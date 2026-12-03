# Backend with the built dashboard. Build context is the project root.
FROM node:22-alpine AS dashboard
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY frontend/ ./frontend-source/
COPY --from=dashboard /frontend/dist ./frontend/dist
RUN rm -rf ./frontend-source && useradd --uid 1000 --no-create-home app && mkdir -p /srv/data /srv/.local && chown -R 1000 /srv/data /srv/.local
USER 1000
EXPOSE 8000
CMD ["sh", "-c", "cd backend && alembic upgrade head && exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --log-level warning --no-access-log"]
