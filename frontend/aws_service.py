from io import BytesIO
import os
from access_control import (
    MAX_OUTPUT_BYTES, DAILY_JOB_LIMIT, TASKS, checked_owner, upload_prefix,
    result_prefix, job_name_prefix, checked_token, checked_filename,
    checked_upload_size, checked_input_key, checked_result_key, quota_key,
)
from uuid import uuid4
from pathlib import PurePosixPath
import boto3
from boto3.s3.transfer import TransferConfig
from botocore.config import Config
from botocore.exceptions import ClientError, HTTPClientError, ConnectionError as AWSConnectionError

UPLOAD_CONFIG = Config(connect_timeout=30, read_timeout=180,
                       retries={"mode": "standard", "total_max_attempts": 6})

def upload_error_message(exc):
    if isinstance(exc, ClientError):
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("AccessDenied", "Forbidden"):
            return "S3 denied access. Check upload permissions for this AWS profile."
        if code in ("ExpiredToken", "InvalidAccessKeyId"):
            return "Check the credentials for your AWS profile and try again."
    if isinstance(exc, (HTTPClientError, AWSConnectionError)):
        return "Connection to S3 interrupted. Check your connection and click Upload to AWS S3 to restart."
    return "Upload could not be confirmed. Check your AWS connection and try again."


BUCKET = 'retailflow-analytics-2027-nw'
REGION = 'us-east-1'

def get_s3(config=None):
    profile = os.getenv('AWS_PROFILE')
    return boto3.Session(profile_name=profile or None, region_name=REGION).client('s3', config=config)

def check_connection(owner):
    get_s3().list_objects_v2(Bucket=BUCKET, Prefix=result_prefix(owner), MaxKeys=1)
    remaining_jobs(owner)
    return True

def upload_dataset(owner, filename, data, progress=None):
    total = len(data)
    checked_upload_size(total)
    name = checked_filename(filename)
    key = f'{upload_prefix(owner)}{uuid4().hex}/{name}'
    sent = 0
    last = 0

    def report(delta):
        nonlocal sent, last
        # SDK retries can rewind a part and report a negative delta.
        sent = max(0, sent + delta)
        percent = min(99, sent * 100 // max(total, 1))
        if progress and percent != last:
            progress(percent)
            last = percent

    # Keep Streamlit callbacks on the script thread.
    options = dict(multipart_threshold=8 * 1024**2, multipart_chunksize=5 * 1024**2,
                   max_concurrency=1, use_threads=False)
    if hasattr(TransferConfig(), "preferred_transfer_client"):
        options["preferred_transfer_client"] = "classic"
    with BytesIO(data) as stream:
        get_s3(UPLOAD_CONFIG).upload_fileobj(
            stream, BUCKET, key, Callback=report, Config=TransferConfig(**options))
    if progress:
        progress(100)
    return f's3://{BUCKET}/{key}'

APPLICATION_ID = '00gat3slocrqd909'
ROLE = 'arn:aws:iam::267908812412:role/RetailFlow-EMR-Runtime-Role'
SCRIPT = f's3://{BUCKET}/scripts/integrated-v4/main.py'
PARAMETERS = f'--conf spark.submit.pyFiles=s3://{BUCKET}/scripts/integrated-v4/retailflow_modules.zip --conf spark.driver.cores=2 --conf spark.driver.memory=4g --conf spark.executor.cores=2 --conf spark.executor.memory=4g --conf spark.dynamicAllocation.enabled=false --conf spark.executor.instances=2'

def get_emr():
    return boto3.Session(profile_name=os.getenv('AWS_PROFILE') or None, region_name=REGION).client('emr-serverless')

def get_usage_table():
    return boto3.Session(profile_name=os.getenv('AWS_PROFILE') or None,
                         region_name=REGION).resource('dynamodb').Table(
                             os.getenv('RETAILFLOW_USAGE_TABLE', 'RetailFlowUsage'))


def remaining_jobs(owner):
    row = get_usage_table().get_item(Key={'pk': quota_key(owner)},
                                    ConsistentRead=True).get('Item', {})
    return max(0, DAILY_JOB_LIMIT - int(row.get('used', 0)))


def reserve_job(owner):
    # Single conditional write remains safe across multiple browsers and tasks.
    try:
        get_usage_table().update_item(
            Key={'pk': quota_key(owner)},
            UpdateExpression='ADD #used :one',
            ConditionExpression='attribute_not_exists(#used) OR #used < :limit',
            ExpressionAttributeNames={'#used': 'used'},
            ExpressionAttributeValues={':one': 1, ':limit': DAILY_JOB_LIMIT})
    except ClientError as exc:
        if exc.response.get('Error', {}).get('Code') == 'ConditionalCheckFailedException':
            raise ValueError('Daily limit reached. Try again after midnight UTC.') from exc
        raise


def submit_job(owner, uri, task, fmt, token):
    if task not in TASKS:
        raise ValueError('Unsupported analysis.')
    checked_token(token)
    key = checked_input_key(owner, uri, BUCKET, fmt)
    checked_upload_size(get_s3().head_object(Bucket=BUCKET, Key=key)['ContentLength'])
    # An attempted submission consumes one slot, even if AWS returns an error.
    reserve_job(owner)
    output = f's3://{BUCKET}/{result_prefix(owner)}{token}/'
    response = get_emr().start_job_run(
        applicationId=APPLICATION_ID, clientToken=token, executionRoleArn=ROLE,
        name=f'{job_name_prefix(owner)}{task}-{token[:8]}', executionTimeoutMinutes=20,
        jobDriver={'sparkSubmit': {'entryPoint': SCRIPT,
            'entryPointArguments': ['--input', uri, '--output', output, '--task',
                                    task, '--format', fmt, '--top-n', '10', '--max-k', '10'],
            'sparkSubmitParameters': PARAMETERS}},
        configurationOverrides={'monitoringConfiguration': {
            's3MonitoringConfiguration': {'logUri': f's3://{BUCKET}/logs/'}}})
    return response['jobRunId']


def list_jobs(owner):
    prefix = job_name_prefix(owner)
    client = get_emr()
    jobs = []
    for page in client.get_paginator('list_job_runs').paginate(applicationId=APPLICATION_ID):
        jobs.extend(j for j in page.get('jobRuns', []) if j.get('name', '').startswith(prefix))
    return jobs


def owned_output_prefix(owner, job):
    if not job.get('name', '').startswith(job_name_prefix(owner)):
        raise PermissionError('This job does not belong to your account.')
    driver = job.get('jobDriver', {}).get('sparkSubmit', {})
    if driver.get('entryPoint') != SCRIPT:
        raise PermissionError('Unknown job entry point.')
    args = driver.get('entryPointArguments', [])
    try:
        uri = args[args.index('--output') + 1]
        input_uri = args[args.index('--input') + 1]
        fmt = args[args.index('--format') + 1]
        checked_input_key(owner, input_uri, BUCKET, fmt)
        base = f's3://{BUCKET}/{result_prefix(owner)}'
        if not uri.startswith(base) or not uri.endswith('/'):
            raise PermissionError('This job does not belong to your account.')
        checked_token(uri[len(base):-1])
        return uri[len(f's3://{BUCKET}/'):]
    except (TypeError, IndexError, ValueError, AttributeError) as exc:
        raise PermissionError('Invalid job metadata.') from exc


def job_details(owner, job_id):
    checked_owner(owner)
    job = get_emr().get_job_run(applicationId=APPLICATION_ID, jobRunId=job_id)['jobRun']
    owned_output_prefix(owner, job)
    return job


def output_files(owner, job):
    prefix = owned_output_prefix(owner, job)
    return [obj for page in get_s3().get_paginator('list_objects_v2').paginate(
        Bucket=BUCKET, Prefix=prefix) for obj in page.get('Contents', [])
        if obj['Size'] and not PurePosixPath(obj['Key']).name.startswith(('_', '.'))]


def read_output(owner, key):
    checked_result_key(owner, key)
    response = get_s3().get_object(Bucket=BUCKET, Key=key)
    with response['Body'] as body:
        if response['ContentLength'] > MAX_OUTPUT_BYTES:
            raise ValueError('This output exceeds the 100 MB download limit.')
        data = body.read(MAX_OUTPUT_BYTES + 1)
        if len(data) > MAX_OUTPUT_BYTES:
            raise ValueError('This output exceeds the 100 MB download limit.')
        return data
