"""Command-line Spark job. Master is supplied by spark-submit, not hardcoded."""
import argparse
import time
from pyspark.sql import SparkSession
from data_cleaning import load_data, run_data_cleaning, handle_missing_values, remove_duplicates
from dataset_summary import dataset_summary
from top_products import top_products
from kmeans import customer_segmentation
from monthly_sales import monthly_sales
from sales_prediction import sales_prediction


def parse_args():
    parser = argparse.ArgumentParser(description="RetailFlow Spark analytics")
    parser.add_argument("--input", required=True, help="Input file or directory, local or S3")
    parser.add_argument("--output", required=True, help="New output directory/prefix, local or S3")
    parser.add_argument("--format", choices=["csv", "json", "parquet"], default="csv")
    parser.add_argument("--task", choices=["summary", "top_products", "kmeans", "monthly_sales", "sales_prediction", "data_cleaning", "handle_missing_values", "remove_duplicates", "all"], default="all")
    parser.add_argument("--top-n", type=int, default=10)
    parser.add_argument("--max-k", type=int, default=10)
    parser.add_argument("--remove-net-duplicates", action="store_true", help="Experimental deduplication for top products only")
    return parser.parse_args()


def save_table(df, output, name):
    path = output.rstrip("/") + "/" + name
    df.write.mode("errorifexists").option("header", True).csv(path)
    print(f"Saved: {path}", flush=True)


def main():
    args = parse_args()
    spark = SparkSession.builder.appName("RetailFlowAnalytics").getOrCreate()
    start = time.perf_counter()
    try:
        df = load_data(spark, args.input, args.format).cache()
        if args.task in ("summary", "all"):
            for name, table in dataset_summary(df).items():
                save_table(table, args.output, name)
        if args.task in ("top_products", "all"):
            result = top_products(df, args.top_n, args.remove_net_duplicates)
            save_table(result, args.output, "top_products")
        if args.task in ("kmeans", "all"):
            for name, table in customer_segmentation(df, args.max_k).items():
                save_table(table, args.output, name)
        if args.task in ("monthly_sales", "all"):
            save_table(monthly_sales(df), args.output, "monthly_sales")
        if args.task in ("sales_prediction", "all"):
            for name, table in sales_prediction(df).items():
                save_table(table, args.output, name)
        preparation = {
            "data_cleaning": (run_data_cleaning, "cleaned_data"),
            "handle_missing_values": (handle_missing_values, "data_without_missing"),
            "remove_duplicates": (remove_duplicates, "data_without_duplicates"),
        }
        if args.task in preparation:
            operation, name = preparation[args.task]
            result = operation(df).cache()
            before, after = df.count(), result.count()
            save_table(result, args.output, name)
            audit = spark.createDataFrame([(before, after, before - after)], ["InputRows", "OutputRows", "RemovedRows"])
            save_table(audit.coalesce(1), args.output, "preparation_audit")
            result.unpersist()
        print(f"Completed task={args.task}; elapsed seconds={time.perf_counter() - start:.3f}", flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
