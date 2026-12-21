import unittest
from datetime import datetime, timezone
from unittest.mock import Mock
from test_access_control import FakeClientError
import access_requests as ar

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)
TOPIC = "arn:aws:sns:us-east-1:123456789012:RetailFlowAccessRequests"

class AccessRequestTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.table = self.session.resource.return_value.Table.return_value
        self.sns = self.session.client.return_value

    def submit(self, email="Student@Example.com"):
        return ar.submit_access_request(email, TOPIC, self.session, NOW)

    def test_invalid_email_never_contacts_aws(self):
        for value in ("", "a", "x@example.com\nInjected", "x..y@example.com", "a@-example.com", "a"*65+"@example.com"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.submit(value)
        self.session.resource.assert_not_called()
        self.session.client.assert_not_called()

    def test_email_deduplicated_and_global_limit_atomic(self):
        self.assertEqual(self.submit(), "received")
        kw = self.table.update_item.call_args.kwargs
        self.assertEqual(kw["Key"], {"pk": "2026-12-21"})
        self.assertIn("attribute_not_exists(#request)", kw["ConditionExpression"])
        self.assertIn("#count < :limit", kw["ConditionExpression"])
        self.assertEqual(kw["ExpressionAttributeValues"][":limit"], 10)
        self.assertEqual(kw["ExpressionAttributeValues"][":request"]["email"], "student@example.com")
        self.assertEqual(len(kw["ExpressionAttributeNames"]["#request"]), 72)
        self.assertEqual(kw["ExpressionAttributeValues"][":expiry"] - int(NOW.timestamp()), 30*86400)

    def test_notification_uses_fixed_topic(self):
        self.assertEqual(self.submit(), "received")
        kw = self.sns.publish.call_args.kwargs
        self.assertEqual(kw["TopicArn"], TOPIC)
        self.assertIn("student@example.com", kw["Message"])
        self.assertIn("No account has been created", kw["Message"])

    def test_duplicate_or_limit_never_notifies(self):
        self.table.update_item.side_effect = FakeClientError("ConditionalCheckFailedException")
        self.assertEqual(self.submit(), "limited")
        self.sns.publish.assert_not_called()

    def test_storage_failure_never_notifies(self):
        self.table.update_item.side_effect = FakeClientError("AccessDeniedException")
        self.assertEqual(self.submit(), "unavailable")
        self.sns.publish.assert_not_called()

    def test_notification_failure_keeps_saved_request(self):
        self.sns.publish.side_effect = RuntimeError("Offline")
        self.assertEqual(self.submit(), "received")
        self.table.update_item.assert_called_once()

    def test_disabled_form_cannot_store_request(self):
        self.assertEqual(ar.submit_access_request("student@example.com", "", self.session, NOW), "unavailable")
        self.session.resource.assert_not_called()
