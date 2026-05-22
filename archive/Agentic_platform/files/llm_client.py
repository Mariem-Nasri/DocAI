"""
llm_client.py
─────────────
Drop-in wrapper around Ollama's local REST API.
No API key required — runs 100% on your GPU via Ollama.

Recommended models for RTX 2050 (4 GB VRAM):
  PRIMARY  : qwen2.5:7b-instruct-q4_K_M   ~4.1 GB  best at structured JSON + long docs
  FALLBACK : phi3.5:mini-instruct          ~2.2 GB  fits easily, still very capable
  TINY     : qwen2.5:3b-instruct-q4_K_M   ~1.9 GB  if 7b causes OOM

Install once:
  pip install requests
  # install Ollama: https://ollama.com/download
  ollama pull qwen2.5:7b-instruct-q4_K_M
  ollama pull phi3.5:mini-instruct          # optional fallback
"""

import json
import re
import requests

# ── change these to swap models ───────────────────────────────────────────────
DEFAULT_MODEL  = "phi3.5:latest"
FALLBACK_MODEL = "phi3.5:latest"
OLLAMA_BASE_URL = "http://localhost:11435"
# ─────────────────────────────────────────────────────────────────────────────


class OllamaClient:
    """Minimal Ollama client that mirrors the Anthropic SDK interface used by agents."""

    def __init__(self, model: str = DEFAULT_MODEL, base_url: str = OLLAMA_BASE_URL):
        self.model    = model
        self.base_url = base_url

    def chat(self, prompt: str, max_tokens: int = 1024, temperature: float = 0.0) -> str:
        """
        Send a prompt and return the assistant's text response.
        temperature=0 gives deterministic, consistent JSON output.
        """
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
                "top_p": 0.9,
                # Long context — Qwen2.5 supports up to 128k tokens
                "num_ctx": 8192,
            }
        }

        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=300,          # 5 min — large docs can be slow on 4 GB
            )
            resp.raise_for_status()
            data = resp.json()
            return data["message"]["content"].strip()

        except requests.exceptions.ConnectionError:
            raise RuntimeError(
                "Ollama is not running. Start it with:  ollama serve\n"
                "Then pull a model:  ollama pull qwen2.5:7b-instruct-q4_K_M"
            )
        except requests.exceptions.HTTPError as e:
            # Try fallback model automatically
            if self.model != FALLBACK_MODEL:
                print(f"  [llm_client] {self.model} failed ({e}), retrying with {FALLBACK_MODEL}")
                self.model = FALLBACK_MODEL
                return self.chat(prompt, max_tokens, temperature)
            raise

    def chat_json(self, prompt: str, max_tokens: int = 1024) -> dict | list:
        """
        Like chat() but strips markdown fences and parses JSON.
        Falls back to empty dict on parse failure.
        """
        raw = self.chat(prompt, max_tokens)
        raw = re.sub(r"^```[a-z]*\n?", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\n?```$", "", raw)
        raw = raw.strip()

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # Try to salvage a JSON block from the middle of the text
            match = re.search(r"(\{.*\}|\[.*\])", raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    pass
            print(f"  [llm_client] WARNING: JSON parse failed. Raw output:\n{raw[:300]}")
            return {}


def is_ollama_running() -> bool:
    try:
        requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=3)
        return True
    except Exception:
        return False


def list_local_models() -> list[str]:
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        return [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        return []


def pick_best_available_model() -> str:
    """Auto-select the best locally available model."""
    available = list_local_models()
    preference = [
        "qwen2.5:7b-instruct-q4_K_M",
        "qwen2.5:7b",
        "mistral:7b-instruct-q4_K_M",
        "mistral:7b",
        "phi3.5:mini-instruct",
        "phi3:mini",
        "qwen2.5:3b",
        "llama3.2:3b",
    ]
    for model in preference:
        if any(model in m or m.startswith(model.split(":")[0]) for m in available):
            return model

    # Return whatever is installed
    if available:
        return available[0]

    return DEFAULT_MODEL  # will fail gracefully with a helpful error
