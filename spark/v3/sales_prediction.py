"""Predict transaction quantity using the original notebook's linear regression."""
from pyspark.sql import functions as F
from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import LinearRegression
from pyspark.ml.evaluation import RegressionEvaluator
from data_cleaning import clean_data


def sales_prediction(df):
    """Return held-out predictions and evaluation metrics as Spark tables."""
    features = (clean_data(df)
        .filter(F.col("InvoiceDate").isNotNull())
        .withColumn("Year", F.year("InvoiceDate"))
        .withColumn("Month", F.month("InvoiceDate"))
        .withColumn("DayOfWeek", F.dayofweek("InvoiceDate"))
        .withColumn("Hour", F.hour("InvoiceDate")))
    feature_cols = ["Year", "Month", "DayOfWeek", "Hour", "Price"]
    assembled = VectorAssembler(inputCols=feature_cols, outputCol="features").transform(features)
    train_data, test_data = assembled.randomSplit([0.8, 0.2], seed=42)
    train_count, test_count = train_data.count(), test_data.count()
    if train_count < 2 or test_count < 2:
        raise ValueError("Sales prediction requires at least two training and two test rows.")
    model = LinearRegression(featuresCol="features", labelCol="Quantity",
                             predictionCol="prediction", maxIter=100).fit(train_data)
    predictions = model.transform(test_data).select(
        "Invoice", "StockCode", "InvoiceDate", *feature_cols,
        F.col("Quantity").alias("ActualQuantity"),
        F.col("prediction").alias("PredictedQuantity"),
    ).cache()
    scores = {}
    for metric in ("rmse", "mae", "r2"):
        scores[metric] = float(RegressionEvaluator(
            labelCol="ActualQuantity", predictionCol="PredictedQuantity",
            metricName=metric).evaluate(predictions))
    metrics = df.sparkSession.createDataFrame(
        [(train_count, test_count, scores["rmse"], scores["mae"], scores["r2"])],
        ["TrainingRows", "TestingRows", "RMSE", "MAE", "R2"],
    )
    return {"sales_prediction_metrics": metrics, "sales_predictions": predictions}
