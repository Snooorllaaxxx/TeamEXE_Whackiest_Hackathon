# GroundTruth v2

**AI-Powered Product Claim & Review Verification Agent for Online Shopping**

[![Hackathon](https://img.shields.io/badge/Hackathon-wHACKiest%202026-2563EB)](#teamexe)
[![Track](https://img.shields.io/badge/Track-Beyond%20the%20Browser-7C3AED)](#why-groundtruth)
[![Platform](https://img.shields.io/badge/Chrome%20Extension-Manifest%20V3-059669)](#end-to-end-architecture)
[![AI](https://img.shields.io/badge/AI-Gemini%20%7C%20ElevenLabs-EA580C)](#4-grounded-synthesis-overlays--voice-backendanalyzerpy)

**GroundTruth v2** is a Manifest V3 Chrome browser extension and deterministic Python verification pipeline built by **TeamEXE** for **wHACKiest 2026** (*Track 2: Beyond the Browser*).

When you open any online shopping product page and click the extension, GroundTruth extracts the listing's specifications and marketing claims, searches real human discussions across Reddit, Hacker News, Stack Exchange, and niche forums, filters out bots and paid shills using account metadata and thread consensus, checks live prices and ratings across competing stores, and compares real-world owner consensus directly against the storefront's claims—rendered inside a **4-tab Chrome Side Panel** and **non-destructive on-page Shadow-DOM overlays**.

---

## Why GroundTruth?

E-commerce product pages are packed with inflated marketing promises, cherry-picked ratings, and incentivized reviews. Before making a purchase, shoppers routinely open dozens of tabs to cross-check Reddit threads, enthusiast forums, and rival stores manually.

GroundTruth v2 automates that entire research loop inside your active shopping tab while enforcing a strict architectural split:

- **100% Deterministic Data Collection & Trust Scoring (Python):** Every URL, upvote count, Reddit author profile, reply consensus ratio, and cross-store price comes from real APIs or live DOM extraction—never from LLM memory.
- **Grounded Synthesis & Citation Resolution (Gemini):** Gemini receives only cleaned, pre-scored evidence tagged with deterministic source IDs (`[S1]`, `[S2]`, …), and Python resolves every citation back to its verified URL—eliminating hallucinated links.

---

## End-to-End Architecture

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ 1. CHROME EXTENSION (Manifest V3)                                            │
│    Product Page (Amazon / Flipkart / Croma / Nykaa / Myntra)                 │
│         │                                                                    │
│         ▼                                                                    │
│    extension/content.js ──► JSON-LD, specs, claims, seller & 15 reviews      │
│    extension/background.js ──► Streams payload via MV3 Port (POST /audit)    │
└──────────────────────────────────────┬───────────────────────────────────────┘
                                       │
                                       ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│ 2. PYTHON VERIFICATION PIPELINE (FastAPI)                                    │
│    backend/main.py ──► Parallel async orchestration                          │
│      ├── backend/retriever.py ──► Arctic Shift Reddit, HN, SE, Forums, Stores│
│      ├── backend/filter.py    ──► Pre-filter, reply consensus, author lookup │
│      │                            & deterministic 0–100 Authenticity Score   │
│      └── backend/analyzer.py  ──► Gemini synthesis + [S#] URL resolver       │
└──────────────────────────────────────┬───────────────────────────────────────┘
                                       │
                    ┌──────────────────┴──────────────────┐
                    ▼                                     ▼
┌───────────────────────────────────────┐ ┌────────────────────────────────────┐
│ 3A. 4-TAB SIDE PANEL                  │ │ 3B. ON-PAGE SHADOW-DOM OVERLAYS    │
│  • Overview (Verdict & Seller Trust)  │ │  • Non-destructive claim badges    │
│  • Claims   (Verified / Caveated)     │ │  • Click-to-inspect evidence cards │
│  • Stores   (Rival prices & ratings)  │ │                                    │
│  • Sources  (Scored reviews & chips)  │ │ 3C. ON-DEMAND VOICE & Q&A          │
│                                       │ │  • POST /audio (ElevenLabs TTS)    │
│                                       │ │  • POST /chat  (Grounded Gemini)   │
└───────────────────────────────────────┘ └────────────────────────────────────┘
```
---

## How It Works Under the Hood

### 1. Zero-Blocking In-Page Extraction (`extension/content.js` & `extension/background.js`)
- **JSON-LD First:** Parses `<script type="application/ld+json">` (`Product`, `AggregateRating`, `Offer`, `Review`) before traversing the DOM so lazy-loaded SPA fields are never missed.
- **Complete Listing Capture:** Extracts up to **12 un-truncated feature bullets**, **12 specification table rows**, product description, overall star rating and review count, return policy, seller metadata/badges (`Amazon Fulfilled`, `Flipkart Assured`, `Official Store`), and up to **15 structured buyer reviews** (rating, title, body, verified purchase badge, helpful votes, date).
- **MV3 Port Relay:** `extension/background.js` streams the structured payload over a Manifest V3 Port to `POST /audit`.

### 2. Multi-Source Forum & Cross-Store Retrieval (`backend/retriever.py`)
- **Product Query Normalization (`extract_search_query` & `extract_product_tokens`):** Strips marketplace clutter (`No Cost EMI`, color/RAM parentheses, marketing adjectives) into `core_tokens` (brand/product line) and `variant_tokens` (exact model identifiers like `pro`, `ultra`, `max`, `12r`, `xm5`).
- **Discussion Forums:**
  - **Reddit (Arctic Shift + Search Discovery):** Combines targeted search (`site:reddit.com "<product>" (review OR problem OR issue OR worth OR alternative)`) with scoped Arctic Shift post searches across category-matched subreddits (`r/headphones`, `r/GadgetsIndia`, `r/IndianSkincareAddicts`, `r/laptops`, `r/BuyItForLife`). Fetches full parent-to-child comment trees (`limit=40`) for the top 5 posts, supplements via comment search if needed, and strictly validates every link against `https://www.reddit.com/r/{subreddit}/comments/{post_id}/...`.
  - **Hacker News:** Queries Algolia HN Search (`tags=comment`) linking directly to `news.ycombinator.com/item?id=...`.
  - **Stack Exchange:** Queries Stack Exchange API v2.3 across category-mapped communities (`sound`, `photo`, `cooking`, `fitness`, `bicycles`, `diy`, `superuser`, `electronics`).
  - **Niche Web Forums & Q&A:** Searches `techenclave.com`, `head-fi.org`, `notebookcheck.net`, `gsmarena.com`, `team-bhp.com`, and `quora.com` via `ddgs` (auto-upgrading to `Serper` when `SERPER_API_KEY` is configured and `Exa` full-text highlights when `EXA_API_KEY` is configured).
- **Cross-Store Pricing & Counterpart Reviews:**
  - Adapts target stores dynamically by category: **Tech/General** (`amazon.in`, `amazon.com`, `flipkart.com`, `croma.com`, `reliancedigital.in`, `vijaysales.com`, `tatacliq.com`, `bestbuy.com`), **Beauty** (`nykaa.com`, `tirabeauty.com`, `purplle.com`), and **Fashion** (`myntra.com`, `ajio.com`, `tatacliq.com`).
  - Pulls cross-store prices, star ratings, counterpart buyer reviews, and lightweight 3-second HTML JSON-LD `AggregateRating` reads on non-anti-bot retail/D2C storefronts.
- **Exact-Model Guardrails (`compute_product_match`):** Weights **40% core brand/line overlap + 60% exact model/variant overlap (`P_match`)**, penalizes sibling models by **0.25×** (`12` vs `12R`, `Pro` vs base, `XM4` vs `XM5`), and rejects appliance efficiency mismatches (`5-Star` vs `3-Star`).

### 3. Multi-Stage Bot & Paid-Review Authentication (`backend/filter.py` & `backend/analyzer.py`)
- **Stage 1 — Surface & Thread-Consensus Pre-Filter (Python):**
  - Removes `[deleted]`/`[removed]`, low-effort comments (`< 12` words), affiliate/sponsored/PR spam (`amzn.to`, `review unit`, `sponsored`, `use my code`, `gifted by`, SEO listicles like `"Top 10 best..."`), broken URLs, near-duplicates (`> 65%` token Jaccard overlap), and off-model threads (`P_match < 0.50`).
  - Walks Reddit comment trees prior to flattening to tally direct child replies that **corroborate** (`"same issue"`, `"can confirm"`, `"100%"`, `"happened to me"`) versus **dispute** (`"not true"`, `"mine doesn't"`, `"shill"`, `"misleading"`, weighted higher when pushback out-upvotes the parent).
- **Stage 2 — Author Profile Enrichment (Python):**
  - Enriches the top ~12 candidate Reddit authors (1-hour cache, 3.5s timeout) via `user/{author}/about.json` and Arctic Shift author history to inspect **account age (days)**, **link + comment karma**, **recent activity volume**, and **subreddit diversity** (flagging single-subreddit astroturf/shill accounts).
  - Filters store reviews for generic 2-word fluff (`"good product"`, `"nice"`), prioritizing **Verified Purchase / Certified Buyer** badges, helpful votes, review depth, and long-term usage cues.
- **Stage 3 — Semantic Tone Audit (Gemini):**
  - Evaluates up to **15 top community discussions** and **11 store reviews** alongside their trust metadata (`trust=78/100`, `acct=820d`, `karma=4200`, `upvotes=34`, `replies=agreed(+3/-0)`) to flag subtle promotional bias and generate per-source `Authenticity Check` notes.

### 4. Grounded Synthesis, Overlays & Voice (`backend/analyzer.py`)
- **Model Pipeline:** Uses the official `google-genai` SDK (`GEMINI_MODEL` if set, else `gemini-3.5-flash-lite` → `gemini-3.8-flash` → `gemini-2.5-flash`, `temperature=0.2`, structured JSON output).
- **Deterministic `[S#]` Citation Resolver:** Gemini outputs structured pros, cons, claim checks, alternatives, a long-term failure radar, and a day-one unboxing checklist citing `[S#]` IDs, which Python resolves back to verified URLs in `source_registry`.
- **4-Tab Chrome Side Panel & On-Page Overlays:**
  - **Overview:** `BUY` / `CAUTION` / `SKIP` verdict, Product Truth Score, Seller Trust badge, top pros/cons, Day-One Unboxing Checklist, and Long-Term Failure Radar.
  - **Claims:** Verbatim product page claims labeled `verified`, `caveated`, or `false` with reality notes and cited evidence excerpts.
  - **Stores:** Cross-store price comparison, ratings, and counterpart buyer reviews.
  - **Sources:** Ranked discussions and buyer reviews with `0–100` Authenticity Scores, transparent reason chips (`4.2yr account`, `14k karma`, `3 agreeing replies`, `Verified Purchase`), and Gemini `Authenticity Check` notes.
  - **Shadow-DOM Page Overlays:** Injects non-destructive claim status badges directly next to matched product claims with click-to-inspect popovers.
- **On-Demand Voice & Grounded Q&A:** Browser Web Speech API (`SpeechRecognition`) for voice questions (`POST /chat`) and **ElevenLabs Flash v2.5** (`eleven_flash_v2_5`, `mp3_44100_128` via `POST /audio`) for spoken verdict briefings.

---

## Three-Score Trust Framework

GroundTruth v2 separates **review authenticity**, **seller reliability**, and **overall product honesty** into three distinct scores:

| Score | Range | Engine | Scoring Criteria & Badges |
| :--- | :---: | :--- | :--- |
| **Per-Review Authenticity**<br>*(Sources Tab)* | `0–100` | Deterministic Python<br>(`compute_authenticity_score`) | **Account Trust (0–30):** Account age (`≥2yr`: +12, `≥1yr`: +10, `<30d`: −5), karma (`≥5k`: +10, `≥1k`: +8, `<15`: −3), subreddit diversity (`≥5` subs: +8, single-sub spam: −4)<br>**Community Consensus (0–25):** Log-scaled upvotes (0–14) + reply agreement (`agreed`: +11, `mixed`: +5, `disputed`: −6, `controversial`: −3)<br>**Ownership & Depth (0–25):** First-person cues (+12), usage duration (+7), length (+2 to +6), generic hype (−8)<br>**Match & Recency (0–20):** `12 × P_match` + age (`≤180d`: +8, `≤1yr`: +7, `≤2yr`: +5)<br>**Badges:** `High Trust` (`≥76`), `Genuine` (`54–75`), `Caution` (`<54`) |
| **Seller Trust Score**<br>*(Overview Tab)* | `0–100` | Deterministic Python<br>(`evaluate_seller_safety`) | Starts at **72**; adds for recognized/authorized sellers (+12), `Amazon Fulfilled` / `Flipkart Assured` / `Official Store` (+10), rating `≥85%` or `≥4.2★` (+8), and 7–30 day return window (+8). Deducts for missing seller (−14), rating `<70%` (−22), `Service center replacement only` (−18), `Non-returnable` (−22), `Replacement only` (−8), or `Open-box delivery` (−6).<br>**Risk Badges:** `LOW`, `MEDIUM`, `HIGH` |
| **Product Truth Score**<br>*(Hero Header)* | `0–100` | Gemini Synthesis<br>(`analyzer.py`) | Evaluates how honestly the listing's claims hold up against verified owner pros, defect severity, and cross-store value.<br>**Verdicts:** `BUY` (`≥75`), `CAUTION` (`50–74`), `SKIP` (`<50`) |

---

## Backend API Reference

| Endpoint | Method | Description |
| :--- | :---: | :--- |
| `/audit` | `POST` | Runs parallel forum retrieval, cross-store lookup, two-stage authenticity filtering, and Gemini claim synthesis. |
| `/audio` | `POST` | Synthesizes on-demand spoken verdict briefings using ElevenLabs Flash v2.5 (`eleven_flash_v2_5`). |
| `/chat` | `POST` | Answers follow-up user questions grounded strictly in the audited product's verified `[S#]` evidence. |

---

## Repository Structure

```text
TeamEXE_Whackiest_Hackathon/
├── extension/
│   ├── manifest.json           # Manifest V3 configuration & Side Panel permissions
│   ├── content.js              # JSON-LD + DOM scraper & Shadow-DOM claim overlays
│   ├── background.js           # MV3 service worker & Port bridge to backend
│   └── sidepanel/              # 4-tab UI (Overview, Claims, Stores, Sources), voice & chat
├── backend/
│   ├── main.py                 # FastAPI server (/audit, /audio, /chat) & async orchestrator
│   ├── retriever.py            # Arctic Shift Reddit, HN, StackExchange, forums & store search
│   ├── filter.py               # Stage 1 pre-filter, reply consensus, author lookup & scoring
│   ├── analyzer.py             # Gemini synthesis, claim verification & [S#] URL resolver
│   └── requirements.txt        # Python dependencies (fastapi, google-genai, ddgs, httpx, etc.)
├── scripts/
│   └── readme_gen.py           # Automated README generator powered by Gemini
├── .github/workflows/          # GitHub Actions CI/CD workflows
└── PROBLEM_STATEMENT.md        # wHACKiest 2026 problem statement & solution breakdown
```

---

## Getting Started

### Prerequisites
- **Google Chrome** (or any Chromium browser supporting Manifest V3 Side Panel)
- **Python 3.10+**
- **Gemini API Key** (`GEMINI_API_KEY`)
- *(Optional)* **ElevenLabs API Key** (`ELEVENLABS_API_KEY`) for spoken briefings, plus `SERPER_API_KEY` or `EXA_API_KEY` for upgraded forum search

### 1. Clone the Repository
```bash
git clone [https://github.com/Not-Named-Later/TeamEXE_Whackiest_Hackathon.git](https://github.com/Not-Named-Later/TeamEXE_Whackiest_Hackathon.git)
cd TeamEXE_Whackiest_Hackathon
```

### 2. Configure & Run the Backend
```bash
cd backend
pip install -r requirements.txt
```

Set your environment variables:

```bash
# Linux / macOS
export GEMINI_API_KEY="your_gemini_api_key"
export ELEVENLABS_API_KEY="your_elevenlabs_api_key"   # Optional (for TTS audio)
```

```powershell
# Windows PowerShell
$env:GEMINI_API_KEY="your_gemini_api_key"
$env:ELEVENLABS_API_KEY="your_elevenlabs_api_key"     # Optional (for TTS audio)
```

Start the FastAPI server:
```bash
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Load the Chrome Extension
1. Open `chrome://extensions` in Google Chrome.
2. Enable **Developer mode** in the top-right corner.
3. Click **Load unpacked** and select the `extension/` directory.
4. Visit any product page on Amazon, Flipkart, Croma, Nykaa, Myntra, or another online store, click the **GroundTruth** extension icon, and start an audit.

---

## TeamEXE

Built during **wHACKiest 2026** by students from **M.S. Ramaiah Institute of Technology (MSRIT), Bengaluru**:

- **Swastik Bhandary**
- **Sanchit**
- **Shawn**
