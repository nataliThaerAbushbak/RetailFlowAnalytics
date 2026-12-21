FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    python -c "from authlib.integrations.starlette_client import OAuth; import httpx"
COPY app.py aws_service.py access_control.py authentication.py access_requests.py start.py retailflow_logo.png ./
COPY .streamlit/config.toml .streamlit/config.toml
EXPOSE 8501
CMD ["python", "start.py"]
