FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY support ./support
COPY scripts ./scripts
COPY migrations ./migrations
COPY load ./load

RUN useradd --create-home --uid 10001 coursework \
    && mkdir -p /app/evidence \
    && chown -R coursework:coursework /app
USER coursework

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "support.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
