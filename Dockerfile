FROM node:24-alpine AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY index.html vite.config.ts tsconfig.json ./
COPY public ./public
COPY src ./src
COPY shared ./shared
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY shared ./shared
COPY --from=frontend /build/dist ./dist
COPY public/diagrams ./public/diagrams
COPY public/models ./public/models
COPY scripts/blender/build_scene.py ./scripts/blender/build_scene.py
RUN useradd --create-home labuser && mkdir -p /app/.local && chown labuser:labuser /app/.local
USER labuser
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
