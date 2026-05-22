FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_DEFAULT_TIMEOUT=600 \
    HF_HOME=/root/.cache/huggingface \
    LIGHTON_CACHE_DIR=/root/.cache/lighton_ocr

RUN apt-get update && apt-get install -y \
    python3 python3-pip \
    git curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# LightOn dependencies — transformers must come from source (no stable release yet)
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install \
        torch==2.6.0 torchvision --index-url https://download.pytorch.org/whl/cu124 && \
    pip install \
        git+https://github.com/huggingface/transformers@v5.3.0 \
        accelerate==1.13.0 \
        pypdfium2==5.4.0 \
        pillow==12.1.0 \
        fastapi==0.115.0 \
        uvicorn[standard]==0.30.0 \
        python-multipart==0.0.9

COPY lighton_runner.py .
COPY light_out/service.py .

EXPOSE 8001

CMD ["uvicorn", "service:app", "--host", "0.0.0.0", "--port", "8001"]
