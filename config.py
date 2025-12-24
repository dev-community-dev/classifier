from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv

DEFAULT_FREE_VISION_MODELS = [
    "google/gemma-3-27b-it:free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
    "google/gemma-3-12b-it:free",
    "qwen/qwen2.5-vl-7b-instruct:free",
]

@dataclass
class Settings:
    openrouter_api_key: str
    openrouter_model: str | None = None

    dpi: int = 200
    ocr_lang: str = "eng"
    min_text_chars_for_digital: int = 80

    max_images: int = 18

    topk_per_statement: int = 8
    continuation_max_forward: int = 12

    max_blocks_per_statement: int = 2
    neighbor_pad: int = 0  # keep tight

    _last_extract_seconds: float = 0.0


def load_settings(openrouter_api_key: str | None = None) -> Settings:
    load_dotenv()

    key = openrouter_api_key or os.environ.get("OPENROUTER_API_KEY") or ""
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is missing. Set env var or pass it into load_settings().")

    model = os.environ.get("OPENROUTER_MODEL") or None

    s = Settings(openrouter_api_key=key, openrouter_model=model)

    if os.environ.get("DPI"):
        s.dpi = int(os.environ["DPI"])
    if os.environ.get("MAX_IMAGES"):
        s.max_images = int(os.environ["MAX_IMAGES"])
    if os.environ.get("TOPK_PER_STATEMENT"):
        s.topk_per_statement = int(os.environ["TOPK_PER_STATEMENT"])
    if os.environ.get("CONT_MAX_FORWARD"):
        s.continuation_max_forward = int(os.environ["CONT_MAX_FORWARD"])
    if os.environ.get("MAX_BLOCKS_PER_STATEMENT"):
        s.max_blocks_per_statement = int(os.environ["MAX_BLOCKS_PER_STATEMENT"])
    if os.environ.get("NEIGHBOR_PAD"):
        s.neighbor_pad = int(os.environ["NEIGHBOR_PAD"])

    return s
