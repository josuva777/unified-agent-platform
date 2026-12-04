FROM node:22-alpine AS frontend
WORKDIR /workspace/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY --from=frontend /workspace/src/uap/studio/dist ./src/uap/studio/dist
RUN pip install --no-cache-dir .

EXPOSE 8420
ENV UAP_HOST=0.0.0.0
ENV UAP_PORT=8420
CMD ["uap", "serve"]
