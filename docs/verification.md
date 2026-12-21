# Verification notes

## Source versions

V3 is the source package used for the 24 original performance observations. V4 adds support for alternative column names and three standalone preparation tasks. The team checked the differences in CloudShell against the two S3 versions. The four core analytics modules and the dataset summary module were unchanged. For the full dataset, the canonical column names are already present.

The V4 Python source in this repository was reconstructed from the complete V3 to V4 differences displayed in CloudShell. The main file and rebuilt module archive sizes match the S3 listing (3,439 bytes and 5,454 bytes). Byte sizes are not cryptographic verification; retain the actual S3 files as the deployment source of record.

The frontend source comes from the latest frontend archive supplied by Wafaa. The AWS profile default was removed, Plotly was added to the dependencies, and a Dockerfile was added using the commands executed during deployment.

## Observed tests

On December 19, 2026, the ECS service reached a steady state with one running task. The web interface opened from an allowed IP and displayed a successful cloud connection.

A three record synthetic CSV was uploaded through the web interface and its first rows were displayed. The Monthly Sales job submitted from the interface, job ID 00gb6grk81i8oo0b, succeeded on V4. Both the table and visualizations showed the expected results:

| Month | Quantity | Revenue |
| --- | ---: | ---: |
| 2010-01 | 6 | 26 |
| 2010-02 | 1 | 3 |

The team reported that Wafaa tested the other interface operations successfully. Save her test records in the final submission to support that statement. The small Monthly Sales test above does not validate the machine learning algorithms by itself.

The existing V3 workbook records 24 successful observations. The eight V4 verification measurements were transcribed from the actual completed CloudShell CSV displayed by the team. The original timing file and its associated output data remain under the performance V4 result prefix on S3. Preserve that original file for the report, including the job run IDs.

## Final hosted access tests (December 21, 2026, UTC)

The final image tag is secure-v3. Results below are based on the team's actual browser screenshots, CLI output and reported live tests. They are separate from the repeated V3 performance measurements.

| Check | Observed result |
| --- | --- |
| Anonymous landing page | Displayed sign in rather than the analytics workspace. |
| Invitation and password change | The first invited user signed in successfully after replacing the temporary password. A second invited account also signed in. |
| Authenticated Monthly Sales | Job 00gb7k8dfdv1hg0b succeeded with execution duration 31 seconds. The charts showed quantities 6 and 1 and revenues 26 and 3. |
| Daily quota | The first account submitted three jobs. The allowance displayed zero remaining and the interface disabled a fourth submission. |
| Second account quota | After one job, the second account displayed two of three jobs remaining. |
| Job history isolation | The second account's history showed only one completed job and no failed jobs; the first account's three jobs were not listed. |
| Access request | A new visitor submitted an email using the request form; the administrator received the SNS notification. The message said that no account had been created. |
| Approval | The administrator created the second invited account in Cognito manually from the request. |

Save the corresponding screenshots privately with the report, obscuring account email addresses and any credentials or tokens. The authorization and request modules have 23 passing local tests using SDK test doubles. These cover code paths including rejecting cross account input and download paths, excluding other owners from job lists, conditional quota updates, and duplicate or exhausted access request handling. They do not constitute an independent security audit or a live exploit test.

The 150 MiB limit, request deduplication and global request cap are implemented and have local coverage, but a separate live oversized upload and live duplicate request test have not been recorded here. The second account history test confirms the normal UI behavior; do not claim it establishes complete isolation against all attacks. The final login request form is intended for a controlled course demonstration.

## Interpretation

A successful job confirms execution, not necessarily model quality. The linear regression notebook had R² close to zero, indicating that its chosen transaction features provided little explanatory power for quantity. V4 retained the regression code. Cloud model metrics should be reported using the actual cloud results.

The overview reference cards show prior dataset measurements rather than live values for a newly selected dataset. Data preparation operations and analytics are independent jobs; selecting cleaning and an analysis does not automatically feed the cleaned output into the analysis.
