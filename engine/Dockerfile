FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEPLOY_STUDIO_DB=/data/deploy-studio.sqlite3
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY server.py simulator.py resource_jobs.py ./
COPY fixtures/ ./fixtures/
USER 10001:10001
EXPOSE 8080
CMD ["python", "server.py"]
