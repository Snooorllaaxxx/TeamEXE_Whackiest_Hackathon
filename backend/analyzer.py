import json
import logging
import os
import re
import traceback
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from elevenlabs import VoiceSettings
from elevenlabs.client import AsyncElevenLabs
from google import genai
from google.genai import types

try:
    from backend.filter import clean_listing_inputs
    from backend.retriever import detect_product_category, is_valid_reddit_url
    from backend.schemas import (
        AlternativeRecommendation,
        AuditRequest,
        AuditResponse,
        ChatRequest,
        CitedPoint,
        ClaimMarker,
        PriceOffer,
        SellerSafety,
        SourceBreakdown,
        SourceCitation,
        Telemetry,
        VerifiedSource,
    )
except ImportError:
    from filter import clean_listing_inputs
    from retriever import detect_product_category, is_valid_reddit_url
    from schemas import (
        AlternativeRecommendation,
        AuditRequest,
        AuditResponse,
        ChatRequest,
        CitedPoint,
        ClaimMarker,
        PriceOffer,
        SellerSafety,
        SourceBreakdown,
        SourceCitation,
        Telemetry,
        VerifiedSource,
    )

logger = logging.getLogger(__name__)

# Load backend/.env reliably regardless of current working directory.
load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()

GEMINI_MODEL_CANDIDATES: tuple[str, ...] = tuple(
    dict.fromkeys(
        m
        for m in (
            os.getenv("GEMINI_MODEL", "").strip(),
            "gemini-3.5-flash-lite",
            "gemini-4-hydrogen",
            "gemini-3.1-flash-lite",
        )
        if m
    )
)
_WORKING_GEMINI_MODEL: str | None = None
_DISCOVERED_GEMINI_MODELS: list[str] = []
_LAST_GEMINI_ERROR: str = ""


def get_gemini_status() -> dict[str, Any]:
    return {
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "active_gemini_model": _WORKING_GEMINI_MODEL,
        "last_gemini_error": _LAST_GEMINI_ERROR[:180],
    }

ELEVENLABS_MODEL_ID = "eleven_flash_v2_5"
ELEVENLABS_OUTPUT_FORMAT = "mp3_44100_128"
DEFAULT_ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"

_MAX_OUTPUT_TOKENS = 4096

_SYSTEM_INSTRUCTION = (
    "You are GroundTruth, a rigorous consumer advocate auditing e-commerce product listings "
    "using authentic human discussions (Reddit, Quora, forums, HN, StackExchange) and "
    "cross-store buyer reviews. Always cite ONLY the provided [S#] source IDs (never invent "
    "URLs), stay strictly within the product's real category, give every pro and con a crisp "
    "2-4 word contextual Title Case feature/issue name (NEVER sentence fragments), compare "
    "website claims verbatim against real owner reports, and ALWAYS provide 3 real same-category "
    "Brand + Model alternatives."
)

_CATEGORY_PROFILES: dict[str, dict[str, str]] = {
    "cooling_appliance": {
        "focus": "cooling effectiveness, room coverage (sq ft/CFM/tonnage), honeycomb pad durability, water pump/blower reliability, noise (dB), leakage, power draw, and brand service",
        "forbid": "NEVER mention battery life, charging port, camera, display screen, GPU, RAM, or skin irritation.",
    },
    "home_appliance": {
        "focus": "real-world cleaning/heating/cooling output, motor/compressor durability, energy rating, noise/vibration, water/steam leaks, spare parts, and brand service",
        "forbid": "NEVER mention battery drain, charging port, camera, GPU, or smartphone display.",
    },
    "footwear_apparel": {
        "focus": "sole durability & glue separation, midsole cushioning & arch support, true-to-size fit/width, wet grip, stitching/fabric quality after washes, and counterfeit risk",
        "forbid": "NEVER mention battery, charging port, thermal throttling, camera, display, or firmware.",
    },
    "beauty_personal_care": {
        "focus": "active ingredient efficacy, skin/scalp irritation, breakouts, fragrance/alcohol sensitivity, texture/white cast, and seal/expiry authenticity",
        "forbid": "NEVER mention battery, charging port, camera, GPU, or display.",
    },
    "laptop_pc": {
        "focus": "sustained CPU/GPU performance & GPU TGP wattage, thermal throttling & fan noise, battery Wh & iGPU presence, display brightness/sRGB/refresh, RAM/SSD upgradeability, and hinge/chassis durability",
        "forbid": "Stay focused strictly on PC/laptop hardware, thermals, display, and value.",
    },
    "smartphone_tablet": {
        "focus": "battery life & charging thermals, real-world camera quality, display reliability (green line/burn-in/brightness), chipset throttling, software updates/bloatware, and 5G reception",
        "forbid": "Stay focused strictly on smartphone/tablet hardware, software, and reliability.",
    },
    "audio_wearable": {
        "focus": "sound quality & call mic clarity, ANC effectiveness, hinge/headband build durability, fit & long-session comfort, battery degradation, and Bluetooth/multipoint stability",
        "forbid": "NEVER mention GPU, RAM, camera, or cooling capacity.",
    },
    "camera_tv": {
        "focus": "real-world picture/video quality, HDR brightness & panel uniformity (TVs) or autofocus/low-light/overheating (cameras), smart OS speed/ads, ports, and warranty",
        "forbid": "Stay focused strictly on camera/TV image quality, hardware, and reliability.",
    },
    "general_goods": {
        "focus": "build quality, material honesty, real-world durability, value for money, and seller authenticity/return coverage",
        "forbid": "NEVER mention irrelevant electronics parts like battery, charging port, camera, GPU, or display unless actually present in the listing.",
    },
}

_BANNED_ALT_PHRASES = (
    "vetted",
    "peer",
    "authorized seller",
    "best value option",
    "similar option",
    "recommended alternative",
    "trusted option",
    "alternative option",
    "comparable model",
    "competitor model",
    "generic ",
)

_GENERIC_FILLER_RE = re.compile(
    r"(?:verify key claims(?:,\s*long-term reliability,?\s*and return policy)?\s*first\.?"
    r"|compare trusted [^.]*options before buying\.?)",
    re.IGNORECASE,
)

_EXAGGERATED_CLAIM_RE = re.compile(
    r"\b(?:dslr[- ]grade|zero\s+thermal|no\s+throttl|10x\s+true\s+optical|"
    r"100%|unbreakable|48[- ]hour|unlimited|lifetime\s+battery|zero\s+lag|best[- ]in[- ]class)\b",
    re.IGNORECASE,
)

# =========================================================================
# Contextual Feature Title Validation & Aspect Inference
# =========================================================================
_BAD_TITLE_START_RE = re.compile(
    r"^(?:i\b|i'?ve\b|i'?m\b|my\b|we\b|they\b|he\b|she\b|it\b|it'?s\b|this\b|that\b|"
    r"these\b|those\b|users?\b|owners?\b|people\b|buyers?\b|reviewers?\b|"
    r"after\b|been\b|using\b|bought\b|got\b|had\b|just\b|honestly\b|overall\b|"
    r"very\b|really\b|so\b|also\b|however\b|although\b|if\s+you\b|don'?t\b|"
    r"the\s+\d+\s+|top\s+\d+\b|\d+\s+best\b|\d+\s+biggest\b|"
    r"good\s+product|nice\s+product|great\s+product|bad\s+product|awesome\s+product|"
    r"worth\s+it|love\s+this|hate\s+this|best\s+product|worst\s+product|[1-5](?:\.[0-9])?/5)",
    re.IGNORECASE,
)

_SKU_NOISE_TITLE_RE = re.compile(
    r"\b(?:\d+gb|\d+tb|unlocked|iron\s+gray|phantom\s+black|midnight|starlight)\b|\(",
    re.IGNORECASE,
)

_DANGLING_TITLE_END_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has",
    "have", "in", "into", "is", "it", "its", "my", "of", "on", "or", "our", "so",
    "than", "that", "the", "their", "this", "to", "very", "was", "were", "with",
}

# Ordered (pattern, pro_title, con_title) contextual feature taxonomy
_FEATURE_ASPECT_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (
        re.compile(r"\b(?:anc|noise\s+cancell\w*|ambient\s+mode|transparency\s+mode|isolation|wind\s+noise)\b", re.IGNORECASE),
        "Active Noise Cancellation",
        "Noise Cancellation Limits",
    ),
    (
        re.compile(r"\b(?:hinge|headband|swivel|snapped|crack(?:ed|ing)?|creak(?:ing)?)\b", re.IGNORECASE),
        "Solid Hinge & Frame",
        "Hinge & Frame Fragility",
    ),
    (
        re.compile(r"\b(?:mic(?:rophone)?|call\s+quality|voice\s+pickup|outdoor\s+calls?)\b", re.IGNORECASE),
        "Clear Call Microphone",
        "Call Microphone Quality",
    ),
    (
        re.compile(r"\b(?:sound\s+quality|audio|bass|treble|soundstage|ldac|codec|eq|driver|speaker|dolby)\b", re.IGNORECASE),
        "Rich Sound Quality",
        "Audio Tuning & Clarity",
    ),
    (
        re.compile(r"\b(?:fast\s+charg\w*|supervooc|warp\s+charge|charging\s+speed|charger\s+in\s+box|wireless\s+charg\w*)\b", re.IGNORECASE),
        "Fast Charging Speed",
        "Charging Speed & Heat",
    ),
    (
        re.compile(r"\b(?:battery|sot|screen\s+on\s+time|standby|drain|mah|backup|endurance)\b", re.IGNORECASE),
        "Long Battery Endurance",
        "Battery Drain Concerns",
    ),
    (
        re.compile(r"\b(?:overheat\w*|thermal\s+throttl\w*|throttl\w*|heating|runs?\s+hot|warm\s+under|temp(?:erature)?)\b", re.IGNORECASE),
        "Controlled Thermals",
        "Heating & Throttling",
    ),
    (
        re.compile(r"\b(?:low\s+light|night\s+mode|camera|photo|video|portrait|zoom|ois|shutter|lens|autofocus|selfie)\b", re.IGNORECASE),
        "Reliable Camera Output",
        "Camera & Low-Light Limits",
    ),
    (
        re.compile(r"\b(?:green\s+line|burn[- ]in|backlight\s+bleed|dead\s+pixel|amoled|oled|ltpo|display|screen|brightness|nits|120hz|refresh\s+rate|hdr)\b", re.IGNORECASE),
        "Vivid High-Refresh Display",
        "Display & Panel Issues",
    ),
    (
        re.compile(r"\b(?:snapdragon|dimensity|ryzen|intel|processor|chipset|gaming|fps|gpu|tgp|performance|snappy|fluid|lag|stutter|slow)\b", re.IGNORECASE),
        "Smooth Performance",
        "Performance Lag & Stutter",
    ),
    (
        re.compile(r"\b(?:bloatware|ads\s+in\s+ui|software|os\s+update|firmware|bug(?:gy|s)?|ui|smart\s+os|oxygenos|one\s*ui|hyperos|app\s+crash)\b", re.IGNORECASE),
        "Clean Software Experience",
        "Software Bugs & Bloatware",
    ),
    (
        re.compile(r"\b(?:bluetooth|multipoint|wi-?fi|5g|network|signal|connectivity|disconnect|pairing|latency)\b", re.IGNORECASE),
        "Stable Connectivity",
        "Connectivity Dropouts",
    ),
    (
        re.compile(r"\b(?:cooling|air\s+throw|cfm|tonnage|humid|compressor|honeycomb)\b", re.IGNORECASE),
        "Effective Room Cooling",
        "Limited Cooling Output",
    ),
    (
        re.compile(r"\b(?:water\s+pump|pump|leak(?:age|ing|s)?|drain\s+plug|motor|vibration)\b", re.IGNORECASE),
        "Reliable Motor & Pump",
        "Pump & Leakage Risks",
    ),
    (
        re.compile(r"\b(?:noisy|fan\s+noise|blower\s+noise|loud|quiet|silent|db\b)\b", re.IGNORECASE),
        "Quiet Operation",
        "High Operating Noise",
    ),
    (
        re.compile(r"\b(?:sole|midsole|outsole|cushion\w*|arch\s+support|grip|traction|stitching|glue|peel\w*)\b", re.IGNORECASE),
        "Cushioning & Sole Grip",
        "Sole & Stitching Wear",
    ),
    (
        re.compile(r"\b(?:comfort\w*|fit\b|sizing|true\s+to\s+size|narrow|tight|clamp\w*|heavy|bulky|lightweight|earpad|ergonomic)\b", re.IGNORECASE),
        "All-Day Comfort & Fit",
        "Fit & Comfort Issues",
    ),
    (
        re.compile(r"\b(?:irritation|breakout\w*|acne|redness|rashes?|purging|allergic|stinging|burning|sensitive\s+skin|hair\s+fall)\b", re.IGNORECASE),
        "Gentle Skin Tolerance",
        "Irritation & Breakout Risk",
    ),
    (
        re.compile(r"\b(?:white\s+cast|greasy|sticky|oily|absorbs?|texture|fragrance|scent|smell|matte|hydrat\w*|moistur\w*|glow|serum|spf)\b", re.IGNORECASE),
        "Lightweight Formula Feel",
        "Texture & Residue Issues",
    ),
    (
        re.compile(r"\b(?:warranty|service\s+cent(?:er|re)|customer\s+support|rma|replacement|return\s+policy|spare\s+parts)\b", re.IGNORECASE),
        "Dependable Brand Support",
        "Service & Return Friction",
    ),
    (
        re.compile(r"\b(?:build\s+quality|sturdy|durable|durability|flimsy|cheap\s+plastic|polycarbonate|plastic\s+back|metal|glass|scratch|finish)\b", re.IGNORECASE),
        "Durable Build Quality",
        "Build Material Concerns",
    ),
    (
        re.compile(r"\b(?:value\s+for\s+money|bang\s+for\s+buck|worth\s+the\s+price|overpriced|expensive|price|budget|affordable)\b", re.IGNORECASE),
        "Strong Value for Money",
        "Price-to-Value Tradeoff",
    ),
)

_CATEGORY_DEFAULT_TITLES: dict[str, tuple[str, str]] = {
    "audio_wearable": ("Audio & Everyday Usability", "Audio & Durability Caveat"),
    "smartphone_tablet": ("Everyday Phone Experience", "Hardware & Daily Caveat"),
    "laptop_pc": ("Core System Performance", "System & Thermal Caveat"),
    "cooling_appliance": ("Cooling & Daily Utility", "Cooling & Maintenance Caveat"),
    "home_appliance": ("Everyday Appliance Utility", "Reliability & Service Caveat"),
    "footwear_apparel": ("Wearability & Finish", "Fit & Durability Caveat"),
    "beauty_personal_care": ("Formula & Skin Results", "Skin Compatibility Caveat"),
    "camera_tv": ("Visual & Media Quality", "Panel & Feature Caveat"),
    "general_goods": ("Practical Everyday Value", "Real-World Quality Caveat"),
}


def _infer_contextual_feature_title(
    text: str,
    category: str,
    kind: str,
    used_titles: set[str] | None = None,
) -> str:
    """Derive an accurate, contextual 2-4 word Title Case feature/issue name from detail text."""
    is_pro = kind == "pro"
    sample = re.sub(r"\s+", " ", (text or "").strip())
    taken = used_titles if used_titles is not None else set()

    for pattern, pro_title, con_title in _FEATURE_ASPECT_RULES:
        if pattern.search(sample):
            candidate = pro_title if is_pro else con_title
            if candidate.lower() not in taken:
                return candidate

    pro_default, con_default = _CATEGORY_DEFAULT_TITLES.get(
        category, _CATEGORY_DEFAULT_TITLES["general_goods"]
    )
    base = pro_default if is_pro else con_default
    if base.lower() not in taken:
        return base
    return "Verified Owner Highlight" if is_pro else "Reported Owner Drawback"


def _normalize_feature_title(
    raw_title: str,
    detail: str,
    category: str,
    kind: str,
    used_titles: set[str],
) -> str:
    """Validate and clean a feature title, replacing conversational fragments with contextual names."""
    cleaned = re.sub(r"\[S\d+\]", "", str(raw_title or "")).strip()
    cleaned = re.sub(r"^[•\-*–—:\s]+", "", cleaned)
    cleaned = re.sub(r"[.!?:;,\s]+$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    words = cleaned.split()
    needs_inference = (
        len(cleaned) < 4
        or len(words) < 2
        or len(words) > 6
        or "..." in cleaned
        or "http" in cleaned.lower()
        or bool(_BAD_TITLE_START_RE.search(cleaned))
        or bool(_SKU_NOISE_TITLE_RE.search(cleaned))
        or words[-1].lower().strip("-.,") in _DANGLING_TITLE_END_WORDS
    )

    if needs_inference:
        title = _infer_contextual_feature_title(
            f"{cleaned} {detail}", category, kind, used_titles
        )
    else:
        # Preserve acronyms (ANC, AMOLED, 100W, 5G, HDR, USB-C) while applying crisp Title Case
        styled: list[str] = []
        minor_words = {"and", "or", "of", "for", "in", "on", "to", "with", "vs", "by", "at"}
        for idx, w in enumerate(words):
            if any(ch.isupper() for ch in w[1:]) or any(ch.isdigit() for ch in w):
                styled.append(w)
            elif idx > 0 and w.lower() in minor_words:
                styled.append(w.lower())
            else:
                styled.append(w[:1].upper() + w[1:].lower())
        title = " ".join(styled)

    if title.lower() in used_titles:
        alt = _infer_contextual_feature_title(detail, category, kind, used_titles)
        if alt.lower() not in used_titles:
            title = alt

    used_titles.add(title.lower())
    return title[:64]


def _get_category_profile(category: str) -> dict[str, str]:
    if category in _CATEGORY_PROFILES:
        return _CATEGORY_PROFILES[category]
    if category == "sensitive_beauty":
        return _CATEGORY_PROFILES["beauty_personal_care"]
    if category == "complex_tech":
        return _CATEGORY_PROFILES["smartphone_tablet"]
    return _CATEGORY_PROFILES["general_goods"]


async def _discover_available_flash_models(client: genai.Client) -> list[str]:
    """If configured candidates return 404 on a user's API key, discover live Flash models once."""
    global _DISCOVERED_GEMINI_MODELS
    if _DISCOVERED_GEMINI_MODELS:
        return list(_DISCOVERED_GEMINI_MODELS)
    found: list[str] = []
    try:
        pager = await client.aio.models.list()
        async for m in pager:
            raw_name = str(getattr(m, "name", "") or "").replace("models/", "").strip()
            actions = [str(a).lower() for a in (getattr(m, "supported_actions", None) or [])]
            if not raw_name.startswith("gemini-"):
                continue
            if actions and not any("generatecontent" in a for a in actions):
                continue
            low = raw_name.lower()
            if any(skip in low for skip in ("tts", "image", "embedding", "live", "omni", "vision", "audio", "exp", "1.0", "1.5")):
                continue
            if "flash" in low or "hydrogen" in low:
                found.append(raw_name)
    except Exception as exc:
        logger.debug("Gemini model discovery failed: %s", exc)
    # Prefer newest stable flash / flash-lite models first
    found.sort(key=lambda n: (0 if "lite" in n else 1, n), reverse=True)
    _DISCOVERED_GEMINI_MODELS = found[:4]
    return list(_DISCOVERED_GEMINI_MODELS)


async def _generate_with_model_fallback(
    client: genai.Client,
    contents: str,
    config: types.GenerateContentConfig,
) -> Any:
    global _WORKING_GEMINI_MODEL, _LAST_GEMINI_ERROR

    ordered: list[str] = []
    for m in (_WORKING_GEMINI_MODEL, *GEMINI_MODEL_CANDIDATES, *_DISCOVERED_GEMINI_MODELS):
        if m and m not in ordered:
            ordered.append(m)

    last_exc: Exception | None = None
    for model_id in ordered:
        try:
            response = await client.aio.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            _WORKING_GEMINI_MODEL = model_id
            _LAST_GEMINI_ERROR = ""
            return response
        except Exception as exc:
            last_exc = exc
            _LAST_GEMINI_ERROR = f"{model_id}: {type(exc).__name__}: {exc}"
            logger.warning("Gemini model '%s' failed: %s", model_id, exc)
            if _WORKING_GEMINI_MODEL == model_id:
                _WORKING_GEMINI_MODEL = None

    # Dynamic discovery fallback if static model IDs were unavailable for this API key
    discovered = await _discover_available_flash_models(client)
    for model_id in discovered:
        if model_id in ordered:
            continue
        try:
            response = await client.aio.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            _WORKING_GEMINI_MODEL = model_id
            _LAST_GEMINI_ERROR = ""
            return response
        except Exception as exc:
            last_exc = exc
            _LAST_GEMINI_ERROR = f"{model_id}: {type(exc).__name__}: {exc}"

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini model candidates configured.")


def _extract_non_thought_text(response: Any) -> str:
    direct = (getattr(response, "text", None) or "").strip()
    if direct:
        return direct
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return ""
    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", None) or []
    chunks: list[str] = []
    for part in parts:
        if getattr(part, "thought", False):
            continue
        part_text = getattr(part, "text", None)
        if isinstance(part_text, str) and part_text.strip():
            chunks.append(part_text.strip())
    return " ".join(chunks).strip()


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in Gemini audit response.")
    parsed = json.loads(match.group(0))
    if not isinstance(parsed, dict):
        raise ValueError("Parsed Gemini audit JSON is not an object.")
    return parsed


def _clamp_words(text: str, max_words: int) -> str:
    words = re.sub(r"\s+", " ", (text or "").strip()).split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(" ,;:-")


def _clamp_chars(text: str, max_chars: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[: max_chars - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return f"{clipped}."


def _clean_briefing_text(text: str, max_chars: int = 240) -> str:
    cleaned = _GENERIC_FILLER_RE.sub("", text or "")
    cleaned = re.sub(r"[*_`#]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .;-")
    if not cleaned:
        return ""
    if cleaned[-1] not in ".!?":
        cleaned += "."
    return _clamp_chars(cleaned, max_chars)


def _is_usable_url(url: str, platform: str = "") -> bool:
    clean = (url or "").strip()
    if not clean.startswith(("http://", "https://")):
        return False
    if platform.lower() == "reddit" or "reddit.com" in clean.lower():
        return is_valid_reddit_url(clean)
    return True


def _build_source_registry(
    evidence: list[dict[str, Any]],
    store_reviews: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, VerifiedSource], list[VerifiedSource]]:
    """Build deterministic [S#] -> VerifiedSource registry with strictly validated URLs."""
    registry: dict[str, VerifiedSource] = {}
    ordered: list[VerifiedSource] = []

    for item in evidence or []:
        sid = str(item.get("source_id") or "").strip().upper()
        if not sid:
            continue
        platform = str(item.get("source") or "reddit").lower()
        url = str(item.get("permalink") or item.get("url") or "").strip()
        if not _is_usable_url(url, platform):
            continue
        community = str(item.get("community") or platform).strip()
        if platform == "reddit" and community and not community.startswith("r/"):
            community = f"r/{community}"
        vs = VerifiedSource(
            source_id=sid,
            platform=platform,
            community=community,
            title=str(item.get("title") or community)[:120],
            excerpt=str(item.get("text") or "")[:550],
            url=url,
            author=str(item.get("author") or ""),
            upvotes=int(item.get("score") or 0),
            discussion_age_days=item.get("discussion_age_days"),
            account_age_days=item.get("account_age_days"),
            author_karma=item.get("author_karma"),
            author_post_count=item.get("author_post_count"),
            reply_agreement=str(item.get("reply_agreement") or "none"),  # type: ignore[arg-type]
            agreeing_replies=int(item.get("agreeing_replies") or 0),
            disagreeing_replies=int(item.get("disagreeing_replies") or 0),
            authenticity_score=int(item.get("authenticity_score") or 60),
            authenticity_tier=str(item.get("authenticity_tier") or "Genuine"),  # type: ignore[arg-type]
            authenticity_reasons=list(item.get("authenticity_reasons") or [])[:5],
            llm_authenticity_note="",
        )
        registry[sid] = vs
        ordered.append(vs)

    for rev in store_reviews or []:
        sid = str(rev.get("source_id") or "").strip().upper()
        if not sid:
            continue
        url = str(rev.get("url") or "").strip()
        if not _is_usable_url(url, "store"):
            continue
        platform_label = str(rev.get("platform_label") or rev.get("platform") or "Store")
        vs = VerifiedSource(
            source_id=sid,
            platform="store",
            community=platform_label,
            title=str(rev.get("title") or platform_label)[:120],
            excerpt=str(rev.get("text") or "")[:320],
            url=url,
            author=(
                "Verified Buyer"
                if "Verified Purchase" in (rev.get("authenticity_reasons") or [])
                else "Store Reviewer"
            ),
            upvotes=int(rev.get("upvotes") or 0),
            authenticity_score=int(rev.get("authenticity_score") or 65),
            authenticity_tier=str(rev.get("authenticity_tier") or "Genuine"),  # type: ignore[arg-type]
            authenticity_reasons=list(rev.get("authenticity_reasons") or [])[:4],
            llm_authenticity_note="",
        )
        registry[sid] = vs
        ordered.append(vs)

    return registry, ordered


def _resolve_citations(
    raw_ids: Any,
    registry: dict[str, VerifiedSource],
    fallback_text: str = "",
) -> tuple[list[str], list[SourceCitation], str]:
    """Deterministically resolve [S#] IDs to clickable SourceCitations."""
    ids: list[str] = []
    if isinstance(raw_ids, str):
        ids = re.findall(r"S\d+", raw_ids.upper())
    elif isinstance(raw_ids, list):
        for entry in raw_ids:
            for sid in re.findall(r"S\d+", str(entry or "").upper()):
                if sid not in ids:
                    ids.append(sid)

    citations: list[SourceCitation] = []
    valid_ids: list[str] = []
    for sid in ids:
        src = registry.get(sid)
        if not src or not src.url:
            continue
        valid_ids.append(sid)
        citations.append(
            SourceCitation(
                source_id=sid,
                label=src.community or src.platform,
                url=src.url,
                platform=src.platform,
            )
        )
        if len(citations) >= 4:
            break

    if not citations and registry and fallback_text:
        q_tokens = set(re.findall(r"[a-z0-9]{3,}", fallback_text.lower()))
        best_src: VerifiedSource | None = None
        best_score = 0.0
        for src in registry.values():
            s_tokens = set(re.findall(r"[a-z0-9]{3,}", f"{src.title} {src.excerpt}".lower()))
            overlap = len(q_tokens & s_tokens)
            if overlap == 0:
                continue
            ext_bonus = 0.6 if src.platform == "reddit" else (
                0.4 if "(on-page)" not in (src.community or "").lower() else 0.0
            )
            sc = overlap + ext_bonus
            if sc > best_score:
                best_score = sc
                best_src = src
        if best_src and best_score >= 1.0:
            valid_ids = [best_src.source_id]
            citations = [
                SourceCitation(
                    source_id=best_src.source_id,
                    label=best_src.community or best_src.platform,
                    url=best_src.url,
                    platform=best_src.platform,
                )
            ]

    return valid_ids, citations, (citations[0].url if citations else "")


_PLATFORM_DISPLAY = {
    "reddit": "Reddit",
    "quora": "Quora",
    "forums": "Forums",
    "hackernews": "Hacker News",
    "stackexchange": "StackExchange",
}


def _origin_label(src: VerifiedSource) -> str:
    """Short human label for where a source comes from (Reddit, Flipkart, On-page, ...)."""
    if src.platform == "store":
        community = (src.community or "Store").strip()
        name = re.sub(r"\s*\((?:on-page|cross-store)\)\s*", "", community, flags=re.IGNORECASE).strip()
        if "(on-page)" in community.lower():
            return f"{name or 'Store'} (this page)"
        return name or "Store"
    return _PLATFORM_DISPLAY.get(src.platform, src.platform.title() or "Web")


def _platform_labels(source_ids: list[str], registry: dict[str, VerifiedSource]) -> list[str]:
    labels: list[str] = []
    for sid in source_ids:
        src = registry.get(sid)
        if not src:
            continue
        label = _origin_label(src)
        if label not in labels:
            labels.append(label)
    return labels


def _format_source_line(src: VerifiedSource) -> str:
    bits = [_origin_label(src), f"trust={src.authenticity_score}"]
    if src.platform == "reddit" and src.community:
        bits[0] = f"Reddit {src.community}"
    if src.account_age_days is not None:
        bits.append(f"acct={src.account_age_days}d")
    if src.author_karma is not None:
        bits.append(f"karma={src.author_karma}")
    if src.upvotes:
        bits.append(f"up={src.upvotes}")
    if src.reply_agreement != "none":
        bits.append(f"replies={src.reply_agreement}")
    text = re.sub(r"\s+", " ", src.excerpt).strip()[:320]
    return f"[{src.source_id}|{'|'.join(bits)}] {text}"


def _format_verified_sources_for_prompt(sources: list[VerifiedSource]) -> str:
    """Group evidence by origin so the LLM can weigh human discussions vs. shopper reviews."""
    if not sources:
        return "None."
    discussions = [s for s in sources if s.platform != "store"][:12]
    store_reviews = [s for s in sources if s.platform == "store"][:10]

    blocks: list[str] = []
    blocks.append(
        "A) HUMAN DISCUSSIONS (Reddit / Quora / review forums; spam-filtered by account age, karma, activity & interactions):\n"
        + ("\n".join(_format_source_line(s) for s in discussions) if discussions else "None found.")
    )
    blocks.append(
        "B) SHOPPER REVIEWS (this page + the same product on other retailers):\n"
        + ("\n".join(_format_source_line(s) for s in store_reviews) if store_reviews else "None found.")
    )
    return "\n\n".join(blocks)


def _build_store_comparisons(
    req: AuditRequest,
    trusted_store_prices: list[dict[str, Any]] | None,
) -> tuple[list[PriceOffer], str]:
    offers: list[PriceOffer] = []
    cheaper_note = ""
    best_savings = 0.0

    if req.url and req.page_rating is not None and 1.0 <= float(req.page_rating) <= 5.0:
        url_low = req.url.lower()
        if "amazon.in" in url_low:
            cur_store = "Amazon.in (Current)"
        elif "amazon.com" in url_low:
            cur_store = "Amazon.com (Current)"
        elif "flipkart.com" in url_low:
            cur_store = "Flipkart (Current)"
        elif "croma.com" in url_low:
            cur_store = "Croma (Current)"
        elif "nykaa.com" in url_low:
            cur_store = "Nykaa (Current)"
        elif "myntra.com" in url_low:
            cur_store = "Myntra (Current)"
        else:
            cur_store = "Current Store"
        offers.append(
            PriceOffer(
                store_name=cur_store,
                price_inr=req.price_inr,
                price_display=f"₹{int(round(req.price_inr)):,}" if req.price_inr else "",
                rating=round(float(req.page_rating), 1),
                review_count=req.page_review_count,
                trust_tier=(
                    "Check Seller"
                    if "amazon" in url_low or "flipkart" in url_low
                    else "Verified Retailer"
                ),
                review_snippet="",
                safety_note="Currently viewing",
                url=req.url,
            )
        )

    for item in (trusted_store_prices or [])[:6]:
        store = str(item.get("store_name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not store or not url.startswith("http"):
            continue
        raw_rating = item.get("rating")
        rating_val = (
            round(float(raw_rating), 1)
            if isinstance(raw_rating, (int, float)) and 1.0 <= float(raw_rating) <= 5.0
            else None
        )
        p_val = item.get("price_inr")
        p_disp = str(item.get("price_display") or "").strip()
        rev_cnt = item.get("review_count")
        snippet = str(item.get("snippet") or "").strip()[:180]
        # Keep competing retailers whenever they have ANY verified rating, price, or review snippet!
        if rating_val is None and not p_disp and len(snippet) < 20:
            continue
        is_marketplace = store.lower() in {"amazon.in", "amazon.com", "flipkart"}
        offers.append(
            PriceOffer(
                store_name=store,
                price_inr=float(p_val) if isinstance(p_val, (int, float)) else None,
                price_display=p_disp or "",
                rating=rating_val,
                review_count=int(rev_cnt) if isinstance(rev_cnt, int) and rev_cnt > 0 else None,
                trust_tier="Check Seller" if is_marketplace else "Verified Retailer",
                review_snippet=snippet,
                safety_note=(
                    "Verify authorized seller badge & return window"
                    if is_marketplace
                    else "Authorized retailer with brand warranty"
                ),
                url=url,
            )
        )
        if (
            req.price_inr is not None
            and isinstance(p_val, (int, float))
            and req.price_inr - float(p_val) > best_savings
        ):
            best_savings = req.price_inr - float(p_val)
            star_txt = f" (★ {rating_val}/5)" if rating_val else ""
            cheaper_note = f"₹{int(round(best_savings)):,} cheaper on {store}{star_txt}"

    if cheaper_note:
        return offers, cheaper_note
    competing = [o for o in offers if "(Current)" not in o.store_name]
    if competing:
        summary_bits = [
            f"{o.store_name} {o.rating:.1f}★" if o.rating else f"{o.store_name}"
            for o in competing[:3]
        ]
        return offers, f"Also available on {', '.join(summary_bits)} — compare ratings & reviews below."
    if len(offers) == 1:
        return offers, "Only this store listing was matched for the exact model."
    return offers, "No competing store listings were matched for this exact model."


def _build_audit_prompt(
    req: AuditRequest,
    sources: list[VerifiedSource],
    telemetry: Telemetry,
    seller_safety: SellerSafety,
    store_offers: list[PriceOffer] | None = None,
    alternative_hints: list[dict[str, Any]] | None = None,
) -> str:
    clean_title, clean_bullets = clean_listing_inputs(req.title, req.bullets)
    bullets_block = (
        "\n".join(f"- {b}" for b in clean_bullets[:8])
        if clean_bullets
        else f"- {clean_title}"
    )
    specs_lines = [
        f"- {str(s).strip()[:110]}" for s in (req.specs or [])[:8] if str(s).strip()
    ]
    specs_block = ("\nSPECS:\n" + "\n".join(specs_lines)) if specs_lines else ""
    desc_clean = re.sub(r"\s+", " ", (req.description or "").strip())[:240]
    desc_block = f"\nDESC: {desc_clean}" if desc_clean else ""

    price_str = f"₹{req.price_inr:,.0f}" if req.price_inr is not None else "?"
    rating_str = f"{req.page_rating}/5" if req.page_rating else "?"

    stores_lines = [
        f"- {o.store_name}: {o.price_display or '?'}, {o.rating or '?'}/5"
        + (f" ({o.review_count:,} ratings)" if o.review_count else "")
        for o in (store_offers or [])[:5]
    ]
    stores_block = ("\nSTORE RATINGS FOR THIS PRODUCT:\n" + "\n".join(stores_lines)) if stores_lines else ""

    hint_lines = [
        f"- {h['product_name']} (mentioned in {h.get('community', 'discussions')})"
        for h in (alternative_hints or [])[:5]
        if h.get("product_name")
    ]
    hints_block = (
        "\nCOMMUNITY-MENTIONED COMPETITORS:\n" + "\n".join(hint_lines)
        if hint_lines
        else ""
    )

    resolved_category = detect_product_category(req.title, req.bullets, req.url)
    profile = _get_category_profile(resolved_category)

    return (
        f"PRODUCT ({resolved_category}): {clean_title}\n"
        f"Price: {price_str} | Page rating: {rating_str}\n"
        f"Seller: {seller_safety.seller_name} (trust={seller_safety.trust_score}/100, risk={seller_safety.risk_level})\n"
        f"WEBSITE CLAIMS:\n{bullets_block}{specs_block}{desc_block}{stores_block}{hints_block}\n\n"
        f"EVIDENCE ({len(sources)} kept of {telemetry.scanned} scanned; {telemetry.spam_removed} removed as spam/bot-like):\n"
        f"{_format_verified_sources_for_prompt(sources)}\n\n"
        "Return ONLY valid JSON (no markdown fences):\n"
        '{"verdict":"BUY|CAUTION|SKIP","truth_score":0-100,"verdict_headline":"<=10 words",'
        '"live_briefing":"2 crisp spoken sentences (<=210 chars)","claims_summary":"<=18 words",'
        '"appreciate_summary":"1 sentence starting \'Users appreciate\' (<=28 words)",'
        '"complaint_summary":"1 sentence starting \'Users complain\' (<=28 words)",'
        '"store_review_summary":"1-2 sentences comparing what buyers say on Amazon vs Flipkart vs this page (<=40 words); empty string if no store reviews",'
        '"users_appreciate":[{"title":"2-4 word Title Case feature name","detail":"<=18 words","source_ids":["S1","S9"]}],'
        '"users_complain":[{"title":"2-4 word Title Case issue name","detail":"<=18 words","severity":"high|medium|low","source_ids":["S2","S10"]}],'
        '"claim_markers":[{"exact_page_text":"VERBATIM from WEBSITE CLAIMS","status":"false|caveated|verified","reality_note":"<=18 words","source_ids":["S3"]}],'
        '"alternatives":[{"product_name":"Real Brand + Model","why_community_prefers_it":"<=18 words","best_for":"<=8 words, e.g. \'Better low-light camera\'","tradeoff":"<=12 words, what you give up vs the audited product","reliability_note":"<=14 words","reliability_score":0-100,"price_tier":"Cheaper|Similar|Higher","source_ids":["S4"]}],'
        '"flagged_sources":{"S#":"ONLY include if a source looks promotional, bot-like, or disputed (<=12 words)"}}\n\n'
        "RULES:\n"
        f"1) Category focus: {profile['focus']}. {profile['forbid']}\n"
        "2) Use ALL evidence groups: A) human discussions (Reddit/Quora/forums) AND B) shopper reviews (this page + other retailers). "
        "Give A slightly more weight (higher trust, filtered for bots) but never ignore B.\n"
        "3) users_complain: list the MAIN recurring complaints, ordered by how many DISTINCT sources raise them (most-mentioned first). "
        "For every point cite ALL supporting source_ids across different platforms (up to 4), so e.g. a Reddit thread AND a Flipkart review appear together when both mention it. "
        "Only include a complaint if it is actually stated in the evidence.\n"
        "4) users_appreciate: same rules, for what buyers genuinely praise.\n"
        "5) Feature Titles: every title MUST be an accurate 2-4 word Title Case aspect noun phrase for this exact product (e.g. 'Active Noise Cancellation', '100W Fast Charging', 'Hinge Cracking Risk'). "
        "NEVER use sentence fragments, first-person words, or generic labels like 'Good Product'.\n"
        "6) claim_markers: compare WEBSITE CLAIMS against what owners report; 3-5 markers with VERBATIM exact_page_text; mark 'false' only when evidence contradicts the claim.\n"
        "7) Counts: 3-4 users_appreciate, 3-4 users_complain.\n"
        "8) Similar Products (REQUIRED): ALWAYS return 3 real Brand + Model alternatives in the same category & price bracket "
        "(never empty, never the audited product). Prefer models named in the evidence or COMMUNITY-MENTIONED COMPETITORS (cite their [S#]); "
        "fill remaining slots with well-known reliable competitors using \"source_ids\":[]. Each must have a distinct best_for and an honest tradeoff.\n"
        "9) Cite ONLY real [S#] IDs from EVIDENCE; never invent IDs, URLs or quotes. Leave flagged_sources as {} if everything looks human."
    )


def _matches_current_product(alt_name: str, current_title: str) -> bool:
    if not alt_name or not current_title:
        return False
    alt_toks = set(re.findall(r"[a-z0-9]{2,}", alt_name.lower()))
    cur_toks = set(re.findall(r"[a-z0-9]{2,}", current_title.lower()))
    if not alt_toks or not cur_toks:
        return False
    return alt_toks.issubset(cur_toks)


def _match_alt_in_sources(
    alt_name: str,
    registry: dict[str, VerifiedSource],
) -> tuple[list[str], list[SourceCitation], str]:
    """Match an alternative model strictly to sources whose text actually names it."""
    skip = {
        "the", "pro", "max", "plus", "ultra", "mini", "gen", "edition", "series",
        "wireless", "bluetooth", "headphones", "earbuds", "phone", "laptop",
    }
    tokens = [t for t in re.findall(r"[a-z0-9]{2,}", alt_name.lower()) if t not in skip]
    if not tokens:
        return [], [], ""
    alnum_tokens = [t for t in tokens if any(c.isdigit() for c in t)]
    alt_low = alt_name.lower().strip()

    sids: list[str] = []
    citations: list[SourceCitation] = []
    for src in registry.values():
        if not src.url:
            continue
        hay = f"{src.title} {src.excerpt}".lower()
        hit = alt_low in hay
        if not hit:
            tok_hits = sum(1 for t in tokens if re.search(rf"\b{re.escape(t)}\b", hay))
            alnum_hit = not alnum_tokens or any(
                re.search(rf"\b{re.escape(t)}\b", hay) for t in alnum_tokens
            )
            if alnum_hit and tok_hits >= min(2, len(tokens)):
                hit = True
        if hit:
            sids.append(src.source_id)
            citations.append(
                SourceCitation(
                    source_id=src.source_id,
                    label=src.community or src.platform,
                    url=src.url,
                    platform=src.platform,
                )
            )
            if len(citations) >= 2:
                break
    return sids, citations, (citations[0].url if citations else "")


def _filter_and_resolve_alternatives(
    raw_alts: Any,
    registry: dict[str, VerifiedSource],
    current_title: str = "",
    alternative_hints: list[dict[str, Any]] | None = None,
) -> list[AlternativeRecommendation]:
    clean_alts: list[AlternativeRecommendation] = []
    seen_names: set[str] = set()
    tier_map = {"cheaper": "Cheaper", "similar": "Similar", "higher": "Higher"}

    for item in (raw_alts if isinstance(raw_alts, list) else []):
        if not isinstance(item, dict):
            continue
        name = re.sub(r"\s+", " ", str(item.get("product_name") or "").strip())
        reason = re.sub(r"\s+", " ", str(item.get("why_community_prefers_it") or "").strip())
        best_for = re.sub(r"\s+", " ", str(item.get("best_for") or "").strip())
        tradeoff = re.sub(r"\s+", " ", str(item.get("tradeoff") or "").strip())
        rel_note = re.sub(r"\s+", " ", str(item.get("reliability_note") or "").strip())
        raw_rel_score = item.get("reliability_score")
        rel_score: int | None = None
        if raw_rel_score is not None:
            try:
                rel_score = max(0, min(100, int(round(float(raw_rel_score)))))
            except (TypeError, ValueError):
                rel_score = None

        raw_tier = str(item.get("price_tier") or "Similar").strip().lower()
        tier = tier_map.get(raw_tier, "Similar")
        mentions = max(1, int(item.get("mention_count") or 1))

        if len(name) < 3:
            continue
        name_lower = name.lower()
        if any(phrase in name_lower for phrase in _BANNED_ALT_PHRASES):
            continue
        if _matches_current_product(name, current_title):
            continue
        if name_lower in seen_names:
            continue
        seen_names.add(name_lower)

        sids, citations, primary_url = _resolve_citations(
            item.get("source_ids"), registry, fallback_text=""
        )
        if not citations:
            sids, citations, primary_url = _match_alt_in_sources(name, registry)

        source_kind = "User Mentioned" if citations else "Reliable Peer"
        clean_alts.append(
            AlternativeRecommendation(
                product_name=name[:80],
                why_community_prefers_it=reason[:200]
                or "Frequently compared as a dependable alternative in this category.",
                best_for=best_for[:80],
                tradeoff=tradeoff[:120],
                reliability_note=rel_note[:160]
                or "Consistent long-term owner feedback and solid build quality.",
                reliability_score=rel_score,
                price_tier=tier,  # type: ignore[arg-type]
                source_kind=source_kind,  # type: ignore[arg-type]
                mention_count=max(mentions, len(citations)) if citations else 1,
                source_url=primary_url,
                source_ids=sids,
                citations=citations,
            )
        )
        if len(clean_alts) >= 4:
            break

    # Top up from community-mined competitors (e.g. from Reddit/forum "vs" threads) if < 3
    for hint in alternative_hints or []:
        if len(clean_alts) >= 3:
            break
        h_name = re.sub(r"\s+", " ", str(hint.get("product_name") or "").strip())
        if len(h_name) < 4:
            continue
        key = h_name.lower()
        if key in seen_names or _matches_current_product(h_name, current_title):
            continue
        if any(phrase in key for phrase in _BANNED_ALT_PHRASES):
            continue
        seen_names.add(key)

        sids, citations, primary_url = _match_alt_in_sources(h_name, registry)
        hint_url = str(hint.get("source_url") or "").strip()
        if not citations and hint_url.startswith("http"):
            primary_url = hint_url
            citations = [
                SourceCitation(
                    source_id="",
                    label=str(hint.get("community") or "Discussion"),
                    url=hint_url,
                    platform="reddit" if "reddit.com" in hint_url else "forums",
                )
            ]
        clean_alts.append(
            AlternativeRecommendation(
                product_name=h_name[:80],
                why_community_prefers_it=f"Directly compared against this product by owners in {hint.get('community') or 'community discussions'}.",
                best_for="Cross-shopped in same segment",
                tradeoff="Check price and warranty before switching",
                reliability_note="Actively cross-shopped by real buyers in the same segment.",
                reliability_score=78,
                price_tier="Similar",
                source_kind="User Mentioned" if citations else "Reliable Peer",
                mention_count=max(1, int(hint.get("mention_count") or 1)),
                source_url=primary_url,
                source_ids=sids,
                citations=citations,
            )
        )

    clean_alts.sort(
        key=lambda a: (0 if a.source_kind == "User Mentioned" else 1, -(a.reliability_score or 0))
    )
    return clean_alts[:4]


async def _rescue_similar_products(
    client: genai.Client,
    req: AuditRequest,
    resolved_category: str,
    existing_names: set[str],
    registry: dict[str, VerifiedSource],
) -> list[AlternativeRecommendation]:
    """Focused lightweight rescue call when main synthesis returned fewer than 2 alternatives."""
    clean_title, _ = clean_listing_inputs(req.title, req.bullets)
    price_str = f"₹{req.price_inr:,.0f}" if req.price_inr is not None else "similar price"
    exclude_str = ", ".join(sorted(existing_names)) if existing_names else "none"
    prompt = (
        f"Product: {clean_title} (category: {resolved_category}, price: {price_str}).\n"
        f"Already listed: {exclude_str}.\n"
        "Return ONLY valid JSON with 3 real, well-known Brand + Model competing alternatives "
        "in the exact same product category and price range (never include the product itself):\n"
        '{"alternatives":[{"product_name":"Brand Model","why_community_prefers_it":"<=16 words",'
        '"best_for":"<=8 words","tradeoff":"<=12 words vs the audited product",'
        '"reliability_note":"<=12 words","reliability_score":75,"price_tier":"Cheaper|Similar|Higher"}]}'
    )
    try:
        resp = await _generate_with_model_fallback(
            client=client,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
                max_output_tokens=600,
            ),
        )
        raw_text = _extract_non_thought_text(resp)
        if not raw_text:
            return []
        parsed = _extract_json_object(raw_text)
        return _filter_and_resolve_alternatives(
            parsed.get("alternatives"),
            registry,
            current_title=req.title,
        )
    except Exception as exc:
        logger.debug("Similar-products rescue call failed: %s", exc)
        return []


_PRO_SIGNAL_RE = re.compile(
    r"\b(?:great|good|love|loved|comfortable|solid|excellent|impressive|smooth|fast|"
    r"worth|value|amazing|best|sturdy|quiet|crisp|reliable|recommend|happy|nice|superb|clear)\b",
    re.IGNORECASE,
)
_CON_SIGNAL_RE = re.compile(
    r"\b(?:issue|issues|problem|problems|broke|broken|crack\w*|creak\w*|snapped|peel\w*|"
    r"drain\w*|heat\w*|overheat\w*|throttl\w*|hot|noisy|fan\s+noise|blower\s+noise|wind\s+noise|"
    r"loud|poor|weak|bad|worst|mediocre|disappoint\w*|lag\w*|stutter\w*|slow|short|tight|"
    r"uncomfortable|return\w*|refund|defect\w*|faulty|fail\w*|complaint\w*|flimsy|cheap|"
    r"leak\w*|irritat\w*|breakout\w*|bloatware|buggy|disconnect\w*)\b",
    re.IGNORECASE,
)


def _synthesize_fallback_pros_cons(
    ordered_sources: list[VerifiedSource],
    category: str = "general_goods",
    seller_safety: SellerSafety | None = None,
) -> tuple[list[CitedPoint], list[CitedPoint]]:
    """Deterministically extract cited Pros and Cons with accurate contextual feature titles."""
    pros: list[CitedPoint] = []
    cons: list[CitedPoint] = []
    used_pro_ids: set[str] = set()
    used_con_ids: set[str] = set()
    used_pro_titles: set[str] = set()
    used_con_titles: set[str] = set()

    for src in ordered_sources:
        text = re.sub(r"\s+", " ", (src.excerpt or src.title or "").strip())
        if len(text) < 20 or not src.url:
            continue
        cit = SourceCitation(
            source_id=src.source_id,
            label=src.community or src.platform,
            url=src.url,
            platform=src.platform,
        )
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 18]
        if not sentences:
            sentences = [text]

        if len(cons) < 3 and src.source_id not in used_con_ids:
            con_sent = next((s for s in sentences if _CON_SIGNAL_RE.search(s)), "")
            if con_sent:
                used_con_ids.add(src.source_id)
                con_title = _infer_contextual_feature_title(
                    con_sent, category, "con", used_con_titles
                )
                used_con_titles.add(con_title.lower())
                cons.append(
                    CitedPoint(
                        title=con_title,
                        detail=_clamp_chars(con_sent, 150),
                        severity="medium",
                        source_ids=[src.source_id],
                        citations=[cit],
                        platforms=[_origin_label(src)],
                        mention_count=1,
                    )
                )

        if len(pros) < 3 and src.source_id not in used_pro_ids:
            pro_sent = next(
                (s for s in sentences if _PRO_SIGNAL_RE.search(s) and not _CON_SIGNAL_RE.search(s)),
                "",
            )
            if not pro_sent:
                pro_sent = next((s for s in sentences if _PRO_SIGNAL_RE.search(s)), "")
            if pro_sent:
                used_pro_ids.add(src.source_id)
                pro_title = _infer_contextual_feature_title(
                    pro_sent, category, "pro", used_pro_titles
                )
                used_pro_titles.add(pro_title.lower())
                pros.append(
                    CitedPoint(
                        title=pro_title,
                        detail=_clamp_chars(pro_sent, 150),
                        severity="low",
                        source_ids=[src.source_id],
                        citations=[cit],
                        platforms=[_origin_label(src)],
                        mention_count=1,
                    )
                )

    if not pros and ordered_sources:
        top_src = ordered_sources[0]
        if top_src.url and (top_src.excerpt or top_src.title):
            txt = re.sub(r"\s+", " ", (top_src.excerpt or top_src.title).strip())
            pro_title = _infer_contextual_feature_title(txt, category, "pro", used_pro_titles)
            pros.append(
                CitedPoint(
                    title=pro_title,
                    detail=_clamp_chars(txt, 150),
                    severity="low",
                    source_ids=[top_src.source_id],
                    citations=[
                        SourceCitation(
                            source_id=top_src.source_id,
                            label=top_src.community or top_src.platform,
                            url=top_src.url,
                            platform=top_src.platform,
                        )
                    ],
                )
            )

    if not cons and seller_safety and seller_safety.warnings:
        for w in seller_safety.warnings[:2]:
            cons.append(
                CitedPoint(
                    title="Seller & Return Policy",
                    detail=_clamp_chars(w, 150),
                    severity="medium",
                    source_ids=[],
                    citations=[],
                )
            )

    return pros, cons


def _parse_cited_points(
    raw_items: Any,
    registry: dict[str, VerifiedSource],
    *,
    category: str,
    kind: str,
    default_sev: str = "medium",
) -> list[CitedPoint]:
    if not isinstance(raw_items, list):
        return []
    out: list[CitedPoint] = []
    used_titles: set[str] = set()

    for item in raw_items[:5]:
        if isinstance(item, str) and item.strip():
            raw_title = ""
            detail = item.strip()[:220]
            raw_ids: Any = []
            sev = default_sev
        elif isinstance(item, dict):
            raw_title = str(
                item.get("title")
                or item.get("feature")
                or item.get("issue")
                or item.get("complaint")
                or item.get("point")
                or ""
            )
            detail = re.sub(
                r"\s+",
                " ",
                str(
                    item.get("detail")
                    or item.get("summary")
                    or item.get("description")
                    or item.get("text")
                    or ""
                ).strip(),
            )[:240]
            raw_ids = item.get("source_ids") or item.get("sources")
            raw_sev = str(item.get("severity") or default_sev).strip().lower()
            sev = raw_sev if raw_sev in {"high", "medium", "low"} else default_sev
        else:
            continue

        if not raw_title.strip() and not detail:
            continue

        clean_title = _normalize_feature_title(
            raw_title, detail or raw_title, category, kind, used_titles
        )
        sids, citations, _ = _resolve_citations(
            raw_ids, registry, fallback_text=f"{clean_title} {detail}"
        )
        out.append(
            CitedPoint(
                title=clean_title,
                detail=detail or clean_title,
                severity=sev,  # type: ignore[arg-type]
                source_ids=sids,
                citations=citations,
                platforms=_platform_labels(sids, registry),
                mention_count=len(sids),
            )
        )
    return out


def _rank_points(points: list[CitedPoint], *, by_severity: bool) -> list[CitedPoint]:
    """Most-corroborated points first (distinct sources, then distinct platforms)."""
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(
        points,
        key=lambda p: (
            -len(p.platforms),
            -p.mention_count,
            sev_rank.get(p.severity, 1) if by_severity else 0,
        ),
    )


def _titles_phrase(points: list[CitedPoint], limit: int = 3) -> str:
    titles = [p.title for p in points[:limit] if p.title]
    if not titles:
        return ""
    if len(titles) == 1:
        return titles[0].lower()
    return ", ".join(t.lower() for t in titles[:-1]) + f" and {titles[-1].lower()}"


def _normalize_audit_dict(
    raw: dict[str, Any],
    registry: dict[str, VerifiedSource],
    ordered_sources: list[VerifiedSource],
    *,
    category: str,
    current_title: str = "",
    seller_safety: SellerSafety | None = None,
    alternative_hints: list[dict[str, Any]] | None = None,
) -> AuditResponse:
    raw_score = raw.get("truth_score", 65)
    try:
        score = max(0, min(100, int(round(float(raw_score)))))
    except Exception:
        score = 65

    raw_verdict = str(raw.get("verdict") or "").strip().upper()
    if raw_verdict not in {"BUY", "CAUTION", "SKIP"}:
        verdict = "BUY" if score >= 75 else ("CAUTION" if score >= 50 else "SKIP")
    else:
        verdict = raw_verdict

    pros = _parse_cited_points(
        raw.get("users_appreciate") or raw.get("pros") or raw.get("main_features_appreciated"),
        registry,
        category=category,
        kind="pro",
        default_sev="low",
    )
    cons = _parse_cited_points(
        raw.get("users_complain") or raw.get("cons") or raw.get("main_complaints"),
        registry,
        category=category,
        kind="con",
        default_sev="medium",
    )
    if not pros or not cons:
        fb_pros, fb_cons = _synthesize_fallback_pros_cons(
            ordered_sources, category=category, seller_safety=seller_safety
        )
        if not pros:
            pros = fb_pros
        if not cons:
            cons = fb_cons
    pros = _rank_points(pros, by_severity=False)[:4]
    cons = _rank_points(cons, by_severity=True)[:4]

    appreciate_summary = re.sub(r"\s+", " ", str(raw.get("appreciate_summary") or "").strip())
    if not appreciate_summary and pros:
        appreciate_summary = f"Users appreciate the {_titles_phrase(pros)}."
    complaint_summary = re.sub(r"\s+", " ", str(raw.get("complaint_summary") or "").strip())
    if not complaint_summary and cons:
        complaint_summary = f"Users complain about {_titles_phrase(cons)}."
    store_review_summary = re.sub(r"\s+", " ", str(raw.get("store_review_summary") or "").strip())

    markers: list[ClaimMarker] = []
    for m in (raw.get("claim_markers") or [])[:5]:
        if not isinstance(m, dict):
            continue
        status = str(m.get("status") or "caveated").strip().lower()
        if status not in {"false", "caveated", "verified"}:
            status = "caveated"
        exact = re.sub(r"\s+", " ", str(m.get("exact_page_text") or "").strip())
        note = re.sub(r"\s+", " ", str(m.get("reality_note") or "").strip())
        excerpt = re.sub(r"\s+", " ", str(m.get("evidence_excerpt") or "").strip())
        if not exact:
            continue
        sids, citations, primary_url = _resolve_citations(
            m.get("source_ids"), registry, fallback_text=f"{exact} {note}"
        )
        if not excerpt and sids and sids[0] in registry:
            excerpt = registry[sids[0]].excerpt[:180]
        markers.append(
            ClaimMarker(
                exact_page_text=exact[:240],
                status=status,  # type: ignore[arg-type]
                reality_note=note[:240] or "Check verified owner reports for real-world behavior.",
                evidence_excerpt=excerpt[:220],
                source_url=primary_url,
                source_ids=sids,
                citations=citations,
            )
        )

    llm_notes = raw.get("flagged_sources") or raw.get("source_authenticity_notes")
    updated_sources: list[VerifiedSource] = []
    for src in ordered_sources:
        note_str = ""
        if isinstance(llm_notes, dict):
            note_str = str(
                llm_notes.get(src.source_id) or llm_notes.get(src.source_id.lower()) or ""
            ).strip()[:160]
        updated_sources.append(src.model_copy(update={"llm_authenticity_note": note_str}))

    briefing = _clean_briefing_text(
        str(raw.get("live_briefing") or raw.get("audio_summary") or ""),
        220,
    )
    headline = _clamp_words(
        _GENERIC_FILLER_RE.sub("", str(raw.get("verdict_headline") or "")).strip()
        or briefing,
        14,
    )
    claims_summary = _clamp_words(str(raw.get("claims_summary") or ""), 18)

    alternatives = _filter_and_resolve_alternatives(
        raw.get("alternatives"),
        registry,
        current_title=current_title,
        alternative_hints=alternative_hints,
    )

    return AuditResponse.model_validate(
        {
            "verdict": verdict,
            "verdict_headline": headline,
            "claims_summary": claims_summary,
            "appreciate_summary": _clamp_words(appreciate_summary, 34),
            "complaint_summary": _clamp_words(complaint_summary, 34),
            "store_review_summary": _clamp_words(store_review_summary, 50),
            "live_briefing": briefing,
            "truth_score": score,
            "pros": pros,
            "cons": cons,
            "claim_markers": markers,
            "alternatives": alternatives,
            "verified_sources": updated_sources,
            "audio_summary": briefing,
            "cached": False,
        }
    )


def _build_fallback_audit(
    req: AuditRequest,
    registry: dict[str, VerifiedSource],
    ordered_sources: list[VerifiedSource],
    telemetry: Telemetry,
    seller_safety: SellerSafety,
    source_breakdown: SourceBreakdown,
    store_offers: list[PriceOffer],
    price_verdict: str,
    alternative_hints: list[dict[str, Any]] | None = None,
) -> AuditResponse:
    """Return a clean, populated deterministic AuditResponse if Gemini is unavailable."""
    clean_title, clean_bullets = clean_listing_inputs(req.title, req.bullets)
    raw_claims = clean_bullets if clean_bullets else [clean_title or "Primary listing claim"]

    claim_markers: list[ClaimMarker] = []
    for idx, claim_text in enumerate(raw_claims[:4]):
        sids, citations, primary_url = _resolve_citations([], registry, fallback_text=claim_text)
        if _EXAGGERATED_CLAIM_RE.search(claim_text):
            status = "false"
            reality_note = "Marketing superlative requires verification against real owner reports."
        elif idx == 0:
            status = "verified"
            reality_note = "Core listed specification appears consistent with product class."
        else:
            status = "caveated"
            reality_note = "Real-world performance varies by usage; inspect verified discussions."
        claim_markers.append(
            ClaimMarker(
                exact_page_text=claim_text,
                status=status,  # type: ignore[arg-type]
                reality_note=reality_note,
                evidence_excerpt=registry[sids[0]].excerpt[:160] if sids and sids[0] in registry else "",
                source_url=primary_url,
                source_ids=sids,
                citations=citations,
            )
        )

    short_title = (clean_title or "this product").split("(")[0].strip()[:44]
    live_briefing = _clamp_chars(
        f"Caution on {short_title}: collected {len(ordered_sources)} verified sources, but live AI synthesis was temporarily unavailable.",
        220,
    )
    resolved_category = detect_product_category(req.title, req.bullets, req.url)
    fb_pros, fb_cons = _synthesize_fallback_pros_cons(
        ordered_sources, category=resolved_category, seller_safety=seller_safety
    )
    fb_alts = _filter_and_resolve_alternatives(
        [], registry, current_title=req.title, alternative_hints=alternative_hints
    )

    fb_appreciate_summary = (
        f"Users appreciate the {_titles_phrase(fb_pros)}." if fb_pros else ""
    )
    fb_complaint_summary = (
        f"Users complain about {_titles_phrase(fb_cons)}." if fb_cons else ""
    )

    fallback = AuditResponse(
        verdict="CAUTION",
        verdict_headline=_clamp_words(
            f"Caution on {short_title}: live AI synthesis temporarily unavailable", 12
        ),
        claims_summary="Live AI synthesis was unavailable; showing deterministic highlights from verified reviews.",
        appreciate_summary=fb_appreciate_summary,
        complaint_summary=fb_complaint_summary,
        store_review_summary=price_verdict,
        live_briefing=live_briefing,
        truth_score=60,
        telemetry=telemetry,
        pros=fb_pros,
        cons=fb_cons,
        claim_markers=claim_markers,
        seller_safety=seller_safety,
        alternatives=fb_alts,
        price_comparison=store_offers,
        store_comparisons=store_offers,
        price_safety_verdict=price_verdict,
        verified_sources=ordered_sources,
        source_breakdown=source_breakdown,
        audio_summary=live_briefing,
        cached=False,
    )
    fallback._is_fallback = True
    return fallback


async def _generate_audit_json_with_fallback(
    client: genai.Client,
    contents: str,
    config: types.GenerateContentConfig,
) -> dict[str, Any]:
    """Call Gemini models in priority order (+ dynamic discovery on 404) and parse JSON."""
    global _WORKING_GEMINI_MODEL, _LAST_GEMINI_ERROR

    ordered: list[str] = []
    for m in (_WORKING_GEMINI_MODEL, *GEMINI_MODEL_CANDIDATES, *_DISCOVERED_GEMINI_MODELS):
        if m and m not in ordered:
            ordered.append(m)

    last_exc: Exception | None = None
    for model_id in ordered:
        try:
            response = await client.aio.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            raw_text = _extract_non_thought_text(response)
            if not raw_text.strip():
                raise RuntimeError(f"Empty response from {model_id}")
            parsed = _extract_json_object(raw_text)
            _WORKING_GEMINI_MODEL = model_id
            _LAST_GEMINI_ERROR = ""
            return parsed
        except Exception as exc:
            last_exc = exc
            _LAST_GEMINI_ERROR = f"{model_id}: {type(exc).__name__}: {exc}"
            logger.warning("Gemini JSON audit failed on '%s': %s", model_id, exc)
            if _WORKING_GEMINI_MODEL == model_id:
                _WORKING_GEMINI_MODEL = None

    discovered = await _discover_available_flash_models(client)
    for model_id in discovered:
        if model_id in ordered:
            continue
        try:
            response = await client.aio.models.generate_content(
                model=model_id,
                contents=contents,
                config=config,
            )
            raw_text = _extract_non_thought_text(response)
            if not raw_text.strip():
                raise RuntimeError(f"Empty response from {model_id}")
            parsed = _extract_json_object(raw_text)
            _WORKING_GEMINI_MODEL = model_id
            _LAST_GEMINI_ERROR = ""
            return parsed
        except Exception as exc:
            last_exc = exc
            _LAST_GEMINI_ERROR = f"{model_id}: {type(exc).__name__}: {exc}"
            logger.warning("Discovered Gemini model '%s' failed: %s", model_id, exc)

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini model candidates configured.")


async def synthesize_audit(
    req: AuditRequest,
    evidence: list[dict[str, Any]],
    telemetry: Telemetry,
    seller_safety: SellerSafety,
    source_breakdown: SourceBreakdown | None = None,
    trusted_store_prices: list[dict[str, Any]] | None = None,
    store_reviews: list[dict[str, Any]] | None = None,
    alternative_hints: list[dict[str, Any]] | None = None,
) -> AuditResponse:
    """Synthesize a source-cited AuditResponse via Gemini with contextual titles & similar products."""
    breakdown = source_breakdown or SourceBreakdown()
    if store_reviews:
        breakdown = breakdown.model_copy(update={"stores": len(store_reviews)})
    resolved_category = detect_product_category(req.title, req.bullets, req.url)
    effective_req = req.model_copy(update={"product_category": resolved_category})

    registry, ordered_sources = _build_source_registry(evidence, store_reviews)
    store_offers, price_verdict = _build_store_comparisons(effective_req, trusted_store_prices)

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        logger.warning("GEMINI_API_KEY is not set; returning fallback audit.")
        return _build_fallback_audit(
            effective_req,
            registry,
            ordered_sources,
            telemetry,
            seller_safety,
            breakdown,
            store_offers,
            price_verdict,
            alternative_hints=alternative_hints,
        )

    prompt = _build_audit_prompt(
        req=effective_req,
        sources=ordered_sources,
        telemetry=telemetry,
        seller_safety=seller_safety,
        store_offers=store_offers,
        alternative_hints=alternative_hints,
    )

    config = types.GenerateContentConfig(
        system_instruction=_SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
        temperature=0.2,
        max_output_tokens=_MAX_OUTPUT_TOKENS,
    )

    client = genai.Client(api_key=api_key)
    try:
        raw_dict = await _generate_audit_json_with_fallback(
            client=client,
            contents=prompt,
            config=config,
        )
        audit = _normalize_audit_dict(
            raw_dict,
            registry,
            ordered_sources,
            category=resolved_category,
            current_title=effective_req.title,
            seller_safety=seller_safety,
            alternative_hints=alternative_hints,
        )
    except Exception as exc:
        traceback.print_exc()
        logger.warning("Gemini audit synthesis failed (%s); returning fallback.", exc)
        return _build_fallback_audit(
            effective_req,
            registry,
            ordered_sources,
            telemetry,
            seller_safety,
            breakdown,
            store_offers,
            price_verdict,
            alternative_hints=alternative_hints,
        )

    # Guarantee Similar Products are populated even if primary JSON returned < 2 alternatives
    final_alts = list(audit.alternatives)
    if len(final_alts) < 2:
        existing_names = {a.product_name.lower() for a in final_alts}
        rescued = await _rescue_similar_products(
            client, effective_req, resolved_category, existing_names, registry
        )
        for alt in rescued:
            if alt.product_name.lower() not in existing_names:
                existing_names.add(alt.product_name.lower())
                final_alts.append(alt)
            if len(final_alts) >= 3:
                break

    unified_briefing = _clean_briefing_text(
        (audit.live_briefing or "").strip()
        or (audit.audio_summary or "").strip()
        or (audit.verdict_headline or "").strip(),
        240,
    )

    result = audit.model_copy(
        update={
            "verdict_headline": _clamp_words(
                audit.verdict_headline or unified_briefing, 14
            ),
            "claims_summary": _clamp_words(audit.claims_summary, 18),
            "live_briefing": unified_briefing,
            "alternatives": final_alts[:4],
            "price_comparison": store_offers,
            "store_comparisons": store_offers,
            "price_safety_verdict": price_verdict,
            "telemetry": telemetry,
            "seller_safety": seller_safety,
            "source_breakdown": breakdown,
            "audio_summary": unified_briefing,
            "cached": False,
        }
    )
    result._is_fallback = False
    return result


# =========================================================================
# Grounded Follow-up Chat (Uses ALL scraped discussions, reviews & comparisons)
# =========================================================================
_CHAT_SYSTEM_INSTRUCTION = (
    "You are GroundTruth Copilot, a sharp consumer advocate answering a shopper's question "
    "strictly using the scraped Reddit/Quora/forum discussions, cross-store reviews, ratings, "
    "seller safety checks, and listing specs provided. Reply in clear, conversational plain "
    "text (no markdown, no raw URLs, no bullet lists) in 2-3 direct sentences (<=320 chars). "
    "If you reference a finding from a source, mention the community naturally (e.g., 'Reddit owners report...')."
)


def _select_relevant_sources_for_chat(
    user_query: str,
    keywords: list[str],
    sources: list[VerifiedSource],
    max_items: int = 8,
) -> list[VerifiedSource]:
    if not sources:
        return []
    q_tokens = set(re.findall(r"[a-z0-9]{2,}", f"{user_query} {' '.join(keywords)}".lower()))
    scored: list[tuple[float, VerifiedSource]] = []
    for src in sources:
        haystack = f"{src.title} {src.excerpt} {src.community}".lower()
        hits = sum(1 for tok in q_tokens if tok in haystack)
        rank = hits * 10.0 + (src.authenticity_score / 20.0)
        scored.append((rank, src))
    scored.sort(key=lambda p: p[0], reverse=True)
    return [src for _, src in scored[:max_items]]


def _build_followup_chat_prompt(
    req: ChatRequest,
    cached_audit: AuditResponse | None,
    extra_snippets: list[str],
    relevant_sources: list[VerifiedSource],
) -> str:
    full_title = re.sub(r"\s+", " ", (req.product_title or "").strip())[:180]
    _, clean_bullets = clean_listing_inputs(req.product_title, req.bullets)
    clean_query = re.sub(r"\s+", " ", (req.user_query or "").strip())[:180]
    price_str = f"₹{req.price_inr:,.0f}" if req.price_inr is not None else "Unknown"

    sections: list[str] = []
    if clean_bullets:
        sections.append("LISTING SPECS:\n" + "\n".join(f"- {b}" for b in clean_bullets[:6]))

    if cached_audit is not None:
        pros_str = "; ".join(f"{p.title}: {p.detail}" for p in cached_audit.pros[:4]) or "None"
        cons_str = "; ".join(f"{c.title}: {c.detail}" for c in cached_audit.cons[:4]) or "None"
        alts_str = ", ".join(
            f"{a.product_name} ({a.price_tier}: {a.why_community_prefers_it})"
            for a in cached_audit.alternatives[:3]
        ) or "None"
        stores_str = "; ".join(
            f"{s.store_name}: {s.price_display or 'N/A'}, {s.rating or 'N/A'}/5"
            for s in (cached_audit.store_comparisons or cached_audit.price_comparison)[:4]
        ) or "None"
        seller = cached_audit.seller_safety
        sections.append(
            f"AUDIT SUMMARY: {cached_audit.verdict} ({cached_audit.truth_score}/100)\n"
            f"Briefing: {cached_audit.live_briefing}\n"
            f"Pros: {pros_str}\n"
            f"Cons: {cons_str}\n"
            f"Seller: {seller.seller_name} ({seller.trust_score}/100, {seller.risk_level} risk; warnings={seller.warnings})\n"
            f"Stores: {stores_str}\n"
            f"Alternatives: {alts_str}"
        )

    if relevant_sources:
        src_lines = [
            f"[{s.source_id} | {s.community} | trust={s.authenticity_score}/100]: {s.excerpt[:280]}"
            for s in relevant_sources
        ]
        sections.append("SCRAPED VERIFIED DISCUSSIONS & REVIEWS:\n" + "\n".join(src_lines))

    if extra_snippets:
        trimmed_extras = "\n".join(
            f"- {re.sub(r'\\s+', ' ', s.strip())[:240]}"
            for s in extra_snippets[:3]
            if s and s.strip()
        )
        if trimmed_extras:
            sections.append(f"LIVE EXTRA SEARCH:\n{trimmed_extras}")

    resolved_cat = detect_product_category(req.product_title, req.bullets, req.url)
    profile = _get_category_profile(resolved_cat)

    return (
        f"PRODUCT (category={resolved_cat}): {full_title}\n"
        f"PRICE: {price_str}\n\n"
        f"{chr(10).join(sections)}\n\n"
        f"USER QUESTION: {clean_query}\n\n"
        f"Answer directly in 2-3 clear plain-text sentences (under 320 characters). {profile['forbid']} "
        "Ground your answer strictly in the scraped discussions, reviews, cross-store comparison, and specs above."
    )


def _build_fallback_chat_reply(
    req: ChatRequest,
    cached_audit: AuditResponse | None,
    extra_snippets: list[str],
    relevant_sources: list[VerifiedSource],
) -> str:
    kws = [k.lower() for k in (req.distilled_keywords or []) if k]
    if relevant_sources and kws:
        for src in relevant_sources:
            if any(k in src.excerpt.lower() for k in kws):
                return _clamp_chars(f"From {src.community}: {src.excerpt}", 280)
    if extra_snippets:
        return _clamp_chars(extra_snippets[0], 280)
    if cached_audit is not None:
        if cached_audit.live_briefing:
            return _clamp_chars(cached_audit.live_briefing, 280)
        return _clamp_chars(
            f"Verdict is {cached_audit.verdict} ({cached_audit.truth_score}/100): {cached_audit.verdict_headline}",
            280,
        )
    if req.bullets:
        return _clamp_chars(f"Listed spec: {req.bullets[0]}", 260)
    return "Run an audit on this product first so I can answer using scraped Reddit and store reviews."


async def answer_followup_chat(
    req: ChatRequest,
    cached_audit: AuditResponse | None,
    extra_snippets: list[str] | None = None,
) -> tuple[str, list[SourceCitation]]:
    """Answer a follow-up question grounded in all scraped audit data, returning (reply, citations)."""
    snippets = [s for s in (extra_snippets or []) if s and s.strip()][:3]
    all_sources = list(cached_audit.verified_sources) if cached_audit else []
    relevant_sources = _select_relevant_sources_for_chat(
        req.user_query, req.distilled_keywords, all_sources, max_items=8
    )
    citations = [
        SourceCitation(
            source_id=s.source_id,
            label=s.community or s.platform,
            url=s.url,
            platform=s.platform,
        )
        for s in relevant_sources[:3]
        if s.url
    ]

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return (
            _build_fallback_chat_reply(req, cached_audit, snippets, relevant_sources),
            citations,
        )

    prompt = _build_followup_chat_prompt(req, cached_audit, snippets, relevant_sources)
    base_config = types.GenerateContentConfig(
        system_instruction=_CHAT_SYSTEM_INSTRUCTION,
        temperature=0.2,
        max_output_tokens=1024,
    )

    try:
        client = genai.Client(api_key=api_key)
        response = await _generate_with_model_fallback(
            client=client,
            contents=prompt,
            config=base_config,
        )
        raw_reply = _extract_non_thought_text(response)
        if not raw_reply:
            return (
                _build_fallback_chat_reply(req, cached_audit, snippets, relevant_sources),
                citations,
            )
        plain_reply = re.sub(r"[*_`#>-]+", " ", raw_reply)
        final_reply = _clamp_chars(plain_reply, 320)
        return (
            final_reply or _build_fallback_chat_reply(req, cached_audit, snippets, relevant_sources),
            citations,
        )
    except Exception as exc:
        traceback.print_exc()
        logger.warning("Gemini follow-up chat failed (%s); using fallback.", exc)
        return (
            _build_fallback_chat_reply(req, cached_audit, snippets, relevant_sources),
            citations,
        )


# =========================================================================
# ElevenLabs TTS with Automatic Default Voice Fallback (JBFqnCBsd6RMkjVDRZzb)
# =========================================================================
async def _stream_elevenlabs_bytes(
    client: AsyncElevenLabs,
    *,
    voice_id: str,
    text: str,
    language_code: str = "",
) -> bytes:
    voice_settings = VoiceSettings(
        stability=0.45,
        similarity_boost=0.80,
        style=0.20,
        use_speaker_boost=True,
    )
    convert_kwargs: dict[str, Any] = {
        "voice_id": voice_id,
        "text": text,
        "model_id": ELEVENLABS_MODEL_ID,
        "output_format": ELEVENLABS_OUTPUT_FORMAT,
        "voice_settings": voice_settings,
    }
    if language_code:
        convert_kwargs["language_code"] = language_code

    audio_stream = client.text_to_speech.convert(**convert_kwargs)
    if isinstance(audio_stream, (bytes, bytearray)):
        audio_bytes = bytes(audio_stream)
    elif hasattr(audio_stream, "__aiter__"):
        buf = bytearray()
        async for chunk in audio_stream:
            if chunk:
                buf.extend(chunk)
        audio_bytes = bytes(buf)
    else:
        audio_bytes = b"".join(chunk for chunk in audio_stream if chunk)

    if not audio_bytes:
        raise RuntimeError("ElevenLabs returned an empty audio stream.")
    return audio_bytes


async def generate_voice_audio(text: str, language: str = "en") -> bytes:
    """Convert text to MP3 bytes via ElevenLabs Flash v2.5 with default voice fallback."""
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is not set in backend/.env.")

    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Cannot generate audio from empty text.")

    spoken_text = re.sub(r"₹\s*([0-9][0-9,]*(?:\.[0-9]+)?)", r"\1 rupees", clean_text)
    spoken_text = spoken_text.replace("₹", "rupees ")
    spoken_text = re.sub(
        r"\bRs\.?\s*([0-9][0-9,]*(?:\.[0-9]+)?)",
        r"\1 rupees",
        spoken_text,
        flags=re.IGNORECASE,
    )
    spoken_text = re.sub(r"\bEMI\b", "E M I", spoken_text)
    spoken_text = re.sub(r"\bOTP\b", "O T P", spoken_text)
    spoken_text = re.sub(r"\bIMEI\b", "I M E I", spoken_text)
    spoken_text = re.sub(r"\s+", " ", spoken_text).strip()[:600]

    configured_voice = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    voice_candidates = list(
        dict.fromkeys(
            v for v in (configured_voice, DEFAULT_ELEVENLABS_VOICE_ID) if v
        )
    )
    clean_lang = (language or "").strip().lower()
    client = AsyncElevenLabs(api_key=api_key)

    last_exc: Exception | None = None
    for idx, voice_id in enumerate(voice_candidates):
        try:
            return await _stream_elevenlabs_bytes(
                client,
                voice_id=voice_id,
                text=spoken_text,
                language_code=clean_lang if idx == 0 else "",
            )
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "ElevenLabs TTS attempt failed with voice_id=%s: %s", voice_id, exc
            )
            err_lower = str(exc).lower()
            if "401" in err_lower or "invalid_api_key" in err_lower or "quota_exceeded" in err_lower:
                break

    raise RuntimeError(f"ElevenLabs synthesis failed: {last_exc}")
