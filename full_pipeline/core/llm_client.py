"""
core/llm_client.py
───────────────────
Unified LLM client — AirLLM (local GPU, layer-split) primary backend.
All data stays on your machine. No external API calls.

Agent model assignments:
────────────────────────────────────────────────────────────────────────────
Agent              AirLLM model
─────────────────  ──────────────────────
doc_map            Llama-3.1-8B-Instruct
tables             Llama-3.1-8B-Instruct
rules              Llama-3.1-8B-Instruct
terms              Llama-3.1-8B-Instruct
description        Llama-3.1-8B-Instruct
all_terms          Llama-3.1-8B-Instruct
all_rules          Llama-3.1-8B-Instruct
validator          Llama-3.1-8B-Instruct
────────────────────────────────────────────────────────────────────────────

Speed reference (AirLLM / Llama-3.1-8B on 4GB GPU, layer-split):
  ~5-15 tok/s → 5–20s/call (layers streamed from disk each inference)

Startup:
  # AirLLM: no server needed — model loads in-process on first call.
  # Override model: export AIRLLM_MODEL=meta-llama/Llama-3.2-3B-Instruct
"""

import os
import re
import json
import time

# ── Per-agent token budgets ───────────────────────────────────────────────────
AGENT_MAX_TOKENS = {
    "doc_map":     4096,
    "tables":      1024,
    "rules":       2048,
    "terms":       1024,
    "description": 512,
    "validator":   512,
    "all_terms":   4096,
    "all_rules":   4096,
    "fallback":    2048,
}

# ── AirLLM max input lengths (tokens) ────────────────────────────────────────
AGENT_AIRLLM_CTX = {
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

# ── Model assignments ─────────────────────────────────────────────────────────

# AirLLM — layer-split inference, runs 8B on 4GB GPU without a server
AIRLLM_MODEL_ID = os.environ.get("AIRLLM_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
AIRLLM_AGENT_MODELS = {agent: AIRLLM_MODEL_ID for agent in
    ["doc_map", "tables", "rules", "terms", "description",
     "validator", "all_terms", "all_rules", "fallback"]
}

# ── Colors ────────────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
RESET  = "\033[0m"

# ── AirLLM singleton (one model shared across all agents) ─────────────────────
_AIRLLM_MODEL    = None
_AIRLLM_MODEL_ID = None

def _get_airllm_model(model_id: str):
    global _AIRLLM_MODEL, _AIRLLM_MODEL_ID
    if _AIRLLM_MODEL is None or _AIRLLM_MODEL_ID != model_id:
        try:
            from airllm import AutoModel
        except ImportError:
            raise ImportError("Run: pip install airllm")
        compression = os.environ.get("AIRLLM_COMPRESSION", "4bit")
        print(f"\n  {YELLOW}[airllm] Loading {model_id} (layer-split, {compression}) …{RESET}")
        _AIRLLM_MODEL    = AutoModel.from_pretrained(model_id, compression=compression)
        _AIRLLM_MODEL_ID = model_id
        print(f"  {GREEN}[airllm] Model ready.{RESET}")
    return _AIRLLM_MODEL


# =============================================================================
# LLM CLIENT
# =============================================================================

class LLMClient:
    """LLM client for one agent. Use build_agent_clients() to get all at once."""

    def __init__(self, backend: str = "airllm",
                 agent: str = "terms",
                 model: str = None,
                 base_url: str = None,
                 timeout: int = 600,
                 max_retries: int = 3):
        self.backend     = backend.lower()
        self.agent       = agent
        self.timeout     = timeout
        self.max_retries = max_retries
        self.default_max_tokens = AGENT_MAX_TOKENS.get(agent, 2048)

        if self.backend == "airllm":
            self.model = model or AIRLLM_AGENT_MODELS.get(agent, AIRLLM_MODEL_ID)

        else:
            raise ValueError(f"Unknown backend '{backend}'. Use 'airllm'.")

        print(f"  [llm] {agent:15s} → {self.model}  ({backend})")

    # ── Chat (plain text response) ─────────────────────────────────────────────

    def chat(self, prompt: str, max_tokens: int = None,
             temperature: float = 0.0) -> str:
        tokens = max_tokens if max_tokens is not None else self.default_max_tokens
        return self._airllm_chat(prompt, tokens, temperature)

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

    # ── AirLLM backend (layer-split, runs locally, no server needed) ──────────

    def _airllm_chat(self, prompt: str, max_tokens: int, temperature: float) -> str:
        import torch
        mdl = _get_airllm_model(self.model)
        max_ctx = AGENT_AIRLLM_CTX.get(self.agent, 4096)

        messages = [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user",   "content": prompt},
        ]
        chat_prompt = mdl.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )

        input_tokens = mdl.tokenizer(
            [chat_prompt],
            return_tensors="pt",
            truncation=True,
            max_length=max_ctx,
            padding=False,
        )
        input_ids = input_tokens["input_ids"].cuda()
        input_len = input_ids.shape[1]

        gen_kwargs = dict(
            max_new_tokens=max_tokens,
            use_cache=True,
            return_dict_in_generate=True,
        )
        if temperature > 0:
            gen_kwargs["do_sample"]   = True
            gen_kwargs["temperature"] = temperature
        else:
            gen_kwargs["do_sample"] = False

        with torch.no_grad():
            output = mdl.generate(input_ids, **gen_kwargs)

        new_tokens = output.sequences[0][input_len:]
        return mdl.tokenizer.decode(new_tokens, skip_special_tokens=True).strip()


# =============================================================================
# FACTORY — build all agent clients at once
# =============================================================================

def build_agent_clients(backend: str = "airllm",
                        base_url: str = None,
                        timeout: int = None) -> dict[str, LLMClient]:
    """
    Build one LLMClient per agent.

    Returns:
        {
            "doc_map"    : Phase 1 Document Map
            "tables"     : Tables Agent
            "rules"      : Rules Sub-Agent
            "terms"      : Terms Agent (Doc-Type Sub-Agent)
            "description": Description Agent
            "validator"  : Validator
            "all_terms"  : Full-document term extraction agent
            "all_rules"  : Full-document rules/covenants extraction agent
            "keyword"    : None (keyword search needs no LLM)
        }
    """
    if timeout is None:
        timeout = 600
    print(f"\n  Initialising LLM clients (backend={backend}, timeout={timeout}s):")

    agents_to_build = ["doc_map", "tables", "rules", "terms", "description",
                       "validator", "all_terms", "all_rules"]
    clients = {}
    for agent_name in agents_to_build:
        clients[agent_name] = LLMClient(
            backend = backend,
            agent   = agent_name,
            timeout = timeout,
        )

    clients["keyword"] = None
    return clients


def model_summary(backend: str = "airllm") -> None:
    """Print model assignments."""
    models = AIRLLM_AGENT_MODELS
    print(f"\n  Model assignments ({backend}):")
    print(f"  {'─'*60}")
    for agent, model in models.items():
        if agent == "fallback":
            continue
        print(f"  {agent:15s}  {model}")
    print(f"  {'─'*60}")
    print(f"\n  {GREEN}▶ Local mode: all data stays on your machine (privacy){RESET}")
    print(f"    Model: {AIRLLM_MODEL_ID}")
