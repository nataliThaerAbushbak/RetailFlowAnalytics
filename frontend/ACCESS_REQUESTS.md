# Requesting workspace access

The sign in landing page has an optional Request access form. Cognito self registration stays disabled. An email submission does not invite a user, grant access, send a message to the submitted address, or start an analysis.

The app stores requests in RetailFlowAccessRequests (partition key pk, string, on demand, TTL expires_at). Each UTC day has a single item, with a hashed email attribute for deduplication. A conditional update permits one request per normalized email per UTC day and at most ten requests in total that day. This bounds notifications, not all network traffic or charges; an abusive visitor can exhaust the shared limit. For a public production service, add bot protection and stronger rate limits. The email is self reported, not verified.

The ECS task role requires only UpdateItem on the new table and Publish to the administrator's SNS topic, as defined in access-request-permissions.json. Do not grant Cognito admin access to the app. Configure an SNS standard topic named RetailFlowAccessRequests and confirm the administrator email subscription. Set RETAILFLOW_ACCESS_REQUESTS_TOPIC on the ECS container to the topic ARN. Keep the existing authentication secret and task role. The form is hidden until the topic is configured.

The administrator can review stored requests even if a notification fails. In CloudShell, use aws dynamodb scan --table-name RetailFlowAccessRequests --region us-east-1. The table contains email addresses, so keep the output private. Requests expire after 30 days; DynamoDB TTL deletion is asynchronous. Review the sender and then create a Cognito invite manually.

Test in an incognito session: submit an approved test email, check confirmation and administrator notification, resubmit the same email and verify no second notification, and confirm the analytics workspace remains inaccessible. Existing invited account login and jobs must still work.
