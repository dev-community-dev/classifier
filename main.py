from __future__ import annotations

import argparse
import json
import time

from config import load_settings, DEFAULT_FREE_VISION_MODELS
from pdf_io import extract_texts_from_pdf, render_pages_to_png_bytes
from statement_candidates import build_candidate_lists, select_pages_for_llm, TARGETS
from openrouter_client import (
    choose_free_vision_model,
    choose_any_free_text_model,
    chat_completion,
    make_user_message_with_images,
    robust_json_loads,
    repair_to_json,
)

PROMPT_TEMPLATE = """
You are given:
1) OCR/extracted text for selected PDF pages from a company's annual report
2) Images of those pages

Task:
Return page ranges for the 3 PRIMARY financial statement TABLES ONLY:
- Balance Sheet / Statement of Financial Position
- Profit & Loss / Income Statement / Statement of Profit and Loss
- Cash Flow Statement

VERY IMPORTANT:
- Many reports include BOTH Standalone and Consolidated statements.
- If both exist, return BOTH ranges (2 items in list).
- If a statement spans multiple pages, return full multi-page range.

Output JSON ONLY (no markdown), schema:
{{
  "balance_sheet": [{{"scope":"consolidated|standalone|unknown","start_page":int|null,"end_page":int|null,"confidence":float,"title":str|null}}],
  "profit_and_loss": [{{"scope":"consolidated|standalone|unknown","start_page":int|null,"end_page":int|null,"confidence":float,"title":str|null}}],
  "cash_flow": [{{"scope":"consolidated|standalone|unknown","start_page":int|null,"end_page":int|null,"confidence":float,"title":str|null}}],
  "notes": ["optional strings"]
}}

Pages provided (snippets):
{page_snippets}

Remember:
- Titles may appear split across lines (e.g., "Standalone" then "Balance Sheet")
- Continuation pages may not repeat title
"""

SCHEMA_HINT = """{{
  "balance_sheet": [{{"scope":"consolidated|standalone|unknown","start_page":"int|null","end_page":"int|null","confidence":"number","title":"string|null"}}],
  "profit_and_loss": [{{"scope":"consolidated|standalone|unknown","start_page":"int|null","end_page":"int|null","confidence":"number","title":"string|null"}}],
  "cash_flow": [{{"scope":"consolidated|standalone|unknown","start_page":"int|null","end_page":"int|null","confidence":"number","title":"string|null"}}],
  "notes": ["string"]
}}"""

def log(msg: str):
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)

def build_page_snippets(page_texts, selected_pages):
    chunks = []
    for p in selected_pages:
        pt = page_texts[p]
        txt = (pt.extracted_text or "") + "\n" + (pt.ocr_text or "")
        txt = " ".join(txt.strip().split())
        if len(txt) > 950:
            txt = txt[:950] + "..."
        chunks.append(f"- Page {p+1}: {txt}")
    return "\n".join(chunks)

def _clamp_int(v, lo, hi):
    if v is None:
        return None
    if not isinstance(v, int):
        return None
    if v < lo or v > hi:
        return None
    return v

def validate_result(result: dict, page_count: int) -> dict:
    for k in TARGETS:
        if k not in result or not isinstance(result[k], list):
            result[k] = []

        cleaned = []
        for item in result[k]:
            if not isinstance(item, dict):
                continue
            scope = item.get("scope", "unknown")
            if scope not in ("consolidated", "standalone", "unknown"):
                scope = "unknown"

            sp = _clamp_int(item.get("start_page"), 1, page_count)
            ep = _clamp_int(item.get("end_page"), 1, page_count)
            if sp is not None and ep is not None and ep < sp:
                sp, ep = None, None

            conf = item.get("confidence", 0.0)
            if not isinstance(conf, (int, float)):
                conf = 0.0

            title = item.get("title", None)
            if title is not None and not isinstance(title, str):
                title = None

            cleaned.append({"scope": scope, "start_page": sp, "end_page": ep, "confidence": float(conf), "title": title})

        # dedup
        uniq, seen = [], set()
        for it in cleaned:
            key = (it["scope"], it["start_page"], it["end_page"])
            if key in seen:
                continue
            seen.add(key)
            uniq.append(it)

        # sort scope + start
        def _rank(x):
            s = x["scope"]
            r = 0 if s == "consolidated" else (1 if s == "standalone" else 2)
            sp = x["start_page"] if x["start_page"] is not None else 10**9
            return (r, sp)

        result[k] = sorted(uniq, key=_rank)

    if "notes" not in result or not isinstance(result["notes"], list):
        result["notes"] = []
    return result

def analyze_pdf(pdf_path: str, output_path: str = "ranges.json") -> dict:
    st = load_settings()

    t0 = time.time()
    log(f"[1/7] Extracting text/OCR from: {pdf_path}")
    page_texts, page_count = extract_texts_from_pdf(
        pdf_path=pdf_path,
        dpi=st.dpi,
        ocr_lang=st.ocr_lang,
        min_text_chars_for_digital=st.min_text_chars_for_digital,
    )
    log(f"      -> pages: {page_count} (t={time.time()-t0:.1f}s)")

    log("[2/7] Building candidates + heuristic blocks...")
    candidates, cand_debug = build_candidate_lists(
        pages=page_texts,
        page_count=page_count,
        topk_per_statement=st.topk_per_statement,
        continuation_max_forward=st.continuation_max_forward,
        debug=True,
    )

    for stmt in TARGETS:
        tops = cand_debug.get("top_scoring", {}).get(stmt, [])[:5]
        if tops:
            log(f"      top_scoring[{stmt}] = {[(p+1, round(sc,1)) for (p,sc) in tops]}")

    log("[3/7] Selecting pages for LLM...")
    selected_pages = select_pages_for_llm(
        candidates=candidates,
        debug_info=cand_debug,
        page_count=page_count,
        max_images=st.max_images,
        max_blocks_per_statement=st.max_blocks_per_statement,
        neighbor_pad=st.neighbor_pad,
    )
    log(f"      -> selected {len(selected_pages)} pages: {[p+1 for p in selected_pages]}")

    log(f"[4/7] Rendering {len(selected_pages)} pages to images (dpi={st.dpi})...")
    images = render_pages_to_png_bytes(pdf_path, selected_pages, dpi=st.dpi)
    log("      -> image rendering done")

    model = st.openrouter_model
    if not model:
        model = choose_free_vision_model(st.openrouter_api_key, preferred=DEFAULT_FREE_VISION_MODELS)
        log(f"[5/7] Auto-selected free vision model: {model}")
    else:
        log(f"[5/7] Using model: {model}")

    snippets = build_page_snippets(page_texts, selected_pages)
    prompt = PROMPT_TEMPLATE.format(page_snippets=snippets)

    log("[6/7] Calling OpenRouter...")
    res = chat_completion(
        api_key=st.openrouter_api_key,
        model=model,
        messages=[make_user_message_with_images(prompt, images)],
        max_tokens=2000,
        temperature=0.0,
        require_json=True,
    )

    raw_text = (res.content or "").strip()
    log("[7/7] Parsing model output...")
    log("DEBUG: raw model output (first 1200 chars):")
    print(raw_text[:1200], flush=True)

    try:
        result = robust_json_loads(raw_text)
    except Exception:
        repair_model = choose_any_free_text_model(st.openrouter_api_key, preferred=[model])
        result = repair_to_json(
            api_key=st.openrouter_api_key,
            model=repair_model,
            bad_output=raw_text if raw_text else json.dumps(res.raw),
            schema_hint=SCHEMA_HINT,
        )

    result = validate_result(result, page_count=page_count)
    result["debug"] = {
        "model_used": model,
        "selected_pages": [p + 1 for p in selected_pages],
        "heuristic_blocks_0_based": cand_debug.get("heuristic_blocks_0_based"),
        "top_scoring": cand_debug.get("top_scoring"),
    }

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        log(f"Saved output: {output_path}")

    return result

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", default="ranges.json")
    args = ap.parse_args()

    out = analyze_pdf(args.pdf, output_path=args.out)
    print(json.dumps(out, indent=2), flush=True)

if __name__ == "__main__":
    main()
