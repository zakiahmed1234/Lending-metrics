FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the demo code
COPY . .

# Environment variables with defaults for Docker network
ENV S3_ENDPOINT=http://minio:9000
ENV S3_ACCESS_KEY=admin
ENV S3_SECRET_KEY=password123
ENV BUCKET_NAME=zakis-parquet-storage
ENV PORT=8001

EXPOSE 8001

# Start the API (following production structure)
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
