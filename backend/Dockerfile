# syntax=docker/dockerfile:1
FROM python:3.12-slim
COPY --from=cloudflare/cloudflared:2026.10.3 /usr/local/bin/cloudflared /usr/local/bin/cloudflared
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean && \
    apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=60 -o Acquire::https::Timeout=60 update && \
    apt-get -o Acquire::Retries=3 -o Acquire::http::Timeout=60 -o Acquire::https::Timeout=60 install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-ben
RUN useradd --create-home appuser && mkdir -p /app/logs /app/data/company_documents /app/data/cvs /app/data/speech_models /app/data/interview_identity /app/data/mcp_sessions /app/data/public_links && chown -R appuser:appuser /app/logs /app/data
ARG PIP_INSTALLER_VERSION=26.2.1
ARG PIP_DOWNLOAD_TIMEOUT=120
ARG PIP_DOWNLOAD_RETRIES=5
ARG PIP_DOWNLOAD_RESUME_RETRIES=8
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked \
    python -m pip install --upgrade --timeout=${PIP_DOWNLOAD_TIMEOUT} --retries=${PIP_DOWNLOAD_RETRIES} "pip==${PIP_INSTALLER_VERSION}"
COPY requirements.txt constraints.txt ./
RUN --mount=type=cache,target=/root/.cache/pip,sharing=locked \
    python -m pip install --timeout=${PIP_DOWNLOAD_TIMEOUT} --retries=${PIP_DOWNLOAD_RETRIES} \
    --resume-retries=${PIP_DOWNLOAD_RESUME_RETRIES} --prefer-binary -r requirements.txt && python -m pip check
COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser migrations ./migrations
COPY --chown=appuser:appuser alembic.ini ./
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
