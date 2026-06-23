FROM python:3.10-slim

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_DEFAULT_TIMEOUT=600 \
    PYTHONPATH=/app:/pipeline:/ocr \
    # Prevent OpenCV / Qt from trying to open a display
    QT_QPA_PLATFORM=offscreen \
    DISPLAY=""

WORKDIR /app

# System libs required by OpenCV (pulled in by python-doctr)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxcb1 \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
COPY pipeline/requirements.txt ./pipeline-requirements.txt

# Install heavy ML deps first, one at a time, to avoid OOM during build
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile torch>=2.0.0 torchvision>=0.15.0 \
    --extra-index-url https://download.pytorch.org/whl/cpu

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile python-doctr>=0.8.0

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile \
        "tokenizers>=0.22.0,<0.24.0" \
        regex safetensors timm

RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile "transformers>=4.30.0,<5.0.0"

# Remaining requirements (fast, no large builds)
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

# Pipeline deps (sentence-transformers, groq, pandas, etc.) — backend imports
# pipeline/run_pipeline.py at runtime via pipeline_runner.py, so they must be
# installed in this image too, not just in local dev environments.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile -r pipeline-requirements.txt

COPY backend/ .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
