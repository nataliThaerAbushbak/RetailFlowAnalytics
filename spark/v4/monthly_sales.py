"""Monthly gross sales: positive quantities and prices; excludes returns."""
from pyspark.sql import functions as F
from data_cleaning import clean_data


def monthly_sales(df):
    """Return quantity sold and revenue grouped by calendar month."""
    prepared = clean_data(df).withColumn(
        "YearMonth", F.date_format("InvoiceDate", "yyyy-MM")
    ).filter(F.col("YearMonth").isNotNull())
    return prepared.groupBy("YearMonth").agg(
        F.sum("Quantity").alias("TotalQuantity"),
        F.round(F.sum(F.col("Quantity") * F.col("Price")), 2).alias("TotalRevenue"),
    ).orderBy("YearMonth")
