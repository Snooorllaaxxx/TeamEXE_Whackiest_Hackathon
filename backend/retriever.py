import asyncio
import html
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

try:
    from backend.filter import compute_product_match
except ImportError:
    from filter import compute_product_match

logger = logging.getLogger(__name__)

# Load backend/.env reliably regardless of current working directory.
load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()

ARCTIC_SHIFT_POSTS_URL = "https://arctic-shift.photon-reddit.com/api/posts/search"
ARCTIC_SHIFT_TREE_URL = "https://arctic-shift.photon-reddit.com/api/comments/tree"
ARCTIC_SHIFT_COMMENTS_URL = "https://arctic-shift.photon-reddit.com/api/comments/search"
REDDIT_SEARCH_URL = "https://www.reddit.com/search.json"
REDDIT_COMMENTS_URL = "https://www.reddit.com/comments/{post_id}.json"
REDDIT_USER_ABOUT_URL = "https://www.reddit.com/user/{author}/about.json"
HN_ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"
STACKEXCHANGE_SEARCH_URL = "https://api.stackexchange.com/2.3/search/advanced"
EXA_SEARCH_URL = "https://api.exa.ai/search"

# Note: Arctic Shift rejects 'permalink' in fields (HTTP 400); canonical URLs are built from subreddit+id+link_id
COMMENT_FIELDS = (
    "id,body,score,created_utc,subreddit,author,link_id,parent_id,controversiality"
)
POST_FIELDS = (
    "id,title,selftext,score,num_comments,created_utc,subreddit,author"
)
USER_AGENT = "GroundTruth-ConsumerAudit/2.2 (by /u/groundtruth_audit)"
REQUEST_TIMEOUT_SECONDS = 6.5
DDGS_TIMEOUT_SECONDS = 7.5
AUTHOR_TIMEOUT_SECONDS = 3.0

_ARCTIC_SEM: asyncio.Semaphore | None = None


def _get_arctic_sem() -> asyncio.Semaphore:
    global _ARCTIC_SEM
    if _ARCTIC_SEM is None:
        _ARCTIC_SEM = asyncio.Semaphore(2)
    return _ARCTIC_SEM

# Strict Reddit discussion URL validation: MUST contain /r/{sub}/comments/{post_id}/...
_VALID_REDDIT_URL_RE = re.compile(
    r"^https://www\.reddit\.com/r/[A-Za-z0-9_]+/comments/[a-z0-9]{4,12}(?:/.*)?$",
    re.IGNORECASE,
)

# In-memory TTL cache for Reddit author profiles (1 hour TTL).
_AUTHOR_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_AUTHOR_CACHE_TTL_SECONDS = 3600.0

_SPEC_PAREN_RE = re.compile(
    r"\b(?:gb|tb|mb|ram|rom|storage|mah|hz|inch|cm|mm|mp|watt|w|kg|pack|edition|"
    r"black|white|blue|gray|grey|silver|gold|green|red|pink|purple|orange|titanium|"
    r"midnight|starlight|obsidian|graphite|onyx|phantom|cosmic|emerald|pearl)\b",
    re.IGNORECASE,
)

_PROMO_TAIL_RE = re.compile(
    r"\b(?:with\s+no\s+cost\s+emi|no\s+cost\s+emi|with\s+exchange|additional\s+exchange|"
    r"bank\s+offer|combo\s+offer|free\s+delivery|limited\s+edition|new\s+launch|"
    r"latest\s+model|best\s+seller|amazon\s+special)\b.*$",
    re.IGNORECASE,
)

_MID_MARKETING_CUT_RE = re.compile(
    r"\b(?:designed\s+by|powered\s+by|engineered\s+by|from\s+the\s+house\s+of|made\s+with|"
    r"wireless\s+industry|industry[- ]leading|active\s+noise\s+cancell\w*|"
    r"noise\s+cancell\w*|true\s+wireless|bluetooth\s+(?:over|in|on|head|ear|speaker)|"
    r"over[- ]ear|in[- ]ear|on[- ]ear|with\s+\d+\s*mics?|with\s+mic|hd\s+sound|"
    r"fast\s+charging|flagship|all[- ]new|ultra[- ]lightweight|for\s+men|for\s+women|"
    r"single\s+seater|two\s+seater|three\s+seater|durable\s+spring)\b.*$",
    re.IGNORECASE,
)

_TRAILING_FILLER_RE = re.compile(
    r"(?:\b(?:5g|4g|lte|ai|volte|dual\s+sim|unlocked|smartphone|mobile\s+phone|mobile|"
    r"wireless|bluetooth|true\s+wireless|tws|active\s+noise\s+cancelling|anc|"
    r"over[- ]ear|in[- ]ear|on[- ]ear|gaming\s+laptop|thin\s+and\s+light)\b\s*)+$",
    re.IGNORECASE,
)

_TRAILING_DANGLING_WORDS = {
    "by", "with", "for", "of", "in", "on", "to", "from", "the", "and", "or", "at", "a", "an",
    "designed", "powered", "engineered", "durable", "premium", "original", "latest",
}

_VARIANT_TIER_WORDS = {
    "pro", "plus", "ultra", "max", "mini", "lite", "air", "fe", "se", "neo",
    "ce", "gt", "xl", "fold", "flip", "ti", "super", "studio", "extreme", "edge",
}

_STOPWORDS = {"with", "for", "the", "and", "from", "new", "by", "of", "in", "on"}

_ALT_INTENT_RE = re.compile(
    r"\b(?:alternative|alternatives|instead\s+of|better\s+than|worth\s+it\s+or|"
    r"versus|\bvs\.?\b|switched\s+to|compare|comparison)\b",
    re.IGNORECASE,
)

_AGREE_REPLY_RE = re.compile(
    r"\b(?:i\s+agree|agreed|100%|same\s+here|same\s+issue|same\s+experience|"
    r"can\s+confirm|confirmed|spot\s+on|exactly|second\s+this|this\s+is\s+true|"
    r"happened\s+to\s+me|can\s+vouch|accurate|plus\s+one|\+1|totally\s+agree|"
    r"my\s+unit\s+also|mine\s+does\s+the\s+same)\b",
    re.IGNORECASE,
)

_DISAGREE_REPLY_RE = re.compile(
    r"\b(?:disagree|not\s+true|false|wrong|actually\s+no|mine\s+doesn'?t|"
    r"never\s+had\s+this|no\s+issues?\s+with\s+mine|misleading|nonsense|bullshit|"
    r"shill|fake\s+review|paid\s+shill|completely\s+opposite|that'?s\s+not\s+accurate)\b",
    re.IGNORECASE,
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")

_BRAND_SUBREDDIT_MAP: tuple[tuple[str, list[str]], ...] = (
    ("oneplus", ["oneplus", "GadgetsIndia", "IndiaTech"]),
    ("iphone", ["iphone", "apple", "GadgetsIndia"]),
    ("airpods", ["airpods", "headphones", "apple"]),
    ("macbook", ["macbook", "macbookpro", "laptops"]),
    ("ipad", ["ipad", "apple"]),
    ("pixel", ["GooglePixel", "Smartphones"]),
    ("samsung", ["samsung", "Smartphones", "GadgetsIndia"]),
    ("galaxy", ["samsung", "Smartphones", "GadgetsIndia"]),
    ("sony", ["sonyheadphones", "headphones", "audio"]),
    ("bose", ["bose", "headphones"]),
    ("sennheiser", ["sennheiser", "headphones"]),
    ("jbl", ["JBL", "headphones", "Bluetooth_Speakers"]),
    ("nothing", ["NothingTech", "GadgetsIndia", "Smartphones"]),
    ("xiaomi", ["Xiaomi", "GadgetsIndia", "Smartphones"]),
    ("redmi", ["Xiaomi", "GadgetsIndia", "Smartphones"]),
    ("poco", ["PocoPhones", "GadgetsIndia", "Smartphones"]),
    ("motorola", ["motorola", "Smartphones", "GadgetsIndia"]),
    ("moto ", ["motorola", "Smartphones", "GadgetsIndia"]),
    ("realme", ["Realme", "GadgetsIndia", "IndiaTech"]),
    ("iqoo", ["GadgetsIndia", "IndiaTech", "Smartphones"]),
    ("vivo", ["GadgetsIndia", "IndiaTech", "Smartphones"]),
    ("oppo", ["GadgetsIndia", "IndiaTech", "Smartphones"]),
    ("thinkpad", ["thinkpad", "laptops"]),
    ("legion", ["LenovoLegion", "GamingLaptops", "LaptopDealsIndia"]),
    ("lenovo", ["Lenovo", "laptops", "LaptopDealsIndia"]),
    ("asus", ["ASUS", "GamingLaptops", "LaptopDealsIndia"]),
    ("acer", ["Acer", "GamingLaptops", "LaptopDealsIndia"]),
    ("hp ", ["Hewlett_Packard", "laptops", "LaptopDealsIndia"]),
    ("dell", ["Dell", "laptops", "LaptopDealsIndia"]),
    ("msi", ["MSILaptops", "GamingLaptops"]),
    ("garmin", ["Garmin", "smartwatch"]),
    ("dyson", ["dyson", "VacuumCleaners"]),
    ("nike", ["Sneakers", "RunningShoeGeeks"]),
    ("adidas", ["Sneakers", "RunningShoeGeeks"]),
    ("asics", ["RunningShoeGeeks", "Sneakers"]),
    ("new balance", ["NewBalance", "RunningShoeGeeks", "Sneakers"]),
    ("minimalist", ["IndianSkincareAddicts", "SkincareAddiction"]),
    ("cerave", ["SkincareAddiction", "IndianSkincareAddicts"]),
    ("ordinary", ["SkincareAddiction", "IndianSkincareAddicts"]),
    ("boat", ["GadgetsIndia", "headphones", "Earbuds"]),
)

_SE_DOMAIN_MAP: list[tuple[tuple[str, ...], list[str]]] = [
    (
        (
            "headphone", "earbud", "earphone", "speaker", "soundbar",
            "microphone", "mic", "audio", "dac", "amplifier", "iem",
            "tws", "anc", "wh-1000", "wf-1000",
        ),
        ["sound", "superuser"],
    ),
    (
        ("camera", "lens", "dslr", "mirrorless", "tripod", "canon", "nikon", "fujifilm", "gopro"),
        ["photo"],
    ),
    (
        ("espresso", "coffee", "air fryer", "blender", "cookware", "skillet", "oven", "microwave", "kettle"),
        ["cooking"],
    ),
    (
        ("treadmill", "dumbbell", "barbell", "fitness", "garmin", "running shoe", "gym"),
        ["fitness"],
    ),
    (
        ("bicycle", "bike", "ebike", "e-bike", "cycling", "shimano", "helmet"),
        ["bicycles"],
    ),
    (
        ("drill", "power tool", "thermostat", "pressure washer", "vacuum", "inverter", "air conditioner"),
        ["diy"],
    ),
    (
        (
            "laptop", "macbook", "thinkpad", "monitor", "router", "keyboard", "mouse",
            "ssd", "gpu", "cpu", "motherboard", "phone", "smartphone", "iphone",
            "android", "oneplus", "galaxy", "pixel", "charger", "usb",
        ),
        ["superuser", "electronics"],
    ),
]

_COOLING_APPLIANCE_RE = re.compile(
    r"\b(?:air\s*cooler|desert\s*cooler|tower\s*cooler|personal\s*cooler|room\s*cooler|"
    r"window\s*ac|split\s*ac|inverter\s*ac|portable\s*ac|air\s*conditioner|"
    r"ceiling\s*fan|pedestal\s*fan|table\s*fan|wall\s*fan|exhaust\s*fan|bldc\s*fan|"
    r"tower\s*fan|honeycomb\s*pad|air\s*throw|ton\s*\d\s*star\s*(?:inverter\s*)?(?:split|window)?\s*ac)\b",
    re.IGNORECASE,
)

_PC_COOLER_GUARD_RE = re.compile(
    r"\b(?:cpu\s*cooler|laptop\s*cool(?:er|ing\s*pad)|liquid\s*cooler|aio\s*cooler|heatsink)\b",
    re.IGNORECASE,
)

_HOME_APPLIANCE_RE = re.compile(
    r"\b(?:refrigerator|fridge|washing\s*machine|washer\s*dryer|microwave|air\s*fryer|"
    r"air\s*purifier|water\s*purifier|ro\s*purifier|mixer\s*grinder|juicer\s*mixer|"
    r"induction\s*cooktop|dishwasher|vacuum\s*cleaner|robot\s*vacuum|geyser|"
    r"water\s*heater|room\s*heater|steam\s*iron|dry\s*iron|electric\s*kettle|"
    r"toaster|otg\s*oven|kitchen\s*chimney|coffee\s*maker|espresso\s*machine|"
    r"wet\s*grinder|food\s*processor|voltage\s*stabilizer)\b",
    re.IGNORECASE,
)

_FOOTWEAR_APPAREL_RE = re.compile(
    r"\b(?:running\s*shoes?|sports\s*shoes?|walking\s*shoes?|casual\s*shoes?|"
    r"formal\s*shoes?|sneakers?|loafers?|boots|sandals?|slippers?|flip\s*flops?|"
    r"clogs|crocs|footwear|shoes?\b|t-?shirt|polo\s*shirt|jeans|trousers|joggers|"
    r"hoodie|sweatshirt|jacket|blazer|kurta|kurti|saree|lehenga|backpack|luggage|"
    r"suitcase|trolley\s*bag|sunglasses)\b",
    re.IGNORECASE,
)

_BEAUTY_PERSONAL_CARE_RE = re.compile(
    r"\b(?:serum|sunscreen|moisturi[sz]er|cleanser|face\s*wash|facewash|toner|"
    r"retinol|niacinamide|salicylic|hyaluronic|glycolic|spf\s*\d+|shampoo|"
    r"conditioner|hair\s*(?:oil|mask|dryer|straightener)|body\s*(?:lotion|wash)|"
    r"perfume|deodorant|fragrance|lipstick|foundation|mascara|skincare|cosmetic|"
    r"whey\s*protein|creatine|multivitamin|supplement|trimmer|shaver|epilator|"
    r"electric\s*toothbrush)\b",
    re.IGNORECASE,
)

_LAPTOP_PC_RE = re.compile(
    r"\b(?:laptop|macbook|notebook|chromebook|ultrabook|gaming\s*laptop|desktop\s*pc|"
    r"mini\s*pc|monitor|graphics\s*card|rtx\s*\d{3,4}|gtx\s*\d{3,4}|radeon|ryzen|"
    r"intel\s*core|motherboard|nvme|internal\s*ssd|external\s*ssd|ddr[45]|"
    r"mechanical\s*keyboard|gaming\s*mouse|wi-?fi\s*router|mesh\s*router)\b",
    re.IGNORECASE,
)

_SMARTPHONE_TABLET_RE = re.compile(
    r"\b(?:smartphone|5g\s*phone|mobile\s*phone|iphone|galaxy\s*[smafz]\d|"
    r"pixel\s*\d|oneplus|redmi|realme|poco\s*[a-z0-9]|iqoo|vivo\s*[a-z0-9]|"
    r"oppo\s*[a-z0-9]|motorola|moto\s*[ge]|nothing\s*phone|ipad|tablet|galaxy\s*tab|kindle)\b",
    re.IGNORECASE,
)

_AUDIO_WEARABLE_RE = re.compile(
    r"\b(?:earbuds?|tws|true\s*wireless|headphones?|headset|earphones?|neckband|"
    r"in-?ear\s*monitor|soundbar|bluetooth\s*speaker|party\s*speaker|smart\s*speaker|"
    r"smart\s*watch|fitness\s*(?:band|tracker)|smart\s*ring|airpods|wh-1000|wf-1000)\b",
    re.IGNORECASE,
)

_CAMERA_TV_RE = re.compile(
    r"\b(?:dslr|mirrorless|action\s*camera|gopro|dash\s*cam|security\s*camera|cctv|"
    r"webcam|camera\s*lens|smart\s*tv|led\s*tv|qled\s*tv|oled\s*tv|4k\s*tv|uhd\s*tv|"
    r"google\s*tv|fire\s*tv|projector)\b",
    re.IGNORECASE,
)

_STORE_SKIP_HOSTS = {
    "amazon.in", "amazon.com", "flipkart.com", "croma.com", "myntra.com",
    "nykaa.com", "reliancedigital.in", "tatacliq.com", "vijaysales.com",
    "bestbuy.com", "walmart.com", "target.com", "youtube.com", "youtu.be",
    "instagram.com", "facebook.com", "pinterest.com", "tiktok.com",
}

_REPUTED_FORUM_LABELS: dict[str, str] = {
    "quora.com": "Quora",
    "head-fi.org": "Head-Fi",
    "rtings.com": "RTINGS",
    "gsmarena.com": "GSMArena",
    "notebookcheck.net": "Notebookcheck",
    "xdaforums.com": "XDA Forums",
    "xda-developers.com": "XDA",
    "techenclave.com": "TechEnclave",
    "team-bhp.com": "Team-BHP",
    "soundguys.com": "SoundGuys",
    "whathifi.com": "What Hi-Fi",
    "techradar.com": "TechRadar",
    "tomshardware.com": "Tom's Hardware",
    "tomsguide.com": "Tom's Guide",
    "theverge.com": "The Verge",
    "wirecutter.com": "Wirecutter",
    "nytimes.com": "Wirecutter",
    "91mobiles.com": "91mobiles",
    "smartprix.com": "Smartprix",
    "mouthshut.com": "MouthShut",
    "trustpilot.com": "Trustpilot",
    "fragrantica.com": "Fragrantica",
    "makeupalley.com": "MakeupAlley",
    "runrepeat.com": "RunRepeat",
}


# =========================================================================
# Product Query, Tokens & Category Utilities
# =========================================================================
def extract_search_query(title: str) -> str:
    """Extract a clean, concise Brand + Model phrase from a noisy e-commerce title."""
    raw = (title or "").strip()
    if not raw:
        return ""

    text = raw.split("|", 1)[0].strip()
    text = _PROMO_TAIL_RE.sub("", text).strip()

    def _strip_paren(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if not inner:
            return " "
        if "," in inner or len(inner) > 6 or _SPEC_PAREN_RE.search(inner):
            return " "
        return f" {inner} "

    text = re.sub(r"\(([^)]*)\)", _strip_paren, text)
    text = re.sub(r"\[([^\]]*)\]", _strip_paren, text)

    for sep in (" - ", " – ", " — ", ",", ";"):
        if sep in text:
            head = text.split(sep, 1)[0].strip()
            if len(head.split()) >= 2:
                text = head

    cut_marketing = _MID_MARKETING_CUT_RE.sub("", text).strip(" -–—,;/")
    if len(cut_marketing.split()) >= 2:
        text = cut_marketing

    stripped = _TRAILING_FILLER_RE.sub("", text).strip(" -–—,;/")
    if len(stripped.split()) >= 2:
        text = stripped

    tokens = re.sub(r"\s+", " ", text).strip(" -–—,;/").split()
    while len(tokens) > 2 and tokens[-1].lower().strip("-.,") in _TRAILING_DANGLING_WORDS:
        tokens.pop()
    if not tokens:
        tokens = re.sub(r"\s+", " ", raw).split()

    return " ".join(tokens[:4])


def extract_product_tokens(title: str) -> tuple[str, list[str], list[str]]:
    """Return (clean_product, core_tokens, variant_tokens) from a product title."""
    clean_product = extract_search_query(title)
    if not clean_product:
        return "", [], []

    raw_tokens = re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?", clean_product)
    core_tokens: list[str] = []
    variant_tokens: list[str] = []

    for tok in raw_tokens:
        low = tok.lower()
        if low in _STOPWORDS:
            continue
        has_digit = any(ch.isdigit() for ch in low)
        if has_digit or low in _VARIANT_TIER_WORDS:
            if low not in variant_tokens:
                variant_tokens.append(low)
        elif len(low) >= 2:
            if low not in core_tokens:
                core_tokens.append(low)

    return clean_product, core_tokens, variant_tokens


def detect_product_category(
    title: str,
    bullets: list[str] | None = None,
    url: str = "",
) -> str:
    """Deterministically classify any e-commerce product into an accurate category."""
    title_text = (title or "").strip()
    url_slug = re.sub(r"[^a-z0-9]+", " ", (url or "").lower())
    bullets_text = " ".join((bullets or [])[:4])
    primary = f"{title_text} {url_slug}"
    combined = f"{primary} {bullets_text}"

    for text in (primary, combined):
        if _PC_COOLER_GUARD_RE.search(text):
            return "laptop_pc"
        if _COOLING_APPLIANCE_RE.search(text):
            return "cooling_appliance"
        if _HOME_APPLIANCE_RE.search(text):
            return "home_appliance"
        if _FOOTWEAR_APPAREL_RE.search(text):
            return "footwear_apparel"
        if _BEAUTY_PERSONAL_CARE_RE.search(text):
            return "beauty_personal_care"
        if _LAPTOP_PC_RE.search(text):
            return "laptop_pc"
        if _SMARTPHONE_TABLET_RE.search(text):
            return "smartphone_tablet"
        if _AUDIO_WEARABLE_RE.search(text):
            return "audio_wearable"
        if _CAMERA_TV_RE.search(text):
            return "camera_tv"

    return "general_goods"


def _select_target_subreddits(
    clean_product: str,
    title: str,
    bullets: list[str] | None = None,
    product_category: str = "general_goods",
) -> list[str]:
    """Select the top 4-5 high-yield subreddits (brand-specific + category-specific)."""
    subreddits: list[str] = []
    seen: set[str] = set()

    def _add(sub: str) -> None:
        key = sub.lower()
        if sub and key not in seen:
            seen.add(key)
            subreddits.append(sub)

    low_prod = f"{clean_product} {title}".lower()
    for brand_kw, subs in _BRAND_SUBREDDIT_MAP:
        if brand_kw in low_prod:
            for s in subs:
                _add(s)

    cat = product_category or detect_product_category(title, bullets)
    cat_defaults = {
        "beauty_personal_care": ["IndianSkincareAddicts", "SkincareAddiction", "AsianBeauty"],
        "cooling_appliance": ["AirConditioners", "GadgetsIndia", "india"],
        "home_appliance": ["Appliances", "BuyItForLife", "india"],
        "footwear_apparel": ["Sneakers", "RunningShoeGeeks", "IndianFashionAddicts"],
        "audio_wearable": ["headphones", "Earbuds", "GadgetsIndia", "HeadphoneAdvice"],
        "laptop_pc": ["laptops", "LaptopDealsIndia", "GamingLaptops"],
        "smartphone_tablet": ["GadgetsIndia", "Smartphones", "PickAnAndroidForMe", "IndiaTech"],
        "camera_tv": ["4kTV", "Cameras", "hometheater"],
        "general_goods": ["BuyItForLife", "GadgetsIndia", "india"],
    }
    for s in cat_defaults.get(cat, cat_defaults["general_goods"]):
        _add(s)

    return subreddits[:5]


def select_stackexchange_sites(
    title: str, bullets: list[str] | None = None
) -> list[str]:
    combined = f"{title or ''} {' '.join(bullets or [])}".lower()
    for keywords, sites in _SE_DOMAIN_MAP:
        if any(kw in combined for kw in keywords):
            return sites
    return ["superuser", "electronics"]


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_tags = _HTML_TAG_RE.sub(" ", unescaped)
    return re.sub(r"\s+", " ", no_tags).strip()


def _strip_reddit_prefix(raw_id: Any) -> str:
    cleaned = str(raw_id or "").strip()
    if re.match(r"^t[1-6]_", cleaned, re.IGNORECASE):
        cleaned = cleaned[3:]
    return re.sub(r"[^a-zA-Z0-9]", "", cleaned)


def is_valid_reddit_url(url: str) -> bool:
    return bool(_VALID_REDDIT_URL_RE.match((url or "").strip()))


def _build_reddit_permalink(
    permalink: str,
    subreddit: str,
    post_id: str = "",
    comment_id: str = "",
) -> str:
    """Build and strictly validate a canonical Reddit URL with a real post ID."""
    clean_link = (permalink or "").strip()
    candidate = ""
    if clean_link:
        if clean_link.startswith(("http://", "https://")):
            candidate = re.sub(
                r"^https?://(?:www\.|old\.|np\.|m\.)?reddit(?:media)?\.com",
                "https://www.reddit.com",
                clean_link,
                flags=re.IGNORECASE,
            )
        elif clean_link.startswith("/r/"):
            candidate = f"https://www.reddit.com{clean_link}"
        elif clean_link.startswith("r/"):
            candidate = f"https://www.reddit.com/{clean_link}"

    if is_valid_reddit_url(candidate):
        return candidate

    clean_sub = re.sub(r"[^A-Za-z0-9_]", "", (subreddit or "").strip())
    clean_post = _strip_reddit_prefix(post_id)
    clean_comment = _strip_reddit_prefix(comment_id)

    if clean_sub and clean_post and len(clean_post) >= 4:
        if clean_comment and clean_comment != clean_post:
            built = (
                f"https://www.reddit.com/r/{clean_sub}/comments/"
                f"{clean_post}/_/{clean_comment}/"
            )
        else:
            built = f"https://www.reddit.com/r/{clean_sub}/comments/{clean_post}/"
        if is_valid_reddit_url(built):
            return built

    return ""


def _is_alternative_text(text: str) -> bool:
    return bool(_ALT_INTENT_RE.search(text or ""))


def _extract_host(url: str) -> str:
    try:
        host = urlparse(url or "").netloc.lower().strip()
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return ""


def _friendly_forum_label(domain: str) -> str:
    clean = (domain or "").lower().strip()
    for host, label in _REPUTED_FORUM_LABELS.items():
        if clean == host or clean.endswith(f".{host}"):
            return label
    return clean or "Forum"


# =========================================================================
# Multi-Backend DDGS Web Search (Rate-Limit Safe & Engine Fallback)
# =========================================================================
_BACKEND_LOCKS: dict[str, asyncio.Lock] = {}
_BACKEND_LAST_TS: dict[str, float] = {}
_BACKEND_MIN_GAP = 0.55


def _get_backend_lock(name: str) -> asyncio.Lock:
    lock = _BACKEND_LOCKS.get(name)
    if lock is None:
        lock = asyncio.Lock()
        _BACKEND_LOCKS[name] = lock
    return lock


async def _ddgs_search_safe(
    query: str,
    max_results: int = 8,
    backends: tuple[str, ...] = ("yahoo", "duckduckgo", "bing"),
) -> list[dict[str, Any]]:
    """Run DDGS web search across resilient backends without cross-blocking engines."""
    if not (query or "").strip():
        return []

    def _run_one(backend_name: str, timeout_s: int) -> list[dict[str, Any]]:
        try:
            from ddgs import DDGS  # type: ignore[import-not-found]
        except ImportError:
            try:
                from duckduckgo_search import DDGS  # type: ignore[import-not-found]
            except ImportError:
                return []

        out: list[dict[str, Any]] = []
        with DDGS(timeout=timeout_s) as ddgs:
            for row in ddgs.text(query, max_results=max_results, backend=backend_name):
                if isinstance(row, dict):
                    out.append(row)
        return out

    for backend_name in backends:
        lock = _get_backend_lock(backend_name)
        async with lock:
            last_ts = _BACKEND_LAST_TS.get(backend_name, 0.0)
            gap = time.time() - last_ts
            if gap < _BACKEND_MIN_GAP:
                await asyncio.sleep(_BACKEND_MIN_GAP - gap)
            _BACKEND_LAST_TS[backend_name] = time.time()
            try:
                rows = await asyncio.wait_for(
                    asyncio.to_thread(_run_one, backend_name, 6),
                    timeout=DDGS_TIMEOUT_SECONDS,
                )
                if rows:
                    return rows
            except Exception as exc:
                logger.debug(
                    "ddgs backend=%s failed for '%s': %s",
                    backend_name,
                    query[:50],
                    exc,
                )
    return []


async def _exa_search(
    client: httpx.AsyncClient,
    query: str,
    *,
    num_results: int = 8,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
    max_characters: int = 450,
) -> list[dict[str, Any]]:
    """Lightweight Exa REST search (reliable on cloud datacenter IPs when EXA_API_KEY is set)."""
    api_key = os.getenv("EXA_API_KEY", "").strip()
    if not api_key or not (query or "").strip():
        return []
    body: dict[str, Any] = {
        "query": query.strip(),
        "type": "auto",
        "numResults": num_results,
        "contents": {"highlights": {"maxCharacters": max_characters}},
    }
    if include_domains:
        body["includeDomains"] = include_domains
    if exclude_domains:
        body["excludeDomains"] = exclude_domains
    try:
        resp = await client.post(
            EXA_SEARCH_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return []
        raw_results = resp.json().get("results") or []
        rows: list[dict[str, Any]] = []
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            if not url.startswith("http"):
                continue
            highlights = item.get("highlights") or []
            snippet = (
                " ".join(str(h).strip() for h in highlights if str(h).strip())
                if isinstance(highlights, list) and highlights
                else str(item.get("text") or "").strip()
            )
            rows.append(
                {
                    "href": url,
                    "title": str(item.get("title") or "").strip(),
                    "body": re.sub(r"\s+", " ", snippet)[:max_characters],
                }
            )
        return rows
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        return []


# =========================================================================
# Source 1: Arctic Shift + Exa + DDGS Reddit Engine
# =========================================================================
async def _arctic_get_json(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, Any],
    timeout: float = REQUEST_TIMEOUT_SECONDS,
) -> Any:
    """GET Arctic Shift endpoint with concurrency throttling and retry on transient 422/5xx."""
    sem = _get_arctic_sem()
    for attempt in range(2):
        try:
            async with sem:
                resp = await client.get(url, params=params, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in {422, 429, 502, 503, 504} and attempt == 0:
                await asyncio.sleep(0.5)
                continue
            logger.debug("Arctic Shift HTTP %s for %s", resp.status_code, url)
            return None
        except (httpx.HTTPError, ValueError, asyncio.TimeoutError) as exc:
            if attempt == 0:
                await asyncio.sleep(0.35)
                continue
            logger.debug("Arctic Shift request failed (%s): %s", url, exc)
            return None
    return None


async def _fetch_arctic_posts(
    client: httpx.AsyncClient,
    query: str,
    subreddit: str,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Query Arctic Shift /api/posts/search using indexed `query` param and valid fields."""
    q = query.strip()
    sub = subreddit.strip()
    if not q or not sub:
        return []
    payload = await _arctic_get_json(
        client,
        ARCTIC_SHIFT_POSTS_URL,
        {
            "subreddit": sub,
            "query": q,
            "after": "2025-01-01",
            "limit": limit,
            "sort": "desc",
            "fields": POST_FIELDS,
        },
        timeout=8.0,
    )
    rows = (
        payload.get("data", [])
        if isinstance(payload, dict)
        else (payload if isinstance(payload, list) else [])
    )
    return rows if isinstance(rows, list) else []


async def _fetch_reddit_public_posts(
    client: httpx.AsyncClient,
    query: str,
    limit: int = 15,
) -> list[dict[str, Any]]:
    """Query Reddit's public search.json across all subreddits."""
    if not query.strip():
        return []
    try:
        resp = await client.get(
            REDDIT_SEARCH_URL,
            params={"q": query.strip(), "sort": "relevance", "limit": limit, "t": "all"},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
        children = (
            payload.get("data", {}).get("children", [])
            if isinstance(payload, dict)
            else []
        )
        return [
            child["data"]
            for child in children
            if isinstance(child, dict) and isinstance(child.get("data"), dict)
        ]
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        return []


def _extract_direct_replies(node: dict[str, Any]) -> list[dict[str, Any]]:
    """Return immediate child comment dicts from an Arctic Shift or Reddit tree node."""
    raw_replies = node.get("replies")
    children: list[Any] = []
    if isinstance(raw_replies, list):
        children = raw_replies
    elif isinstance(raw_replies, dict):
        if isinstance(raw_replies.get("data"), dict):
            children = raw_replies["data"].get("children", []) or []
        elif isinstance(raw_replies.get("data"), list):
            children = raw_replies["data"]
        elif isinstance(raw_replies.get("children"), list):
            children = raw_replies["children"]
    if not children and isinstance(node.get("children"), list):
        children = node["children"]

    out: list[dict[str, Any]] = []
    for child in children:
        if not isinstance(child, dict):
            continue
        if "data" in child and isinstance(child["data"], dict):
            c_data = child["data"]
            if isinstance(c_data.get("body"), str):
                out.append(c_data)
        elif isinstance(child.get("body"), str):
            out.append(child)
    return out


def _analyze_reply_consensus(
    parent_score: int,
    direct_replies: list[dict[str, Any]],
) -> tuple[str, int, int, int, str]:
    """Measure community agreement or pushback across direct comment replies."""
    agree_count = 0
    disagree_count = 0
    best_reply_excerpt = ""
    best_reply_score = -9999

    for rep in direct_replies:
        body = (rep.get("body") or "").strip()
        if not body or body.lower() in {"[deleted]", "[removed]"}:
            continue
        rep_score = _safe_int(rep.get("score"), 0)
        is_agree = bool(_AGREE_REPLY_RE.search(body))
        is_disagree = bool(_DISAGREE_REPLY_RE.search(body))

        if is_agree and not is_disagree:
            agree_count += 1
        elif is_disagree and not is_agree:
            disagree_count += 1
            if rep_score > max(3, parent_score):
                disagree_count += 1

        if rep_score > best_reply_score and len(body) >= 20:
            best_reply_score = rep_score
            best_reply_excerpt = re.sub(r"\s+", " ", body)[:140]

    total_replies = len(direct_replies)
    if agree_count > 0 and disagree_count == 0:
        consensus = "agreed"
    elif disagree_count > 0 and agree_count == 0:
        consensus = "disputed"
    elif agree_count > 0 and disagree_count > 0:
        consensus = "agreed" if agree_count >= disagree_count + 1 else "mixed"
    else:
        consensus = "none"

    return consensus, agree_count, disagree_count, total_replies, best_reply_excerpt


def _walk_comment_tree_with_context(
    node: Any,
    out: list[dict[str, Any]],
    *,
    post_id: str,
    post_title: str,
    fallback_subreddit: str,
    is_alt_thread: bool,
    depth: int = 0,
) -> None:
    """Recursively traverse Arctic Shift / Reddit comment trees preserving reply consensus."""
    if isinstance(node, list):
        for child in node:
            _walk_comment_tree_with_context(
                child,
                out,
                post_id=post_id,
                post_title=post_title,
                fallback_subreddit=fallback_subreddit,
                is_alt_thread=is_alt_thread,
                depth=depth,
            )
        return
    if not isinstance(node, dict):
        return

    if "data" in node and isinstance(node["data"], list):
        _walk_comment_tree_with_context(
            node["data"],
            out,
            post_id=post_id,
            post_title=post_title,
            fallback_subreddit=fallback_subreddit,
            is_alt_thread=is_alt_thread,
            depth=depth,
        )
        return
    if "data" in node and isinstance(node["data"], dict):
        if isinstance(node["data"].get("children"), list):
            _walk_comment_tree_with_context(
                node["data"]["children"],
                out,
                post_id=post_id,
                post_title=post_title,
                fallback_subreddit=fallback_subreddit,
                is_alt_thread=is_alt_thread,
                depth=depth,
            )
            return
        if "body" in node["data"]:
            node = node["data"]

    direct_replies = _extract_direct_replies(node)
    body = (node.get("body") or "").strip()
    if isinstance(node.get("body"), str) and body:
        subreddit = str(node.get("subreddit") or fallback_subreddit).strip()
        comment_id = _strip_reddit_prefix(node.get("id"))
        link_id = _strip_reddit_prefix(node.get("link_id")) or post_id
        permalink = _build_reddit_permalink(
            str(node.get("permalink") or ""),
            subreddit,
            post_id=link_id,
            comment_id=comment_id,
        )
        if permalink:
            score = _safe_int(node.get("score"), 0)
            consensus, agree_n, disagree_n, reply_n, top_reply = _analyze_reply_consensus(
                score, direct_replies
            )
            context_text = (
                f"[r/{subreddit}: {post_title}] {body}" if post_title else body
            )
            out.append(
                {
                    "source": "reddit",
                    "community": subreddit or "reddit",
                    "title": post_title or f"r/{subreddit} discussion",
                    "text": context_text,
                    "display_text": body,
                    "raw_body": body,
                    "thread_matched": True,
                    "author": str(node.get("author") or "").strip(),
                    "score": score,
                    "created_utc": _safe_float(node.get("created_utc"), 0.0),
                    "controversiality": _safe_int(node.get("controversiality"), 0),
                    "permalink": permalink,
                    "post_id": link_id,
                    "comment_id": comment_id,
                    "reply_count": reply_n,
                    "reply_agreement": consensus,
                    "agreeing_replies": agree_n,
                    "disagreeing_replies": disagree_n,
                    "top_reply_excerpt": top_reply,
                    "is_alternative_thread": is_alt_thread or _is_alternative_text(body),
                }
            )

    if depth < 3:
        for child in direct_replies:
            _walk_comment_tree_with_context(
                child,
                out,
                post_id=post_id,
                post_title=post_title,
                fallback_subreddit=fallback_subreddit,
                is_alt_thread=is_alt_thread,
                depth=depth + 1,
            )


async def _fetch_reddit_comment_tree(
    client: httpx.AsyncClient,
    post_id: str,
    post_title: str,
    fallback_subreddit: str,
    is_alt_thread: bool,
) -> list[dict[str, Any]]:
    """Fetch comment tree via Arctic Shift (link_id=t3_<id>), with Reddit JSON fallback."""
    clean_id = _strip_reddit_prefix(post_id)
    if not clean_id:
        return []

    normalized: list[dict[str, Any]] = []

    # Primary: Arctic Shift /api/comments/tree with canonical t3_ prefix
    payload = await _arctic_get_json(
        client,
        ARCTIC_SHIFT_TREE_URL,
        {"link_id": f"t3_{clean_id}", "limit": 50},
    )
    if payload:
        _walk_comment_tree_with_context(
            payload,
            normalized,
            post_id=clean_id,
            post_title=post_title,
            fallback_subreddit=fallback_subreddit,
            is_alt_thread=is_alt_thread,
            depth=0,
        )

    # Fallback for brand-new posts not yet archived in Arctic Shift: public Reddit post JSON
    if not normalized:
        try:
            resp = await client.get(
                REDDIT_COMMENTS_URL.format(post_id=clean_id),
                params={"limit": 30, "depth": 3, "sort": "top"},
                timeout=REQUEST_TIMEOUT_SECONDS,
            )
            if resp.status_code == 200:
                raw_listing = resp.json()
                if isinstance(raw_listing, list) and len(raw_listing) >= 2:
                    _walk_comment_tree_with_context(
                        raw_listing[1],
                        normalized,
                        post_id=clean_id,
                        post_title=post_title,
                        fallback_subreddit=fallback_subreddit,
                        is_alt_thread=is_alt_thread,
                        depth=0,
                    )
        except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
            pass

    return normalized


async def _fetch_arctic_comments_by_subreddit(
    client: httpx.AsyncClient,
    subreddit: str,
    query: str,
) -> list[dict[str, Any]]:
    """Direct Arctic Shift comment-body search inside a targeted subreddit."""
    clean_sub = (subreddit or "").strip()
    if not clean_sub or not query.strip():
        return []

    payload = await _arctic_get_json(
        client,
        ARCTIC_SHIFT_COMMENTS_URL,
        {
            "subreddit": clean_sub,
            "body": query.strip(),
            "after": "2023-01-01",
            "limit": 20,
            "sort": "desc",
            "fields": COMMENT_FIELDS,
        },
    )
    rows = (
        payload.get("data", [])
        if isinstance(payload, dict)
        else (payload if isinstance(payload, list) else [])
    )
    normalized: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        body = (item.get("body") or "").strip()
        sub = str(item.get("subreddit") or clean_sub).strip()
        comment_id = _strip_reddit_prefix(item.get("id"))
        post_id = _strip_reddit_prefix(item.get("link_id"))
        permalink = _build_reddit_permalink(
            str(item.get("permalink") or ""),
            sub,
            post_id=post_id,
            comment_id=comment_id,
        )
        if not body or not permalink:
            continue
        normalized.append(
            {
                "source": "reddit",
                "community": sub,
                "title": f"r/{sub} discussion",
                "text": body,
                "display_text": body,
                "raw_body": body,
                "thread_matched": True,
                "author": str(item.get("author") or "").strip(),
                "score": _safe_int(item.get("score"), 0),
                "created_utc": _safe_float(item.get("created_utc"), 0.0),
                "controversiality": _safe_int(item.get("controversiality"), 0),
                "permalink": permalink,
                "post_id": post_id,
                "comment_id": comment_id,
                "reply_count": 0,
                "reply_agreement": "none",
                "agreeing_replies": 0,
                "disagreeing_replies": 0,
                "top_reply_excerpt": "",
                "is_alternative_thread": _is_alternative_text(body),
            }
        )
    return normalized


async def _fetch_reddit_source(
    client: httpx.AsyncClient,
    title: str,
    bullets: list[str] | None,
    clean_product: str,
    core_tokens: list[str],
    variant_tokens: list[str],
    product_category: str = "general_goods",
) -> list[dict[str, Any]]:
    """Multi-channel Reddit discovery (Arctic Shift + Reddit JSON + DDGS) -> Comment Trees + OP Reviews."""
    short_query = " ".join(clean_product.split()[:4])
    broader_query = (
        " ".join(short_query.split()[:3]) if len(short_query.split()) >= 4 else short_query
    )
    # Tight 2-3 token Brand + Model query maximizes Arctic Shift post & comment hits
    if core_tokens and variant_tokens:
        arctic_query = f"{core_tokens[0]} {variant_tokens[0]}"
    else:
        arctic_query = " ".join(short_query.split()[:2]) or short_query
    target_subs = _select_target_subreddits(clean_product, title, bullets, product_category)
    now_ts = time.time()

    # Step 1: Discover Reddit posts via Arctic Shift (/api/posts/search), Exa (cloud-IP safe), & DDGS!
    arctic_post_subs = target_subs[:3]
    discovery_tasks: list[Any] = [
        _exa_search(
            client,
            f"{short_query} review pros cons problems",
            num_results=10,
            include_domains=["reddit.com"],
            max_characters=400,
        ),
        _ddgs_search_safe(
            f"site:reddit.com {short_query}",
            max_results=10,
            backends=("duckduckgo", "bing", "brave"),
        ),
        _ddgs_search_safe(
            f"{short_query} reddit review",
            max_results=10,
            backends=("yahoo", "duckduckgo"),
        ),
    ]
    for sub in arctic_post_subs:
        discovery_tasks.append(_fetch_arctic_posts(client, arctic_query, sub, limit=8))

    discovery_results = await asyncio.gather(*discovery_tasks, return_exceptions=True)
    arctic_post_start = 3

    # Deduplicated discovered posts: post_id -> dict
    posts_by_id: dict[str, dict[str, Any]] = {}

    def _register_post(
        *,
        pid: str,
        sub: str,
        ptitle: str,
        selftext: str,
        permalink: str,
        author: str,
        score: int,
        num_comments: int,
        created_utc: float,
        source_rank_bonus: float = 0.0,
    ) -> None:
        clean_pid = _strip_reddit_prefix(pid)
        if not clean_pid:
            return
        canon_url = _build_reddit_permalink(permalink, sub, post_id=clean_pid)
        if not canon_url:
            return
        haystack = f"{ptitle} {selftext[:240]} {canon_url}".strip()
        p_match = compute_product_match(haystack, core_tokens, variant_tokens)
        min_match = 0.45 if variant_tokens else 0.35
        if p_match < min_match:
            return

        is_alt = _is_alternative_text(f"{ptitle} {selftext[:240]}")
        rank = (
            p_match * 12.0
            + min(num_comments, 80) * 0.08
            + min(max(score, 0), 100) * 0.04
            + source_rank_bonus
        )
        existing = posts_by_id.get(clean_pid)
        if existing is None or rank > existing["rank"]:
            posts_by_id[clean_pid] = {
                "post_id": clean_pid,
                "subreddit": sub,
                "title": re.sub(r"\s+", " ", ptitle).strip(),
                "selftext": re.sub(r"\s+", " ", selftext).strip(),
                "permalink": canon_url,
                "author": author.strip(),
                "score": score,
                "num_comments": num_comments,
                "created_utc": created_utc,
                "is_alt": is_alt,
                "p_match": p_match,
                "rank": rank,
            }
        elif existing and not existing["selftext"] and selftext.strip():
            existing["selftext"] = re.sub(r"\s+", " ", selftext).strip()

    # Ingest Arctic Shift native post objects
    for batch in discovery_results[arctic_post_start:]:
        if not isinstance(batch, list):
            continue
        for post in batch:
            if not isinstance(post, dict):
                continue
            _register_post(
                pid=str(post.get("id") or ""),
                sub=str(post.get("subreddit") or ""),
                ptitle=str(post.get("title") or ""),
                selftext=str(post.get("selftext") or ""),
                permalink=str(post.get("permalink") or ""),
                author=str(post.get("author") or ""),
                score=_safe_int(post.get("score"), 1),
                num_comments=_safe_int(post.get("num_comments"), 0),
                created_utc=_safe_float(post.get("created_utc"), now_ts),
                source_rank_bonus=2.5,
            )

    # Ingest Exa + DDGS Reddit search rows -> we fetch full comment trees from Arctic Shift below!
    for web_batch in (discovery_results[0], discovery_results[1], discovery_results[2]):
        if not isinstance(web_batch, list):
            continue
        for idx, row in enumerate(web_batch):
            if not isinstance(row, dict):
                continue
            url = str(row.get("href") or row.get("url") or "").strip()
            norm_url = re.sub(
                r"^https?://(?:www\.|old\.|np\.|m\.)?reddit(?:media)?\.com",
                "https://www.reddit.com",
                url,
                flags=re.IGNORECASE,
            )
            m = re.search(
                r"reddit\.com/r/([A-Za-z0-9_]+)/comments/([a-z0-9]{4,12})",
                norm_url,
                re.IGNORECASE,
            )
            if not m:
                continue
            _register_post(
                pid=m.group(2),
                sub=m.group(1),
                ptitle=str(row.get("title") or ""),
                selftext=str(row.get("body") or ""),
                permalink=norm_url,
                author="",
                score=8,
                num_comments=10,
                created_utc=now_ts,
                source_rank_bonus=max(0.0, 2.0 - idx * 0.15),
            )

    # If still 0 posts and query had >2 words, retry Arctic Shift with broader model query
    if not posts_by_id and broader_query != arctic_query:
        retry_batches = await asyncio.gather(
            *[_fetch_arctic_posts(client, broader_query, sub, limit=6) for sub in target_subs[:2]],
            return_exceptions=True,
        )
        for batch in retry_batches:
            if not isinstance(batch, list):
                continue
            for post in batch:
                if not isinstance(post, dict):
                    continue
                _register_post(
                    pid=str(post.get("id") or ""),
                    sub=str(post.get("subreddit") or ""),
                    ptitle=str(post.get("title") or ""),
                    selftext=str(post.get("selftext") or ""),
                    permalink=str(post.get("permalink") or ""),
                    author=str(post.get("author") or ""),
                    score=_safe_int(post.get("score"), 1),
                    num_comments=_safe_int(post.get("num_comments"), 0),
                    created_utc=_safe_float(post.get("created_utc"), now_ts),
                )

    # Pick top 5 posts (ensuring at least 1 comparison/alternative thread if discovered)
    ranked_posts = sorted(posts_by_id.values(), key=lambda p: p["rank"], reverse=True)
    alt_posts = [p for p in ranked_posts if p["is_alt"]]
    reg_posts = [p for p in ranked_posts if not p["is_alt"]]
    selected_posts = (reg_posts[:4] + alt_posts[:1]) if alt_posts else ranked_posts[:5]
    if len(selected_posts) < 5:
        chosen_ids = {p["post_id"] for p in selected_posts}
        for p in ranked_posts:
            if p["post_id"] not in chosen_ids:
                selected_posts.append(p)
                chosen_ids.add(p["post_id"])
                if len(selected_posts) >= 5:
                    break

    unified_items: list[dict[str, Any]] = []

    # Step 2: Fetch full comment trees from Arctic Shift (link_id=t3_<post_id>) in parallel
    if selected_posts:
        tree_results = await asyncio.gather(
            *[
                _fetch_reddit_comment_tree(
                    client,
                    p["post_id"],
                    p["title"],
                    p["subreddit"],
                    p["is_alt"],
                )
                for p in selected_posts
            ],
            return_exceptions=True,
        )

        for post, comments in zip(selected_posts, tree_results):
            # Include OP's self-post review body when substantive (e.g. "6 months review")
            selftext = post["selftext"]
            if (
                selftext
                and selftext.lower() not in {"[deleted]", "[removed]"}
                and len(selftext.split()) >= 22
            ):
                unified_items.append(
                    {
                        "source": "reddit",
                        "community": post["subreddit"] or "reddit",
                        "title": post["title"] or f"r/{post['subreddit']} review",
                        "text": f"[r/{post['subreddit']}: {post['title']}] {selftext}",
                        "display_text": f"{post['title']}: {selftext}" if post["title"] else selftext,
                        "raw_body": selftext,
                        "thread_matched": True,
                        "author": post["author"],
                        "score": post["score"],
                        "created_utc": post["created_utc"],
                        "controversiality": 0,
                        "permalink": post["permalink"],
                        "post_id": post["post_id"],
                        "comment_id": "",
                        "reply_count": post["num_comments"],
                        "reply_agreement": "none",
                        "agreeing_replies": 0,
                        "disagreeing_replies": 0,
                        "top_reply_excerpt": "",
                        "is_alternative_thread": post["is_alt"],
                    }
                )

            if isinstance(comments, list) and comments:
                unified_items.extend(comments)
            elif selftext and len(selftext.split()) >= 10:
                unified_items.append(
                    {
                        "source": "reddit",
                        "community": post["subreddit"] or "reddit",
                        "title": post["title"],
                        "text": f"{post['title']}: {selftext}",
                        "display_text": f"{post['title']}: {selftext}",
                        "raw_body": selftext,
                        "thread_matched": True,
                        "author": post["author"],
                        "score": post["score"],
                        "created_utc": post["created_utc"],
                        "controversiality": 0,
                        "permalink": post["permalink"],
                        "post_id": post["post_id"],
                        "comment_id": "",
                        "reply_count": post["num_comments"],
                        "reply_agreement": "none",
                        "agreeing_replies": 0,
                        "disagreeing_replies": 0,
                        "top_reply_excerpt": "",
                        "is_alternative_thread": post["is_alt"],
                    }
                )

    return unified_items


# =========================================================================
# Stage 2: Accurate Reddit Author Authenticity Lookup
# (Reddit about.json + Arctic Shift recent & earliest comment history)
# =========================================================================
async def _lookup_single_reddit_author(
    client: httpx.AsyncClient,
    sem: asyncio.Semaphore,
    author: str,
) -> dict[str, Any]:
    now = time.time()
    key = author.lower()
    cached = _AUTHOR_CACHE.get(key)
    if cached and (now - cached[0]) < _AUTHOR_CACHE_TTL_SECONDS:
        return dict(cached[1])

    meta: dict[str, Any] = {
        "author_checked": False,
        "account_age_days": None,
        "account_age_is_exact": False,
        "author_karma": None,
        "author_post_count": None,
        "subreddit_diversity": None,
        "posting_burst": False,
    }

    async with sem:
        async def _fetch_reddit_about() -> dict[str, Any]:
            try:
                resp = await client.get(
                    REDDIT_USER_ABOUT_URL.format(author=author),
                    timeout=2.0,
                )
                if resp.status_code == 200:
                    data = resp.json().get("data")
                    return data if isinstance(data, dict) else {}
            except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
                pass
            return {}

        async def _fetch_arctic_recent() -> list[dict[str, Any]]:
            payload = await _arctic_get_json(
                client,
                ARCTIC_SHIFT_COMMENTS_URL,
                {
                    "author": author,
                    "limit": 20,
                    "sort": "desc",
                    "fields": "subreddit,created_utc,score",
                },
                timeout=AUTHOR_TIMEOUT_SECONDS,
            )
            if isinstance(payload, dict) and isinstance(payload.get("data"), list):
                return payload["data"]
            return payload if isinstance(payload, list) else []

        async def _fetch_arctic_earliest() -> float:
            payload = await _arctic_get_json(
                client,
                ARCTIC_SHIFT_COMMENTS_URL,
                {
                    "author": author,
                    "limit": 1,
                    "sort": "asc",
                    "fields": "created_utc",
                },
                timeout=AUTHOR_TIMEOUT_SECONDS,
            )
            rows = (
                payload.get("data", [])
                if isinstance(payload, dict)
                else (payload if isinstance(payload, list) else [])
            )
            if rows and isinstance(rows[0], dict):
                return _safe_float(rows[0].get("created_utc"), 0.0)
            return 0.0

        about_data, recent_rows, earliest_ts = await asyncio.gather(
            _fetch_reddit_about(),
            _fetch_arctic_recent(),
            _fetch_arctic_earliest(),
        )

        # 1. Exact Reddit profile metadata (if available)
        if about_data:
            created = _safe_float(about_data.get("created_utc"), 0.0)
            if created > 0:
                meta["account_age_days"] = max(1, int((now - created) / 86400.0))
                meta["account_age_is_exact"] = True
            total_k = about_data.get("total_karma")
            if total_k is None:
                lk = _safe_int(about_data.get("link_karma"), 0)
                ck = _safe_int(about_data.get("comment_karma"), 0)
                total_k = lk + ck
            meta["author_karma"] = _safe_int(total_k, 0)
            meta["author_checked"] = True

        # 2. Arctic Shift recent activity & subreddit diversity
        if recent_rows:
            subs = {
                str(r.get("subreddit") or "").lower()
                for r in recent_rows
                if isinstance(r, dict) and r.get("subreddit")
            }
            meta["author_post_count"] = len(recent_rows)
            meta["subreddit_diversity"] = len(subs)
            meta["author_checked"] = True

            # Bot signal: a full page of recent comments crammed into a very short window
            recent_ts = [
                _safe_float(r.get("created_utc"), 0.0)
                for r in recent_rows
                if isinstance(r, dict) and _safe_float(r.get("created_utc"), 0.0) > 0
            ]
            if len(recent_ts) >= 15 and (max(recent_ts) - min(recent_ts)) < 3600.0:
                meta["posting_burst"] = True
            if meta["author_karma"] is None:
                meta["author_karma"] = sum(
                    max(0, _safe_int(r.get("score"), 0))
                    for r in recent_rows
                    if isinstance(r, dict)
                )

            if meta["account_age_days"] is None:
                timestamps = [
                    _safe_float(r.get("created_utc"), 0.0)
                    for r in recent_rows
                    if isinstance(r, dict) and _safe_float(r.get("created_utc"), 0.0) > 0
                ]
                if earliest_ts > 0:
                    timestamps.append(earliest_ts)
                if timestamps:
                    meta["account_age_days"] = max(
                        1, int((now - min(timestamps)) / 86400.0)
                    )
                    # Only mark exact if earliest_ts succeeded and user has < 20 comments total
                    meta["account_age_is_exact"] = bool(
                        earliest_ts > 0 and len(recent_rows) < 20
                    )
        elif earliest_ts > 0 and meta["account_age_days"] is None:
            meta["account_age_days"] = max(1, int((now - earliest_ts) / 86400.0))
            meta["author_checked"] = True

    _AUTHOR_CACHE[key] = (now, meta)
    return dict(meta)


async def enrich_reddit_authors(
    candidates: list[dict[str, Any]],
    max_authors: int = 8,
) -> tuple[list[dict[str, Any]], int]:
    """Stage 2 Funnel: verify top Reddit authors via Reddit profile + Arctic Shift history."""
    skip_authors = {"", "[deleted]", "[removed]", "automoderator", "none"}
    unique_authors: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        if item.get("source") != "reddit":
            continue
        author = str(item.get("author") or "").strip()
        if author.lower() in skip_authors or author.lower() in seen:
            continue
        seen.add(author.lower())
        unique_authors.append(author)
        if len(unique_authors) >= max_authors:
            break

    if not unique_authors:
        return candidates, 0

    sem = asyncio.Semaphore(6)
    headers = {"User-Agent": USER_AGENT}
    author_map: dict[str, dict[str, Any]] = {}
    async with httpx.AsyncClient(headers=headers, timeout=AUTHOR_TIMEOUT_SECONDS) as client:
        results = await asyncio.gather(
            *[_lookup_single_reddit_author(client, sem, a) for a in unique_authors],
            return_exceptions=True,
        )
        for author, res in zip(unique_authors, results):
            if isinstance(res, dict):
                author_map[author.lower()] = res

    checked_count = sum(1 for m in author_map.values() if m.get("author_checked"))
    for item in candidates:
        author = str(item.get("author") or "").strip().lower()
        meta = author_map.get(author)
        if meta:
            item.update(meta)

    return candidates, checked_count


# =========================================================================
# Source 2: Quora & Reputed Online Discussion Forums + Article Excerpting
# =========================================================================
_WEB_REVIEW_SIGNAL_RE = re.compile(
    r"\b(?:pros|cons|verdict|battery|camera|display|performance|cooling|heating|"
    r"build|hinge|comfort|sound|anc|noise|durability|issue|problem|complaint|"
    r"worth|recommend|disappoint|impressive|solid|weak|flaw|drawback|charging|"
    r"alternative|instead|better\s+than)\b",
    re.IGNORECASE,
)


async def _fetch_web_article_excerpt(
    client: httpx.AsyncClient,
    url: str,
    core_tokens: list[str],
    variant_tokens: list[str],
) -> str:
    """Fetch high-signal pros/cons/verdict paragraphs from a public review or forum page."""
    try:
        resp = await client.get(url, timeout=3.2, follow_redirects=True)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", "").lower():
            return ""
        raw = resp.text[:350_000]
        cleaned = re.sub(
            r"<(?:script|style|noscript|svg|nav|header|footer)[^>]*>.*?</(?:script|style|noscript|svg|nav|header|footer)>",
            " ",
            raw,
            flags=re.DOTALL | re.IGNORECASE,
        )
        blocks = re.findall(r"<(?:p|li)[^>]*>(.*?)</(?:p|li)>", cleaned, re.DOTALL | re.IGNORECASE)
        scored_sents: list[tuple[float, str]] = []
        seen_s: set[str] = set()
        for blk in blocks[:120]:
            txt = _clean_html_text(blk)
            if len(txt) < 45 or len(txt) > 360:
                continue
            if re.search(
                r"\b(?:cookie|privacy\s+policy|subscribe|sign\s+up|advertisement|all\s+rights\s+reserved)\b",
                txt,
                re.IGNORECASE,
            ):
                continue
            key = txt[:65].lower()
            if key in seen_s:
                continue
            seen_s.add(key)
            p_m = compute_product_match(txt, core_tokens, variant_tokens)
            sig_hits = len(_WEB_REVIEW_SIGNAL_RE.findall(txt))
            if sig_hits == 0 and p_m < 0.35:
                continue
            score = sig_hits * 1.2 + p_m * 3.0
            scored_sents.append((score, txt))

        if not scored_sents:
            return ""
        scored_sents.sort(key=lambda x: x[0], reverse=True)
        return " ".join(s for _, s in scored_sents[:2])[:460]
    except Exception:
        return ""


async def _fetch_quora_and_forums_source(
    client: httpx.AsyncClient,
    clean_product: str,
    core_tokens: list[str],
    variant_tokens: list[str],
) -> list[dict[str, Any]]:
    """Fetch human reviews from Quora, reputed review forums, and comparison/alternative threads."""
    short_q = " ".join(clean_product.split()[:4])
    tasks: list[Any] = [
        _ddgs_search_safe(
            f"{short_q} quora review worth buying",
            max_results=6,
            backends=("duckduckgo", "yahoo", "bing"),
        ),
        _ddgs_search_safe(
            f"{short_q} review pros cons problems",
            max_results=8,
            backends=("yahoo", "duckduckgo", "bing"),
        ),
        _ddgs_search_safe(
            f"{short_q} vs alternative better than",
            max_results=6,
            backends=("duckduckgo", "yahoo", "bing"),
        ),
        _exa_search(
            client,
            f"{short_q} long term review pros cons problems",
            num_results=6,
            exclude_domains=list(_STORE_SKIP_HOSTS) + ["reddit.com"],
            max_characters=420,
        ),
        _exa_search(
            client,
            f"{short_q} vs best alternatives instead of",
            num_results=6,
            exclude_domains=list(_STORE_SKIP_HOSTS),
            max_characters=420,
        ),
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    all_rows: list[tuple[dict[str, Any], bool]] = []
    for batch, is_alt_batch in zip(results, (False, False, True, False, True)):
        if isinstance(batch, list):
            for r in batch:
                if isinstance(r, dict):
                    all_rows.append((r, is_alt_batch))

    items: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    now_ts = time.time()

    for row, is_alt_batch in all_rows:
        url = str(row.get("href") or row.get("url") or "").strip()
        if not url.startswith("http") or url in seen_urls:
            continue
        domain = _extract_host(url)
        if not domain or "reddit.com" in domain:
            continue
        if any(domain == d or domain.endswith(f".{d}") for d in _STORE_SKIP_HOSTS):
            continue

        r_title = re.sub(r"\s+", " ", str(row.get("title") or "").strip())
        r_body = re.sub(r"\s+", " ", str(row.get("body") or "").strip())
        text = (
            f"{r_title}: {r_body}".strip(": ")
            if r_title and r_body
            else (r_title or r_body)
        )
        if len(text) < 35:
            continue

        seen_urls.add(url)
        is_quora = domain == "quora.com" or domain.endswith(".quora.com")
        label = _friendly_forum_label(domain)
        is_reputed = any(
            domain == h or domain.endswith(f".{h}") for h in _REPUTED_FORUM_LABELS
        )

        items.append(
            {
                "source": "quora" if is_quora else "forums",
                "community": label,
                "title": r_title or label,
                "text": text,
                "display_text": text,
                "score": 12 if is_reputed else 8,
                "created_utc": now_ts,
                "permalink": url,
                "reply_agreement": "none",
                "is_reputed_forum": is_reputed,
                "is_alternative_thread": is_alt_batch or _is_alternative_text(text),
            }
        )

    # Enrich top 3 product-matched public review/forum pages with real article paragraphs
    enrichable = [
        it
        for it in items
        if it["source"] == "forums"
        and compute_product_match(
            f"{it['title']} {it['text']} {it['permalink']}",
            core_tokens,
            variant_tokens,
        )
        >= 0.40
    ][:3]

    if enrichable:
        excerpts = await asyncio.gather(
            *[
                _fetch_web_article_excerpt(
                    client, it["permalink"], core_tokens, variant_tokens
                )
                for it in enrichable
            ],
            return_exceptions=True,
        )
        for it, excerpt in zip(enrichable, excerpts):
            if isinstance(excerpt, str) and len(excerpt) >= 80:
                t = str(it.get("title") or "").strip()
                it["text"] = f"{t}: {excerpt}" if t else excerpt
                it["display_text"] = excerpt
                it["score"] = 14

    return items


# =========================================================================
# Source 3 & 4: Hacker News + StackExchange
# =========================================================================
async def _fetch_hackernews_source(
    client: httpx.AsyncClient,
    clean_product: str,
) -> list[dict[str, Any]]:
    """Hacker News comments via Algolia search API."""
    try:
        resp = await client.get(
            HN_ALGOLIA_URL,
            params={"query": clean_product, "tags": "comment", "hitsPerPage": 12},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        return []

    hits = payload.get("hits", []) if isinstance(payload, dict) else []
    normalized: list[dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        comment_text = _clean_html_text(str(hit.get("comment_text") or ""))
        object_id = str(hit.get("objectID") or "").strip()
        if not comment_text or not object_id:
            continue
        story_title = str(hit.get("story_title") or "").strip()
        raw_points = hit.get("points")
        score = _safe_int(raw_points, 2) if raw_points is not None else 2
        created_utc = _safe_float(hit.get("created_at_i"), 0.0)
        permalink = f"https://news.ycombinator.com/item?id={object_id}"
        text = (
            f"{story_title}: {comment_text}"
            if story_title and clean_product.lower() not in comment_text.lower()
            else comment_text
        )
        normalized.append(
            {
                "source": "hackernews",
                "community": "HackerNews",
                "title": story_title or "Hacker News Discussion",
                "text": text,
                "display_text": comment_text,
                "author": str(hit.get("author") or "").strip(),
                "score": score,
                "created_utc": created_utc,
                "permalink": permalink,
                "reply_agreement": "none",
                "is_alternative_thread": _is_alternative_text(f"{story_title} {comment_text}"),
            }
        )
    return normalized


async def _fetch_stackexchange_site(
    client: httpx.AsyncClient,
    clean_product: str,
    site: str,
) -> list[dict[str, Any]]:
    try:
        resp = await client.get(
            STACKEXCHANGE_SEARCH_URL,
            params={
                "order": "desc",
                "sort": "votes",
                "q": clean_product,
                "site": site,
                "pagesize": 6,
                "filter": "withbody",
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if resp.status_code != 200:
            return []
        payload = resp.json()
    except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
        return []

    items = payload.get("items", []) if isinstance(payload, dict) else []
    normalized: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        q_title = _clean_html_text(str(item.get("title") or ""))
        q_body = _clean_html_text(str(item.get("body") or ""))
        text = f"{q_title}\n{q_body}".strip() if q_title and q_body else (q_title or q_body)
        permalink = str(item.get("link") or "").strip()
        if not text or not permalink.startswith("http"):
            continue
        owner = item.get("owner") if isinstance(item.get("owner"), dict) else {}
        normalized.append(
            {
                "source": "stackexchange",
                "community": f"{site}.stackexchange",
                "title": q_title,
                "text": text,
                "display_text": text,
                "author": str(owner.get("display_name") or "").strip(),
                "author_karma": _safe_int(owner.get("reputation"), 0) or None,
                "score": _safe_int(item.get("score"), 0),
                "created_utc": _safe_float(item.get("creation_date"), 0.0),
                "permalink": permalink,
                "reply_agreement": "none",
                "is_alternative_thread": _is_alternative_text(q_title),
            }
        )
    return normalized


async def _fetch_stackexchange_source(
    client: httpx.AsyncClient,
    title: str,
    bullets: list[str] | None,
    clean_product: str,
) -> list[dict[str, Any]]:
    sites = select_stackexchange_sites(title, bullets)
    results = await asyncio.gather(
        *[_fetch_stackexchange_site(client, clean_product, site) for site in sites],
        return_exceptions=True,
    )
    return [item for res in results if isinstance(res, list) for item in res]


# =========================================================================
# Competitor / Similar Product Mining from Retrieved Discussions
# =========================================================================
_VS_SPLIT_RE = re.compile(
    r"\b([A-Z][A-Za-z0-9]*(?:\s+[A-Za-z0-9][A-Za-z0-9+-]*){1,4})\s+"
    r"(?:vs\.?|versus)\s+"
    r"([A-Z][A-Za-z0-9]*(?:\s+[A-Za-z0-9][A-Za-z0-9+-]*){1,4})\b"
)

_REC_MODEL_RE = re.compile(
    r"\b(?:switched\s+to|went\s+(?:with|for)|go\s+(?:with|for)|get|buy|"
    r"try|prefer|recommend|alternative\s+(?:is|like))\s+(?:the\s+)?"
    r"([A-Z][A-Za-z0-9]+(?:\s+[A-Z0-9][A-Za-z0-9+-]*){1,3})\b"
)

_NOISE_ALT_WORDS = {
    "review", "reviews", "reddit", "quora", "amazon", "flipkart", "price", "india",
    "comparison", "which", "should", "worth", "buying", "better", "best", "problem",
    "problems", "issues", "specs", "specification", "camera", "battery", "gaming",
    "test", "update", "after", "months", "years", "honest", "opinion", "opinions",
    "question", "help", "advice", "anyone", "thread", "post", "discussion", "instead",
    "because", "since", "over", "under", "much", "very", "really", "actually",
}


def _clean_mined_candidate(raw: str) -> str:
    tokens = re.sub(r"[^A-Za-z0-9+\-\s]", " ", raw or "").split()
    cleaned: list[str] = []
    for tok in tokens:
        if tok.lower() in _NOISE_ALT_WORDS:
            break
        cleaned.append(tok)
        if len(cleaned) >= 4:
            break
    candidate = " ".join(cleaned).strip()
    if len(candidate) < 4 or len(candidate.split()) < 2:
        return ""
    first_low = candidate.lower().split()[0]
    if first_low in {
        "the", "this", "that", "your", "my", "our", "its", "any", "for", "with",
        "and", "but", "just", "only", "new", "old", "same", "other", "another",
    }:
        return ""
    return candidate


def extract_alternative_candidates(
    evidence_items: list[dict[str, Any]],
    clean_product: str,
    core_tokens: list[str],
    variant_tokens: list[str],
) -> list[dict[str, Any]]:
    """Mine real competitor Brand + Model names from 'A vs B' and recommendation comments."""
    target_toks = set(t.lower() for t in (core_tokens + variant_tokens) if t)
    found: dict[str, dict[str, Any]] = {}

    def _record(comp: str, url: str, community: str, context: str) -> None:
        comp_toks = set(re.findall(r"[a-z0-9]{2,}", comp.lower()))
        if not comp_toks or comp_toks.issubset(target_toks):
            return
        if compute_product_match(comp, core_tokens, variant_tokens) >= 0.55:
            return
        key = comp.lower()
        if key not in found:
            found[key] = {
                "product_name": comp,
                "mention_count": 1,
                "source_url": url,
                "community": community,
                "context": context[:140],
            }
        else:
            found[key]["mention_count"] += 1

    for item in evidence_items:
        title = str(item.get("title") or "")
        text = str(item.get("display_text") or item.get("text") or "")
        url = str(item.get("permalink") or "")
        community = str(item.get("community") or item.get("source") or "Discussion")
        sample = f"{title}. {text[:320]}"

        for m in _VS_SPLIT_RE.finditer(sample):
            left = _clean_mined_candidate(m.group(1))
            right = _clean_mined_candidate(m.group(2))
            if not left or not right:
                continue
            left_match = compute_product_match(left, core_tokens, variant_tokens)
            right_match = compute_product_match(right, core_tokens, variant_tokens)
            if left_match >= 0.5 and right_match < 0.5:
                _record(right, url, community, title or text)
            elif right_match >= 0.5 and left_match < 0.5:
                _record(left, url, community, title or text)

        for m in _REC_MODEL_RE.finditer(sample):
            comp = _clean_mined_candidate(m.group(1))
            if comp:
                _record(comp, url, community, text or title)

    ranked = sorted(
        found.values(),
        key=lambda x: (x["mention_count"], len(x["product_name"])),
        reverse=True,
    )
    return ranked[:6]


# =========================================================================
# Unified Multi-Forum Evidence Orchestrator
# =========================================================================
async def fetch_multi_forum_evidence(
    title: str,
    bullets: list[str] | None = None,
    product_category: str = "general_goods",
) -> tuple[list[dict[str, Any]], list[str], list[str], list[dict[str, Any]]]:
    """Fetch normalized evidence from Reddit/Arctic Shift, Quora, Forums, HN & StackExchange."""
    clean_product, core_tokens, variant_tokens = extract_product_tokens(title)
    if not clean_product:
        return [], core_tokens, variant_tokens, []

    headers = {"User-Agent": USER_AGENT}
    timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)

    async with httpx.AsyncClient(headers=headers, timeout=timeout) as client:
        tasks: list[Any] = [
            _fetch_reddit_source(
                client,
                title,
                bullets,
                clean_product,
                core_tokens,
                variant_tokens,
                product_category=product_category,
            ),
            _fetch_quora_and_forums_source(
                client,
                clean_product,
                core_tokens,
                variant_tokens,
            ),
            _fetch_hackernews_source(client, clean_product),
        ]

        if product_category in {
            "laptop_pc",
            "smartphone_tablet",
            "audio_wearable",
            "camera_tv",
            "home_appliance",
            "cooling_appliance",
        }:
            tasks.append(
                _fetch_stackexchange_source(client, title, bullets, clean_product)
            )

        results = await asyncio.gather(*tasks, return_exceptions=True)

        unified: list[dict[str, Any]] = []
        for idx, res in enumerate(results):
            if isinstance(res, Exception):
                logger.warning("Multi-forum retriever branch %d failed: %s", idx, res)
                continue
            if isinstance(res, list):
                unified.extend(res)

    alternative_hints = extract_alternative_candidates(
        unified, clean_product, core_tokens, variant_tokens
    )
    return unified, core_tokens, variant_tokens, alternative_hints


# =========================================================================
# Cross-Store Ratings, Prices & Reviews (DDGS + Public JSON-LD)
# =========================================================================
_TRUSTED_STORES_GENERAL: dict[str, str] = {
    "amazon.in": "Amazon.in",
    "amazon.com": "Amazon.com",
    "flipkart.com": "Flipkart",
    "croma.com": "Croma",
    "reliancedigital.in": "Reliance Digital",
    "vijaysales.com": "Vijay Sales",
    "tatacliq.com": "Tata CLiQ",
    "bestbuy.com": "Best Buy",
    "pepperfry.com": "Pepperfry",
    "urbanladder.com": "Urban Ladder",
    "wakefit.co": "Wakefit",
    "mysleepyhead.com": "Sleepyhead",
    "ikea.com": "IKEA",
    "jiomart.com": "JioMart",
    "headphonezone.in": "Headphone Zone",
    "meckeys.com": "Meckeys",
    "mdcomputers.in": "MDComputers",
    "vedantcomputers.com": "Vedant Computers",
    "decathlon.in": "Decathlon",
    "shoppersstop.com": "Shoppers Stop",
}

_TRUSTED_STORES_BEAUTY: dict[str, str] = {
    "nykaa.com": "Nykaa",
    "tirabeauty.com": "Tira Beauty",
    "amazon.in": "Amazon.in",
    "flipkart.com": "Flipkart",
    "tatacliq.com": "Tata CLiQ",
    "purplle.com": "Purplle",
}

_TRUSTED_STORES_FASHION: dict[str, str] = {
    "myntra.com": "Myntra",
    "ajio.com": "AJIO",
    "tatacliq.com": "Tata CLiQ",
    "amazon.in": "Amazon.in",
    "flipkart.com": "Flipkart",
}

_INR_PRICE_RE = re.compile(
    r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE
)
_USD_PRICE_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE
)
_STAR_RATING_EXTRACT_RE = re.compile(
    r"(?:rated\s+|rating[:\s]+)?(?<![0-9.])([1-5](?:\.[0-9])?)\s*(?:out\s+of\s+5|/\s*5|★|stars?\b)",
    re.IGNORECASE,
)
_REVIEW_COUNT_EXTRACT_RE = re.compile(
    r"(?<![A-Za-z0-9-])([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?\s*(?:ratings?|reviews?|customer\s+reviews?|verified\s+buyers?)",
    re.IGNORECASE,
)
_PAREN_COUNT_AFTER_STARS_RE = re.compile(
    r"(?:out\s+of\s+5(?:\s+stars?)?|/\s*5|★)\s*\(\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*([kKmM])?\s*\)",
    re.IGNORECASE,
)
_STAR_RATING_VARIANT_RE = re.compile(r"\b([1-5])[- ]?star\b", re.IGNORECASE)
_NON_PRODUCT_STORE_PATH_RE = re.compile(
    r"(?:/s\?|/search\b|/collection/|/unboxed/|/b/|/store/|/category/|/brand/)",
    re.IGNORECASE,
)
_JSONLD_AGG_FALLBACK_RE = re.compile(
    r'"aggregateRating"\s*:\s*\{[^{}]{0,400}?"ratingValue"\s*:\s*"?([1-5](?:\.[0-9]{1,2})?)"?',
    re.IGNORECASE | re.DOTALL,
)
_JSONLD_COUNT_FALLBACK_RE = re.compile(
    r'"(?:ratingCount|reviewCount)"\s*:\s*"?([0-9]{1,7})"?',
    re.IGNORECASE,
)
_MICRODATA_RATING_RE = re.compile(
    r'itemprop=["\']ratingValue["\'][^>]*content=["\']([1-5](?:\.[0-9]{1,2})?)["\']',
    re.IGNORECASE,
)
_MICRODATA_COUNT_RE = re.compile(
    r'itemprop=["\'](?:ratingCount|reviewCount)["\'][^>]*content=["\']([0-9,]{1,9})["\']',
    re.IGNORECASE,
)


def _match_trusted_store(host: str, allowed_map: dict[str, str]) -> str | None:
    clean = (host or "").lower().strip()
    if clean.startswith("www."):
        clean = clean[4:]
    for domain, label in allowed_map.items():
        if clean == domain or clean.endswith(f".{domain}"):
            return label
    return None


def _is_non_product_store_url(url: str) -> bool:
    return bool(_NON_PRODUCT_STORE_PATH_RE.search(url or ""))


def _has_star_variant_conflict(product_text: str, candidate_text: str) -> bool:
    target_stars = set(_STAR_RATING_VARIANT_RE.findall(product_text or ""))
    if not target_stars:
        return False
    cand_stars = set(_STAR_RATING_VARIANT_RE.findall(candidate_text or ""))
    if not cand_stars:
        return False
    return not bool(target_stars & cand_stars)


def _has_model_prefix_conflict(
    candidate_text: str,
    variant_tokens: list[str],
) -> bool:
    """Reject sibling prefix variants such as WF-1000XM5 when searching WH-1000XM5."""
    lower = (candidate_text or "").lower()
    for v in variant_tokens or []:
        vl = v.strip().lower()
        if "-" not in vl:
            continue
        prefix, rest = vl.split("-", 1)
        if len(prefix) < 2 or len(rest) < 3 or not any(ch.isdigit() for ch in rest):
            continue
        if vl in lower or vl.replace("-", "") in lower:
            continue
        alt_pat = re.compile(rf"\b([a-z]{{2,4}})[-\s]?{re.escape(rest)}\b", re.IGNORECASE)
        for m in alt_pat.finditer(lower):
            if m.group(1).lower() != prefix:
                return True
    return False


def _extract_price(text: str) -> tuple[float | None, str]:
    match = _INR_PRICE_RE.search(text or "")
    if match:
        try:
            val = float(match.group(1).replace(",", ""))
            if val > 0:
                return val, f"₹{int(round(val)):,}"
        except ValueError:
            pass
    usd = _USD_PRICE_RE.search(text or "")
    if usd:
        try:
            val = float(usd.group(1).replace(",", ""))
            if val > 0:
                return None, f"${val:,.2f}"
        except ValueError:
            pass
    return None, ""


def _parse_compact_count(num_str: str, suffix: str | None = None) -> int | None:
    raw = (num_str or "").replace(",", "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    if suffix:
        s = suffix.lower()
        if s == "k":
            val *= 1000.0
        elif s == "m":
            val *= 1_000_000.0
    c = int(round(val))
    return c if c > 0 else None


def _extract_rating_and_count(
    text: str,
    raw_rating: Any = None,
    raw_count: Any = None,
) -> tuple[float | None, int | None]:
    rating: float | None = None
    count: int | None = None

    if raw_rating is not None:
        val = _safe_float(raw_rating, 0.0)
        if 1.0 <= val <= 5.0:
            rating = round(val, 1)
    if rating is None:
        m = _STAR_RATING_EXTRACT_RE.search(text or "")
        if m:
            val = _safe_float(m.group(1), 0.0)
            if 1.0 <= val <= 5.0:
                rating = round(val, 1)

    if raw_count is not None:
        c = _safe_int(raw_count, 0)
        if c > 0:
            count = c
    if count is None:
        pm = _PAREN_COUNT_AFTER_STARS_RE.search(text or "")
        if pm:
            count = _parse_compact_count(pm.group(1), pm.group(2))
    if count is None:
        cm = _REVIEW_COUNT_EXTRACT_RE.search(text or "")
        if cm:
            count = _parse_compact_count(cm.group(1), cm.group(2))

    return rating, count


async def _try_fetch_jsonld_rating(
    client: httpx.AsyncClient,
    url: str,
    core_tokens: list[str] | None = None,
    variant_tokens: list[str] | None = None,
) -> dict[str, Any]:
    """Read standard HTTP 200 Product JSON-LD ratings, price & customer reviews."""
    host = _extract_host(url)
    if "amazon." in host or _is_non_product_store_url(url):
        return {}
    try:
        resp = await client.get(url, timeout=3.0, follow_redirects=True)
        if resp.status_code != 200 or "text/html" not in resp.headers.get("content-type", "").lower():
            return {}
        body = resp.text[:2_200_000]
        blocks = re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            body,
            re.DOTALL | re.IGNORECASE,
        )
        result: dict[str, Any] = {}
        extracted_reviews: list[dict[str, Any]] = []
        for raw_block in blocks[:12]:
            try:
                data = json.loads(raw_block.strip())
            except Exception:
                continue
            nodes: list[Any] = list(data) if isinstance(data, list) else [data]
            idx = 0
            while idx < len(nodes):
                node = nodes[idx]
                idx += 1
                if not isinstance(node, dict):
                    continue
                if "@graph" in node and isinstance(node["@graph"], list):
                    nodes.extend(n for n in node["@graph"] if isinstance(n, dict))
                if isinstance(node.get("mainEntity"), dict):
                    nodes.append(node["mainEntity"])
                if "product" not in str(node.get("@type") or "").lower():
                    continue

                node_name = str(node.get("name") or "").strip()
                if node_name and (core_tokens or variant_tokens):
                    if _has_model_prefix_conflict(node_name, variant_tokens or []):
                        continue
                    if compute_product_match(node_name, core_tokens or [], variant_tokens or []) < 0.35:
                        continue
                if isinstance(node.get("description"), str) and node["description"].strip() and "description" not in result:
                    result["description"] = re.sub(r"\s+", " ", node["description"].strip())[:600]

                agg = node.get("aggregateRating")
                if isinstance(agg, dict):
                    rv = _safe_float(agg.get("ratingValue"), 0.0)
                    rc = _safe_int(agg.get("ratingCount") or agg.get("reviewCount"), 0)
                    if 1.0 <= rv <= 5.0 and "rating" not in result:
                        result["rating"] = round(rv, 1)
                    if rc > 0 and "review_count" not in result:
                        result["review_count"] = rc

                offers = node.get("offers")
                if isinstance(offers, list) and offers:
                    offers = offers[0]
                if isinstance(offers, dict):
                    pv = _safe_float(offers.get("price") or offers.get("lowPrice"), 0.0)
                    if pv > 0 and "price_display" not in result:
                        curr = str(offers.get("priceCurrency") or "INR").upper()
                        if curr == "INR":
                            result["price_inr"] = pv
                            result["price_display"] = f"₹{int(round(pv)):,}"
                        else:
                            result["price_display"] = f"{curr} {pv:,.0f}"
                    ret_pol = offers.get("hasMerchantReturnPolicy")
                    if isinstance(ret_pol, dict) and "return_policy" not in result:
                        ret_desc = re.sub(r"\s+", " ", str(ret_pol.get("description") or "").strip())
                        if ret_desc:
                            result["return_policy"] = ret_desc[:220]
                    seller_obj = offers.get("seller")
                    if isinstance(seller_obj, dict) and seller_obj.get("name") and "seller_name" not in result:
                        result["seller_name"] = str(seller_obj["name"]).strip()[:80]

                raw_revs = node.get("review")
                rev_list = (
                    raw_revs
                    if isinstance(raw_revs, list)
                    else ([raw_revs] if isinstance(raw_revs, dict) else [])
                )
                for rev in rev_list[:6]:
                    if not isinstance(rev, dict) or len(extracted_reviews) >= 3:
                        continue
                    r_body = re.sub(
                        r"\s+",
                        " ",
                        html.unescape(str(rev.get("reviewBody") or rev.get("description") or "")).strip(),
                    )
                    r_title = re.sub(r"\s+", " ", html.unescape(str(rev.get("name") or "")).strip())
                    if len(r_body) < 25:
                        continue
                    r_rating_obj = rev.get("reviewRating")
                    r_val = (
                        _safe_float(r_rating_obj.get("ratingValue"), 0.0)
                        if isinstance(r_rating_obj, dict)
                        else 0.0
                    )
                    extracted_reviews.append(
                        {
                            "title": r_title[:80],
                            "body": r_body[:240],
                            "rating": round(r_val, 1) if 1.0 <= r_val <= 5.0 else None,
                        }
                    )

                if "rating" in result and "price_display" in result and extracted_reviews:
                    result["reviews"] = extracted_reviews
                    return result

        if extracted_reviews:
            result["reviews"] = extracted_reviews

        if "rating" not in result:
            m_agg = _JSONLD_AGG_FALLBACK_RE.search(body)
            if m_agg:
                rv = _safe_float(m_agg.group(1), 0.0)
                if 1.0 <= rv <= 5.0:
                    result["rating"] = round(rv, 1)
                    window = body[m_agg.start() : m_agg.end() + 260]
                    m_cnt = _JSONLD_COUNT_FALLBACK_RE.search(window)
                    if m_cnt:
                        rc = _safe_int(m_cnt.group(1), 0)
                        if rc > 0:
                            result["review_count"] = rc
        if "rating" not in result:
            m_micro = _MICRODATA_RATING_RE.search(body)
            if m_micro:
                rv = _safe_float(m_micro.group(1), 0.0)
                if 1.0 <= rv <= 5.0:
                    result["rating"] = round(rv, 1)
                    m_mc = _MICRODATA_COUNT_RE.search(body)
                    if m_mc:
                        rc = _safe_int(m_mc.group(1).replace(",", ""), 0)
                        if rc > 0:
                            result["review_count"] = rc

        return result
    except Exception:
        return {}


async def fetch_page_jsonld_backfill(url: str) -> dict[str, Any]:
    """Backfill missing on-page price/rating/return policy/reviews from public SSR JSON-LD."""
    clean_url = (url or "").strip()
    if not clean_url.startswith("http"):
        return {}
    if "amazon." in _extract_host(clean_url):
        return {}
    try:
        async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=4.0) as client:
            return await _try_fetch_jsonld_rating(client, clean_url)
    except Exception:
        return {}


async def fetch_cross_store_bundle(
    clean_product: str,
    product_category: str = "general_goods",
    current_url: str = "",
    core_tokens: list[str] | None = None,
    variant_tokens: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Cross-store rating, price & review fetcher (DDGS snippets + parallel JSON-LD)."""
    product = (clean_product or "").strip()
    if not product:
        return [], []

    norm_current = _extract_host(current_url)
    if product_category == "beauty_personal_care":
        allowed_map = _TRUSTED_STORES_BEAUTY
        price_q = f"{product} nykaa flipkart tatacliq price rating"
        review_q = (
            f"{product} nykaa flipkart customer reviews rating"
            if "amazon" in norm_current
            else f"{product} amazon out of 5 stars nykaa reviews"
        )
    elif product_category == "footwear_apparel":
        allowed_map = _TRUSTED_STORES_FASHION
        price_q = f"{product} myntra ajio flipkart tatacliq price"
        review_q = (
            f"{product} myntra flipkart customer reviews rating"
            if "amazon" in norm_current
            else f"{product} amazon out of 5 stars myntra reviews"
        )
    elif product_category == "general_goods":
        allowed_map = _TRUSTED_STORES_GENERAL
        price_q = (
            f"{product} flipkart pepperfry amazon price"
            if "amazon" in norm_current
            else f"{product} amazon pepperfry price rating"
        )
        review_q = (
            f"{product} flipkart customer reviews rating"
            if "amazon" in norm_current
            else f"{product} amazon out of 5 stars reviews"
        )
    else:
        allowed_map = _TRUSTED_STORES_GENERAL
        price_q = f"{product} flipkart croma reliance digital price"
        review_q = (
            f"{product} flipkart vijaysales tatacliq price"
            if "amazon" in norm_current
            else f"{product} amazon out of 5 stars croma reliance digital"
        )

    eff_core = [t.lower() for t in (core_tokens or []) if t]
    eff_variants = [t.lower() for t in (variant_tokens or []) if t]

    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        # Target DIFFERENT retail platforms than the one the user is currently viewing!
        other_retailer_domains = [
            d
            for d in allowed_map
            if not (norm_current and (norm_current == d or norm_current.endswith(f".{d}")))
        ]
        marketplace_hosts = [
            h
            for h in ("amazon.in", "flipkart.com")
            if h in other_retailer_domains
        ]
        search_jobs: list[Any] = [
            _ddgs_search_safe(price_q, max_results=10, backends=("yahoo", "duckduckgo", "bing")),
            # Cloud-IP-safe Exa search strictly targeting competing retailers (Flipkart/Amazon/Croma/etc.)
            _exa_search(
                client,
                f"{product} price rating customer reviews",
                num_results=8,
                include_domains=other_retailer_domains[:8],
                max_characters=420,
            ),
        ]
        for host in marketplace_hosts:
            search_jobs.append(
                _ddgs_search_safe(
                    f"site:{host} {product}",
                    max_results=6,
                    backends=("duckduckgo", "bing", "yahoo"),
                )
            )
            search_jobs.append(
                _ddgs_search_safe(
                    f"{product} {host.split('.')[0]} rating reviews",
                    max_results=6,
                    backends=("yahoo", "duckduckgo", "bing"),
                )
            )
        search_batches = await asyncio.gather(*search_jobs, return_exceptions=True)
        rows: list[dict[str, Any]] = []
        seen_row_urls: set[str] = set()
        for batch in search_batches:
            if not isinstance(batch, list):
                continue
            for r in batch:
                if not isinstance(r, dict):
                    continue
                u = str(r.get("href") or r.get("url") or "").strip()
                if u and u in seen_row_urls:
                    continue
                seen_row_urls.add(u)
                rows.append(r)

        matched_hosts = {_extract_host(str(r.get("href") or r.get("url") or "")) for r in rows}
        other_matched = sum(
            1
            for h in matched_hosts
            if _match_trusted_store(h, allowed_map)
            and not (norm_current and (h == norm_current or h.endswith(f".{norm_current}")))
        )
        if other_matched < 2:
            extra_rows = await _ddgs_search_safe(
                review_q, max_results=8, backends=("yahoo", "duckduckgo", "bing")
            )
            rows = list(rows) + list(extra_rows)

        offers_by_store: dict[str, dict[str, Any]] = {}
        alt_urls_by_store: dict[str, list[str]] = {}
        reviews: list[dict[str, Any]] = []
        seen_snippets: set[str] = set()

        for row in rows:
            url = str(row.get("href") or row.get("url") or "").strip()
            if not url.startswith("http"):
                continue
            host = _extract_host(url)
            store_name = _match_trusted_store(host, allowed_map)
            if not store_name:
                continue
            if norm_current and (host == norm_current or host.endswith(f".{norm_current}")):
                continue

            row_title = re.sub(r"\s+", " ", str(row.get("title") or "").strip())
            row_body = re.sub(r"\s+", " ", str(row.get("body") or "").strip())
            combined = f"{row_title} {row_body}".strip()

            if _has_star_variant_conflict(product, combined):
                continue
            if _has_model_prefix_conflict(f"{combined} {url}", eff_variants):
                continue
            p_match = compute_product_match(f"{combined} {url}", eff_core, eff_variants)
            if p_match < 0.36:
                continue

            is_non_product = _is_non_product_store_url(url)
            price_val, price_display = _extract_price(combined)
            rating_val, review_cnt = _extract_rating_and_count(combined)
            if is_non_product and rating_val is not None:
                if compute_product_match(row_body, eff_core, eff_variants) < 0.65:
                    rating_val, review_cnt = None, None

            snippet = row_body[:200].rstrip() if row_body else row_title[:200].rstrip()

            existing = offers_by_store.get(store_name)
            if existing is None:
                if len(offers_by_store) < 6:
                    offers_by_store[store_name] = {
                        "store_name": store_name,
                        "title": row_title[:100],
                        "snippet": snippet,
                        "price_inr": price_val,
                        "price_display": price_display,
                        "rating": rating_val,
                        "review_count": review_cnt,
                        "url": url,
                        "_is_product_url": not is_non_product,
                    }
                    alt_urls_by_store[store_name] = [url] if not is_non_product else []
            else:
                if not is_non_product and not existing.get("_is_product_url"):
                    existing["url"] = url
                    existing["title"] = row_title[:100]
                    existing["_is_product_url"] = True
                if not is_non_product and url not in alt_urls_by_store.get(store_name, []):
                    alt_urls_by_store.setdefault(store_name, []).append(url)
                if existing.get("rating") is None and rating_val is not None:
                    existing["rating"] = rating_val
                if existing.get("review_count") is None and review_cnt is not None:
                    existing["review_count"] = review_cnt
                if not existing.get("price_display") and price_display:
                    existing["price_inr"] = price_val
                    existing["price_display"] = price_display

            if len(snippet) >= 25 and len(reviews) < 4 and not is_non_product:
                key = snippet[:70].lower()
                if key not in seen_snippets:
                    seen_snippets.add(key)
                    reviews.append(
                        {
                            "store_source": f"{store_name} Store Review",
                            "platform": store_name,
                            "title": row_title[:90] or f"{store_name} Customer Review",
                            "text": snippet,
                            "rating": rating_val,
                            "url": url,
                            "p_match": p_match,
                        }
                    )

        # Layer 2: Parallel public JSON-LD / microdata ratings, prices & buyer reviews
        enrich_targets: list[tuple[str, str]] = []
        for s_name, offer in offers_by_store.items():
            cand_urls = alt_urls_by_store.get(s_name) or (
                [offer["url"]] if offer.get("_is_product_url") else []
            )
            for u in cand_urls[:2]:
                if "amazon." not in _extract_host(u):
                    enrich_targets.append((s_name, u))
            if len(enrich_targets) >= 5:
                break

        if enrich_targets:
            jld_results = await asyncio.gather(
                *[
                    _try_fetch_jsonld_rating(client, u, eff_core, eff_variants)
                    for _, u in enrich_targets
                ],
                return_exceptions=True,
            )
            jld_reviews: list[dict[str, Any]] = []
            for (s_name, u), jld in zip(enrich_targets, jld_results):
                if not isinstance(jld, dict) or not jld:
                    continue
                offer = offers_by_store.get(s_name)
                if not offer:
                    continue
                if offer.get("rating") is None and jld.get("rating") is not None:
                    offer["rating"] = jld["rating"]
                    offer["url"] = u
                if offer.get("review_count") is None and jld.get("review_count") is not None:
                    offer["review_count"] = jld["review_count"]
                if not offer.get("price_display") and jld.get("price_display"):
                    offer["price_inr"] = jld.get("price_inr")
                    offer["price_display"] = jld["price_display"]
                for rv in jld.get("reviews") or []:
                    body_txt = str(rv.get("body") or "").strip()
                    if not body_txt:
                        continue
                    r_score = rv.get("rating")
                    r_title = str(rv.get("title") or "").strip()
                    prefix = f"{r_score}/5: " if r_score else ""
                    composed = f"{prefix}{r_title} — {body_txt}" if r_title else f"{prefix}{body_txt}"
                    key = composed[:70].lower()
                    if key not in seen_snippets:
                        seen_snippets.add(key)
                        jld_reviews.append(
                            {
                                "store_source": f"{s_name} Customer Review",
                                "platform": s_name,
                                "title": r_title or f"{s_name} Buyer Review",
                                "text": composed[:260],
                                "rating": r_score,
                                "url": u,
                                "p_match": 0.9,
                            }
                        )
            if jld_reviews:
                reviews = (jld_reviews + reviews)[:6]

        offers: list[dict[str, Any]] = []
        for offer in offers_by_store.values():
            offer.pop("_is_product_url", None)
            offers.append(offer)

    return offers, reviews
