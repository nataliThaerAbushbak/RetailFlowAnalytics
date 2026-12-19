# Performance evaluation

The V3 folder contains the original 24 observations, calculated summary, workbook and charts. The workbook is the main repeated experiment analysis.

The V4 folder contains eight additional successful observations, one for each pair of workload and executor configuration. The values were copied from the completed CloudShell timing output. Retrieve the original V4 timing CSV from S3 for the job IDs and preserve the original job metadata when preparing the report.

Use the same input file and executor settings when comparing runs. The V3 console runtime and the V4 execution duration are different timing measures. Do not combine them in one average. The V4 creation to update interval is recorded separately and includes resource acquisition and scheduling effects; it is not asserted to be exactly the same as the console runtime.

The V4 first run took much longer in elapsed time than the other runs. The execution durations were close. A possible explanation is application startup and resource provisioning. There was only one V4 observation for each configuration, so it is not enough to establish a reliable scaling trend.

The benchmark script reproduces the automated V4 job submission used by the team. It starts eight billable jobs, so only run it when another verification run is actually required.
