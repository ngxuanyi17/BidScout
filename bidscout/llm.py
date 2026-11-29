"""Model backends behind one small interface, plus a ledger of every call.

    parse(...)          one structured-output call, validated against a Pydantic model
    run_tool_loop(...)  the agent loop: model asks for tools, we run them, until it writes final notes

Backends (config.BACKEND):
    "ollama"     free local open-weight model via Ollama (default; no API key, data stays on the machine)
    "anthropic"  Claude via the Anthropic API (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from . import config

T = TypeVar("T", bound=BaseModel)
Executor = Callable[[str, dict], tuple[str, bool]]  # (tool name, args) -> (result text, is_error)


class BackendUnavailable(RuntimeError):
    pass


# ---------------------------------------------------------------- ledger

def cost_usd(model: str, in_tok: int, out_tok: int) -> float:
    pin, pout = config.PRICES.get(model, (0.0, 0.0))
    return (in_tok * pin + out_tok * pout) / 1_000_000


@dataclass
class Ledger:
    """Per-run log of every model call -> cost, latency and token counts per opportunity."""
    path: Path | None = None
    rows: list[dict] = field(default_factory=list)

    def add(self, step: str, notice_id: str | None, model: str, in_tok: int, out_tok: int,
            seconds: float, extra: dict | None = None):
        row = {
            "step": step, "notice_id": notice_id, "backend": config.BACKEND, "model": model,
            "input_tokens": in_tok, "output_tokens": out_tok,
            "cost_usd": round(cost_usd(model, in_tok, out_tok), 6),
            # what the same tokens would cost on a cheap API model (business-case comparison)
            "api_equiv_usd": round(cost_usd(config.REFERENCE_MODEL, in_tok, out_tok), 6),
            "seconds": round(seconds, 2), **(extra or {}),
        }
        self.rows.append(row)
        if self.path:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")

    @property
    def total_cost(self) -> float:
        return sum(r["cost_usd"] for r in self.rows)

    @property
    def total_seconds(self) -> float:
        return sum(r["seconds"] for r in self.rows)


# ---------------------------------------------------------------- health check

def status() -> tuple[bool, str]:
    """(ready, human-readable message) for the app sidebar and the CLI."""
    if config.BACKEND == "anthropic":
        import os
        ok = bool(os.getenv("ANTHROPIC_API_KEY"))
        return ok, "Anthropic API key set" if ok else "ANTHROPIC_API_KEY missing in .env"
    try:
        import ollama
        names = {m.model for m in ollama.Client(host=config.OLLAMA_HOST).list().models}
    except Exception:
        return False, f"Ollama is not running at {config.OLLAMA_HOST}. Install it from ollama.com and start it."
    needed = {config.TRIAGE_MODEL, config.INVESTIGATE_MODEL, config.EXTRACT_MODEL}
    missing = [m for m in needed if m not in names and f"{m}:latest" not in names]
    if missing:
        return False, f"Model not downloaded yet: run  ollama pull {' '.join(missing)}"
    return True, f"Local model ready ({', '.join(sorted(needed))})"


# ---------------------------------------------------------------- ollama backend

LOCAL_MAX_OUTPUT = 2500   # cap on any structured output from the local model
TOOL_TURN_TOKENS = 500    # an agent turn that may call tools
NOTES_TOKENS = 800        # the final research notes (at most 12 bullets)

_ollama = None


def _ollama_client():
    global _ollama
    if _ollama is None:
        import ollama
        _ollama = ollama.Client(host=config.OLLAMA_HOST, timeout=900)
    return _ollama


def _ollama_chat(max_tokens: int, **kw):
    # num_predict caps output length: on a laptop CPU generation runs at ~5 tokens/second,
    # so output tokens dominate run time. Use an *instruct* (non-thinking) model for the same reason.
    try:
        return _ollama_client().chat(**kw, options={"temperature": 0, "num_ctx": config.OLLAMA_NUM_CTX,
                                                    "num_predict": max_tokens})
    except ConnectionError as e:
        raise BackendUnavailable(status()[1]) from e


def _ollama_parse(output_model: type[T], system: str, user: str, model: str, ledger: Ledger,
                  step: str, notice_id: str | None, max_tokens: int) -> T:
    # Grammar-constrained decoding alone let the model pad the JSON with endless whitespace (120 tokens, nothing
    # visible); restating the schema and asking for compact JSON fixed it (24 tokens, 4x faster) in testing.
    schema = json.dumps(output_model.model_json_schema(), separators=(",", ":"))
    system = f"{system}\n\nReply with compact single-line JSON matching this JSON schema:\n{schema}"
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    last_err = None
    for attempt in range(2):  # one retry: small models occasionally emit schema-valid but semantically empty JSON
        t0 = time.time()
        r = _ollama_chat(max_tokens, model=model, messages=messages, format=output_model.model_json_schema())
        ledger.add(step, notice_id, model, r.prompt_eval_count or 0, r.eval_count or 0, time.time() - t0,
                   {"attempt": attempt + 1})
        try:
            return output_model.model_validate_json(r.message.content)
        except ValidationError as e:
            last_err = e
            messages += [{"role": "assistant", "content": r.message.content},
                         {"role": "user", "content": f"That JSON was invalid: {e.errors()[:3]}. Return corrected JSON only."}]
    raise RuntimeError(f"{step} output failed validation for {notice_id}: {last_err}")


def _ollama_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}} for t in tools]


def _ollama_tool_loop(system: str, user: str, tools: list[dict], execute: Executor, budget: int,
                      model: str, ledger: Ledger, step: str, notice_id: str | None) -> str:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    calls = 0
    while True:
        t0 = time.time()
        offer_tools = calls < budget
        r = _ollama_chat(TOOL_TURN_TOKENS if offer_tools else NOTES_TOKENS, model=model, messages=messages,
                         tools=_ollama_tools(tools) if offer_tools else None)
        ledger.add(step, notice_id, model, r.prompt_eval_count or 0, r.eval_count or 0, time.time() - t0,
                   {"tool_calls": len(r.message.tool_calls or [])})
        messages.append(r.message)
        if not r.message.tool_calls or not offer_tools:  # done (or out of budget)
            return r.message.content or ""
        for tc in r.message.tool_calls:
            calls += 1
            out, is_err = execute(tc.function.name, dict(tc.function.arguments or {}))
            messages.append({"role": "tool", "content": out, "tool_name": tc.function.name})
        if calls >= budget:
            messages.append({"role": "user", "content": "Tool budget reached. Write your final research notes now."})


# ---------------------------------------------------------------- anthropic backend

_anthropic = None


def _anthropic_client():
    global _anthropic
    if _anthropic is None:
        import anthropic
        _anthropic = anthropic.Anthropic(max_retries=4)  # reads ANTHROPIC_API_KEY
    return _anthropic


def _anthropic_parse(output_model, system, user, model, ledger, step, notice_id, max_tokens):
    t0 = time.time()
    resp = _anthropic_client().messages.parse(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": user}], output_format=output_model,
    )
    ledger.add(step, notice_id, model, resp.usage.input_tokens, resp.usage.output_tokens, time.time() - t0,
               {"stop_reason": resp.stop_reason})
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Model declined the {step} request for {notice_id}")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise RuntimeError(f"{step} output incomplete for {notice_id} (stop_reason={resp.stop_reason})")
    return resp.parsed_output


def _anthropic_tool_loop(system, user, tools, execute, budget, model, ledger, step, notice_id):
    """Manual loop (not the SDK's beta tool runner) so every call is logged and the budget is enforced."""
    messages = [{"role": "user", "content": user}]
    calls = 0
    while True:
        t0 = time.time()
        offer_tools = calls < budget  # past the budget, tools stay defined (history has tool calls) but can't be used
        resp = _anthropic_client().messages.create(model=model, max_tokens=16000, system=system,
                                                   tools=[{**t, "strict": True} for t in tools],
                                                   tool_choice={"type": "auto" if offer_tools else "none"},
                                                   messages=messages)
        ledger.add(step, notice_id, model, resp.usage.input_tokens, resp.usage.output_tokens, time.time() - t0,
                   {"stop_reason": resp.stop_reason})
        messages.append({"role": "assistant", "content": resp.content})  # append-only history
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Model declined {step} for {notice_id}")
        uses = [b for b in resp.content if b.type == "tool_use"]
        if not uses or not offer_tools:  # done (or out of budget)
            return "\n".join(b.text for b in resp.content if b.type == "text")
        results = []
        for u in uses:
            calls += 1
            out, is_err = execute(u.name, dict(u.input))
            results.append({"type": "tool_result", "tool_use_id": u.id, "content": out, "is_error": is_err})
        if calls >= budget:
            results.append({"type": "text", "text": "Tool budget reached. Write your final research notes now without further tool calls."})
        messages.append({"role": "user", "content": results})


# ---------------------------------------------------------------- public interface

def parse(output_model: type[T], system: str, user: str, *, model: str, ledger: Ledger,
          step: str, notice_id: str | None = None, max_tokens: int = 16000) -> T:
    if config.BACKEND == "anthropic":
        return _anthropic_parse(output_model, system, user, model, ledger, step, notice_id, max_tokens)
    return _ollama_parse(output_model, system, user, model, ledger, step, notice_id, min(max_tokens, LOCAL_MAX_OUTPUT))


def run_tool_loop(system: str, user: str, tools: list[dict], execute: Executor, *, budget: int,
                  model: str, ledger: Ledger, step: str, notice_id: str | None = None) -> str:
    fn = _anthropic_tool_loop if config.BACKEND == "anthropic" else _ollama_tool_loop
    return fn(system, user, tools, execute, budget, model, ledger, step, notice_id)
