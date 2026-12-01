FROM node:24-alpine AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY index.html vite.config.ts tsconfig.json ./
COPY reference ./reference
COPY public ./public
COPY src ./src
COPY shared ./shared
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production DIAGRAM_LAB_DATA_DIR=/app/.local/diagram-lab ASSET_STORAGE=local AWS_ASSET_STORAGE_ENABLED=false BLENDER_THREADS=2 MAX_QUEUED_DIAGRAMS=6
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY shared ./shared
COPY --from=frontend /build/dist ./dist
COPY public ./public
COPY scripts/blender/build_scene.py ./scripts/blender/build_scene.py
RUN useradd --create-home labuser && mkdir -p /app/.local && chown labuser:labuser /app/.local
USER labuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD python -c "import json,urllib.request; assert json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=3))['status']=='ok'"
CMD ["uvicorn", "backend.web:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
