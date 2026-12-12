FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN groupadd --gid 10001 atlas && useradd --uid 10001 --gid atlas --no-create-home atlas
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY --chown=atlas:atlas app /app/app
COPY --chown=atlas:atlas migrations /app/migrations
COPY --chown=atlas:atlas alembic.ini /app/alembic.ini
COPY --chown=atlas:atlas scripts /app/scripts
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--no-access-log"]
