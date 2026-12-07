# Build from the project root:  docker compose -f deploy/docker-compose.yml up -d --build
FROM mcr.microsoft.com/playwright/python:v1.48.0-noble
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt && python -m playwright install chromium
COPY backend backend
COPY dashboard dashboard
COPY wordpress-plugin wordpress-plugin
ENV ISIGMA_DATA_DIR=/app/data
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "isigma.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
