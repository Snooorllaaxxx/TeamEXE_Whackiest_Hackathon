import asyncio
import hashlib
import json
import logging
import os
import re
import time
import traceback
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware

try:
    from backend.analyzer import (
        DEFAULT_ELEVENLABS_VOICE_ID,
        answer_followup_chat,
        generate_voice_audio,
        get_gemini_status,
        synthesize_audit,
    )
    from backend.filter import (
        apply_metadata_spam_filter,
        evaluate_seller_safety,
        prefilter_community_evidence,
        score_and_finalize_evidence,
        select_and_rank_store_reviews,
    )
    from backend.retriever import (
        _ddgs_search_safe,
        detect_product_category,
        enrich_reddit_authors,
        extract_product_tokens,
        extract_search_query,
        fetch_cross_store_bundle,
        fetch_multi_forum_evidence,
        fetch_page_jsonld_backfill,
    )
    from backend.schemas import (
        AudioRequest,
        AuditRequest,
        AuditResponse,
        ChatRequest,
        ChatResponse,
    )
except ImportError:
    from analyzer import (
        DEFAULT_ELEVENLABS_VOICE_ID,
        answer_followup_chat,
        generate_voice_audio,
        get_gemini_status,
        synthesize_audit,
    )
    from filter import (
        apply_metadata_spam_filter,
        evaluate_seller_safety,
        prefilter_community_evidence,
        score_and_finalize_evidence,
        select_and_rank_store_reviews,
    )
    from retriever import (
        _ddgs_search_safe,
        detect_product_category,
        enrich_reddit_authors,
        extract_product_tokens,
        extract_search_query,
        fetch_cross_store_bundle,
        fetch_multi_forum_evidence,
        fetch_page_jsonld_backfill,
    )
    from schemas import (
        AudioRequest,
        AuditRequest,
        AuditResponse,
        ChatRequest,
        ChatResponse,
    )

logger = logging.getLogger(__name__)

app = FastAPI(title="GroundTruth API v2.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================================================================
# 24-Hour Canonical Product-ID Disk Cache (0 LLM calls on repeat visits)
# =========================================================================
_CACHE_FILE = Path(__file__).resolve().parent / ".audit_cache.json"
_CACHE_TTL_SECONDS = 86400.0
_CACHE_MAX_ENTRIES = 100
_CACHE_VERSION = "v8"

_AMAZON_ASIN_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})", re.IGNORECASE)
_FLIPKART_ITM_RE = re.compile(r"/p/(itm[a-z0-9]+)", re.IGNORECASE)

AUDIT_CACHE: dict[str, tuple[float, AuditResponse]] = {}
AUDIO_CACHE: dict[str, bytes] = {}


def _canonicalize_url(url: str) -> str:
    """Canonicalize product URLs by Amazon ASIN, Flipkart PID/ITM, or clean host+path."""
    raw = (url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = (parsed.netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        path = parsed.path or ""

        if "amazon." in host:
            m = _AMAZON_ASIN_RE.search(path)
            if m:
                return f"amazon:{m.group(1).lower()}"

        if "flipkart." in host:
            qs = parse_qs(parsed.query)
            pid = (qs.get("pid") or [""])[0].strip().lower()
            if pid:
                return f"flipkart:{pid}"
            m = _FLIPKART_ITM_RE.search(path)
            if m:
                return f"flipkart:{m.group(1).lower()}"

        clean_path = path.rstrip("/").lower()
        return f"{host}{clean_path}" if host else raw.rstrip("/").lower()
    except Exception:
        return raw.rstrip("/").lower()


def _make_cache_key(url: str) -> str:
    return f"{_CACHE_VERSION}|{_canonicalize_url(url)}"


def _load_disk_cache() -> None:
    if not _CACHE_FILE.exists():
        return
    now = time.time()
    try:
        raw = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return
        for key, entry in raw.items():
            if not isinstance(entry, dict) or not str(key).startswith(f"{_CACHE_VERSION}|"):
                continue
            ts = float(entry.get("ts") or 0.0)
            if (now - ts) > _CACHE_TTL_SECONDS:
                continue
            data = entry.get("audit")
            if isinstance(data, dict):
                try:
                    AUDIT_CACHE[key] = (ts, AuditResponse.model_validate(data))
                except Exception:
                    continue
    except Exception as exc:
        logger.warning("Could not load disk audit cache: %s", exc)


def _save_disk_cache() -> None:
    now = time.time()
    valid_items = [
        (k, ts, resp)
        for k, (ts, resp) in AUDIT_CACHE.items()
        if (now - ts) <= _CACHE_TTL_SECONDS
    ]
    valid_items.sort(key=lambda x: x[1], reverse=True)
    valid_items = valid_items[:_CACHE_MAX_ENTRIES]

    AUDIT_CACHE.clear()
    serializable: dict[str, dict[str, object]] = {}
    for k, ts, resp in valid_items:
        AUDIT_CACHE[k] = (ts, resp)
        serializable[k] = {"ts": ts, "audit": resp.model_dump()}

    try:
        _CACHE_FILE.write_text(
            json.dumps(serializable, ensure_ascii=False), encoding="utf-8"
        )
    except Exception as exc:
        logger.warning("Could not persist disk audit cache: %s", exc)


_load_disk_cache()


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "groundtruth-backend-v2.2",
        "cache_version": _CACHE_VERSION,
        "exa_configured": bool(os.getenv("EXA_API_KEY", "").strip()),
        **get_gemini_status(),
    }


@app.post("/audit", response_model=AuditResponse)
async def audit_product(req: AuditRequest) -> AuditResponse:
    resolved_category = detect_product_category(req.title, req.bullets, req.url)
    effective_req = req.model_copy(update={"product_category": resolved_category})

    cache_key = _make_cache_key(effective_req.url)
    cached_entry = AUDIT_CACHE.get(cache_key)
    if cached_entry and (time.time() - cached_entry[0]) <= _CACHE_TTL_SECONDS:
        return cached_entry[1].model_copy(update={"cached": True})

    clean_product_name, pre_core_tokens, pre_variant_tokens = extract_product_tokens(
        effective_req.title
    )

    # Step 1: Parallel retrieval — Reddit/Arctic Shift + Quora/Forums + Cross-Store + SSR JSON-LD backfill
    needs_page_backfill = bool(
        effective_req.url.startswith("http")
        and (
            effective_req.page_rating is None
            or effective_req.price_inr is None
            or not effective_req.page_reviews
            or not effective_req.return_policy
            or not effective_req.bullets
        )
    )

    async def _noop_backfill() -> dict[str, object]:
        return {}

    evidence_bundle, cross_store_bundle, page_backfill = await asyncio.gather(
        fetch_multi_forum_evidence(
            effective_req.title,
            effective_req.bullets,
            product_category=resolved_category,
        ),
        fetch_cross_store_bundle(
            clean_product_name,
            product_category=resolved_category,
            current_url=effective_req.url,
            core_tokens=pre_core_tokens,
            variant_tokens=pre_variant_tokens,
        ),
        fetch_page_jsonld_backfill(effective_req.url) if needs_page_backfill else _noop_backfill(),
    )
    raw_evidence, core_tokens, variant_tokens, alternative_hints = evidence_bundle
    trusted_store_prices, counterpart_reviews = cross_store_bundle

    # Merge any missing on-page metadata from SSR JSON-LD (for SPA sites like Flipkart)
    if isinstance(page_backfill, dict) and page_backfill:
        updates: dict[str, object] = {}
        if effective_req.page_rating is None and isinstance(page_backfill.get("rating"), (int, float)):
            updates["page_rating"] = float(page_backfill["rating"])
        if effective_req.page_review_count is None and isinstance(page_backfill.get("review_count"), int):
            updates["page_review_count"] = int(page_backfill["review_count"])
        if effective_req.price_inr is None and isinstance(page_backfill.get("price_inr"), (int, float)):
            updates["price_inr"] = float(page_backfill["price_inr"])
        if not effective_req.return_policy and page_backfill.get("return_policy"):
            updates["return_policy"] = str(page_backfill["return_policy"])
        if not effective_req.seller_name and page_backfill.get("seller_name"):
            updates["seller_name"] = str(page_backfill["seller_name"])
        if not effective_req.description and page_backfill.get("description"):
            updates["description"] = str(page_backfill["description"])
        if not effective_req.page_reviews and isinstance(page_backfill.get("reviews"), list):
            updates["page_reviews"] = list(page_backfill["reviews"])
        if not effective_req.bullets and page_backfill.get("description"):
            desc_s = str(page_backfill["description"])
            m_inc = re.search(
                r"(?:features\s+and\s+specifications\s+include|highlights?\s*[:\-])\s*([^.]+)",
                desc_s,
                re.IGNORECASE,
            )
            if m_inc:
                parts = [
                    p.strip()
                    for p in re.split(r",|\band\b", m_inc.group(1), flags=re.IGNORECASE)
                    if 6 <= len(p.strip()) <= 120
                ]
                if parts:
                    updates["bullets"] = parts[:8]
        if updates:
            effective_req = effective_req.model_copy(update=updates)

    # Step 2: Three-stage authenticity & spam funnel:
    #   (a) surface relevance & spam prefilter -> (b) Arctic Shift/Reddit author check
    #   -> (c) metadata spam filter (age, karma, posts, burst, upvotes, replies) -> (d) trust score
    prefiltered_candidates, scanned_count = prefilter_community_evidence(
        raw_evidence,
        core_tokens=core_tokens,
        variant_tokens=variant_tokens,
    )
    enriched_candidates, authors_checked = await enrich_reddit_authors(
        prefiltered_candidates, max_authors=10
    )
    surface_filtered, spam_removed, spam_reasons = apply_metadata_spam_filter(
        enriched_candidates
    )
    clean_evidence, telemetry, source_breakdown = score_and_finalize_evidence(
        surface_filtered,
        scanned=scanned_count,
        authors_checked=authors_checked,
        spam_removed=spam_removed,
        spam_reasons=spam_reasons,
    )

    # Step 3: Rank on-page + cross-store buyer reviews with sequential [S#] IDs
    selected_store_reviews = select_and_rank_store_reviews(
        effective_req.page_reviews,
        counterpart_reviews,
        current_url=effective_req.url,
        start_source_num=len(clean_evidence) + 1,
    )

    # Step 4: Seller reliability evaluation
    seller_safety = evaluate_seller_safety(
        effective_req.seller_name,
        effective_req.return_policy,
        seller_rating=effective_req.seller_rating,
        seller_badges=effective_req.seller_badges,
        current_url=effective_req.url,
    )

    # Step 5: Synthesize claim comparison, contextual features & similar products
    try:
        response = await synthesize_audit(
            req=effective_req,
            evidence=clean_evidence,
            telemetry=telemetry,
            seller_safety=seller_safety,
            source_breakdown=source_breakdown,
            trusted_store_prices=trusted_store_prices,
            store_reviews=selected_store_reviews,
            alternative_hints=alternative_hints,
        )
    except Exception as exc:
        logger.exception("Audit synthesis failed for %s", effective_req.url)
        raise HTTPException(
            status_code=502,
            detail=f"Audit synthesis failed: {exc}",
        ) from exc

    if not getattr(response, "_is_fallback", False):
        AUDIT_CACHE[cache_key] = (time.time(), response)
        _save_disk_cache()
    return response


# =========================================================================
# Grounded Follow-up Chat Endpoint
# =========================================================================
_CHAT_STOPWORDS = {
    "a", "an", "and", "are", "about", "any", "can", "could", "did", "do", "does",
    "for", "good", "has", "have", "hey", "hi", "how", "i", "in", "is", "it", "its",
    "just", "know", "like", "me", "my", "of", "on", "or", "please", "product",
    "really", "should", "tell", "that", "the", "there", "this", "to", "was", "what",
    "when", "where", "which", "who", "why", "will", "with", "would", "you",
}


def _distill_chat_keywords(user_query: str, provided: list[str]) -> list[str]:
    cleaned = [k.strip().lower() for k in (provided or []) if k and k.strip()]
    if cleaned:
        return list(dict.fromkeys(cleaned))[:6]
    tokens = re.findall(r"[a-z0-9][a-z0-9+-]*", (user_query or "").lower())
    keywords: list[str] = []
    for tok in tokens:
        if len(tok) < 2 or tok in _CHAT_STOPWORDS:
            continue
        if tok not in keywords:
            keywords.append(tok)
    return keywords[:6]


def _lookup_cached_audit_by_url(url: str) -> AuditResponse | None:
    canon = _canonicalize_url(url)
    if not canon:
        return None
    best_ts = -1.0
    matched: AuditResponse | None = None
    for key, (ts, value) in AUDIT_CACHE.items():
        parts = key.split("|")
        key_canon = parts[1] if len(parts) >= 2 and parts[0].startswith("v") else parts[0]
        if key_canon == canon and ts > best_ts:
            best_ts = ts
            matched = value
    return matched


def _keywords_covered_by_cache(
    keywords: list[str],
    cached_audit: AuditResponse | None,
) -> bool:
    if cached_audit is None:
        return False
    if not keywords:
        return True
    digest_parts = [
        cached_audit.verdict_headline,
        cached_audit.claims_summary,
        cached_audit.live_briefing,
        " ".join(f"{p.title} {p.detail}" for p in cached_audit.pros),
        " ".join(f"{c.title} {c.detail}" for c in cached_audit.cons),
        " ".join(f"{m.exact_page_text} {m.reality_note}" for m in cached_audit.claim_markers),
        " ".join(f"{a.product_name} {a.why_community_prefers_it}" for a in cached_audit.alternatives),
        " ".join(f"{s.title} {s.excerpt}" for s in cached_audit.verified_sources),
    ]
    digest_lower = " ".join(digest_parts).lower()
    return any(kw in digest_lower for kw in keywords)


async def _fetch_chat_escalation_snippets(
    product_title: str,
    keywords: list[str],
) -> list[str]:
    clean_product = extract_search_query(product_title) or product_title.strip()[:60]
    query = f"{clean_product} {' '.join(keywords[:3])}".strip()
    if not query:
        return []
    ddgs_rows = await _ddgs_search_safe(query, max_results=3)
    out: list[str] = []
    for row in ddgs_rows:
        snippet = re.sub(
            r"\s+",
            " ",
            f"{row.get('title', '')}: {row.get('body', '')}".strip(": "),
        )[:240]
        if snippet:
            out.append(snippet)
    return out


@app.post("/chat", response_model=ChatResponse)
async def followup_chat(req: ChatRequest) -> ChatResponse:
    if not (req.user_query or "").strip():
        return ChatResponse(
            reply="Ask any question about this product's pros, complaints, reliability, cross-store prices, or alternatives.",
            used_escalation=False,
        )

    cached_audit: AuditResponse | None = None
    used_escalation = False
    try:
        keywords = _distill_chat_keywords(req.user_query, req.distilled_keywords)
        resolved_chat_cat = detect_product_category(
            req.product_title, req.bullets, req.url
        )
        normalized_req = req.model_copy(
            update={
                "distilled_keywords": keywords,
                "product_category": resolved_chat_cat,
            }
        )
        cached_audit = _lookup_cached_audit_by_url(req.url)

        extra_snippets: list[str] = []
        if not _keywords_covered_by_cache(keywords, cached_audit):
            used_escalation = True
            try:
                extra_snippets = await asyncio.wait_for(
                    _fetch_chat_escalation_snippets(req.product_title, keywords),
                    timeout=4.0,
                )
            except Exception:
                extra_snippets = []

        reply, citations = await answer_followup_chat(
            normalized_req, cached_audit, extra_snippets
        )
        reply = reply.strip() or (
            cached_audit.live_briefing
            if cached_audit is not None
            else "Run an audit on this product to inspect scraped owner reviews."
        )
        return ChatResponse(
            reply=reply,
            used_escalation=used_escalation,
            citations=citations,
        )
    except Exception:
        traceback.print_exc()
        fallback = (
            (cached_audit.live_briefing or cached_audit.verdict_headline)
            if cached_audit is not None
            else "I couldn't reach live data right now — check the Overview and Sources tabs."
        )
        return ChatResponse(reply=fallback[:260], used_escalation=used_escalation)


# =========================================================================
# ElevenLabs TTS Audio Endpoint
# =========================================================================
@app.post("/audio")
async def generate_audio(req: AudioRequest) -> Response:
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Audio text must not be empty.")

    voice_id = (
        os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_ELEVENLABS_VOICE_ID).strip()
        or DEFAULT_ELEVENLABS_VOICE_ID
    )
    cache_key = hashlib.sha256(f"{voice_id}:{req.text}".encode("utf-8")).hexdigest()

    cors_headers = {
        "Access-Control-Allow-Origin": "*",
        "Cache-Control": "no-store",
    }

    if cache_key in AUDIO_CACHE:
        return Response(
            content=AUDIO_CACHE[cache_key],
            media_type="audio/mpeg",
            headers=cors_headers,
        )

    try:
        audio_bytes = await generate_voice_audio(req.text, req.language)
    except Exception as exc:
        logger.exception("ElevenLabs audio synthesis failed")
        raise HTTPException(
            status_code=502,
            detail=f"ElevenLabs audio generation failed: {exc}",
        ) from exc

    AUDIO_CACHE[cache_key] = audio_bytes
    return Response(
        content=audio_bytes,
        media_type="audio/mpeg",
        headers=cors_headers,
    )
