# syntax=docker/dockerfile:1
# AI DocSense API image. Build from the repo root:
#   docker build -f apps/api/Dockerfile -t docsense-api .
# Behind an HTTPS-inspecting antivirus or proxy, pass a CA bundle for the build only (not kept in the image):
#   docker build --secret id=ca,src=path/to/ca-bundle.pem ...
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1

# Keep the repo layout (/opt/docsense/apps/api) so app.config.REPO_ROOT resolves to /opt/docsense.
WORKDIR /opt/docsense/apps/api

# Dependencies first (cached layer), then the source.
COPY apps/api/pyproject.toml ./
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    mkdir app && touch app/__init__.py && pip install -e . && rm -rf app

RUN useradd --system --uid 10001 docsense

COPY apps/api/app ./app
COPY apps/api/alembic.ini ./
COPY apps/api/alembic ./alembic

# Local search models, copied from the build machine's cache so the container never downloads at start-up.
# Owner set while copying: a later chown would store the models in the image twice.
COPY --chown=docsense .cache/fastembed /opt/docsense/.cache/fastembed

USER docsense

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1", "--no-server-header"]
