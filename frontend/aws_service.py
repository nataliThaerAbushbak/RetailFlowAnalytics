from io import BytesIO
import os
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

def check_connection():
    get_s3().list_objects_v2(Bucket=BUCKET, MaxKeys=1)
    return True

def upload_dataset(filename, data, progress=None):
    name = PurePosixPath(filename.replace('\\', '/')).name
    key = f'uploads/{uuid4().hex}/{name}'
    total = len(data)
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

def submit_job(uri, task, fmt, token):
    output = f's3://{BUCKET}/results/ui/{token}/'
    response = get_emr().start_job_run(applicationId=APPLICATION_ID, clientToken=token, executionRoleArn=ROLE, name=f'RetailFlow-{task}-{token[:8]}', executionTimeoutMinutes=30, jobDriver={'sparkSubmit': {'entryPoint': SCRIPT, 'entryPointArguments': ['--input', uri, '--output', output, '--task', task, '--format', fmt, '--top-n', '10', '--max-k', '10'], 'sparkSubmitParameters': PARAMETERS}}, configurationOverrides={'monitoringConfiguration': {'s3MonitoringConfiguration': {'logUri': f's3://{BUCKET}/logs/'}}})
    return response['jobRunId']

def list_jobs():
    client = get_emr()
    jobs = []
    for page in client.get_paginator('list_job_runs').paginate(applicationId=APPLICATION_ID):
        jobs.extend(page.get('jobRuns', []))
    return jobs

def job_details(job_id):
    return get_emr().get_job_run(applicationId=APPLICATION_ID, jobRunId=job_id)['jobRun']

def output_files(job):
    args = job.get('jobDriver', {}).get('sparkSubmit', {}).get('entryPointArguments', [])
    if '--output' not in args:
        return []
    uri = args[args.index('--output') + 1]
    base = f's3://{BUCKET}/'
    if not uri.startswith(base + 'results/'):
        return []
    prefix = uri[len(base):].rstrip('/') + '/'
    return [obj for page in get_s3().get_paginator('list_objects_v2').paginate(Bucket=BUCKET, Prefix=prefix) for obj in page.get('Contents', []) if obj['Size'] and not PurePosixPath(obj['Key']).name.startswith(('_', '.'))]

def read_output(key):
    with get_s3().get_object(Bucket=BUCKET, Key=key)['Body'] as body:
        return body.read()
