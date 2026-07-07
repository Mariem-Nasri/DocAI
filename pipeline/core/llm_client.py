"""
core/llm_client.py
───────────────────
Unified LLM client — Ollama local (production) or Groq cloud (fallback).

All agents share one Ollama model, set via OLLAMA_MODEL environment variable.
With 4 GB VRAM only one model fits in memory at a time.

Ollama (production):
────────────────────────────────────────────────────────────────────────────
All agents → qwen2.5:7b-instruct-q4_K_M  (4.7 GB, partially CPU-offloaded)
────────────────────────────────────────────────────────────────────────────

Groq agent models (fallback backend):
────────────────────────────────────────────────────────────────────────────
Agent              Model
─────────────────  ──────────────────────────────────────
doc_map            llama-3.1-8b-instant
tables             llama-3.1-8b-instant
rules              gemma2-9b-it
terms              llama-3.1-8b-instant
description        llama-3.1-8b-instant
validator          llama-3.1-8b-instant
────────────────────────────────────────────────────────────────────────────

Environment:
  OLLAMA_HOST   — Ollama base URL  (default: http://localhost:11434)
  OLLAMA_MODEL  — model tag        (default: qwen2.5:7b-instruct-q4_K_M)
  GROQ_API_KEY  — required for groq backend
"""

import os
import re
import json
import time
import random
import threading
import requests

# ── Per-model Groq rate-limiters ──────────────────────────────────────────────
# Groq enforces rate limits per model independently, so we use one lock+timestamp
# per model. This allows calls to different models to run truly in parallel while
# still serializing calls within the same model's RPM pool.
#
# Intervals are tuned to the Groq free-tier TPM limits:
#   llama-3.3-70b-versatile : 6,000  TPM  → ~1 large call/min fits; 12 s gap = 5 RPM
#   gemma2-9b-it            : 15,000 TPM  → comfortable at 15 RPM (4 s gap)
#   llama-3.1-8b-instant    : 131,072 TPM → comfortable at 24 RPM (2.5 s gap)
_GROQ_MIN_INTERVAL: dict[str, float] = {
    "llama-3.3-70b-versatile": 12.0,
    "gemma2-9b-it":             4.0,
    "llama-3.1-8b-instant":     2.5,
}
_GROQ_DEFAULT_INTERVAL = 4.0        # fallback for any other model

_groq_model_locks: dict[str, threading.Lock] = {}
_groq_model_last_ts: dict[str, float]        = {}
_groq_registry_lock  = threading.Lock()      # guards creation of per-model entries


def _get_model_lock(model: str) -> tuple[threading.Lock, dict]:
    with _groq_registry_lock:
        if model not in _groq_model_locks:
            _groq_model_locks[model] = threading.Lock()
            _groq_model_last_ts[model] = 0.0
    return _groq_model_locks[model], _groq_model_last_ts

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
# Ollama reloads the model whenever num_ctx changes between calls to the same
# model — keep every agent used inside the Phase 2 per-key loop (tables, rules,
# terms, description, validator) on the same value so the model stays resident
# for the whole loop instead of reloading on every key. doc_map/all_terms/
# all_rules only run once (Phase 1) so a different value there costs one reload.
AGENT_CTX = {
    "doc_map":     8192,   # unified with Phase-2 agents — avoids Ollama model reload
    "all_terms":   8192,
    "all_rules":   8192,
    "tables":      8192,
    "rules":       8192,
    "terms":       8192,
    "description": 8192,
    "validator":   8192,
    "fallback":    8192,
}

# ── Groq config ───────────────────────────────────────────────────────────────
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

GROQ_AGENT_MODELS = {
    "doc_map":     "llama-3.1-8b-instant",
    "tables":      "llama-3.1-8b-instant",
    "rules":       "gemma2-9b-it",
    "terms":       "llama-3.1-8b-instant",
    "description": "llama-3.1-8b-instant",
    "validator":   "llama-3.1-8b-instant",
    "all_terms":   "llama-3.1-8b-instant",
    "all_rules":   "llama-3.1-8b-instant",
    "fallback":    "llama-3.1-8b-instant",
}

# ── Ollama config ─────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL    = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b-instruct-q4_K_M")

# All agents share the same model. With 4 GB VRAM only one model fits at a time.
# To switch models, change OLLAMA_MODEL in the environment or .env file.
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
                 max_retries: int = None):
        if max_retries is None:
            # Ollama retries don't wait for a rate-limit window to clear like Groq's
            # do — a stuck local call just repeats the same multi-minute timeout, so
            # keep retries low. Groq's higher count absorbs transient 429s/5xx.
            max_retries = 8 if backend == "groq" else 3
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
        if self.backend == "groq":
            # Respect the model's rate-limit gap before retrying to avoid a 429
            min_gap = _GROQ_MIN_INTERVAL.get(self.model, _GROQ_DEFAULT_INTERVAL)
            time.sleep(min_gap)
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
            "temperature": max(temperature, 0.01),  # gemma2 rejects exactly 0.0
            "stream":      False,
        }

        last_err = None
        for attempt in range(self.max_retries):
            try:
                # Serialize calls to the same model and enforce minimum inter-call
                # gap. Different models run independently (separate RPM pools).
                model_lock, ts_map = _get_model_lock(self.model)
                min_gap = _GROQ_MIN_INTERVAL.get(self.model, _GROQ_DEFAULT_INTERVAL)
                with model_lock:
                    gap = time.time() - ts_map[self.model]
                    if gap < min_gap:
                        time.sleep(min_gap - gap)
                    resp = requests.post(
                        GROQ_API_URL,
                        headers=headers,
                        json=payload,
                        timeout=self.timeout,
                    )
                    ts_map[self.model] = time.time()
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"].strip()

            except requests.exceptions.HTTPError as e:
                last_err = e
                status = e.response.status_code if e.response is not None else 0
                # Groq sometimes raises HTTPError with no response object attached;
                # fall back to parsing the error message for the status code.
                if status == 0 and "429" in str(e):
                    status = 429
                elif status == 0:
                    import re as _re
                    m = _re.search(r"\b([45]\d{2})\b", str(e))
                    if m:
                        status = int(m.group(1))

                if status == 429:
                    retry_after = None
                    if e.response is not None:
                        retry_after = (
                            e.response.headers.get("Retry-After")
                            or e.response.headers.get("x-ratelimit-reset-requests")
                        )
                    if retry_after:
                        try:
                            wait = float(retry_after)
                        except ValueError:
                            wait = 5 * (2 ** attempt)
                    else:
                        wait = 5 * (2 ** attempt)
                    wait = min(wait + random.uniform(0, 2), 120)
                    print(f"  [llm:{self.agent}] {YELLOW}⚠ Groq rate limit — waiting {wait:.1f}s (attempt {attempt+1}/{self.max_retries}){RESET}")
                    time.sleep(wait)
                elif 500 <= status < 600:
                    wait = min(2 ** attempt + random.uniform(0, 1), 30)
                    print(f"  [llm:{self.agent}] {YELLOW}⚠ Groq server error {status} — retrying in {wait:.1f}s{RESET}")
                    time.sleep(wait)
                else:
                    print(f"  [llm:{self.agent}] {RED}✗ Groq HTTP {status}: {e}{RESET}")
                    if attempt >= self.max_retries - 1:
                        raise
                    time.sleep(min(2 ** attempt, 10))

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
            # Keep the model resident in VRAM between calls — a full pipeline run
            # makes dozens of sequential calls to the same model, and Ollama's
            # default 5-minute keep_alive can expire during the OCR phase or a
            # slow key, forcing an avoidable cold reload on the next call.
            "keep_alive": "30m",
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
                status = e.response.status_code if e.response is not None else 0
                if status == 404:
                    # Model not found — permanent error, retrying won't help.
                    raise RuntimeError(
                        f"[{self.agent}] Ollama model '{self.model}' is not installed.\n"
                        f"Install it with:  ollama pull {self.model}\n"
                        f"Installed models: {', '.join(list_local_models(self.base_url)) or '(none)'}"
                    ) from e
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
                        timeout: int = None,
                        model: str = None) -> dict[str, LLMClient]:
    """Build one LLMClient per agent.

    model — optional override: for ollama it replaces OLLAMA_MODEL for every
    agent (all agents share one local model); for groq it is ignored (agents
    keep their per-agent model table).
    """
    if timeout is None:
        timeout = 60 if backend == "groq" else 300

    if backend == "ollama":
        if not is_ollama_running(base_url or OLLAMA_BASE_URL):
            raise RuntimeError(
                f"Ollama is not running at {base_url or OLLAMA_BASE_URL}.\n"
                "Start it with:  ollama serve"
            )
        # Validate the requested model against what's actually installed —
        # a stale saved setting (e.g. an uninstalled model name) would
        # otherwise 404 on every single chat call and fail the whole pipeline.
        installed = list_local_models(base_url or OLLAMA_BASE_URL)
        if installed:
            if model and model not in installed:
                fallback = OLLAMA_MODEL if OLLAMA_MODEL in installed else installed[0]
                print(f"  {YELLOW}[llm] ⚠ requested model '{model}' is not installed "
                      f"(available: {', '.join(installed)}) — falling back to '{fallback}'{RESET}")
                model = fallback
            elif not model and OLLAMA_MODEL not in installed:
                model = installed[0]
                print(f"  {YELLOW}[llm] ⚠ default model '{OLLAMA_MODEL}' is not installed "
                      f"— falling back to '{model}'{RESET}")

    print(f"\n  Initialising LLM clients (backend={backend}):")

    agents_to_build = ["doc_map", "tables", "rules", "terms", "description",
                       "validator", "all_terms", "all_rules"]
    clients = {}
    for agent_name in agents_to_build:
        clients[agent_name] = LLMClient(
            backend  = backend,
            agent    = agent_name,
            model    = model if backend == "ollama" else None,
            base_url = base_url,
            timeout  = timeout,
        )

    clients["keyword"] = None
    return clients


# =============================================================================
# SINGLETON CACHE — call this instead of build_agent_clients in request handlers
# =============================================================================

_client_cache: dict[str, dict] = {}
_cache_lock = threading.Lock()


def get_or_build_clients(backend: str = "groq",
                         base_url: str = None,
                         timeout: int = None,
                         model: str = None) -> dict[str, LLMClient]:
    """
    Returns a cached set of agent clients for the given backend config.
    Clients are built only once per (backend, base_url, timeout, model)
    combination so that repeated API calls do not re-initialize the LLM stack.
    """
    key = f"{backend}:{base_url or ''}:{timeout or ''}:{model or ''}"
    with _cache_lock:
        if key not in _client_cache:
            _client_cache[key] = build_agent_clients(
                backend=backend, base_url=base_url, timeout=timeout, model=model
            )
        return _client_cache[key]


def model_summary(backend: str = "groq") -> None:
    models = GROQ_AGENT_MODELS if backend == "groq" else OLLAMA_AGENT_MODELS
    print(f"\n  Model assignments ({backend}):")
    print(f"  {'─'*60}")
    for agent, model in models.items():
        if agent == "fallback":
            continue
        print(f"  {agent:15s}  {model}")
    print(f"  {'─'*60}")
