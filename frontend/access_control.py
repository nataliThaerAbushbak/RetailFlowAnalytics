"""Identity and request limits for the hosted RetailFlow app."""
import hashlib
import re
import time
from datetime import datetime, timezone

MAX_UPLOAD_BYTES = 150 * 1024**2
MAX_OUTPUT_BYTES = 100 * 1024**2
DAILY_JOB_LIMIT = 3
FORMATS = {"csv", "json", "parquet"}
TASKS = {
    "summary", "monthly_sales", "top_products", "kmeans", "sales_prediction",
    "data_cleaning", "handle_missing_values", "remove_duplicates",
}


def identity_owner(claims, issuer, client_id, now=None):
    """Use only verified OIDC claims, never an email or user-entered identifier."""
    if now is None:
        now = time.time()
    aud = claims.get("aud")
    valid_aud = aud == client_id or (isinstance(aud, list) and client_id in aud)
    sub = claims.get("sub")
    exp = claims.get("exp")
    if (not issuer or not client_id or claims.get("iss") != issuer
            or not valid_aud or not isinstance(sub, str) or not sub
            or not isinstance(exp, (int, float)) or not exp > now):
        raise PermissionError("Please sign in again.")
    return hashlib.sha256(f"{issuer}\n{sub}".encode()).hexdigest()


def checked_owner(owner):
    if not isinstance(owner, str) or not re.fullmatch(r"[0-9a-f]{64}", owner):
        raise PermissionError("Sign in is required.")
    return owner


def upload_prefix(owner):
    return f"uploads/ui/{checked_owner(owner)}/"


def result_prefix(owner):
    return f"results/ui/{checked_owner(owner)}/"


def job_name_prefix(owner):
    return f"RetailFlow-{checked_owner(owner)}-"


def checked_token(token):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ValueError("Invalid job token.")
    return token


def checked_filename(filename):
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    if not name or len(name.encode()) > 220 or name.startswith(".") or "." not in name:
        raise ValueError("Use a valid CSV, JSON or Parquet file name.")
    if name.rsplit(".", 1)[-1].lower() not in FORMATS:
        raise ValueError("Unsupported file format.")
    return name


def checked_upload_size(size):
    if not 0 < size <= MAX_UPLOAD_BYTES:
        raise ValueError("Select a nonempty file of at most 150 MB.")


def checked_input_key(owner, uri, bucket, fmt):
    prefix = f"s3://{bucket}/{upload_prefix(owner)}"
    if not isinstance(uri, str) or not uri.startswith(prefix):
        raise PermissionError("This dataset does not belong to your account.")
    tail = uri[len(prefix):].split("/")
    if len(tail) != 2:
        raise PermissionError("Invalid dataset path.")
    checked_token(tail[0])
    if checked_filename(tail[1]) != tail[1]:
        raise PermissionError("Invalid dataset path.")
    if fmt not in FORMATS or tail[1].rsplit(".", 1)[-1].lower() != fmt:
        raise ValueError("Dataset format does not match.")
    return uri[len(f"s3://{bucket}/"):]


def checked_result_key(owner, key):
    prefix = result_prefix(owner)
    if not isinstance(key, str) or not key.startswith(prefix):
        raise PermissionError("This result does not belong to your account.")
    parts = key[len(prefix):].split("/")
    if len(parts) < 3 or any(p in ("", ".", "..") for p in parts):
        raise PermissionError("Invalid result path.")
    checked_token(parts[0])
    return key


def quota_key(owner, now=None):
    day = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    return f"{checked_owner(owner)}#{day.isoformat()}"
