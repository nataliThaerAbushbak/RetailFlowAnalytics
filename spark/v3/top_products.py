"""Rank products by net quantity; select the most frequent purchase description."""
from pyspark.sql import functions as F
from pyspark.sql.window import Window
from data_cleaning import clean_data, prepare_net_sales


def top_products(df, limit=10, remove_duplicates=False):
    if limit < 1:
        raise ValueError("limit must be positive")

    description_counts = clean_data(df).filter(
        F.col("StockCode").isNotNull() & F.col("Description").isNotNull()
    ).groupBy("StockCode", "Description").count()

    window = Window.partitionBy("StockCode").orderBy(
        F.col("count").desc(), F.col("Description").asc()
    )
    product_names = description_counts.withColumn(
        "rank", F.row_number().over(window)
    ).filter(F.col("rank") == 1).select("StockCode", "Description")

    totals = prepare_net_sales(df, remove_duplicates).filter(
        F.col("StockCode").isNotNull()
    ).groupBy("StockCode").agg(F.sum("Quantity").alias("NetQuantity"))

    return totals.join(product_names, "StockCode", "left").select(
        "StockCode", "Description", "NetQuantity"
    ).orderBy(F.col("NetQuantity").desc(), F.col("StockCode").asc()).limit(limit)
