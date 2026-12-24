"""LLM-powered curation, scoring, summarization, and language adaptation."""

import json
import logging
import os
import re
import time
from datetime import date
from typing import Any

import httpx
from google import genai
from google.genai import types
from pydantic import BaseModel

from src.config_loader import ThemeConfig
from src.models import CollectionReport, CuratedBlock, CuratedItem, NewsletterEdition, RawItem

logger = logging.getLogger(__name__)


class CuratedBlockPayload(BaseModel):
    """Structured block payload returned by the LLM."""

    block_id: str
    items: list[CuratedItem]


class CuratedPayload(BaseModel):
    """Structured edition payload returned by the LLM."""

    intro_note: str
    blocks: list[CuratedBlockPayload]


def _build_prompt(
    theme: ThemeConfig,
    items_by_block: dict[str, list[RawItem]],
    language_mode: str,
    max_items_per_block: int,
) -> str:
    lang_instruction = (
        "Write all titles, summaries, and 'why_it_matters' in Brazilian Portuguese (PT-BR). "
        "Keep established English technical terms untouched (e.g., Model Serving, KV Cache, "
        "Cold Start, TTFT, TPOT, Batch Inference, FP8, Quantization)."
        if language_mode == "pt-br"
        else "Keep all titles, summaries, and 'why_it_matters' in the original English language of the sources."
    )

    blocks_spec = []
    for block in theme.blocks:
        candidates = items_by_block.get(block.id, [])
        blocks_spec.append(
            {
                "block_id": block.id,
                "block_title": block.title,
                "featured": block.featured,
                "max_items": max_items_per_block,
                "candidates": [
                    {
                        "title": item.title,
                        "url": item.url,
                        "source_name": item.source_name,
                        "summary_raw": item.summary_raw[:700],
                    }
                    for item in candidates[:60]
                ],
            }
        )

    return f"""{theme.persona_prompt}

Language rule:
{lang_instruction}

Editorial rules:
- Each block has candidate items. Select genuinely relevant technical updates (up to max_items per block).
- For the `benchmark` block (Silicon Valley inference companies & AI labs), aim to include at least 2 to 5 items whenever candidates exist—even if they are product announcements, partnerships, or company news rather than deep benchmarks.
- Never move an item to a different block_id than the one it came from.
- Never invent URLs or facts not present in the candidate data.
- For each selected item, write:
  - "summary": 2-3 concise sentences explaining what changed or launched.
  - "why_it_matters": 1 punchy sentence explaining the practical engineering impact.
  - "tags": 1-3 short tags (e.g., ["AWS SageMaker", "Latency"], ["vLLM", "FP8"]).
  - "relevance_score": integer 1-10.
- Also write "intro_note": a 2-sentence executive summary of this week's edition.

Return ONLY valid JSON matching this exact schema:
{{
  "intro_note": "string",
  "blocks": [
    {{
      "block_id": "<block_id>",
      "items": [
        {{
          "title": "string",
          "url": "string",
          "source_name": "string",
          "summary": "string",
          "why_it_matters": "string",
          "tags": ["string"],
          "relevance_score": 8
        }}
      ]
    }}
  ]
}}

Input blocks and candidates:
{json.dumps(blocks_spec, ensure_ascii=False, indent=2)}
"""


def _extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Parse JSON from an LLM response, stripping optional markdown fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    return json.loads(cleaned)


def _call_gemini(prompt: str, model: str, api_key: str) -> tuple[str, dict[str, int]]:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=CuratedPayload,
            temperature=0.2,
        ),
    )
    meta = getattr(response, "usage_metadata", None)
    usage = {
        "input_tokens": int(getattr(meta, "prompt_token_count", 0) or 0),
        "output_tokens": int(getattr(meta, "candidates_token_count", 0) or 0),
        "total_tokens": int(getattr(meta, "total_token_count", 0) or 0),
    }
    return response.text or "{}", usage


def _call_openai(prompt: str, model: str, api_key: str) -> tuple[str, dict[str, int]]:
    resp = httpx.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=90,
    )
    resp.raise_for_status()
    data = resp.json()
    raw_usage = data.get("usage", {})
    usage = {
        "input_tokens": int(raw_usage.get("prompt_tokens", 0)),
        "output_tokens": int(raw_usage.get("completion_tokens", 0)),
        "total_tokens": int(raw_usage.get("total_tokens", 0)),
    }
    return data["choices"][0]["message"]["content"], usage


def _call_anthropic(prompt: str, model: str, api_key: str) -> tuple[str, dict[str, int]]:
    resp = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        json={
            "model": model,
            "max_tokens": 4096,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=90,
    )
    resp.raise_for_status()
    data = resp.json()
    raw_usage = data.get("usage", {})
    in_tok = int(raw_usage.get("input_tokens", 0))
    out_tok = int(raw_usage.get("output_tokens", 0))
    usage = {
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "total_tokens": in_tok + out_tok,
    }
    return data["content"][0]["text"], usage


def _call_llm(
    prompt: str, provider: str, model: str, api_key: str
) -> tuple[dict[str, Any], dict[str, int]]:
    provider_norm = provider.lower().strip()
    fallback_models = [model]
    if provider_norm == "gemini":
        for candidate in ("gemini-3.5-flash", "gemini-3.8-flash"):
            if candidate not in fallback_models:
                fallback_models.append(candidate)

    last_err: Exception | None = None
    for attempt in range(3):
        active_model = fallback_models[min(attempt, len(fallback_models) - 1)]
        try:
            if provider_norm == "gemini":
                raw, usage = _call_gemini(prompt, active_model, api_key)
            elif provider_norm == "openai":
                raw, usage = _call_openai(prompt, active_model, api_key)
            elif provider_norm == "anthropic":
                raw, usage = _call_anthropic(prompt, active_model, api_key)
            else:
                raise ValueError(f"Unsupported LLM_PROVIDER: {provider}")
            return _extract_json_payload(raw), usage
        except (json.JSONDecodeError, httpx.HTTPError, Exception) as exc:  # noqa: BLE001
            last_err = exc
            logger.warning(
                "LLM call failed with %s (attempt %d/3): %s",
                active_model,
                attempt + 1,
                exc,
            )
            if attempt < 2:
                time.sleep(5 * (attempt + 1))
    assert last_err is not None
    raise last_err


def curate_edition(
    theme: ThemeConfig,
    items: list[RawItem],
    language_mode: str = "original",
    max_items_per_block: int = 8,
    use_llm: bool = True,
    edition_date: str | None = None,
    report: CollectionReport | None = None,
) -> NewsletterEdition:
    """Group items by block and curate/summarize them using the configured LLM."""
    today_str = edition_date or date.today().isoformat()
    items_by_block: dict[str, list[RawItem]] = {b.id: [] for b in theme.blocks}
    for item in items:
        if item.block_id in items_by_block:
            items_by_block[item.block_id].append(item)

    api_key = os.getenv("LLM_API_KEY", "").strip()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip()
    model = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip()

    llm_data: dict[str, Any] | None = None
    if use_llm and api_key and items:
        prompt = _build_prompt(theme, items_by_block, language_mode, max_items_per_block)
        logger.info("Curating %d items using %s/%s", len(items), provider, model)
        llm_data, usage = _call_llm(prompt, provider, model, api_key)
        logger.info(
            "LLM tokens: input=%d | output=%d | total=%d",
            usage["input_tokens"],
            usage["output_tokens"],
            usage["total_tokens"],
        )
        if report is not None:
            report.input_tokens += usage["input_tokens"]
            report.output_tokens += usage["output_tokens"]
            report.total_tokens += usage["total_tokens"]
    elif use_llm and not api_key:
        logger.warning("LLM_API_KEY not set; falling back to non-LLM raw curation.")

    curated_blocks: list[CuratedBlock] = []
    if llm_data is not None:
        intro_note = llm_data.get("intro_note", "")
        raw_blocks = llm_data.get("blocks", [])
        if isinstance(raw_blocks, list):
            blocks_payload = {
                b["block_id"]: b.get("items", [])
                for b in raw_blocks
                if isinstance(b, dict) and "block_id" in b
            }
        else:
            blocks_payload = raw_blocks
        for block_cfg in theme.blocks:
            raw_selected = blocks_payload.get(block_cfg.id, [])[:max_items_per_block]
            curated_items = [CuratedItem(**entry) for entry in raw_selected]
            curated_items.sort(key=lambda x: x.relevance_score, reverse=True)
            curated_blocks.append(
                CuratedBlock(
                    id=block_cfg.id,
                    title=block_cfg.title,
                    description=block_cfg.description,
                    featured=block_cfg.featured,
                    empty_message=block_cfg.empty_message,
                    items=curated_items,
                )
            )
    else:
        intro_note = (
            f"Automated digest of {len(items)} collected items (raw mode without LLM)."
        )
        for block_cfg in theme.blocks:
            fallback_items = [
                CuratedItem(
                    title=raw.title,
                    url=raw.url,
                    source_name=raw.source_name,
                    why_it_matters="Collected directly from configured feed.",
                    summary=raw.summary_raw[:280] or raw.title,
                    tags=[raw.source_name],
                    relevance_score=5,
                )
                for raw in items_by_block.get(block_cfg.id, [])[:max_items_per_block]
            ]
            curated_blocks.append(
                CuratedBlock(
                    id=block_cfg.id,
                    title=block_cfg.title,
                    description=block_cfg.description,
                    featured=block_cfg.featured,
                    empty_message=block_cfg.empty_message,
                    items=fallback_items,
                )
            )

    return NewsletterEdition(
        theme_id=theme.theme_id,
        brand_tag=theme.brand_tag,
        title=theme.title,
        subtitle=theme.subtitle,
        disciplines=theme.disciplines,
        edition_date=today_str,
        language_mode=language_mode,
        intro_note=intro_note,
        blocks=curated_blocks,
    )
