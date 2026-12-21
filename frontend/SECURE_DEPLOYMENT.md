# Hosted workspace access

This version keeps the existing Streamlit interface and the integrated V4 Spark jobs. It adds invitation only accounts for the hosted demo. Existing S3 results and old job runs are retained, but they are not included in the new accounts' job history.

## Access and limits

Amazon Cognito is the OpenID Connect identity provider. Public sign up must remain disabled. The administrator creates invited accounts and Cognito handles their passwords. Streamlit checks the signed identity, issuer, audience and expiration before rendering the workspace.

Each account has a stable identifier derived from the issuer and subject claim. New dataset and result paths are under uploads/ui and results/ui, with separate account folders. Job names and input and output paths are checked on the server. Accounts do not have AWS credentials or direct access to the S3 bucket.

An account can submit three jobs per UTC day. The DynamoDB table RetailFlowUsage (string partition key pk, on demand capacity) stores the counter. A conditional update reserves a slot before an EMR job is submitted. A failed submission still consumes that slot. Each selected analysis is one job. The upload limit is 150 MiB. Individual output reads are limited to 100 MiB. The Spark timeout is 20 minutes.

The daily quota does not include storage costs or impose a global AWS spending cap. AWS Budgets alerts are also not hard spending limits. Do not keep the service running unnecessarily.

## Deployment settings

Build the Dockerfile in the frontend directory and publish the new image separately from the existing image. A secure image that has no authentication configuration only shows a configuration message. Keep the current restricted service unchanged until the new deployment is verified.

The new ECS service needs a task execution role for image pulls, logs and retrieval of the authentication parameter from Systems Manager. The application task role needs the permissions in secure-task-permissions.json; it also needs the ECS task trust relationship. The existing EMR execution role still needs access to the Spark scripts, uploaded files, results and logs. Express Mode needs its separate infrastructure role.

Use one Fargate task initially and health check path /_stcore/health. Configure an HTTPS URL from ECS Express Mode before creating the Cognito app client. Use Authorization Code with the openid, email and profile scopes and a client secret. Register the service URL followed by /oauth2callback as the callback URL. Register the root service URL as the sign out URL.

Store the JSON authentication configuration in an SSM SecureString parameter. Pass it to the ECS container as the secret environment variable RETAILFLOW_AUTH_JSON. The fields are redirect_uri, cookie_secret, client_id, client_secret, server_metadata_url and optionally logout_url. Generate the cookie secret randomly, and never commit this JSON or paste it into messages. The discovery URL is the user pool issuer followed by /.well-known/openid-configuration. For the optional logout URL use the Cognito hosted domain /logout endpoint with the client_id and encoded logout_uri query parameters. The sign in screen offers a link to clear the Cognito session as well as login.

## Access requests

For the optional request form, see [Requesting workspace access](ACCESS_REQUESTS.md). This uses a separate DynamoDB table and SNS topic, with the additional permissions in access-request-permissions.json. Account creation remains an administrator action.

## Verification

Run the local tests with python -m unittest discover -s frontend/tests -v. They use SDK test doubles and do not create cloud resources. The final live results are recorded in [Verification notes](../docs/verification.md). The following checklist describes recommended verification steps, including checks not yet recorded live.

1. Open the URL in a private browser window and confirm the workspace is not visible before login.
2. Confirm that an invited user can change their temporary password and sign in.
3. Upload the small sample dataset and run Monthly Sales. The January 2010 quantity should be 6 and revenue 26; February should be 1 and 3.
4. Sign in as a second invited user in a separate browser, and confirm the first account's jobs and results are absent.
5. Confirm the daily allowance persists across new browser sessions. After three attempted jobs, a fourth should be blocked.
6. Confirm a file larger than the upload limit cannot be uploaded. Check the job history, results and downloads.
7. Verify sign out, and use the link to clear the hosted login session on shared devices.

Use the existing performance evaluation results for the Spark report. These changes are to the web access layer, not the V4 analysis algorithms.
