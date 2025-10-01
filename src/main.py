import csv_reader as csv
import db_utils as db
import logging
import yaml
import sqlite3


def main():
    config = yaml.safe_load(open("src/config.yml"))

    # Logger set up
    logging.basicConfig(
        filename=config.get('log_file_name'),
        level=config.get('file_logging_level'),
        format="%(asctime)s - %(module)s - %(levelname)s - %(message)s")
    consoleHandler = logging.StreamHandler()
    consoleHandler.setLevel(config.get('console_logging_level'))
    formatter = logging.Formatter('%(name)-12s: %(levelname)-8s %(message)s')
    consoleHandler.setFormatter(formatter)
    logging.getLogger('').addHandler(consoleHandler)

    logger = logging.getLogger(__name__)

    try:

        df_customers, df_policies, df_quote_versions, df_quotes = csv.read_csv(logger, 'data/')

        db_path = 'db/motor_insurance.db'
        con = sqlite3.connect(db_path)
        logger.debug(f'db_path = {db_path}')
        db.setup_db_model(logger, con)
        db.ingest_data(logger, con, df_customers, 'customers', 'customer_id')
        db.ingest_data(logger, con, df_policies, 'policies', 'policy_id')
        db.ingest_data(logger, con, df_quotes, 'quotes', 'quote_id')
        db.ingest_data(logger, con, df_quote_versions, 'quote_versions', 'quote_id')
        db.data_modelling(logger, con)
        db.data_analytics(logger, con)

        logger.debug('The app finished successfully.')

    except Exception as e:
        logger.error(f"Unexpected {e=}, {type(e)=}")


if __name__ == "__main__":
    main()