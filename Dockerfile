# One image for the data pipeline, the scheduled refresh (src/refresh.py) and the error-log endpoint (src/serve.py).
# The web pages themselves are served by the Caddy container (deploy/Caddyfile). Guide: docs/deployment.md
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Europe/Berlin \
    DATA_ROOT=/data

WORKDIR /opt/project

# Packages first, so code changes do not reinstall them. scikit-learn is pinned in requirements.txt: the saved
# random forests must be loaded with the version they were trained with (src/release_checks.py checks this).
COPY requirements.txt deploy/requirements-server.txt ./
RUN pip install -r requirements.txt -r requirements-server.txt

COPY src/ src/
COPY app/ app/
COPY explorer/ explorer/
COPY mockup/ mockup/
COPY tests/ tests/
COPY docs/results/ docs/results/

# Run as a normal user; the data volume and the log folder belong to it
RUN useradd --create-home --uid 1000 ev \
    && mkdir -p /data /opt/project/logs \
    && chown -R ev:ev /data /opt/project/logs
USER ev

CMD ["python", "src/refresh.py", "schedule"]
