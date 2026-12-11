"""Thin LLM client for any OpenAI-compatible endpoint (default: NVIDIA NIM open-weight models),
with JSON extraction and a token/cost tracker."""

from __future__ import annotations

import json
import re
import threading
import time

from . import config


class LLMUnavailable(RuntimeError):
    """Raised when no LLM key is configured or the call fails."""

    pass


class CostTracker:
    """Thread-safe token, time and cost counter for LLM calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        """Zero all counters."""
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.seconds = 0.0
        self.errors = 0

    def add(self, prompt: int, completion: int, secs: float) -> None:
        """Record one call."""
        with self._lock:
            self.calls += 1
            self.prompt_tokens += prompt
            self.completion_tokens += completion
            self.seconds += secs

    @property
    def usd(self) -> float:
        """Estimated spend in USD."""
        return round((self.prompt_tokens + self.completion_tokens) / 1000 * config.LLM_COST_PER_1K, 4)

    def summary(self) -> dict:
        """Counters as a dict for the report."""
        return {
            "model": config.LLM_MODEL,
            "calls": self.calls,
            "errors": self.errors,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "est_cost_usd": self.usd,
            "llm_seconds": round(self.seconds, 1),
        }


COST = CostTracker()
_client = None
_think_kw_ok = True


def available() -> bool:
    """True if an LLM API key is configured."""
    return bool(config.LLM_API_KEY)


def _get_client():
    global _client
    if _client is None:
        if not available():
            raise LLMUnavailable("No LLM key set (NVIDIA_API_KEY / LLM_API_KEY).")
        from openai import OpenAI

        _client = OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY, timeout=60)
    return _client


def chat(system: str, user: str, temperature: float = 0.2, max_tokens: int = 1200, retries: int = 2) -> str:
    """Send one chat completion request and return the text."""
    global _think_kw_ok
    client = _get_client()
    last: Exception | None = None
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            kw = {}
            if _think_kw_ok:
                # Reasoning models otherwise burn the whole token budget "thinking" and return empty content.
                kw["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
            try:
                r = client.chat.completions.create(
                    model=config.LLM_MODEL,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kw,
                )
            except Exception as e:
                if kw and "400" in str(e):  # endpoint rejects the thinking switch: stop sending it
                    _think_kw_ok = False
                    continue
                raise
            u = getattr(r, "usage", None)
            COST.add(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0, time.time() - t0)
            return r.choices[0].message.content or ""
        except Exception as e:  # network / rate limit
            last = e
            COST.errors += 1
            time.sleep(1.5 * (attempt + 1))
    raise LLMUnavailable(f"LLM call failed: {last}")


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (handles code fences / chatter)."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[start:])  # respects braces inside strings
    except json.JSONDecodeError as e:
        raise ValueError("unterminated or invalid JSON object") from e
    return obj


def chat_json(system: str, user: str, **kw) -> dict:
    """Chat and parse a JSON object out of the reply."""
    return extract_json(chat(system, user, **kw))
