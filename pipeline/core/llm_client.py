"""
core/llm_client.py
───────────────────
Unified LLM client — Groq cloud API (default) or Ollama local.

Agent model assignments (Groq):
────────────────────────────────────────────────────────────────────────────
Agent              Model
─────────────────  ──────────────────────────────────────
doc_map            llama-3.3-70b-versatile
tables             llama-3.3-70b-versatile
rules              llama-3.3-70b-versatile
terms              llama-3.3-70b-versatile
description        llama-3.1-8b-instant
validator          llama-3.1-8b-instant
────────────────────────────────────────────────────────────────────────────

Environment:
  GROQ_API_KEY  — required for groq backend
  OLLAMA_HOST   — base URL  (default: http://localhost:11434)
  OLLAMA_MODEL  — model tag (default: qwen2.5:7b-instruct-q4_K_M)
"""

import os
import re
import json
import time
import requests

# ── Per-agent token budgets ───────────────────────────────────────────────────
AGENT_MAX_TOKENS = {
    "doc_map":     4096,
    "tables":      1024,
    "rules":       2048,
    "terms":       512,
    "description": 512,
    "validator":   256,
    "all_terms":   4096,
    "all_rules":   4096,
    "fallback":    2048,
}

# ── Per-agent context window lengths (tokens) ─────────────────────────────────
AGENT_CTX = {
    "doc_map":     16384,
    "all_terms":   16384,
    "all_rules":   16384,
    "tables":      8192,
    "rules":       8192,
    "terms":       8192,
    "description": 4096,
    "validator":   4096,
    "fallback":    8192,
}

# ── Groq config ───────────────────────────────────────────────────────────────
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

GROQ_AGENT_MODELS = {
    "doc_map":     "llama-3.3-70b-versatile",
    "tables":      "llama-3.3-70b-versatile",
    "rules":       "llama-3.3-70b-versatile",
    "terms":       "llama-3.3-70b-versatile",
    "description": "llama-3.1-8b-instant",
    "validator":   "llama-3.1-8b-instant",
    "all_terms":   "llama-3.3-70b-versatile",
    "all_rules":   "llama-3.3-70b-versatile",
    "fallback":    "llama-3.1-8b-instant",
}

# ── Ollama config ─────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL    = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")

OLLAMA_AGENT_MODELS = {agent: OLLAMA_MODEL for agent in GROQ_AGENT_MODELS}

# ── Colors ────────────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
RESET  = "\033[0m"


def is_ollama_running(base_url: str = OLLAMA_BASE_URL) -> bool:
    try:
        requests.get(f"{base_url}/api/tags", timeout=3)
        return True
    except Exception:
        return False


def list_local_models(base_url: str = OLLAMA_BASE_URL) -> list[str]:
    try:
        resp = requests.get(f"{base_url}/api/tags", timeout=5)
        return [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        return []


# =============================================================================
# LLM CLIENT
# =============================================================================

class LLMClient:
    """LLM client for one agent. Use build_agent_clients() to get all at once."""

    def __init__(self, backend: str = "groq",
                 agent: str = "terms",
                 model: str = None,
                 base_url: str = None,
                 timeout: int = 60,
                 max_retries: int = 3):
        self.backend     = backend.lower()
        self.agent       = agent
        self.timeout     = timeout
        self.max_retries = max_retries
        self.default_max_tokens = AGENT_MAX_TOKENS.get(agent, 2048)

        if self.backend == "groq":
            self.model   = model or GROQ_AGENT_MODELS.get(agent, "llama-3.3-70b-versatile")
            self.api_key = os.environ.get("GROQ_API_KEY", "")
            if not self.api_key:
                raise RuntimeError(
                    "GROQ_API_KEY not set. Add it to backend/.env or export it."
                )
        elif self.backend == "ollama":
            self.model    = model or OLLAMA_AGENT_MODELS.get(agent, OLLAMA_MODEL)
            self.base_url = base_url or OLLAMA_BASE_URL
        else:
            raise ValueError(f"Unknown backend '{backend}'. Use 'groq' or 'ollama'.")

        print(f"  [llm] {agent:15s} → {self.model}  ({backend})")

    # ── Chat (plain text response) ─────────────────────────────────────────────

    def chat(self, prompt: str, max_tokens: int = None,
             temperature: float = 0.0) -> str:
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        if self.backend == "groq":
            return self._groq_chat(prompt, tokens, temperature)
        return self._ollama_chat(prompt, tokens, temperature)

    # ── Chat JSON (expects JSON response) ─────────────────────────────────────

    def chat_json(self, prompt: str, max_tokens: int = None) -> dict | list:
        raw = self.chat(prompt, max_tokens)
        raw = re.sub(r"^```[a-z]*\n?", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\n?```$", "", raw).strip()

        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            m = re.search(r"(\{.*?\}|\[.*?\])", raw, re.DOTALL)
            if m:
                try:
                    return json.loads(m.group(1))
                except json.JSONDecodeError:
                    pass

        print(f"  [llm:{self.agent}] {YELLOW}⚠ JSON parse failed — retrying{RESET}")
        strict = (prompt + "\n\nIMPORTANT: Output ONLY raw JSON. "
                  "No markdown, no explanation, no text before/after the JSON object.")
        raw2 = self.chat(strict, max_tokens)
        raw2 = re.sub(r"^```[a-z]*\n?", "", raw2, flags=re.IGNORECASE)
        raw2 = re.sub(r"\n?```$", "", raw2).strip()
        try:
            return json.loads(raw2)
        except json.JSONDecodeError:
            m2 = re.search(r"(\{.*?\}|\[.*?\])", raw2, re.DOTALL)
            if m2:
                try:
                    return json.loads(m2.group(1))
                except json.JSONDecodeError:
                    pass

        raise ValueError(
            f"[{self.agent}] LLM did not return valid JSON after 2 attempts.\n"
            f"Response preview: {raw2[:200]}"
        )

    # ── Groq backend ──────────────────────────────────────────────────────────

    def _groq_chat(self, prompt: str, max_tokens: int, temperature: float) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type":  "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant. Always respond with valid JSON when asked."},
                {"role": "user",   "content": prompt},
            ],
            "max_tokens":  max_tokens,
            "temperature": temperature,
            "stream":      False,
        }

        last_err = None
        for attempt in range(self.max_retries):
            try:
                resp = requests.post(
                    GROQ_API_URL,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"].strip()

            except requests.exceptions.HTTPError as e:
                last_err = e
                status = e.response.status_code if e.response else 0
                if status == 429:
                    wait = 2 ** attempt
                    print(f"  [llm:{self.agent}] {YELLOW}⚠ Groq rate limit — waiting {wait}s{RESET}")
                    time.sleep(wait)
                else:
                    print(f"  [llm:{self.agent}] {RED}✗ Groq HTTP {status}: {e}{RESET}")
                    if attempt >= self.max_retries - 1:
                        raise

            except requests.exceptions.Timeout:
                last_err = TimeoutError(f"Groq timeout after {self.timeout}s")
                print(f"  [llm:{self.agent}] {YELLOW}⚠ timeout on attempt {attempt+1}{RESET}")

            except requests.exceptions.ConnectionError as e:
                raise RuntimeError(f"Cannot reach Groq API: {e}") from e

        raise RuntimeError(
            f"[{self.agent}] Groq failed after {self.max_retries} attempts."
        ) from last_err

    # ── Ollama backend ────────────────────────────────────────────────────────

    def _ollama_chat(self, prompt: str, max_tokens: int, temperature: float) -> str:
        num_ctx = AGENT_CTX.get(self.agent, 8192)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user",   "content": prompt},
            ],
            "stream": False,
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
                "top_p":       0.9,
                "num_ctx":     num_ctx,
            },
        }

        last_err = None
        for attempt in range(self.max_retries):
            try:
                resp = requests.post(
                    f"{self.base_url}/api/chat",
                    json=payload,
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                return resp.json()["message"]["content"].strip()

            except requests.exceptions.ConnectionError as e:
                raise RuntimeError(
                    f"Ollama is not running at {self.base_url}.\n"
                    "Start it with:  ollama serve"
                ) from e

            except requests.exceptions.HTTPError as e:
                last_err = e
                print(f"  [llm:{self.agent}] {RED}✗ attempt {attempt+1} failed: {e}{RESET}")

            except requests.exceptions.Timeout:
                last_err = TimeoutError(f"Ollama timeout after {self.timeout}s")
                print(f"  [llm:{self.agent}] {YELLOW}⚠ timeout on attempt {attempt+1}{RESET}")

        raise RuntimeError(
            f"[{self.agent}] Ollama failed after {self.max_retries} attempts."
        ) from last_err


# =============================================================================
# FACTORY
# =============================================================================

def build_agent_clients(backend: str = "groq",
                        base_url: str = None,
                        timeout: int = None) -> dict[str, LLMClient]:
    if timeout is None:
        timeout = 60 if backend == "groq" else 300

    if backend == "ollama" and not is_ollama_running(base_url or OLLAMA_BASE_URL):
        raise RuntimeError(
            f"Ollama is not running at {base_url or OLLAMA_BASE_URL}.\n"
            "Start it with:  ollama serve"
        )

    print(f"\n  Initialising LLM clients (backend={backend}):")

    agents_to_build = ["doc_map", "tables", "rules", "terms", "description",
                       "validator", "all_terms", "all_rules"]
    clients = {}
    for agent_name in agents_to_build:
        clients[agent_name] = LLMClient(
            backend  = backend,
            agent    = agent_name,
            base_url = base_url,
            timeout  = timeout,
        )

    clients["keyword"] = None
    return clients


def model_summary(backend: str = "groq") -> None:
    models = GROQ_AGENT_MODELS if backend == "groq" else OLLAMA_AGENT_MODELS
    print(f"\n  Model assignments ({backend}):")
    print(f"  {'─'*60}")
    for agent, model in models.items():
        if agent == "fallback":
            continue
        print(f"  {agent:15s}  {model}")
    print(f"  {'─'*60}")
