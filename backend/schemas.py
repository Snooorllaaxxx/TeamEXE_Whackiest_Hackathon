from typing import Any, Literal

from pydantic import BaseModel, Field, PrivateAttr


class PageReviewInput(BaseModel):
    rating: float | None = None
    title: str = ""
    body: str = ""
    verified_purchase: bool = False
    helpful_votes: int = 0
    date: str = ""


class AuditRequest(BaseModel):
    url: str
    title: str
    bullets: list[str] = Field(default_factory=list)
    description: str = ""
    specs: list[str] = Field(default_factory=list)
    page_rating: float | None = None
    page_review_count: int | None = None
    page_reviews: list[str | dict[str, Any]] = Field(default_factory=list)
    seller_name: str = ""
    seller_rating: str = ""
    seller_badges: list[str] = Field(default_factory=list)
    return_policy: str = ""
    user_priority: str = "Best Value"
    user_priorities: list[str] = Field(default_factory=list)
    price_inr: float | None = None
    product_category: str = ""
    specific_query: str = ""


class Telemetry(BaseModel):
    scanned: int = 0
    dropped: int = 0
    verified: int = 0
    authors_checked: int = 0
    spam_removed: int = 0
    spam_reasons: list[str] = Field(default_factory=list)


class SourceCitation(BaseModel):
    source_id: str = ""
    label: str = ""
    url: str = ""
    platform: str = ""


class CitedPoint(BaseModel):
    title: str = ""
    detail: str = ""
    severity: Literal["high", "medium", "low"] = "medium"
    source_ids: list[str] = Field(default_factory=list)
    citations: list[SourceCitation] = Field(default_factory=list)
    # Human-readable origins backing this point, e.g. ["Reddit", "Flipkart", "On-page"]
    platforms: list[str] = Field(default_factory=list)
    mention_count: int = 0


class ClaimMarker(BaseModel):
    exact_page_text: str = ""
    status: Literal["false", "caveated", "verified"] = "caveated"
    reality_note: str = ""
    evidence_excerpt: str = ""
    source_url: str = ""
    source_ids: list[str] = Field(default_factory=list)
    citations: list[SourceCitation] = Field(default_factory=list)


class SellerSafety(BaseModel):
    seller_name: str = "Unknown Seller"
    risk_level: Literal["low", "medium", "high"] = "medium"
    trust_score: int = Field(default=60, ge=0, le=100)
    seller_rating: str = ""
    fulfillment_badges: list[str] = Field(default_factory=list)
    return_policy: str = ""
    positive_signals: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AlternativeRecommendation(BaseModel):
    product_name: str
    why_community_prefers_it: str = ""
    best_for: str = ""
    tradeoff: str = ""
    reliability_note: str = ""
    reliability_score: int | None = Field(default=None, ge=0, le=100)
    price_tier: Literal["Cheaper", "Similar", "Higher"] = "Similar"
    source_kind: Literal["User Mentioned", "Reliable Peer"] = "User Mentioned"
    mention_count: int = 1
    source_url: str = ""
    source_ids: list[str] = Field(default_factory=list)
    citations: list[SourceCitation] = Field(default_factory=list)


class SourceBreakdown(BaseModel):
    reddit: int = 0
    quora: int = 0
    forums: int = 0
    hackernews: int = 0
    stackexchange: int = 0
    stores: int = 0


class PriceOffer(BaseModel):
    store_name: str
    price_inr: float | None = None
    price_display: str = ""
    rating: float | None = None
    review_count: int | None = None
    trust_tier: Literal[
        "Official Store", "Verified Retailer", "Check Seller"
    ] = "Verified Retailer"
    review_snippet: str = ""
    safety_note: str = ""
    url: str = ""


class VerifiedSource(BaseModel):
    source_id: str
    platform: str = "reddit"
    community: str = ""
    title: str = ""
    excerpt: str = ""
    url: str = ""
    author: str = ""
    upvotes: int = 0
    discussion_age_days: int | None = None
    account_age_days: int | None = None
    author_karma: int | None = None
    author_post_count: int | None = None
    reply_agreement: Literal["agreed", "mixed", "disputed", "none"] = "none"
    agreeing_replies: int = 0
    disagreeing_replies: int = 0
    authenticity_score: int = Field(default=60, ge=0, le=100)
    authenticity_tier: Literal["High Trust", "Genuine", "Caution"] = "Genuine"
    authenticity_reasons: list[str] = Field(default_factory=list)
    llm_authenticity_note: str = ""


class AuditResponse(BaseModel):
    verdict: Literal["BUY", "CAUTION", "SKIP"] = "CAUTION"
    verdict_headline: str = ""
    claims_summary: str = ""
    appreciate_summary: str = ""
    complaint_summary: str = ""
    store_review_summary: str = ""
    live_briefing: str = ""
    truth_score: int = Field(default=65, ge=0, le=100)
    telemetry: Telemetry = Field(default_factory=Telemetry)
    pros: list[CitedPoint] = Field(default_factory=list)
    cons: list[CitedPoint] = Field(default_factory=list)
    claim_markers: list[ClaimMarker] = Field(default_factory=list)
    seller_safety: SellerSafety = Field(default_factory=SellerSafety)
    alternatives: list[AlternativeRecommendation] = Field(default_factory=list)
    price_comparison: list[PriceOffer] = Field(default_factory=list)
    store_comparisons: list[PriceOffer] = Field(default_factory=list)
    price_safety_verdict: str = ""
    verified_sources: list[VerifiedSource] = Field(default_factory=list)
    source_breakdown: SourceBreakdown = Field(default_factory=SourceBreakdown)
    audio_summary: str = ""
    cached: bool = False
    _is_fallback: bool = PrivateAttr(default=False)


class ChatRequest(BaseModel):
    url: str = ""
    product_title: str = ""
    bullets: list[str] = Field(default_factory=list)
    price_inr: float | None = None
    user_query: str = ""
    distilled_keywords: list[str] = Field(default_factory=list)
    product_category: str = "complex_tech"


class ChatResponse(BaseModel):
    reply: str
    used_escalation: bool = False
    citations: list[SourceCitation] = Field(default_factory=list)


class AudioRequest(BaseModel):
    text: str
    language: str = "en"
