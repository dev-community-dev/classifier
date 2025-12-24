# statement_candidates.py
from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

TARGETS = ["balance_sheet", "profit_and_loss", "cash_flow"]

TITLE_VARIANTS: Dict[str, List[str]] = {
    "balance_sheet": [
        "Consolidated Balance Sheet",
        "Consolidated Balance Sheets",
        "Standalone Balance Sheet",
        "Standalone Balance Sheets",
        "Balance Sheet",
        "Balance Sheets",
        "Statement of Financial Position",
        "Standalone Statement of Financial Position",
        "Consolidated Statement of Financial Position",
    ],
    "profit_and_loss": [
        "Consolidated Statement of Profit and Loss",
        "Consolidated Statement of Profit or Loss",
        "Consolidated Statements of Profit and Loss",
        "Consolidated Statement of Profit & Loss",
        "Standalone Statement of Profit and Loss",
        "Standalone Statement of Profit or Loss",
        "Standalone Statements of Profit and Loss",
        "Statement of Profit and Loss",
        "Statement of Profit or Loss",
        "Statement of Profit & Loss",
        "Income Statement",
        "Statement of Income",
        "Statements of Income",
        "Statements of Earnings",
        "Statements of Operations",
        "Statement of Operations",
        "Statement of Earnings",
    ],
    "cash_flow": [
        "Consolidated Statement of Cash Flows",
        "Consolidated Statements of Cash Flows",
        "Standalone Statement of Cash Flows",
        "Standalone Statements of Cash Flows",
        "Statement of Cash Flows",
        "Statements of Cash Flows",
        "Cash Flow Statement",
    ],
}

INTEGRAL_FOOTER_PHRASES = [
    "the accompanying notes are an integral part",
    "notes are an integral part of these",
    "the accompanying notes form an integral part",
    "the accompanying notes form an integral part of these",
]

AUDITOR_FOOTER_CUES = [
    "as per our report of even date",
    "for and on behalf of",
    "chartered accountants",
    "firm registration number",
    "membership no",
    "membership number",
    "udin",
    "place:",
    "date:",
]

CONTINUED_RE = re.compile(r"\bcontinued\b", re.IGNORECASE)
NOTE_HEADING_RE = re.compile(r"^\s*note\s+\d+\b", re.IGNORECASE)
DOT_LEADER_RE = re.compile(r"\.{4,}")
TOCISH_RE = re.compile(r"\bcontents\b|\btable of contents\b|\bindex\b", re.IGNORECASE)
NOTES_TO_FS_RE = re.compile(
    r"notes\s+to\s+(?:the\s+)?(?:consolidated|standalone|financial)\s+statements",
    re.IGNORECASE,
)

SIG_TERMS: Dict[str, List[str]] = {
    "balance_sheet": [
        "total assets",
        "total liabilities",
        "total equity",
        "total shareholders' equity",
        "total shareholders’ equity",
        "liabilities and equity",
        "current assets",
        "non-current assets",
        "non current assets",
        "current liabilities",
        "non-current liabilities",
        "non current liabilities",
        "property, plant and equipment",
        "property plant and equipment",
        "trade receivables",
        "cash and cash equivalents",
        "inventory",
        "borrowings",
        "share capital",
        "other equity",
    ],
    "profit_and_loss": [
        "revenue",
        "revenue from operations",
        "total income",
        "other income",
        "cost of materials consumed",
        "employee benefits expense",
        "finance costs",
        "depreciation and amortisation",
        "depreciation and amortization",
        "profit before tax",
        "profit for the year",
        "profit after tax",
        "net profit",
        "earnings per share",
        "basic",
        "diluted",
        "tax expense",
        "exceptional items",
    ],
    "cash_flow": [
        "cash flows from operating activities",
        "cash flow from operating activities",
        "cash flows from investing activities",
        "cash flows from financing activities",
        "net cash from operating activities",
        "net cash used in investing activities",
        "net cash from financing activities",
        "net increase in cash",
        "cash and cash equivalents at end",
        "cash and cash equivalents at the end",
        "effect of exchange rate changes on cash and cash equivalents",
    ],
}

HEADER_PATTERNS: Dict[str, re.Pattern] = {
    "balance_sheet": re.compile(
        r"(?:^|\b)(?:consolidated|standalone|separate)?\s*(?:statement(?:s)?\s+of\s+)?"
        r"(?:balance\s+sheet|financial\s+position)\b",
        re.IGNORECASE,
    ),
    "profit_and_loss": re.compile(
        r"(?:^|\b)(?:consolidated|standalone|separate)?\s*(?:statement(?:s)?\s+of\s+)?"
        r"(?:profit\s+and\s+loss|profit\s+or\s+loss|income|operations|earnings)\b",
        re.IGNORECASE,
    ),
    "cash_flow": re.compile(
        r"(?:^|\b)(?:consolidated|standalone|separate)?\s*(?:statement(?:s)?\s+of\s+)?"
        r"(?:cash\s+flows?|cash\s+flow\s+statement)\b",
        re.IGNORECASE,
    ),
}


def _combined_text(page_obj: Any) -> str:
    if page_obj is None:
        return ""
    if isinstance(page_obj, str):
        return page_obj
    if isinstance(page_obj, dict):
        a = page_obj.get("extracted_text") or page_obj.get("text") or ""
        b = page_obj.get("ocr_text") or ""
        return (a + "\n" + b).strip()
    a = getattr(page_obj, "extracted_text", "") or ""
    b = getattr(page_obj, "ocr_text", "") or ""
    return (a + "\n" + b).strip()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def _scope_from_text(s: str) -> str:
    t = _norm(s)
    if "consolidated" in t:
        return "consolidated"
    if "standalone" in t or "separate" in t:
        return "standalone"
    return "unknown"


def _is_probable_title_line(line: str) -> bool:
    l = line.strip()
    if not l:
        return False
    if len(l) > 160:
        return False
    bad = ["recognised in", "recognized in", "basis of", "refer to", "note", "notes"]
    low = _norm(l)
    if any(b in low for b in bad):
        return False
    return True


def _title_scan_lines(text: str) -> List[str]:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    head = lines[:45]
    tail = lines[-30:] if len(lines) > 45 else []
    return head + tail


def _multi_line_header_candidates(lines: List[str], max_join: int = 3) -> List[str]:
    """
    Build joined strings like:
      lines[i]
      lines[i] + " " + lines[i+1]
      lines[i] + " " + lines[i+1] + " " + lines[i+2]
    This fixes reports where "Standalone" is on its own line and "Balance Sheet" on next line.
    """
    out: List[str] = []
    n = len(lines)
    for i in range(n):
        if not _is_probable_title_line(lines[i]):
            continue
        acc = lines[i]
        out.append(acc)
        for k in range(1, max_join):
            if i + k >= n:
                break
            if not _is_probable_title_line(lines[i + k]):
                break
            acc = acc + " " + lines[i + k]
            out.append(acc)
    return out


def detect_title_match(text: str, stmt: str) -> Tuple[bool, Optional[str], str]:
    lines = _title_scan_lines(text)
    candidates = _multi_line_header_candidates(lines, max_join=3)

    pat = HEADER_PATTERNS.get(stmt)
    if pat:
        for s in candidates:
            if pat.search(s):
                return True, None, _scope_from_text(s)

    # fuzzy against variants (also multi-line)
    for variant in TITLE_VARIANTS.get(stmt, []):
        t = _norm(variant)
        for s in candidates:
            sn = _norm(s)
            if not sn:
                continue
            if t in sn:
                return True, variant, _scope_from_text(sn)
            # fuzzy only if similar length
            if abs(len(sn) - len(t)) <= 60 and difflib.SequenceMatcher(None, sn, t).ratio() >= 0.90:
                return True, variant, _scope_from_text(sn)

    return False, None, "unknown"


def detect_title(text: str, stmt: str) -> bool:
    ok, _, _ = detect_title_match(text, stmt)
    return ok


def _page_stats(text: str) -> Dict[str, float]:
    t = text or ""
    low = t.lower()

    years = len(re.findall(r"\b20\d{2}\b", t))
    currency = len(re.findall(r"[$₹€£]|inr|usd|eur|gbp|rs\.|₹", low))
    paren_neg = len(re.findall(r"\(\s*\d", t))

    integral = 0.0
    for ph in INTEGRAL_FOOTER_PHRASES:
        if ph in low:
            integral = 1.0
            break

    auditor = 0.0
    for ph in AUDITOR_FOOTER_CUES:
        if ph in low:
            auditor = 1.0
            break

    tokens = re.findall(r"[A-Za-z]+|\d+(?:,\d{3})*(?:\.\d+)?", t)
    if not tokens:
        return {
            "num_ratio": 0.0,
            "year_count": float(years),
            "currency": float(currency),
            "paren": float(paren_neg),
            "integral": integral,
            "auditor": auditor,
        }

    nums = sum(1 for tok in tokens if re.fullmatch(r"\d+(?:,\d{3})*(?:\.\d+)?", tok))
    alphas = sum(1 for tok in tokens if re.fullmatch(r"[A-Za-z]+", tok))
    num_ratio = nums / max(1.0, nums + alphas)

    return {
        "num_ratio": float(num_ratio),
        "year_count": float(years),
        "currency": float(currency),
        "paren": float(paren_neg),
        "integral": integral,
        "auditor": auditor,
    }


def _is_indexish_or_notes(text: str) -> bool:
    t = text or ""
    low = _norm(t[:2200])

    if DOT_LEADER_RE.search(t) and len(re.findall(r"\b\d{1,4}\b", t)) >= 18:
        return True
    if TOCISH_RE.search(low) and len(re.findall(r"\b\d{1,4}\b", t)) >= 18:
        return True
    if NOTES_TO_FS_RE.search(t[:900]):
        return True
    if NOTE_HEADING_RE.search(t[:220]):
        return True
    return False


def score_statement_page(text: str, stmt: str) -> Tuple[float, Dict[str, Any]]:
    t = text or ""
    low = t.lower()
    st = _page_stats(t)

    score = 0.0
    why: Dict[str, Any] = {
        "title": False,
        "scope": "unknown",
        "sig_hits": [],
        "integral": False,
        "auditor": False,
        "penalties": [],
        "stats": st,
    }

    ok, variant, scope = detect_title_match(t[:2200], stmt)
    if ok:
        score += 70.0
        why["title"] = True
        why["scope"] = scope
        why["variant"] = variant
    else:
        score -= 8.0
        why["penalties"].append("no_title(-8)")

    hits = 0
    for term in SIG_TERMS.get(stmt, []):
        if term in low:
            hits += 1
            why["sig_hits"].append(term)
    score += min(hits, 14) * 5.0

    score += st["num_ratio"] * 34.0
    score += min(st["year_count"], 10.0) * 1.2
    score += min(st["currency"], 10.0) * 1.3
    score += min(st["paren"], 10.0) * 0.6

    if st["integral"] > 0:
        score += 14.0
        why["integral"] = True
    if st["auditor"] > 0:
        score += 16.0
        why["auditor"] = True

    if _is_indexish_or_notes(t):
        score -= 90.0
        why["penalties"].append("indexish_or_notes(-90)")

    if why["title"] and st["num_ratio"] < 0.08 and st["year_count"] < 1:
        score -= 36.0
        why["penalties"].append("title_without_table(-36)")

    return score, why


def _signal_continuation(text: str, stmt: str) -> float:
    t = text or ""
    if not t:
        return 0.0
    if _is_indexish_or_notes(t):
        return 0.0

    low = t.lower()
    st = _page_stats(t)

    hits = 0
    for term in SIG_TERMS.get(stmt, []):
        if term in low:
            hits += 1

    score = 0.0
    score += min(hits, 12) * 4.0
    score += st["num_ratio"] * 30.0
    score += min(st["year_count"], 10.0) * 1.0
    score += min(st["currency"], 10.0) * 1.0

    if CONTINUED_RE.search(t[:280]):
        score += 10.0
    if st["integral"] > 0:
        score += 6.0
    if st["num_ratio"] < 0.10:
        score -= 10.0

    return score


def _any_other_statement_title(text: str, stmt: str) -> bool:
    for other in TARGETS:
        if other == stmt:
            continue
        if detect_title((text or "")[:2200], other):
            return True
    return False


def expand_block(all_texts: Sequence[str], stmt: str, start: int, max_forward: int = 10) -> int:
    end = start
    n = len(all_texts)

    for j in range(start + 1, min(n, start + 1 + max_forward)):
        txt = all_texts[j] or ""

        if _any_other_statement_title(txt, stmt) and not detect_title(txt[:2200], stmt):
            break

        sig = _signal_continuation(txt, stmt)

        if sig >= 16.0:
            end = j
            continue
        if CONTINUED_RE.search(txt[:280]) and sig >= 10.0:
            end = j
            continue

        break

    return end


def _overlap(a: Tuple[int, int], b: Tuple[int, int]) -> bool:
    return not (a[1] < b[0] or b[1] < a[0])


def dedup_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    blocks = sorted(blocks, key=lambda x: (int(x.get("start", 10**9)), -(float(x.get("score") or 0.0))))
    kept: List[Dict[str, Any]] = []
    for b in blocks:
        r = (int(b["start"]), int(b["end"]))
        merged = False
        for k in kept:
            kr = (int(k["start"]), int(k["end"]))
            if _overlap(r, kr):
                if float(b.get("score") or 0.0) > float(k.get("score") or 0.0):
                    k.update(b)
                merged = True
                break
        if not merged:
            kept.append(b)
    return kept


def _cluster_indices(idxs: List[int], gap: int = 2) -> List[List[int]]:
    if not idxs:
        return []
    idxs = sorted(idxs)
    clusters: List[List[int]] = [[idxs[0]]]
    for x in idxs[1:]:
        if x <= clusters[-1][-1] + gap:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    return clusters


def _scope_for_block(all_texts: Sequence[str], start: int, end: int) -> str:
    # try title scan on any page in block
    for i in range(start, end + 1):
        s = all_texts[i] or ""
        sc = _scope_from_text(s[:2500])
        if sc in ("standalone", "consolidated"):
            return sc
    return "unknown"


def build_blocks_from_titles(all_texts: Sequence[str], continuation_max_forward: int = 10) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in TARGETS}

    for stmt in TARGETS:
        title_hits: List[Tuple[int, float, str, Optional[str]]] = []

        for i, txt in enumerate(all_texts):
            if _is_indexish_or_notes(txt or ""):
                continue
            ok, variant, scope = detect_title_match((txt or "")[:2500], stmt)
            if not ok:
                continue
            sc, why = score_statement_page(txt or "", stmt)
            if why["stats"]["num_ratio"] < 0.10:
                continue
            if sc < 35.0:
                continue
            title_hits.append((i, float(sc), scope, variant))

        if not title_hits:
            continue

        title_hits.sort(key=lambda x: x[0])

        clusters: List[List[Tuple[int, float, str, Optional[str]]]] = []
        for hit in title_hits:
            if not clusters:
                clusters.append([hit])
                continue
            last = clusters[-1][-1]
            if hit[2] == last[2] and hit[0] <= last[0] + 3:
                clusters[-1].append(hit)
            else:
                clusters.append([hit])

        blocks: List[Dict[str, Any]] = []
        for cl in clusters:
            start = min(h[0] for h in cl)
            best = max(cl, key=lambda x: x[1])
            best_score = best[1]
            scope = best[2]
            title = best[3]
            end = expand_block(all_texts, stmt, start, max_forward=continuation_max_forward)
            blocks.append({"start": int(start), "end": int(end), "scope": scope, "title": title, "score": float(best_score)})

        out[stmt] = dedup_blocks(blocks)

    return out


def build_blocks_from_scores(
    all_texts: Sequence[str],
    continuation_max_forward: int = 10,
    per_page_threshold: float = 85.0,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    NEW: If titles are missing, still create blocks from high-score clusters.
    This is what restores Britannia standalone 90-92.
    """
    out: Dict[str, List[Dict[str, Any]]] = {k: [] for k in TARGETS}

    for stmt in TARGETS:
        good_pages: List[Tuple[int, float]] = []
        for i, txt in enumerate(all_texts):
            if _is_indexish_or_notes(txt or ""):
                continue
            sc, why = score_statement_page(txt or "", stmt)
            # require table-ish
            if why["stats"]["num_ratio"] < 0.12:
                continue
            if sc >= per_page_threshold:
                good_pages.append((i, float(sc)))

        if not good_pages:
            continue

        idxs = [i for (i, _sc) in good_pages]
        clusters = _cluster_indices(idxs, gap=2)

        blocks: List[Dict[str, Any]] = []
        score_map = {i: sc for (i, sc) in good_pages}

        for cl in clusters:
            start = min(cl)
            end0 = max(cl)
            # expand forward a bit to catch continuation
            end = expand_block(all_texts, stmt, start, max_forward=continuation_max_forward)
            end = max(end, end0)

            block_score = max(score_map.get(i, 0.0) for i in cl)
            scope = _scope_for_block(all_texts, start, min(end, start + 2))
            blocks.append({"start": int(start), "end": int(end), "scope": scope, "title": None, "score": float(block_score)})

        out[stmt] = dedup_blocks(blocks)

    return out


def build_candidate_lists(
    pages: Sequence[Any],
    page_count: int,
    topk_per_statement: int = 6,
    continuation_max_forward: int = 10,
    debug: bool = True,
) -> Tuple[Dict[str, List[Tuple[int, float]]], Dict[str, Any]]:
    all_texts = [_combined_text(p) for p in pages]

    debug_info: Dict[str, Any] = {
        "heuristic_blocks_0_based": {k: [] for k in TARGETS},
        "top_scoring": {k: [] for k in TARGETS},
    }

    # Blocks from titles + blocks from score clusters
    title_blocks = build_blocks_from_titles(all_texts, continuation_max_forward=continuation_max_forward)
    score_blocks = build_blocks_from_scores(all_texts, continuation_max_forward=continuation_max_forward, per_page_threshold=85.0)

    merged_blocks: Dict[str, List[Dict[str, Any]]] = {}
    for stmt in TARGETS:
        merged_blocks[stmt] = dedup_blocks((title_blocks.get(stmt) or []) + (score_blocks.get(stmt) or []))
    debug_info["heuristic_blocks_0_based"] = merged_blocks

    # per-page scoring list for debug + fallback
    candidates: Dict[str, List[Tuple[int, float]]] = {k: [] for k in TARGETS}
    for i, txt in enumerate(all_texts):
        if _is_indexish_or_notes(txt or ""):
            continue
        for stmt in TARGETS:
            sc, _why = score_statement_page(txt or "", stmt)
            if sc > 0:
                candidates[stmt].append((i, float(sc)))

    for stmt in TARGETS:
        candidates[stmt].sort(key=lambda x: x[1], reverse=True)
        debug_info["top_scoring"][stmt] = candidates[stmt][:15]
        candidates[stmt] = candidates[stmt][:topk_per_statement]

    return candidates, debug_info


def select_pages_for_llm(
    candidates: Dict[str, List[Tuple[int, float]]],
    debug_info: Dict[str, Any],
    page_count: int,
    max_images: int,
    max_blocks_per_statement: int = 2,
    neighbor_pad: int = 0,
) -> List[int]:
    """
    Key fix: pick TWO distinct clusters if available (standalone + consolidated or far apart).
    For Britannia, this restores 90-92 and 133-135 instead of only 133-135.
    """
    picked: List[int] = []
    seen = set()

    def add(p: int):
        if 0 <= p < page_count and p not in seen and len(picked) < max_images:
            seen.add(p)
            picked.append(p)

    blocks_by_stmt = debug_info.get("heuristic_blocks_0_based") or {}

    def choose_blocks(bl: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not bl:
            return []
        bl_sorted = sorted(bl, key=lambda b: float(b.get("score") or 0.0), reverse=True)
        chosen: List[Dict[str, Any]] = []
        seen_scope = set()

        # pick best
        chosen.append(bl_sorted[0])
        seen_scope.add(bl_sorted[0].get("scope") or "unknown")

        # pick second: prefer different scope; otherwise far apart
        best0 = bl_sorted[0]
        s0 = int(best0["start"])

        best_candidate = None
        best_candidate_score = -1e9

        for b in bl_sorted[1:]:
            s = int(b["start"])
            scope = b.get("scope") or "unknown"
            dist = abs(s - s0)

            # prefer different scope if known
            if (scope in ("standalone", "consolidated")) and (scope not in seen_scope):
                score = float(b.get("score") or 0.0) + dist * 0.8
            else:
                # if scope unknown, still allow if far enough
                score = float(b.get("score") or 0.0) + dist * 0.6

            # require actual separation to represent different section
            if dist < 8:
                continue

            if score > best_candidate_score:
                best_candidate = b
                best_candidate_score = score

        if best_candidate and len(chosen) < max_blocks_per_statement:
            chosen.append(best_candidate)

        return chosen[:max_blocks_per_statement]

    if isinstance(blocks_by_stmt, dict) and any(blocks_by_stmt.get(k) for k in TARGETS):
        for stmt in ["balance_sheet", "profit_and_loss", "cash_flow"]:
            bl = blocks_by_stmt.get(stmt) or []
            if not isinstance(bl, list) or not bl:
                continue

            chosen = choose_blocks(bl)

            for b in chosen:
                s, e = int(b["start"]), int(b["end"])
                for p in range(s, e + 1):
                    add(p)
                for pad in range(1, neighbor_pad + 1):
                    add(s - pad)
                    add(e + pad)

        return sorted(picked)

    # fallback: top candidates tight
    for stmt in ["balance_sheet", "profit_and_loss", "cash_flow"]:
        for (p, _sc) in candidates.get(stmt, [])[:2]:
            add(p)
            add(p - 1)
            add(p + 1)
    return sorted(picked)
