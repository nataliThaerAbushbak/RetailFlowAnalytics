# RetailFlow Analytics

RetailFlow Analytics is a project for our Distributed and Cloud Systems course. We built a web application that accepts retail transaction data, runs Apache Spark jobs on AWS and displays the results in a browser.

Our goal was to make it possible to explore a retail dataset without writing Spark commands for every analysis. The web application handles the upload, job submission, monitoring and result display. Spark handles the actual data processing.

## How the system works

The interface is built with Streamlit. When a dataset is uploaded, it is stored in Amazon S3. The application submits the selected operation to EMR Serverless through the AWS SDK. Spark reads the data from S3, runs the analysis and writes its results back to S3. The interface then reads these results and displays tables and charts.

The Streamlit application is hosted on Amazon ECS using Fargate. Its Docker image is stored in Amazon ECR. IAM roles give the application access to the resources it needs, without storing AWS access keys in the container.

## Available analyses

| Operation | Description |
| --- | --- |
| Dataset summary | Counts records, columns, products, customers, invoices and countries. Shows missing values and numerical statistics. |
| Data cleaning | Filters out invalid quantities and prices according to the sales analysis rules. |
| Handle missing values | Removes records with missing required fields or blank text values. |
| Remove duplicates | Removes identical records. |
| Top products | Ranks products by net quantity sold, including returns. |
| Monthly sales | Calculates positive sales quantity and revenue by month. |
| Customer segmentation | Groups customers using K Means and recency, frequency and monetary features. |
| Linear regression | Predicts the quantity in a transaction and evaluates predictions using RMSE, MAE and R². |

The application supports CSV, JSON and Parquet files with the retail column structure. Each selected operation runs as a separate Spark job.

## Dataset

We used the Online Retail II dataset for our main experiments. It contains 1,067,371 transaction records from December 2009 to December 2011. The columns include invoice number, product code, description, quantity, transaction date, price, customer ID and country.

The original dataset is not stored in this repository. The examples folder contains a small synthetic file that we used to check the monthly sales calculation.

## Performance evaluation

We tested Top Products and Monthly Sales with 1, 2, 4 and 8 configured executors. Each driver and executor had 2 CPU cores and 4 GB of memory. Dynamic allocation was disabled during these experiments.

The V3 evaluation includes three successful runs for each configuration, giving 24 recorded observations. After adding more data preparation options in V4, we compared the source code and ran eight additional verification jobs on the same full dataset. All eight completed successfully.

| Workload | V3 mean with 1 executor | V3 mean with 8 executors |
| --- | ---: | ---: |
| Top Products | 157.33 s | 132.67 s |
| Monthly Sales | 205.00 s | 149.67 s |

The V3 measurements use the runtime shown in the AWS console. The V4 verification file records both execution duration and the time between job creation and the last status update. These measurements are kept separate. We observed variation between runs, especially during resource provisioning, so we do not assume that adding executors always makes a job faster.

See the performance folder for the original workbook, charts, run records and V4 verification data.

## Running the project

The frontend needs AWS access to the S3 bucket and EMR Serverless application. For local use, configure AWS credentials through an appropriate AWS profile or credential provider, then run:

```bash
cd frontend
python -m pip install -r requirements.txt
streamlit run app.py
```

The project was deployed using the Dockerfile in the frontend folder. The AWS deployment configuration and instructions are in the deployment folder and the deployment notes.

The Spark source is separated into V3 and V4 so the original benchmarks can be traced to their implementation. V4 is the version used by the deployed interface.

## Repository contents

| Folder | Contents |
| --- | --- |
| frontend | Streamlit application, AWS service and Dockerfile |
| spark | V3 and V4 Spark entry points and analysis modules |
| performance | Original performance evaluation and V4 verification results |
| deployment | ECS task configuration and IAM policies |
| notebooks | Initial analysis and regression experiments |
| examples | Synthetic data and expected monthly sales result |
| docs | Deployment and verification notes |

## Contributors

Natali Abushbak and Wafaa Obaid.

We worked on the Spark analyses, AWS configuration, interface integration, deployment and testing as part of the course project.
