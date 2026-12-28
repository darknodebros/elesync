# Production image for self-hosting the EleSync dashboard.
# Compose publishes port 7477 on host loopback only; see docker-compose.yml.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ELESYNC_DIR=/vault \
    HOME=/home/elesync \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.12.23 /uv /usr/local/bin/uv

RUN apt-get update \
    && apt-get install -y --no-install-recommends util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin elesync \
    && mkdir -p /vault \
    && chown elesync:elesync /vault

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY elesync ./elesync
COPY scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN uv sync --locked --no-dev --no-editable \
    && chmod 755 /usr/local/bin/docker-entrypoint.sh

EXPOSE 7477
VOLUME ["/vault"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7477/login', timeout=3)"

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
