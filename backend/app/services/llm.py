"""Grounded answer generation through an OpenAI chat model.

The assistant may answer only from the documents the retriever found. The
prompt says so, the sources are numbered in the prompt, and the caller keeps the
template answer whenever no key is configured or the call fails — the page never
silently swaps a citation for a model's recollection.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings
from app.services.knowledge import RetrievedDocument

CHAT_COMPLETIONS_URL = "https://api.openai.com/v1/chat/completions"

# A small, widely available chat model. Overridable with LLM_MODEL.
DEFAULT_MODEL = "gpt-4.1-mini"

# One document is trimmed to this length in the prompt: enough for the fact the
# answer needs, short enough that four sources stay inside a small context.
MAX_SOURCE_CHARS = 900

SYSTEM_PROMPT = (
    "You are TrafficMind Kenya's road assistant. Answer using ONLY the numbered "
    "sources given in the user message. Cite them inline as [1], [2]. If the "
    "sources do not contain the answer, say that plainly instead of guessing. "
    "Never invent a speed limit, a fine, a statistic or a road name. Keep the "
    "answer under 120 words, in plain English, with Kenyan context (EAT, KES, "
    "NTSA) where the sources mention it."
)


class LLMError(RuntimeError):
    """Raised when a configured model cannot produce a usable answer."""


def llm_configured(settings: Settings) -> bool:
    return bool(settings.openai_api_key.strip())


def llm_model(settings: Settings) -> str:
    return settings.llm_model.strip() or DEFAULT_MODEL


def _client(settings: Settings) -> httpx.AsyncClient:
    """A client that follows the machine's proxy settings when one is needed.

    api.openai.com is unreachable without a proxy on some networks, so the
    proxy is taken from LLM_PROXY first and then from the usual HTTPS_PROXY.
    """
    proxy = settings.llm_proxy.strip()
    timeout = httpx.Timeout(30.0, connect=20.0)
    if proxy:
        return httpx.AsyncClient(timeout=timeout, proxy=proxy)
    return httpx.AsyncClient(timeout=timeout, trust_env=True)


def _source_block(docs: list[RetrievedDocument]) -> str:
    blocks: list[str] = []
    for index, doc in enumerate(docs, start=1):
        heading = doc.document_name
        if doc.document_source:
            heading += f" — {doc.document_source}"
        if doc.publication_date:
            heading += f" ({doc.publication_date})"
        content = doc.content.strip()
        if len(content) > MAX_SOURCE_CHARS:
            content = content[:MAX_SOURCE_CHARS].rstrip() + "…"
        blocks.append(f"[{index}] {heading}\n{content}")
    return "\n\n".join(blocks)


async def generate_grounded_answer(
    question: str,
    docs: list[RetrievedDocument],
    settings: Settings,
) -> tuple[str, str]:
    """Return (answer, model) from the model, or raise ``LLMError``.

    Raising rather than returning an empty string keeps the caller in charge of
    the fallback, so an outage always degrades to the cited template answer.
    """
    if not llm_configured(settings):
        raise LLMError("OPENAI_API_KEY is not configured.")
    if not docs:
        raise LLMError("There are no retrieved sources to ground an answer in.")

    model = llm_model(settings)
    payload: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 400,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Sources:\n\n{_source_block(docs)}\n\n"
                    f"Question: {question.strip()}\n\n"
                    "Answer only from these sources and cite them."
                ),
            },
        ],
    }

    try:
        async with _client(settings) as client:
            response = await client.post(
                CHAT_COMPLETIONS_URL,
                json=payload,
                headers={"Authorization": f"Bearer {settings.openai_api_key.strip()}"},
            )
    except httpx.HTTPError as exc:
        raise LLMError(f"The language model could not be reached ({type(exc).__name__}).") from exc

    if response.status_code >= 400:
        reason = "the request was rejected"
        try:
            reason = response.json().get("error", {}).get("message") or reason
        except ValueError:
            pass
        raise LLMError(f"The language model returned HTTP {response.status_code}: {reason}")

    try:
        answer = (response.json()["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise LLMError("The language model returned an unusable answer.") from exc
    if not answer:
        raise LLMError("The language model returned an empty answer.")
    return answer, model
