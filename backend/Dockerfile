FROM nvidia/cuda:12.1.1-cudnn8-runtime-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DEFAULT_TIMEOUT=600

WORKDIR /app

RUN apt-get update && apt-get install -y \
    python3.10 python3-pip python3.10-dev \
    libgl1 libglib2.0-0 tesseract-ocr poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# Install PyTorch with CUDA 12.1 first so requirements.txt doesn't downgrade to CPU build
RUN pip3 install torch --index-url https://download.pytorch.org/whl/cu121

COPY requirements.txt .
RUN pip3 install -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
