FROM python:3.12-slim AS app
WORKDIR /app
COPY requirements.txt requirements-lock-linux.txt ./
RUN pip install --no-cache-dir -r requirements-lock-linux.txt
COPY backend backend
COPY ml_service ml_service
COPY migrations migrations
COPY scripts scripts
COPY deploy/postgres deploy/postgres
COPY alembic.ini .
RUN useradd -m safespace && mkdir -p data artifacts && chown -R safespace:safespace /app
USER safespace
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app
CMD ["uvicorn","backend.api:app","--host","0.0.0.0","--port","8000"]

FROM app AS transformer
USER root
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir 'transformers>=4.45,<5'
USER safespace
