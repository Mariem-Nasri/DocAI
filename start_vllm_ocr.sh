#!/bin/bash
# Start the GLM-OCR vLLM server for local OCR processing.
# Tested configuration for RTX 2050 4GB (3.23 GB effective free VRAM).
#
# GPU memory breakdown:
#   - 0.78 * 4096 MB = 3195 MB reserved for vLLM
#   - Model weights (GLM-OCR + ViT encoder): ~2.2 GB
#   - KV cache: ~0.17 GB (2704 tokens) — the full usable capacity at this VRAM
#
# CPU offload was tested but rejected:
#   --cpu-offload-gb 0.3 → 7792 tokens but 7x slower (PCIe bandwidth bottleneck)
#   --cpu-offload-gb 1.0 → 17856 tokens but 75x slower (~7 min/page)
#   Quality gain was negligible — hallucinations are scan quality issues, not context.

set -e

VLLM_PID_FILE="/tmp/vllm_ocr.pid"
LOG_FILE="/tmp/vllm_ocr.log"

# Check if already running
if [ -f "$VLLM_PID_FILE" ]; then
    PID=$(cat "$VLLM_PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        echo "[vllm] Already running (PID $PID)"
        exit 0
    fi
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/.venv/bin/activate"

echo "[vllm] Starting GLM-OCR server on port 8082 …"

VLLM_WORKER_MULTIPROC_METHOD=spawn nohup python3 -m vllm.entrypoints.openai.api_server \
    --model zai-org/GLM-OCR \
    --served-model-name glm-ocr \
    --port 8082 \
    --gpu-memory-utilization 0.78 \
    --max-num-seqs 1 \
    --enforce-eager \
    --max-model-len 2700 \
    --trust-remote-code \
    >> "$LOG_FILE" 2>&1 &

echo $! > "$VLLM_PID_FILE"
echo "[vllm] PID $! — waiting for startup …"

until curl -s http://localhost:8082/v1/models > /dev/null 2>&1; do sleep 3; done
echo "[vllm] Ready at http://localhost:8082"
