"""Input and cleaning helpers for the Online Retail II column layout."""
from pyspark.sql import functions as F

REQUIRED_COLUMNS = (
    "Invoice", "StockCode", "Description", "Quantity", "InvoiceDate",
    "Price", "Customer ID", "Country",
)


def load_data(spark, input_path, input_format="csv"):
    if input_format == "csv":
        df = spark.read.option("header", True).option("inferSchema", True).csv(input_path)
    elif input_format == "json":
        df = spark.read.json(input_path)
    elif input_format == "parquet":
        df = spark.read.parquet(input_path)
    else:
        raise ValueError(f"Unsupported input format: {input_format}")

    for alias, canonical in (("InvoiceNo", "Invoice"), ("UnitPrice", "Price"), ("CustomerID", "Customer ID")):
        if canonical not in df.columns and alias in df.columns:
            df = df.withColumnRenamed(alias, canonical)

    missing = sorted(set(REQUIRED_COLUMNS) - set(df.columns))
    if missing:
        raise ValueError(f"Missing retail columns: {', '.join(missing)}")

    # Normalize the fields used by the analyses. Invalid casts become null.
    for name in ("Invoice", "StockCode", "Description", "Customer ID", "Country"):
        df = df.withColumn(name, F.col(name).cast("string"))
    df = df.withColumn("Quantity", F.expr("try_cast(`Quantity` as double)"))
    df = df.withColumn("Price", F.expr("try_cast(`Price` as double)"))
    return df.withColumn("InvoiceDate", F.expr("try_cast(`InvoiceDate` as timestamp)"))


def _finite(name):
    c = F.col(name)
    return c.isNotNull() & ~F.isnan(c) & (F.abs(c) < float("inf"))


def clean_data(df):
    return df.filter(_finite("Quantity") & _finite("Price") &
                     (F.col("Quantity") > 0) & (F.col("Price") > 0))


def prepare_net_sales(df, remove_duplicates=False):
    # Keep negative quantities (returns/cancellations) at positive prices.
    net_df = df.filter(_finite("Quantity") & _finite("Price") &
                       (F.col("Price") > 0))
    return net_df.dropDuplicates() if remove_duplicates else net_df


def prepare_customer_data(df):
    return clean_data(df).filter(
        F.col("Customer ID").isNotNull() &
        (F.length(F.trim(F.col("Customer ID"))) > 0) &
        F.col("Invoice").isNotNull() & F.col("InvoiceDate").isNotNull()
    )


def run_data_cleaning(df):
    return clean_data(df)


def handle_missing_values(df):
    result = df.dropna(subset=list(REQUIRED_COLUMNS))
    for name in ("Invoice", "StockCode", "Description", "Customer ID", "Country"):
        result = result.filter(F.length(F.trim(F.col(name))) > 0)
    return result


def remove_duplicates(df):
    return df.dropDuplicates()
