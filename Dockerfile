# Reproducible environment for FinInvariant: Python 3.12 + Node.js 22.18
# (22.18 is the first 22.x release with TypeScript type stripping on by default).
FROM node:22.18.0-bookworm-slim AS node

FROM python:3.12.8-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0 TZ=UTC
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN apt-get update \
 && apt-get install -y --no-install-recommends patch make \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /work
COPY requirements-dev.lock ./
RUN pip install --no-cache-dir -r requirements-dev.lock
COPY . .
RUN pip install --no-cache-dir --no-deps -e .
CMD ["make", "smoke", "PY=python"]
