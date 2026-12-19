import boto3

session = boto3.Session(
    profile_name="retailflow",
    region_name="us-east-1"
)

s3 = session.client("s3")

response = s3.list_objects_v2(
    Bucket="retailflow-analytics-2027-nw",
    Delimiter="/"
)

print("AWS S3 connection successful!")

for folder in response.get("CommonPrefixes", []):
    print(folder["Prefix"])