FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY shared ./shared
COPY public/diagrams ./public/diagrams
COPY public/models ./public/models
COPY scripts/blender/build_scene.py ./scripts/blender/build_scene.py
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
