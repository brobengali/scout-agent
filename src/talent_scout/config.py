"""Configuration, model factory, and threshold constants for Talent Market Scout."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()


# Confidence tag thresholds (number of supporting postings).
# Justified in README & write-up:
# - High (>= 15 postings): statistically meaningful sample size for directional pay & skill frequency.
# - Medium (5–14 postings): useful signal, but sensitive to outliers or single-employer skew.
# - Low (< 5 postings): thin evidence; treat as directional only.
CONFIDENCE_HIGH_MIN = 15
CONFIDENCE_MEDIUM_MIN = 5

# Search & batching defaults
DEFAULT_MIN_POSTINGS = int(os.getenv("MIN_POSTINGS_THRESHOLD", "15"))
DEFAULT_MAX_RETRIES = int(os.getenv("MAX_SEARCH_RETRIES", "2"))
DEFAULT_BATCH_SIZE = int(os.getenv("ANALYSIS_BATCH_SIZE", "60"))
DEFAULT_CURRENCY = os.getenv("DEFAULT_CURRENCY", "USD")

# Primary & fallback Gemini models
PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite")

# Static FX rates to USD for normalizing multi-currency postings into a single target currency.
# Using a deterministic table avoids LLM arithmetic drift and keeps compensation math auditable.
FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "INR": 0.0118,
    "CAD": 0.72,
    "AUD": 0.65,
    "SGD": 0.74,
}


def confidence_for_count(count: int) -> str:
    """Map an evidence posting count to High / Medium / Low confidence."""
    if count >= CONFIDENCE_HIGH_MIN:
        return "High"
    if count >= CONFIDENCE_MEDIUM_MIN:
        return "Medium"
    return "Low"


def convert_currency(amount: float, from_currency: str, to_currency: str) -> float:
    """Convert an amount between supported currencies via USD pivot."""
    src = (from_currency or "USD").upper()
    dst = (to_currency or "USD").upper()
    if src == dst:
        return amount
    src_rate = FX_TO_USD.get(src, 1.0)
    dst_rate = FX_TO_USD.get(dst, 1.0)
    usd_amount = amount * src_rate
    return round(usd_amount / dst_rate, 2)


@lru_cache(maxsize=4)
def get_llm(model_name: str | None = None, temperature: float = 0.1) -> ChatGoogleGenerativeAI:
    """Return a configured Gemini chat model instance."""
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY is not set. Copy .env.example to .env and add your Gemini API key."
        )
    return ChatGoogleGenerativeAI(
        model=model_name or PRIMARY_MODEL,
        google_api_key=api_key,
        temperature=temperature,
        timeout=15.0,
        max_retries=1,
    )


def invoke_structured_with_fallback(
    schema: type[Any],
    messages: list[Any],
    llm: Any | None = None,
    fallback_llm: Any | None = None,
) -> Any:
    """Invoke an LLM with structured Pydantic output, retrying with a fallback model on failure."""
    primary = llm or get_llm(PRIMARY_MODEL)
    try:
        return primary.with_structured_output(schema).invoke(messages)
    except Exception as primary_err:
        fb = fallback_llm or get_llm(FALLBACK_MODEL)
        try:
            return fb.with_structured_output(schema).invoke(messages)
        except Exception as fallback_err:
            raise RuntimeError(
                f"Structured output failed on primary ({primary_err}) and fallback ({fallback_err})"
            ) from fallback_err
