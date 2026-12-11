# CoGrade in one container: the React app is built once, then served by the FastAPI backend.
# Build context is the cograde/ folder.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
# tesseract = the free handwriting/print reader; libglib is needed by OpenCV
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY --from=web /web/dist frontend/dist
COPY deploy/start.sh /app/start.sh
ENV PYTHONUNBUFFERED=1 COGRADE_DATA_DIR=/data
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "/app/start.sh"]
