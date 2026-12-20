import sys
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# These tests use SDK test doubles, so no credentials or AWS account are needed.
class FakeClientError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}
        super().__init__(code)


def install_sdk_doubles():
    for name in ("boto3", "boto3.s3", "boto3.s3.transfer", "botocore",
                 "botocore.config", "botocore.exceptions"):
        sys.modules[name] = types.ModuleType(name)
    sys.modules["boto3.s3.transfer"].TransferConfig = Mock()
    sys.modules["botocore.config"].Config = Mock()
    sys.modules["botocore.exceptions"].ClientError = FakeClientError
    sys.modules["botocore.exceptions"].HTTPClientError = type("HTTPClientError", (Exception,), {})
    sys.modules["botocore.exceptions"].ConnectionError = type("ConnectionError", (Exception,), {})


install_sdk_doubles()
import access_control as a
import aws_service as service

OWNER = "a" * 64
OTHER = "b" * 64
TOKEN = "1" * 32
BUCKET = service.BUCKET
URI = f"s3://{BUCKET}/uploads/ui/{OWNER}/{TOKEN}/sales.csv"
ISSUER = "https://cognito.example/pool"
CLAIMS = {"iss": ISSUER, "aud": "client", "sub": "user", "exp": 2000}


class IdentityTests(unittest.TestCase):
    def test_identity_stable_and_unique(self):
        first = a.identity_owner(CLAIMS, ISSUER, "client", now=1000)
        self.assertEqual(len(first), 64)
        self.assertEqual(first, a.identity_owner(CLAIMS, ISSUER, "client", now=1001))
        self.assertNotEqual(first, a.identity_owner(dict(CLAIMS, sub="other"), ISSUER, "client", now=1000))

    def test_invalid_identity_rejected(self):
        for claims in ({}, dict(CLAIMS, exp=1000), dict(CLAIMS, aud="wrong"), dict(CLAIMS, iss="wrong"), dict(CLAIMS, sub="")):
            with self.subTest(claims=claims), self.assertRaises(PermissionError):
                a.identity_owner(claims, ISSUER, "client", now=1000)

    def test_upload_size(self):
        a.checked_upload_size(a.MAX_UPLOAD_BYTES)
        for size in (0, a.MAX_UPLOAD_BYTES + 1):
            with self.assertRaises(ValueError):
                a.checked_upload_size(size)

    def test_cross_account_upload_and_format_rejected(self):
        self.assertTrue(a.checked_input_key(OWNER, URI, BUCKET, "csv").startswith(a.upload_prefix(OWNER)))
        with self.assertRaises(PermissionError):
            a.checked_input_key(OTHER, URI, BUCKET, "csv")
        with self.assertRaises(ValueError):
            a.checked_input_key(OWNER, URI, BUCKET, "parquet")
        with self.assertRaises(PermissionError):
            a.checked_input_key(OWNER, URI.replace("sales.csv", "../sales.csv"), BUCKET, "csv")

    def test_cross_account_results_rejected(self):
        key = f"{a.result_prefix(OWNER)}{TOKEN}/monthly_sales/part.csv"
        self.assertEqual(a.checked_result_key(OWNER, key), key)
        with self.assertRaises(PermissionError):
            a.checked_result_key(OTHER, key)
        with self.assertRaises(PermissionError):
            a.checked_result_key(OWNER, key.replace("monthly_sales", ".."))

    def test_quota_key_uses_utc_date(self):
        now = datetime(2026,12,20,23,59, tzinfo=timezone.utc)
        self.assertEqual(a.quota_key(OWNER, now), OWNER + "#2026-12-20")


class ServiceTests(unittest.TestCase):
    def job(self, owner=OWNER):
        return {"name": f"{a.job_name_prefix(owner)}monthly_sales-12345678",
                "jobDriver": {"sparkSubmit": {"entryPoint": service.SCRIPT,
                    "entryPointArguments": ["--input", URI, "--output",
                        f"s3://{BUCKET}/{a.result_prefix(owner)}{TOKEN}/",
                        "--format", "csv"]}}}

    def test_job_details_protect_other_owner(self):
        api = Mock()
        api.get_job_run.return_value = {"jobRun": self.job()}
        with patch.object(service, "get_emr", return_value=api):
            self.assertEqual(service.job_details(OWNER, "job"), self.job())
            with self.assertRaises(PermissionError):
                service.job_details(OTHER, "job")

    def test_list_excludes_legacy_and_other_users(self):
        api = Mock()
        api.get_paginator.return_value.paginate.return_value = [
            {"jobRuns": [{"name": self.job()["name"]}, {"name": self.job(OTHER)["name"]},
                         {"name": "RetailFlow-older-job"}]}]
        with patch.object(service, "get_emr", return_value=api):
            self.assertEqual(service.list_jobs(OWNER), [{"name": self.job()["name"]}])

    def test_bad_job_metadata_cannot_list_results(self):
        job = self.job()
        job["jobDriver"]["sparkSubmit"]["entryPointArguments"][3] = f"s3://{BUCKET}/results/old/"
        with patch.object(service, "get_s3") as s3, self.assertRaises(PermissionError):
            service.output_files(OWNER, job)
        s3.assert_not_called()

    def test_cross_account_download_never_calls_s3(self):
        with patch.object(service, "get_s3") as s3, self.assertRaises(PermissionError):
            service.read_output(OTHER, f"{a.result_prefix(OWNER)}{TOKEN}/monthly_sales/part.csv")
        s3.assert_not_called()

    def test_quota_condition_sent_to_dynamodb(self):
        table = Mock()
        with patch.object(service, "get_usage_table", return_value=table):
            service.reserve_job(OWNER)
        args = table.update_item.call_args.kwargs
        self.assertEqual(args["ConditionExpression"], "attribute_not_exists(#used) OR #used < :limit")
        self.assertEqual(args["ExpressionAttributeValues"], {":one": 1, ":limit": 3})

    def test_exhausted_quota_never_starts_job(self):
        s3, emr, table = Mock(), Mock(), Mock()
        s3.head_object.return_value = {"ContentLength": 100}
        table.update_item.side_effect = FakeClientError("ConditionalCheckFailedException")
        with patch.object(service, "get_s3", return_value=s3), patch.object(service, "get_emr", return_value=emr), patch.object(service, "get_usage_table", return_value=table):
            with self.assertRaisesRegex(ValueError, "Daily limit"):
                service.submit_job(OWNER, URI, "monthly_sales", "csv", TOKEN)
        emr.start_job_run.assert_not_called()

    def test_unavailable_quota_fails_closed(self):
        s3, emr = Mock(), Mock()
        s3.head_object.return_value = {"ContentLength": 100}
        with patch.object(service, "get_s3", return_value=s3), patch.object(service, "get_emr", return_value=emr), patch.object(service, "reserve_job", side_effect=RuntimeError("offline")):
            with self.assertRaises(RuntimeError):
                service.submit_job(OWNER, URI, "monthly_sales", "csv", TOKEN)
        emr.start_job_run.assert_not_called()

    def test_job_uses_v4_scoped_output_and_timeout(self):
        s3, emr = Mock(), Mock()
        s3.head_object.return_value = {"ContentLength": 100}
        emr.start_job_run.return_value = {"jobRunId": "abc"}
        with patch.object(service, "get_s3", return_value=s3), patch.object(service, "get_emr", return_value=emr), patch.object(service, "reserve_job") as reserve:
            self.assertEqual(service.submit_job(OWNER, URI, "monthly_sales", "csv", TOKEN), "abc")
        reserve.assert_called_once_with(OWNER)
        kw = emr.start_job_run.call_args.kwargs
        self.assertIn("integrated-v4", kw["jobDriver"]["sparkSubmit"]["entryPoint"])
        self.assertIn(f"s3://{BUCKET}/{a.result_prefix(OWNER)}{TOKEN}/", kw["jobDriver"]["sparkSubmit"]["entryPointArguments"])
        self.assertEqual(kw["executionTimeoutMinutes"], 20)

    def test_unsupported_task_never_calls_aws(self):
        with patch.object(service, "get_s3") as s3, self.assertRaises(ValueError):
            service.submit_job(OWNER, URI, "all", "csv", TOKEN)
        s3.assert_not_called()

    def test_remaining_jobs_persistent(self):
        table = Mock()
        table.get_item.return_value = {"Item": {"used": 2}}
        with patch.object(service, "get_usage_table", return_value=table):
            self.assertEqual(service.remaining_jobs(OWNER), 1)
        self.assertTrue(table.get_item.call_args.kwargs["ConsistentRead"])


if __name__ == "__main__":
    unittest.main()
