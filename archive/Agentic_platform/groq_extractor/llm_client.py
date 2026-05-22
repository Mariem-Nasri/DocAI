"""
extractor/llm_client.py
────────────────────────
Groq API client — free tier, no credit card required.
Your RTX 2050 is NOT used for inference (runs on Groq's servers).

Free limits: 14,400 requests/day, ~6,000 tokens/min
Best models for financial extraction:
  llama-3.3-70b-versatile  ← default, strongest
  mixtral-8x7b-32768       ← great at structured JSON
  llama-3.1-8b-instant     ← fastest, use if rate limited

Get free key: https://console.groq.com
Set it:       export GROQ_API_KEY='gsk_...'
"""

import os
import re
import json
import time

try:
    from groq import Groq
except ImportError:
    raise ImportError(
        "Groq not installed. Run:  pip install groq"
    )

DEFAULT_MODEL  = "llama-3.3-70b-versatile"
FALLBACK_MODEL = "llama-3.1-8b-instant"


def is_api_key_set() -> bool:
    return bool(os.environ.get("GROQ_API_KEY", "").strip())


class OllamaClient:
    """
    Same interface as the Ollama version so all agents work unchanged.
    Internally uses Groq's free API.
    """

    def __init__(self, model: str = DEFAULT_MODEL, base_url: str = None):
        self.model = model
        api_key = os.environ.get("GROQ_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError(
                "\nGROQ_API_KEY not set.\n"
                "  1. Get free key: https://console.groq.com\n"
                "  2. export GROQ_API_KEY='gsk_...'\n"
            )
        self._client = Groq(api_key=api_key)

    def chat(self, prompt: str, max_tokens: int = 2048, temperature: float = 0.0) -> str:
        for attempt in range(3):
            try:
                response = self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
                return response.choices[0].message.content.strip()

            except Exception as e:
                err = str(e).lower()
                if "rate_limit" in err:
                    wait = 60 * (attempt + 1)
                    print(f"  [llm] Rate limit — waiting {wait}s...")
                    time.sleep(wait)
                    # Switch to faster model on rate limit
                    self.model = FALLBACK_MODEL
                elif "model" in err and "not found" in err:
                    print(f"  [llm] Model {self.model} not found, switching to {FALLBACK_MODEL}")
                    self.model = FALLBACK_MODEL
                else:
                    raise

        raise RuntimeError("Groq API failed after 3 attempts")

    def chat_json(self, prompt: str, max_tokens: int = 2048) -> dict | list:
        raw = self.chat(prompt, max_tokens)
        raw = re.sub(r"^```[a-z]*\n?", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\n?```$", "", raw)
        raw = raw.strip()

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # Try to salvage JSON block from middle of text
            match = re.search(r"(\[.*\]|\{.*\})", raw, re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(1))
                except json.JSONDecodeError:
                    pass
            print(f"  [llm] JSON parse failed. Raw output:\n{raw[:500]}")
            return {}


def pick_best_available_model() -> str:
    return DEFAULT_MODEL


def list_local_models() -> list[str]:
    return [DEFAULT_MODEL, FALLBACK_MODEL]


def is_ollama_running() -> bool:
    return is_api_key_set()
