# Deployment notes

The application ran in AWS region us-east-1. Streamlit used port 8501 in a Fargate task with 0.5 vCPU and 2 GB of memory. ECS pulled its image from the private ECR repository. EMR Serverless ran Spark independently.

## Project resources

| Service | Resource |
| --- | --- |
| S3 | retailflow-analytics-2027-nw |
| EMR Serverless | RetailFlow-Spark |
| EMR release | emr-spark-8.0.0 |
| ECS cluster | RetailFlow-Cluster |
| ECS service | RetailFlow-Web |
| ECS task family | retailflow-frontend |
| ECR repository | retailflow-frontend |
| CloudWatch log group | /ecs/retailflow |

These identifiers are specific to the course project. The configuration contains account identifiers but no AWS access keys. Keep the repository private while it contains these values. To deploy on another account, change the resource identifiers and set up suitable IAM roles.

## Container build

From the frontend folder:

```bash
docker build -t retailflow-frontend:latest .
```

Push the image to the private ECR repository and use it in the ECS task definition. The task execution role pulls the image and writes container logs. The task role allows the interface to upload data to S3 and submit and monitor EMR jobs. The Spark runtime role is separate.

The task definition and IAM policy files in this repository reflect the settings used during the demonstration. The network configuration is intentionally not included with personal IP addresses.

## Access and cost

During the deployment test, the ECS task had a public IP with inbound port 8501 restricted to the team's allowed IP. This is an HTTP test deployment, not a public production endpoint. Use only synthetic or otherwise non sensitive data on that endpoint. Access for the instructor must be configured separately. Avoid opening the service to the entire internet because a visitor could submit billable Spark jobs and view results.

The task public IP can change when the service restarts. To stop hosting charges for the running container when it is not needed, scale the service to zero:

```bash
aws ecs update-service --cluster RetailFlow-Cluster --service RetailFlow-Web --desired-count 0 --region us-east-1
```

ECR storage, S3 storage and other resources may still incur charges. Restore the desired count to one for the next authorized demonstration and retrieve the new task IP.
