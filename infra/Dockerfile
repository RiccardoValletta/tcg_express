# One deployable backend container (ADR-001). Build from repo root:
#   docker build -f infra/Dockerfile -t cardscout-api .
#   docker run --env-file .env -p 8000:8000 cardscout-api
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
COPY frontend/ /frontend/
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
