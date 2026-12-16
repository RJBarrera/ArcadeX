# syntax=docker/dockerfile:1

# 1. Compilar Frontend (React + Vite)
FROM node:22-alpine AS frontend-build
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install --no-audit --no-fund; fi
COPY frontend/ ./
ENV VITE_API_URL=/api
RUN npm run build

# 2. Backend (FastAPI) + Servidor estático
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./

# Copiar los archivos compilados de Vite al contenedor de Python
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist

# Script puente para servir el frontend y la API en el mismo puerto
# Script puente para servir el frontend y redirigir /api al backend
RUN cat > server.py <<'PY'
import os
from pathlib import Path
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from app.main import app as backend_app

DIST = Path("/app/frontend/dist").resolve()

root_app = FastAPI()

# Monta toda tu API actual bajo /api (ej. /api/auth/login -> /auth/login)
root_app.mount("/api", backend_app)

# Sirve los archivos estáticos compilados de Vite
root_app.mount(
    "/assets",
    StaticFiles(directory=DIST / "assets"),
    name="assets",
)

# Cualquier otra ruta devuelve React (SPA)
@root_app.get("/{path:path}", include_in_schema=False)
async def frontend(path: str):
    target = (DIST / path).resolve()

    if target.is_relative_to(DIST) and target.is_file():
        return FileResponse(target)

    return FileResponse(DIST / "index.html")

if __name__ == "__main__":
    uvicorn.run(
        root_app,
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
    )
PY

RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

CMD ["python", "server.py"]