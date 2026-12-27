# One image for the data pipeline, the scheduled refresh (src/refresh.py) and the web interface (src/api.py).
# The web pages themselves are served by the Caddy container (deploy/Caddyfile). Guide: docs/deployment.md
FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Europe/Berlin \
    DATA_ROOT=/data

WORKDIR /opt/project

# osmium (OpenStreetMap step of src/extract.py) needs this system library on ARM servers; the slim image lacks it
RUN apt-get update \
    && apt-get install -y --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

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
