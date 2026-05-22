#!/bin/bash
# Optimized Ollama startup script with GPU acceleration

# Kill any existing Ollama processes
pkill -f "ollama serve" || true
sleep 2

# Set GPU environment variables
export OLLAMA_GPU_LAYERS=35      # Load 35 layers to GPU (adjust based on VRAM)
export OLLAMA_NUM_GPU=1          # Use 1 GPU
export OLLAMA_NUM_THREAD=4       # CPU threads for non-GPU operations
export OLLAMA_MAX_LOADED_MODELS=1  # Keep only 1 model loaded
export OLLAMA_HOST=127.0.0.1:11434

# Start Ollama with GPU acceleration
echo "Starting Ollama with GPU acceleration..."
echo "GPU Layers: $OLLAMA_GPU_LAYERS"
echo "GPU Count: $OLLAMA_NUM_GPU"
echo "CPU Threads: $OLLAMA_NUM_THREAD"

ollama serve