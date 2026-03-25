FROM python:3.11-slim

# Install curl for healthcheck + gcc for some psycopg2 builds
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy all source files
COPY database.py .
COPY main.py .
COPY models/ models/
COPY services/ services/

EXPOSE 8000

# uvicorn: single worker (dlt not thread-safe), bind all interfaces
CMD ["uvicorn", "main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--log-level", "info"]
