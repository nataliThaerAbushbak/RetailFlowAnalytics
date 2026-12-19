"""RFM customer segmentation with log scaling and silhouette-based K selection."""
from math import isfinite
from pyspark.sql import functions as F
from pyspark.ml.feature import VectorAssembler, StandardScaler
from pyspark.ml.clustering import KMeans
from pyspark.ml.evaluation import ClusteringEvaluator
from data_cleaning import prepare_customer_data


def customer_segmentation(df, max_k=10, seed=42):
    if max_k < 2:
        raise ValueError("max_k must be at least 2")
    spark = df.sparkSession
    customers = prepare_customer_data(df).withColumn(
        "TotalAmount", F.col("Quantity") * F.col("Price")
    )
    reference_date = customers.agg(
        F.date_add(F.to_date(F.max("InvoiceDate")), 1).alias("ReferenceDate")
    ).first()["ReferenceDate"]
    if reference_date is None:
        raise ValueError("No valid customer purchases for RFM")

    rfm = customers.groupBy("Customer ID").agg(
        F.max("InvoiceDate").alias("LastPurchase"),
        F.countDistinct("Invoice").alias("Frequency"),
        F.sum("TotalAmount").alias("Monetary"),
    ).withColumn("Recency", F.datediff(F.lit(reference_date), F.col("LastPurchase")))
    rfm = rfm.select("Customer ID", "Recency", "Frequency", "Monetary")
    rfm = rfm.filter((F.col("Monetary") > 0) & (F.col("Monetary") < float("inf")) &
                     ~F.isnan("Monetary") & (F.col("Frequency") > 0))

    metrics = ["Recency", "Frequency", "Monetary"]
    log_columns = [f"{c}_log" for c in metrics]
    for c, log_c in zip(metrics, log_columns):
        rfm = rfm.withColumn(log_c, F.log1p(F.col(c)))

    n = rfm.count()
    distinct_features = rfm.select(*log_columns).distinct().count()
    upper_k = min(max_k, n - 1, distinct_features)
    if upper_k < 2:
        raise ValueError("K-Means requires at least three customers and two distinct RFM vectors")

    vectors = VectorAssembler(inputCols=log_columns, outputCol="features").transform(rfm)
    scaler = StandardScaler(inputCol="features", outputCol="scaledFeatures", withStd=True, withMean=True)
    scaled = scaler.fit(vectors).transform(vectors).cache()
    evaluator = ClusteringEvaluator(featuresCol="scaledFeatures", predictionCol="prediction", metricName="silhouette")
    scores = []
    best_model = None
    best_score = float("-inf")
    try:
        for k in range(2, upper_k + 1):
            model = KMeans(featuresCol="scaledFeatures", k=k, seed=seed).fit(scaled)
            predictions = model.transform(scaled)
            actual_k = predictions.select("prediction").distinct().count()
            if actual_k < 2 or actual_k >= n:
                continue
            score = evaluator.evaluate(predictions)
            if not isfinite(score):
                continue
            scores.append((k, actual_k, float(score)))
            print(f"K={k}, actual clusters={actual_k}, silhouette={score:.4f}", flush=True)
            if score > best_score:
                best_score, best_model = score, model
        if best_model is None:
            raise ValueError("No valid K-Means model could be evaluated")

        # IDs are arbitrary: do not assume cluster 0 is high-value.
        segments = best_model.transform(scaled).select(
            "Customer ID", *metrics, "prediction"
        ).withColumn("CustomerSegment", F.concat(F.lit("Cluster "), F.col("prediction").cast("string")))
        profile = segments.groupBy("prediction", "CustomerSegment").agg(
            F.count("*").alias("CustomerCount"),
            F.round(F.avg("Recency"), 2).alias("Avg_Recency"),
            F.round(F.avg("Frequency"), 2).alias("Avg_Frequency"),
            F.round(F.avg("Monetary"), 2).alias("Avg_Monetary"),
        ).withColumn("Percentage", F.round(F.col("CustomerCount") * 100.0 / n, 2)).orderBy("prediction")
        counts = profile.select("prediction", "CustomerSegment", "CustomerCount", "Percentage")
        summary = best_model.summary
        evaluation = spark.createDataFrame([(
            int(best_model.getK()), int(segments.select("prediction").distinct().count()),
            int(n), float(best_score), float(summary.trainingCost), int(summary.numIter),
            reference_date.isoformat(), int(seed)
        )], ["SelectedK", "ActualClusters", "TotalCustomers", "SilhouetteScore",
             "TrainingCost", "Iterations", "ReferenceDate", "Seed"])
        score_table = spark.createDataFrame(scores, ["K", "ActualClusters", "SilhouetteScore"])
        return {"customer_segments": segments, "cluster_profile": profile,
                "cluster_counts": counts, "model_evaluation": evaluation,
                "silhouette_scores": score_table}
    finally:
        scaled.unpersist()
