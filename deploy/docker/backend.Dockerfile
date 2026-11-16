FROM python:3.12-slim AS app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
COPY requirements/production.lock /tmp/requirements.lock
RUN pip install --no-cache-dir -r /tmp/requirements.lock
COPY backend backend
COPY ml_service ml_service
COPY migrations migrations
COPY scripts/init_db.py scripts/sqlite_backup.py scripts/smoke_workflow.py scripts/parity_check.py scripts/
COPY deploy/postgres deploy/postgres
COPY config/alembic.ini config/alembic.ini
RUN useradd -m safespace && mkdir -p data artifacts && chown -R safespace:safespace /app
USER safespace
CMD ["uvicorn","backend.api:app","--host","0.0.0.0","--port","8000"]

FROM app AS transformer
USER root
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir 'transformers>=4.45,<5'
USER safespace
