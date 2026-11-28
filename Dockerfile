FROM python:3.13-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# System libs required by PyMuPDF / OpenCV (RapidOCR)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/pyproject.toml backend/uv.lock* ./
RUN pip install --no-cache-dir uv && uv sync --frozen --no-dev --no-install-project || pip install --no-cache-dir \
    fastapi "uvicorn[standard]" sqlmodel "psycopg[binary]" pymupdf pillow httpx python-multipart pydantic-settings rapidocr-onnxruntime

COPY backend/app ./app

RUN mkdir -p /app/data/uploads

EXPOSE 8000

CMD ["sh", "-c", "if [ -d .venv ]; then .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}; else uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}; fi"]
