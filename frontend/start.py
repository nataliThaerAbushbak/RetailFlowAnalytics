"""Start Streamlit with credentials injected by ECS, never stored in the image."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

secret = os.environ.pop("RETAILFLOW_AUTH_JSON", "")
args = ["streamlit", "run", "app.py", "--server.address=0.0.0.0",
        "--server.port=8501", "--server.headless=true"]
if secret:
    conf = json.loads(secret)
    fields = ("redirect_uri", "cookie_secret", "client_id", "client_secret",
              "server_metadata_url")
    if any(not isinstance(conf.get(k), str) or not conf[k] for k in fields):
        raise RuntimeError("Incomplete authentication configuration")
    redirect = urlsplit(conf["redirect_uri"])
    if redirect.scheme != "https" or not redirect.hostname or redirect.path != "/oauth2callback":
        raise RuntimeError("Use the HTTPS service URL for the OIDC callback")
    if len(conf["cookie_secret"]) < 32:
        raise RuntimeError("Insufficient cookie secret length")
    p = Path(".streamlit/secrets.toml")
    p.parent.mkdir(exist_ok=True)
    fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("[auth]\n")
        for k in fields:
            f.write(f"{k} = {json.dumps(conf[k])}\n")
        f.write('client_kwargs = { prompt = "login" }\n')
        if conf.get("logout_url"):
            logout = urlsplit(conf["logout_url"])
            if logout.scheme != "https" or not logout.hostname or logout.path != "/logout":
                raise RuntimeError("Invalid provider logout URL")
            f.write("[retailflow]\n")
            f.write(f'logout_url = {json.dumps(conf["logout_url"])}\n')
    args += [f"--browser.serverAddress={redirect.hostname}", "--browser.serverPort=443"]
os.execvp(args[0], args)
