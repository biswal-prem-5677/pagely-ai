FROM python:3.15-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PAGELY_DATA_DIR=/data
WORKDIR /app
COPY requirements.txt .
# CPU-only torch keeps the image small; sentence-transformers pulls it in
RUN pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
COPY . .
RUN useradd --create-home --uid 10001 pagely && mkdir -p /data && chown -R pagely:pagely /app /data
USER pagely
# Optional: bake the embedding model into the image so first start needs no download.
# Runs as the app user so the model lands in that user's cache (a root-owned cache would be invisible at runtime).
ARG PRELOAD_MODEL=1
RUN if [ "$PRELOAD_MODEL" = "1" ]; then python -c "from sentence_transformers import SentenceTransformer as S; S('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')"; fi
VOLUME /data
EXPOSE 8501 8787
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
