"""Public access requests. This module cannot create accounts or submit jobs."""
import hashlib
import logging
import os
import re
from datetime import datetime, timezone, timedelta

REGION = "us-east-1"
TABLE = "RetailFlowAccessRequests"
DAILY_REQUEST_LIMIT = 10
RETENTION_DAYS = 30
logger = logging.getLogger(__name__)

def normalize_email(value):
    if not isinstance(value, str) or len(value) > 254 or any(c in value for c in "\r\n"):
        raise ValueError("Enter a valid email address.")
    email = value.strip().lower()
    local, sep, domain = email.partition("@")
    if (not sep or not 1 <= len(local) <= 64 or not re.fullmatch(
            r"[a-z0-9!#$%&'*+/=?^_`{|}~.\-]+", local)
            or local.startswith(".") or local.endswith(".") or ".." in local
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", domain)):
        raise ValueError("Enter a valid email address.")
    return email


def submit_access_request(value, topic_arn, session=None, now=None):
    """Store first, then notify. Never send email to a visitor-supplied address."""
    email = normalize_email(value)
    if not topic_arn:
        return "unavailable"
    from botocore.exceptions import ClientError
    if session is None:
        import boto3
        session = boto3.Session(region_name=REGION)
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    day = now.date().isoformat()
    key = "request_" + hashlib.sha256(email.encode()).hexdigest()
    try:
        table = session.resource("dynamodb").Table(TABLE)
        table.update_item(
            Key={"pk": day},
            UpdateExpression="SET #request = :request, #count = if_not_exists(#count, :zero) + :one, #expiry = :expiry",
            ConditionExpression="attribute_not_exists(#request) AND (attribute_not_exists(#count) OR #count < :limit)",
            ExpressionAttributeNames={"#request": key, "#count": "request_count", "#expiry": "expires_at"},
            ExpressionAttributeValues={
                ":request": {"email": email, "requested_at": now.isoformat()},
                ":zero": 0, ":one": 1, ":limit": DAILY_REQUEST_LIMIT,
                ":expiry": int((now + timedelta(days=RETENTION_DAYS)).timestamp()),
            },
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return "limited"
        logger.warning("Access request could not be saved.")
        return "unavailable"
    except Exception:
        logger.warning("Access request could not be saved.")
        return "unavailable"

    try:
        session.client("sns").publish(
            TopicArn=topic_arn,
            Subject="RetailFlow: access request",
            Message=f"A visitor requested RetailFlow access.\nEmail (self-reported): {email}\nRequested at: {now.isoformat()}\nReview the request before creating a Cognito invitation. No account has been created.",
        )
    except Exception:
        # The administrator can still review the saved request in DynamoDB.
        logger.warning("Access request saved, but notification failed.")
    return "received"


def show_access_request_form():
    import streamlit as st
    topic = os.getenv("RETAILFLOW_ACCESS_REQUESTS_TOPIC")
    if not topic:
        return
    st.divider()
    st.subheader("Don't have an invitation?")
    st.write("Request access using your email. An administrator will review your request.")
    with st.form("request_access", clear_on_submit=True):
        email = st.text_input("Email address", max_chars=254, placeholder="name@example.com")
        st.caption("Your email is shared with the administrator for access review. Request records are scheduled for deletion after 30 days.")
        submitted = st.form_submit_button("Request access")
    if submitted:
        try:
            outcome = submit_access_request(email, topic)
        except ValueError as exc:
            st.warning(str(exc))
            return
        if outcome == "received":
            st.success("Request received. If approved, you will receive an invitation by email.")
        elif outcome == "limited":
            st.info("A request may already be recorded, or today's request limit has been reached. Please try again tomorrow.")
        else:
            st.error("Access requests are temporarily unavailable. Please try again later.")
