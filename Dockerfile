FROM node:24.22.1-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
ARG OFFLINE=false
RUN --mount=type=cache,id=film-agency-npm,target=/root/.npm,sharing=locked \
    npm ci --ignore-scripts --no-audit --no-fund --offline=$OFFLINE
COPY frontend/theme-init.js frontend/index.html frontend/tsconfig.json frontend/*.config.cjs frontend/vite.config.ts ./
COPY frontend/src/ ./src/
RUN --network=none npm run build

FROM python:3.12-slim-trixie
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt /tmp/requirements.txt
ARG OFFLINE=false
RUN --mount=type=cache,id=film-agency-wheels,target=/wheels,sharing=locked \
    if [ "$OFFLINE" = false ]; then \
        python -m pip download --disable-pip-version-check --no-cache-dir --only-binary=:all: --dest=/wheels -r /tmp/requirements.txt || exit 1; \
    fi && python -m pip install --no-cache-dir --no-index --find-links=/wheels -r /tmp/requirements.txt
COPY --chown=10001:10001 backend/*.py ./backend/
COPY --chown=10001:10001 backend/migrations/*.sql ./backend/migrations/
COPY --chown=10001:10001 m3/__init__.py m3/contract.py m3/rotalar.json ./m3/
COPY --chown=10001:10001 kurallar/kabul.json kurallar/Film_Agency_Altin_Kurallar.md ./kurallar/
COPY --from=ui --chown=10001:10001 /build/dist/ ./frontend/dist/
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "python -B -m backend.db && exec python -B -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --no-access-log"]
