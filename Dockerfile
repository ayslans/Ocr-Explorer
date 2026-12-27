FROM python:3.11-slim

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install system dependencies if any are needed (none for pure python API client, but useful for updates)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY app/ ./app/
COPY scripts/ ./scripts/
COPY tests/ ./tests/


COPY pyproject.toml .

# Create logging and data mount points
RUN mkdir -p /app/logs /app/data/input /app/data/raw /app/data/sanitized

# Expose FastAPI (8000) and debugpy (5678)
EXPOSE 8000 5678

# Run uvicorn server via python runner
ENTRYPOINT ["python", "-m", "app.main"]
