# FinAgent — reproducible container
# PyMuPDF/pdfplumber need no system libs on the slim image beyond these.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# Fonts for Vietnamese PDF export (ReportLab) + build essentials for wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
        fonts-dejavu-core \
        build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Data (uploads, outputs, sqlite) lives on a volume so it survives restarts
RUN mkdir -p /app/data/uploads /app/data/outputs
VOLUME ["/app/data"]

EXPOSE 8000

# Bind to 0.0.0.0 so the port is reachable from the host
CMD ["python", "-m", "uvicorn", "finagent.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
