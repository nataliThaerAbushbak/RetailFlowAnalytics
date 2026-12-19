"""Run one V4 verification job per workload and executor configuration."""
import boto3
import csv
import json
import time
import uuid

emr = boto3.client("emr-serverless", region_name="us-east-1")
s3 = boto3.client("s3", region_name="us-east-1")

bucket = "retailflow-analytics-2027-nw"
app = "00gat3slocrqd909"
role = "arn:aws:iam::267908812412:role/RetailFlow-EMR-Runtime-Role"

batch = uuid.uuid4().hex[:8]
filename = f"V4-performance-{batch}.csv"


def run():
    with open(filename, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Version", "Task", "Executors", "JobID", "Status",
            "ExecutionSeconds", "CreatedToUpdatedSeconds"
        ])
        for task in ["top_products", "monthly_sales"]:
            for n in [1, 2, 4, 8]:
                print(f"Starting V4: {task}, executors={n}", flush=True)
                output = f"s3://{bucket}/results/performance-v4/{batch}/{task}/e{n}/"
                response = emr.start_job_run(
                    applicationId=app,
                    clientToken=uuid.uuid4().hex,
                    executionRoleArn=role,
                    name=f"RetailFlow-V4-{task}-E{n}-{batch}",
                    executionTimeoutMinutes=20,
                    jobDriver={"sparkSubmit": {
                        "entryPoint": f"s3://{bucket}/scripts/integrated-v4/main.py",
                        "entryPointArguments": [
                            "--input", f"s3://{bucket}/uploads/online_retail_II.csv",
                            "--output", output,
                            "--task", task,
                            "--format", "csv"
                        ],
                        "sparkSubmitParameters": (
                            f"--conf spark.submit.pyFiles=s3://{bucket}/scripts/integrated-v4/retailflow_modules.zip "
                            "--conf spark.driver.cores=2 "
                            "--conf spark.driver.memory=4g "
                            "--conf spark.executor.cores=2 "
                            "--conf spark.executor.memory=4g "
                            "--conf spark.dynamicAllocation.enabled=false "
                            f"--conf spark.executor.instances={n}"
                        )
                    }}
                )
                job_id = response["jobRunId"]
                print("Job ID:", job_id)
                while True:
                    job = emr.get_job_run(applicationId=app, jobRunId=job_id)["jobRun"]
                    state = job["state"]
                    print(state, flush=True)
                    if state in ["SUCCESS", "FAILED", "CANCELLED"]:
                        break
                    time.sleep(15)

                duration = job.get("totalExecutionDurationSeconds", "")
                elapsed = (job["updatedAt"] - job["createdAt"]).total_seconds()
                writer.writerow(["V4", task, n, job_id, state, duration, elapsed])
                f.flush()
                s3.upload_file(filename, bucket, f"results/performance-v4/{batch}/{filename}")
                with open(f"{job_id}.json", "w") as raw:
                    json.dump(job, raw, default=str, indent=2)
                print(f"Execution: {duration} seconds")
                if state != "SUCCESS":
                    print(job.get("stateDetails"))
                    raise SystemExit("Benchmark stopped: job unsuccessful")
    print("ALL 8 TESTS COMPLETED")
    print("Results file:", filename)


if __name__ == "__main__":
    run()
