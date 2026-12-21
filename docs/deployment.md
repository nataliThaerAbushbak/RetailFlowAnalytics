# Deployment notes

The final RetailFlow deployment runs in AWS region us-east-1. The Streamlit application runs in an ECS Express Mode service using Fargate with 0.5 vCPU and 2 GB memory. It uses port 8501 internally and an HTTPS endpoint externally. Spark runs separately on EMR Serverless.

## Final configuration

| Service | Resource |
| --- | --- |
| S3 | retailflow-analytics-2027-nw |
| EMR Serverless | RetailFlow-Spark |
| EMR release | emr-spark-8.0.0 |
| ECS cluster | RetailFlow-Cluster |
| ECS Express service | retailflow-secure |
| ECR repository | retailflow-frontend |
| Deployed ECR image tag | secure-v3 |
| Cognito user pool | RetailFlowUsers |
| DynamoDB usage table | RetailFlowUsage |
| DynamoDB access request table | RetailFlowAccessRequests |
| SNS topic | RetailFlowAccessRequests |
| CloudWatch log group | /aws/ecs/RetailFlow-Cluster/retailflow-secure-3bfe |

[Hosted application](https://re-d5275f69008a4e49b5d66c2a86cdddd6.ecs.us-east-1.on.aws)

The resource identifiers in the code belong to the course AWS account. Keep this repository private and share it with authorized reviewers. Never commit the Cognito client secret, cookie secret, AWS keys or user credentials.

## Build and configuration

The deployed frontend uses the code in commit [67a31cb](https://github.com/nataliThaerAbushbak/RetailFlowAnalytics/commit/67a31cbde413a818fb0d2797bbcfe8f124288191). We built it in CloudShell by extending the working secure-v2 image with the updated authentication and access request modules. The repository Dockerfile can also build the frontend from source.

The ECS execution role retrieves the image, writes container logs and reads the encrypted authentication configuration from Systems Manager. The application task role can submit and monitor the project's EMR jobs, access the specific S3 prefixes, update the DynamoDB quota and request tables, and publish to the SNS topic. The Spark execution role is separate. The application task role does not have permission to create Cognito users.

See [Secure deployment](../frontend/SECURE_DEPLOYMENT.md), [Access requests](../frontend/ACCESS_REQUESTS.md), and the two task policy JSON files in the frontend folder for setup requirements. A rebuild from source requires the same authentication and AWS environment settings. Dependency versions use ranges rather than a fully pinned lockfile.

## Access for demonstration

Invite authorized reviewers through Cognito or ask them to submit a request from the RetailFlow landing page. Review the email before manually inviting the account. Each approved user creates their own password. The daily allowance is three jobs per user; the upload limit is 150 MiB.

## Original deployment

The earlier ECS service, RetailFlow-Web, used HTTP on port 8501 with inbound access limited to the team's permitted IP. Its configuration in the deployment folder is historical and should not be used as the final public service configuration. After validating the secure service, the team set the old service's desired task count to zero. The stop request returned desired zero while one task was still shutting down.

The final Express service is separate and remains running for demonstration. ECS, load balancing, public IPv4 addresses, logs, S3 and other resources may still incur charges. Job limits and budget alerts are not account spending caps. After the course demonstration, remove the hosted service if it is no longer needed while preserving the project source and required results.
