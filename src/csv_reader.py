import pandas as pd

def read_csv(logger, data_dir):

    try:
        df_customers = pd.read_csv(data_dir + 'customers.csv')
        #print(df_customers.head())

        df_policies = pd.read_csv(data_dir + 'policies.csv')
        #print(df_policies.head())
        df_quote_versions = pd.read_csv(data_dir + 'quote_versions.csv')
        #print(df_quote_versions.head())
        df_quotes = pd.read_csv(data_dir + 'quotes.csv')
        #print(df_quotes.head())

        return (df_customers, df_policies, df_quote_versions, df_quotes)

    except Exception as e:
        logger.error(f"Unexpected {e=}, {type(e)=}")

