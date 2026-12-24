# Backend API + LiveKit voice worker. Cùng một image, khác lệnh chạy (xem Docker/docker-compose.staging.yml).
# Build từ thư mục gốc repo:  docker build -f Docker/Dockerfile -t alosm-backend .

# ---- Stage 1: cài phụ thuộc theo uv.lock (tái lập được) ----
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---- Stage 2: runtime ----
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 app

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --chown=app:app . .

# Chính sách, bảng giá, gazetteer được nướng sẵn vào /app/config để vẫn dùng được
# khi /app/data bị mount volume đè lên (xem policy_service.py).
RUN mkdir -p /app/data /app/config /app/logs \
    && for d in policies pricing safety gazetteer; do \
         if [ -d "/app/data/$d" ]; then cp -r "/app/data/$d" /app/config/; fi; \
       done \
    && chown -R app:app /app/data /app/config /app/logs

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
