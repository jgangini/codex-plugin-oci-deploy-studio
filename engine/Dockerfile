FROM ghcr.io/astral-sh/uv:0.8.12 AS uv
FROM python:3.11-slim AS python-base

FROM python-base AS dependencies
COPY --from=uv /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/oci-executor/.venv
WORKDIR /opt/oci-executor/runtime
COPY plugin/runtime/pyproject.toml plugin/runtime/uv.lock ./
RUN uv sync --locked --no-dev --python 3.11 --no-python-downloads

FROM python-base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEPLOY_STUDIO_DB=/data/deploy-studio.sqlite3 \
    PATH="/opt/oci-executor/.venv/bin:${PATH}"
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY --from=dependencies /opt/oci-executor/.venv /opt/oci-executor/.venv
COPY plugin/runtime/oci_credentials_doctor.py /opt/oci-executor/runtime/
COPY engine/server.py engine/simulator.py engine/resource_jobs.py ./
COPY engine/fixtures/select-ai-analyzer-v1.0.17.json ./fixtures/
USER 10001:10001
EXPOSE 8080
CMD ["python", "server.py"]
