FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONHASHSEED=0 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Dependencies first so the layer is cached across code changes.
COPY requirements.txt .
RUN pip install --only-binary=:all: -r requirements.txt

COPY pyproject.toml ./
COPY src ./src
COPY tests ./tests
COPY benchmarks ./benchmarks
COPY data ./data
COPY scripts ./scripts

RUN useradd --create-home runner && chown -R runner /app
USER runner

ENTRYPOINT ["sh", "scripts/run_all.sh"]
