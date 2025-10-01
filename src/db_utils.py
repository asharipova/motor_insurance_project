import sqlite3
from datetime import datetime

def setup_db_model(logger, con):

    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER primary key,
            customer_id TEXT NOT NULL,
            name TEXT,
            email TEXT,
            start_date TEXT, 
            end_date TEXT,
            is_current INTEGER
        )
    """)

    cur.execute ("CREATE INDEX  IF NOT EXISTS customers_curr_idx ON customers(customer_id, is_current)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS quotes (
            id INTEGER primary key,
            quote_id TEXT NOT NULL,
            quote_bound_at TEXT,
            renewal_quote_id TEXT,
            policy_id TEXT,
            customer_id TEXT NOT NULL,
            start_date TEXT, 
            end_date TEXT,
            is_current INTEGER
        )
    """)

    cur.execute ("CREATE INDEX  IF NOT EXISTS quotes_curr_idx ON quotes(quote_id, is_current)")

    cur.execute("""
        CREATE TABLE IF NOT EXISTS quote_versions (
            quote_version_id TEXT primary key,
            quote_id TEXT NOT NULL,
            version_number INTEGER NOT NULL,
            policy_holder_age INTEGER,
            vehicle_value REAL,
            vehicle_age INTEGER,
            quote_status TEXT,
            quote_version_created_at TEXT,
            annual_premium REAL
        )
    """)

    cur.execute ("CREATE INDEX  IF NOT EXISTS quote_versions_quote_idx ON quote_versions(quote_id)")
   
    cur.execute("""
        CREATE TABLE IF NOT EXISTS policies (
            id INTEGER primary key,
            policy_id TEXT NOT NULL,
            policy_number TEXT NOT NULL,
            policy_incepts_at TEXT,
            policy_expires_at TEXT,
            policy_terminated_at TEXT,
            customer_id TEXT NOT NULL,
            start_date TEXT, 
            end_date TEXT,
            is_current INTEGER
        )
    """)

    cur.execute ("CREATE INDEX  IF NOT EXISTS policies_curr_idx ON policies(policy_id, is_current)")

    con.commit()   
    return con


def ingest_data(logger, con, df, table_name, table_id):

    cur = con.cursor()

    # Load raw data
    uploaded_at = datetime.now().isoformat()
    default_end_date = datetime(9999, 12, 31)

    logger.debug(f"Before dedup: {len(df.index)}")
    df.drop_duplicates(inplace=True)
    logger.debug(f"After dedup: {len(df.index)}")

    if table_name != 'quote_versions':
        df['start_date'] = uploaded_at
        df['end_date'] = default_end_date
        df['is_current'] = 1
 
    try:
        if table_name != 'quote_versions':
            # Update previous records to keep SCD2 valid
            update_smnt = f"UPDATE {table_name} SET end_date = ?, is_current = 0 WHERE {table_id} = ? AND is_current = 1"
            cur.executemany(update_smnt, [(uploaded_at, x) for x in df[table_id]])
            logger.debug(f'Updated rows in {table_name}: {cur.rowcount}')
    
        df.to_sql(name=table_name, con=con, if_exists='append', index=False)

        logger.debug(f'Inserted into {table_name}: {len(df.index)}')

    except sqlite3.Error as e:
        logger.error(f"INSERT INTO/UPDATE {table_name}: {e}")

    con.commit()

def data_modelling(logger, con):

    cur = con.cursor()

    try:

        cur.execute('DROP TABLE IF EXISTS latest_quote_versions')
        cur.execute('DROP TABLE IF EXISTS active_policies_by_day')
        cur.execute('DROP TABLE IF EXISTS renewal_funnel')


        cur.execute(''' CREATE TABLE latest_quote_versions AS
                            SELECT qv.quote_id, qv.quote_version_id, qv.version_number, q.customer_id, 
                                qv.annual_premium, qv.quote_status, qv.quote_version_created_at, 
                                q.quote_bound_at, q.renewal_quote_id, q.policy_id
                            FROM quote_versions qv
                            JOIN quotes q ON qv.quote_id = q.quote_id
                            WHERE qv.version_number = (SELECT MAX(version_number) FROM quote_versions WHERE quote_id = q.quote_id)
                            AND q.is_current = 1''')
        
        logger.debug('Table latest_quote_versions created.')


        cur.execute(''' CREATE TABLE active_policies_by_day AS
                                WITH RECURSIVE policies_date_range(min_date, max_date) AS (
                                    SELECT MIN(DATE(policy_incepts_at)), MAX(DATE(policy_incepts_at)) FROM policies 
                                    UNION ALL 
                                    SELECT date(min_date, '+1 day'), max_date  FROM policies_date_range WHERE min_date < max_date)
                                SELECT min_date as date_day, count(policy_id) as number_of_active_policies
                                FROM policies_date_range pdr
                                LEFT JOIN policies p
                                ON min_date BETWEEN policy_incepts_at AND policy_expires_at
                                WHERE p.is_current = 1
                                GROUP BY pdr.min_date 
                                ORDER BY 1''')
        
        logger.debug('Table active_policies_by_day created.')

        
        cur.execute(''' CREATE TABLE renewal_funnel AS
                                SELECT
                                    p.customer_id,  p.policy_id, p.policy_number,  p2.policy_id as renewal_policy_id, 
                                    p2.policy_number as renewal_policy_number, 
                                    IIF(p.policy_terminated_at is not null, 1, 0) as cancelled_original_policy, 
                                    IIF(lqv2.version_number > 1, 1, 0) as edited_renewal_quote,
                                    IIF(q2.quote_bound_at is not null, 1, 0) as bound_renewal,
                                    IIF(p2.policy_incepts_at is not null, 1, 0) as incepted_renewal, lqv2.quote_status 
                                FROM policies p
                                JOIN quotes q
                                ON p.policy_id  = q.policy_id AND p.is_current = 1 AND q.is_current = 1
                                JOIN quotes q2
                                ON q.renewal_quote_id = q2.quote_id AND q2.is_current = 1
                                JOIN policies p2
                                ON p2.policy_id  = q2.policy_id AND p2.is_current = 1
                                JOIN latest_quote_versions lqv2
                                ON lqv2.quote_id  = q2.quote_id''')
        
        logger.debug('Table renewal_funnel created.')


    except sqlite3.Error as e:
        logger.error(f"CREATE TABLE latest_quote_versions AS: {e}")


def data_analytics(logger, con):
    ''' ● What is the average quoted, bound and incepted premium over the last 90 days? 
        ● How many customers have had more than 1 policy active at the same time? 
        ● What is the bind rate by day for the last 30 days? '''

    cur = con.cursor()

    try:

        cur.execute('DROP VIEW IF EXISTS vw_avg_quoted_bound_incepted_90days')
        cur.execute('DROP VIEW IF EXISTS vw_num_customers_with_multi_active_policies')
        cur.execute('DROP VIEW IF EXISTS vw_bind_rate_30days')


        cur.execute(''' CREATE VIEW vw_avg_quoted_bound_incepted_90days AS
                            SELECT
                                ROUND(AVG(CASE WHEN quote_bound_at IS NULL THEN annual_premium END), 2) AS avg_quoted,
                                ROUND(AVG(CASE WHEN quote_bound_at IS NOT NULL THEN annual_premium END), 2) AS avg_bound,
                                ROUND(AVG(CASE WHEN policy_incepts_at IS NOT NULL THEN annual_premium END), 2) AS avg_incepted
                            FROM latest_quote_versions lqv
                            LEFT JOIN policies p
                            ON lqv.policy_id = p.policy_id AND p.is_current  = 1
                            WHERE quote_version_created_at >= DATE('now', '-90 days')''')
        
        logger.debug('View vw_avg_quoted_bound_incepted_90days created.')

        cur.execute(''' CREATE VIEW vw_num_customers_with_multi_active_policies AS
                            SELECT count(p.customer_id) as customers_with_multi_active_policies
                            FROM policies p
                            JOIN  policies p2
                                ON p.customer_id = p2.customer_id 
                                AND p.policy_id <> p2.policy_id
                                AND p.policy_expires_at >= p2.policy_incepts_at 
                                AND p.policy_incepts_at < p2.policy_incepts_at 
                                AND p.is_current = 1 AND p2.is_current = 1''')
        
        logger.debug('View vw_num_customers_with_multi_active_policies created.')
                
        cur.execute(''' CREATE VIEW vw_bind_rate_30days AS
                            SELECT 1.0 * COUNT(CASE WHEN quote_bound_at IS NOT NULL THEN 1 END) / COUNT(*) AS bind_rate
                            FROM latest_quote_versions
                            WHERE quote_version_created_at >= DATE('now', '-30 days')
                            GROUP BY date_day''')
        
        logger.debug('View vw_bind_rate_30days created.')


    except sqlite3.Error as e:
        logger.error(f"CREATE TABLE latest_quote_versions AS: {e}")


def close_db(con):
    con.close()