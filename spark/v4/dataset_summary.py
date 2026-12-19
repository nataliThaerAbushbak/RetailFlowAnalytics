"""Summary tables for normalized input, before sales filtering."""
from pyspark.sql import functions as F
from data_cleaning import clean_data


def dataset_summary(df):
    overview = df.agg(
        F.count("*").alias("TotalRows"),
        F.countDistinct("StockCode").alias("UniqueProducts"),
        F.countDistinct("Customer ID").alias("UniqueCustomers"),
        F.countDistinct("Invoice").alias("UniqueInvoices"),
        F.countDistinct("Country").alias("UniqueCountries"),
    ).withColumn("TotalColumns", F.lit(len(df.columns)))

    missing_values = df.select([
        F.count(F.when(F.col(c).isNull(), 1)).alias(c)
        for c in df.columns
    ])
    numerical_summary = df.select("Quantity", "Price").describe()
    positive = clean_data(df)
    audit = df.sparkSession.createDataFrame([(
        df.count(), positive.count(), positive.dropDuplicates().count()
    )], ["InputRows", "PositiveSalesRows", "DistinctPositiveSalesRows"])
    audit = audit.withColumn("ExcludedRows", F.col("InputRows") - F.col("PositiveSalesRows"))
    audit = audit.withColumn("IdenticalPositiveRows", F.col("PositiveSalesRows") - F.col("DistinctPositiveSalesRows"))

    return {"overview": overview, "missing_values": missing_values,
            "numerical_summary": numerical_summary, "cleaning_audit": audit}
