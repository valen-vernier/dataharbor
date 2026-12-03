FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev curl git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml README.md ./
COPY ingestion ./ingestion
COPY generator ./generator
COPY orchestration ./orchestration
COPY ops ./ops
COPY dbt ./dbt
COPY contracts ./contracts
COPY bi ./bi

RUN pip install --upgrade pip \
    && pip install -e ".[dev,generator,orchestration]"

RUN mkdir -p /app/.dagster /app/data

ENV PYTHONPATH=/app

ENTRYPOINT []
CMD ["bash", "/app/ops/docker/pipeline/entrypoint.sh"]
