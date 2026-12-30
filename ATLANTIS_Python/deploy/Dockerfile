ARG PYTHON_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_IMAGE}
ARG REQUIREMENTS=requirements-api-gpu-cu12.txt
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 \
    ATLANTIS_HOST=0.0.0.0 ATLANTIS_PORT=8000 ATLANTIS_DATA_DIR=/var/lib/atlantis \
    HOME=/var/lib/atlantis CUPY_CACHE_DIR=/tmp/atlantis-cupy NVIDIA_DRIVER_CAPABILITIES=compute,utility
WORKDIR /app
COPY deploy/requirements-api*.txt /tmp/requirements/
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements/${REQUIREMENTS} \
    && python -m pip check
RUN mkdir -m 0700 -p /var/lib/atlantis && chown 10001:10001 /var/lib/atlantis
COPY atlantis /app/atlantis
USER 10001:10001
RUN python -c "from atlantis.api.app import create_app; from atlantis.quantum.bnet_engine import run_bnet"
EXPOSE 8000
HEALTHCHECK --start-period=65s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
CMD ["python", "-m", "atlantis.api"]
