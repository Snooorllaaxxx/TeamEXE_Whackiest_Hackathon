(() => {
  if (window.__GROUNDTRUTH_CONTENT_LOADED__) {
    return;
  }
  window.__GROUNDTRUTH_CONTENT_LOADED__ = true;

  const DEFAULT_BACKEND_URL = "https://teamexewhackiesthackathon-production.up.railway.app";
  const LEGACY_LOCAL_BACKEND_URL = "http://127.0.0.1:8000";
  const OVERLAY_HOST_ID = "gt-claim-overlay-host";

  let cachedBackendUrl = DEFAULT_BACKEND_URL;

  function normalizeBackendUrl(rawUrl) {
    const cleaned = String(rawUrl || "").trim().replace(/\/+$/, "");
    return cleaned || DEFAULT_BACKEND_URL;
  }

  async function getBackendUrl() {
    try {
      if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
        const stored = await chrome.storage.local.get(["backendUrl", "railwayDefaultMigrated"]);
        const rawSaved = String((stored && stored.backendUrl) || "").trim().replace(/\/+$/, "");
        if (!stored || (!stored.railwayDefaultMigrated && rawSaved === LEGACY_LOCAL_BACKEND_URL)) {
          cachedBackendUrl = DEFAULT_BACKEND_URL;
          return DEFAULT_BACKEND_URL;
        }
        cachedBackendUrl = normalizeBackendUrl(rawSaved);
        return cachedBackendUrl;
      }
    } catch (_err) {}
    return cachedBackendUrl || DEFAULT_BACKEND_URL;
  }

  try {
    getBackendUrl().catch(() => {});
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.onChanged) {
      chrome.storage.onChanged.addListener((changes, areaName) => {
        if (areaName === "local" && changes && changes.backendUrl) {
          cachedBackendUrl = normalizeBackendUrl(changes.backendUrl.newValue);
        }
      });
    }
  } catch (_storageInitErr) {}

  const PROMO_BULLET_RE =
    /\b(no\s+cost\s+emi|bank\s+offer|instant\s+discount|cashback|credit\s+card|free\s+delivery|fast\s+delivery|exchange\s+offer|gst\s+invoice|limited\s+time\s+deal|coupon|partner\s+offers?|pay\s+on\s+delivery|inclusive\s+of\s+all\s+taxes|easy\s+returns?|shipping\s+charges?)\b/i;

  const PC_COOLER_GUARD_RE =
    /\b(?:cpu\s*cooler|laptop\s*cool(?:er|ing\s*pad)|liquid\s*cooler|aio\s*cooler|heatsink)\b/i;
  const COOLING_APPLIANCE_RE =
    /\b(?:air\s*cooler|desert\s*cooler|tower\s*cooler|personal\s*cooler|room\s*cooler|window\s*ac|split\s*ac|inverter\s*ac|portable\s*ac|air\s*conditioner|ceiling\s*fan|pedestal\s*fan|table\s*fan|wall\s*fan|exhaust\s*fan|bldc\s*fan|tower\s*fan|honeycomb\s*pad|air\s*throw|ton\s*\d\s*star\s*(?:inverter\s*)?(?:split|window)?\s*ac)\b/i;
  const HOME_APPLIANCE_RE =
    /\b(?:refrigerator|fridge|washing\s*machine|washer\s*dryer|microwave|air\s*fryer|air\s*purifier|water\s*purifier|ro\s*purifier|mixer\s*grinder|juicer\s*mixer|induction\s*cooktop|dishwasher|vacuum\s*cleaner|robot\s*vacuum|geyser|water\s*heater|room\s*heater|steam\s*iron|dry\s*iron|electric\s*kettle|toaster|otg\s*oven|kitchen\s*chimney|coffee\s*maker|espresso\s*machine|wet\s*grinder|food\s*processor|voltage\s*stabilizer)\b/i;
  const FOOTWEAR_APPAREL_RE =
    /\b(?:running\s*shoes?|sports\s*shoes?|walking\s*shoes?|casual\s*shoes?|formal\s*shoes?|sneakers?|loafers?|boots|sandals?|slippers?|flip\s*flops?|clogs|crocs|footwear|shoes?\b|t-?shirt|polo\s*shirt|jeans|trousers|joggers|hoodie|sweatshirt|jacket|blazer|kurta|kurti|saree|lehenga|backpack|luggage|suitcase|trolley\s*bag|sunglasses)\b/i;
  const BEAUTY_PERSONAL_CARE_RE =
    /\b(?:serum|sunscreen|moisturi[sz]er|cleanser|face\s*wash|facewash|toner|retinol|niacinamide|salicylic|hyaluronic|glycolic|spf\s*\d+|shampoo|conditioner|hair\s*(?:oil|mask|dryer|straightener)|body\s*(?:lotion|wash)|perfume|deodorant|fragrance|lipstick|foundation|mascara|skincare|cosmetic|whey\s*protein|creatine|multivitamin|supplement|trimmer|shaver|epilator|electric\s*toothbrush)\b/i;
  const LAPTOP_PC_RE =
    /\b(?:laptop|macbook|notebook|chromebook|ultrabook|gaming\s*laptop|desktop\s*pc|mini\s*pc|monitor|graphics\s*card|rtx\s*\d{3,4}|gtx\s*\d{3,4}|radeon|ryzen|intel\s*core|motherboard|nvme|internal\s*ssd|external\s*ssd|ddr[45]|mechanical\s*keyboard|gaming\s*mouse|wi-?fi\s*router|mesh\s*router)\b/i;
  const SMARTPHONE_TABLET_RE =
    /\b(?:smartphone|5g\s*phone|mobile\s*phone|iphone|galaxy\s*[smafz]\d|pixel\s*\d|oneplus|redmi|realme|poco\s*[a-z0-9]|iqoo|vivo\s*[a-z0-9]|oppo\s*[a-z0-9]|motorola|moto\s*[ge]|nothing\s*phone|ipad|tablet|galaxy\s*tab|kindle)\b/i;
  const AUDIO_WEARABLE_RE =
    /\b(?:earbuds?|tws|true\s*wireless|headphones?|headset|earphones?|neckband|in-?ear\s*monitor|soundbar|bluetooth\s*speaker|party\s*speaker|smart\s*speaker|smart\s*watch|fitness\s*(?:band|tracker)|smart\s*ring|airpods|wh-1000|wf-1000)\b/i;
  const CAMERA_TV_RE =
    /\b(?:dslr|mirrorless|action\s*camera|gopro|dash\s*cam|security\s*camera|cctv|webcam|camera\s*lens|smart\s*tv|led\s*tv|qled\s*tv|oled\s*tv|4k\s*tv|uhd\s*tv|google\s*tv|fire\s*tv|projector)\b/i;

  const GENERIC_REVIEW_RE =
    /^(?:good|nice|super|awesome|best|ok|okay|great|bad|worst|amazing|excellent|superb|fantastic|value\s+for\s+money|worth\s+(?:it|buying)|good\s+product|nice\s+product|very\s+good|very\s+nice|not\s+bad|loved\s+it|love\s+it|fine|average)[.!,\s]*$/i;

  function normalizeText(value) {
    return String(value || "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function trimText(text, maxChars) {
    const clean = normalizeText(text);
    if (clean.length <= maxChars) return clean;
    const cut = clean.slice(0, maxChars).replace(/\s+\S*$/, "").trim();
    return cut || clean.slice(0, maxChars).trim();
  }

  function queryFirstText(selectors) {
    for (const selector of selectors) {
      try {
        const el = document.querySelector(selector);
        if (!el) continue;
        const text =
          el.tagName === "META"
            ? normalizeText(el.getAttribute("content"))
            : normalizeText(el.textContent);
        if (text) return text;
      } catch (_err) {}
    }
    return "";
  }

  function isSafeHttpUrl(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch (_err) {
      return false;
    }
  }

  function openExternalUrl(url) {
    if (!isSafeHttpUrl(url)) return;
    try {
      chrome.runtime.sendMessage({ type: "GROUNDTRUTH_OPEN_URL", url }, () => {
        if (chrome.runtime.lastError) {
          window.open(url, "_blank", "noopener,noreferrer");
        }
      });
    } catch (_err) {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  function classifyProductCategory(title, bullets, url = "") {
    const titleStr = String(title || "").trim();
    const urlSlug = String(url || window.location.href || "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, " ");
    const bulletsStr = (bullets || []).slice(0, 6).join(" ");
    const primary = `${titleStr} ${urlSlug}`;
    const combined = `${primary} ${bulletsStr}`;

    for (const text of [primary, combined]) {
      if (PC_COOLER_GUARD_RE.test(text)) return "laptop_pc";
      if (COOLING_APPLIANCE_RE.test(text)) return "cooling_appliance";
      if (HOME_APPLIANCE_RE.test(text)) return "home_appliance";
      if (FOOTWEAR_APPAREL_RE.test(text)) return "footwear_apparel";
      if (BEAUTY_PERSONAL_CARE_RE.test(text)) return "beauty_personal_care";
      if (LAPTOP_PC_RE.test(text)) return "laptop_pc";
      if (SMARTPHONE_TABLET_RE.test(text)) return "smartphone_tablet";
      if (AUDIO_WEARABLE_RE.test(text)) return "audio_wearable";
      if (CAMERA_TV_RE.test(text)) return "camera_tv";
    }
    return "general_goods";
  }

  /* =====================================================================
   * Priority 1: JSON-LD Structured Data Extraction (Lazy-Load Safe!)
   * ===================================================================== */
  function extractJsonLdProduct() {
    const result = {
      title: "",
      description: "",
      price_inr: null,
      page_rating: null,
      page_review_count: null,
      seller_name: "",
      return_policy: "",
      reviews: [],
    };

    const scripts = document.querySelectorAll('script[type="application/ld+json"]');
    scripts.forEach((script) => {
      let parsed;
      try {
        parsed = JSON.parse(script.textContent || "");
      } catch (_err) {
        return;
      }
      const queue = Array.isArray(parsed) ? [...parsed] : [parsed];
      while (queue.length > 0) {
        const node = queue.shift();
        if (!node || typeof node !== "object") continue;
        if (Array.isArray(node["@graph"])) {
          queue.push(...node["@graph"]);
        }
        if (node.mainEntity && typeof node.mainEntity === "object") {
          queue.push(node.mainEntity);
        }
        const rawType = Array.isArray(node["@type"])
          ? node["@type"].join(" ")
          : String(node["@type"] || "");
        if (!/product/i.test(rawType)) continue;

        if (!result.title && typeof node.name === "string") {
          result.title = normalizeText(node.name);
        }
        if (!result.description && typeof node.description === "string") {
          result.description = normalizeText(node.description).slice(0, 800);
        }

        const agg = node.aggregateRating;
        if (agg && typeof agg === "object") {
          const rv = Number.parseFloat(agg.ratingValue);
          const rc = Number.parseInt(String(agg.ratingCount || agg.reviewCount || "").replace(/,/g, ""), 10);
          if (Number.isFinite(rv) && rv >= 1 && rv <= 5 && result.page_rating === null) {
            result.page_rating = Math.round(rv * 10) / 10;
          }
          if (Number.isFinite(rc) && rc > 0 && result.page_review_count === null) {
            result.page_review_count = rc;
          }
        }

        const rawOffers = Array.isArray(node.offers) ? node.offers[0] : node.offers;
        if (rawOffers && typeof rawOffers === "object") {
          const pv = Number.parseFloat(String(rawOffers.price || rawOffers.lowPrice || "").replace(/,/g, ""));
          if (Number.isFinite(pv) && pv > 0 && result.price_inr === null) {
            result.price_inr = pv;
          }
          if (rawOffers.seller && typeof rawOffers.seller === "object" && rawOffers.seller.name && !result.seller_name) {
            result.seller_name = normalizeText(rawOffers.seller.name);
          }
          const retPol = rawOffers.hasMerchantReturnPolicy;
          if (retPol && typeof retPol === "object" && !result.return_policy) {
            const retDesc = normalizeText(retPol.description || "");
            if (retDesc) {
              result.return_policy = retDesc.slice(0, 220);
            } else if (/NotPermitted/i.test(String(retPol.returnPolicyCategory || ""))) {
              result.return_policy = "Returns not permitted";
            }
          }
        }

        const rawReviews = Array.isArray(node.review)
          ? node.review
          : node.review && typeof node.review === "object"
          ? [node.review]
          : [];
        rawReviews.forEach((rev) => {
          if (!rev || typeof rev !== "object" || result.reviews.length >= 10) return;
          const body = normalizeText(rev.reviewBody || rev.description || "");
          if (body.length < 25 || GENERIC_REVIEW_RE.test(body)) return;
          const ratingObj = rev.reviewRating;
          const rv = ratingObj ? Number.parseFloat(ratingObj.ratingValue) : NaN;
          result.reviews.push({
            rating: Number.isFinite(rv) && rv >= 1 && rv <= 5 ? rv : null,
            title: normalizeText(rev.name || "").slice(0, 100),
            body: trimText(body, 320),
            verified_purchase: false,
            helpful_votes: 0,
            date: normalizeText(rev.datePublished || "").slice(0, 32),
          });
        });
      }
    });

    return result;
  }

  /* =====================================================================
   * Priority 2: Deep Site-Specific + Class-Independent Semantic Extraction
   * (Works on Amazon, 2026 React Native Web Flipkart, Croma, Nykaa, Any Site)
   * ===================================================================== */
  function extractBullets(jsonLdDesc = "") {
    const seen = new Set();
    const bullets = [];

    const addBullet = (raw) => {
      const text = normalizeText(raw);
      if (!text || text.length < 10 || text.length > 520) return;
      if (PROMO_BULLET_RE.test(text)) return;
      const trimmed = trimText(text, 240);
      if (trimmed.length < 10) return;
      const key = trimmed.toLowerCase();
      if (seen.has(key)) return;
      seen.add(key);
      bullets.push(trimmed);
    };

    const prioritizedGroups = [
      "[data-gt-bullet]",
      "[data-gt-bullets] li",
      "#feature-bullets ul li span.a-list-item",
      "#feature-bullets li",
      "#productFactsDesktop_feature_div ul li",
      "div.xFVion ul li",
      "div._2418kt ul li",
      "ul._1xgFaf li",
      "div._1mXcCf ul li",
      ".pdp-product-description-content ul li",
      ".pdp-sizeFitDescContent",
      ".cp-key-features ul li",
      ".key-features li",
      ".pdp__feature-list li",
    ];

    for (const selector of prioritizedGroups) {
      const nodes = document.querySelectorAll(selector);
      if (nodes.length > 0) {
        nodes.forEach((node) => {
          if (bullets.length < 12) addBullet(node.textContent);
        });
        if (bullets.length >= 3) {
          return bullets.slice(0, 12);
        }
      }
    }

    // Semantic section scan for modern React/RN-Web stores (e.g., 2026 Flipkart "Key Highlights" div blocks)
    const headingRe = /^(?:key\s+highlights|highlights|key\s+features|product\s+highlights|about\s+this\s+item)$/i;
    const allEls = document.querySelectorAll("h2, h3, h4, div, span, p");
    for (const el of allEls) {
      if (bullets.length >= 10) break;
      if (el.children.length > 2) continue;
      const label = normalizeText(el.textContent);
      if (!headingRe.test(label)) continue;
      // Walk up 2-4 ancestors to find the highlights card container
      let container = el.parentElement;
      for (let up = 0; up < 4 && container; up += 1) {
        const textLen = normalizeText(container.textContent).length;
        if (textLen > label.length + 35 && textLen < 3200) break;
        container = container.parentElement;
      }
      if (!container) continue;
      container.querySelectorAll("li, p, div").forEach((child) => {
        if (bullets.length >= 10 || child === el) return;
        if (child.querySelector("div, li, p, ul, table")) return;
        const txt = normalizeText(child.textContent);
        if (txt.length >= 12 && txt.length <= 220 && !headingRe.test(txt)) {
          addBullet(txt);
        }
      });
    }

    // Generic semantic fallback for any product website
    if (bullets.length < 3) {
      const fallbackNodes = document.querySelectorAll(
        "main ul li, article ul li, [class*='feature'] li, [class*='highlight'] li, [class*='spec'] li, details li, ul li"
      );
      fallbackNodes.forEach((node) => {
        if (bullets.length >= 12) return;
        if (node.closest("nav, header, footer, aside, [role='navigation']")) return;
        const text = normalizeText(node.textContent);
        if (text.length >= 16 && text.length <= 360) {
          addBullet(text);
        }
      });
    }

    // Extract concrete spec highlights from JSON-LD description if DOM had no bullets (e.g., Flipkart SPA)
    if (bullets.length < 3 && jsonLdDesc) {
      const incMatch = jsonLdDesc.match(/(?:features\s+and\s+specifications\s+include|highlights?\s*[:\-])\s*([^.]+)/i);
      if (incMatch && incMatch[1]) {
        incMatch[1].split(/,| and /i).forEach((part) => {
          const p = normalizeText(part);
          if (p.length >= 6 && p.length <= 120) addBullet(p);
        });
      }
    }

    return bullets.slice(0, 12);
  }

  function extractSpecs() {
    const specs = [];
    const seen = new Set();
    const cleanBidi = (s) =>
      normalizeText(String(s || "").replace(/[\u200e\u200f\u202a-\u202e]/g, ""));
    const addSpec = (k, v) => {
      const key = cleanBidi(k).replace(/[:：]+$/, "").trim();
      const val = cleanBidi(v).replace(/^[:：\s]+/, "").trim();
      if (!key || !val || key.length > 60 || val.length > 160) return;
      if (PROMO_BULLET_RE.test(`${key} ${val}`)) return;
      const line = `${key}: ${val}`;
      const norm = line.toLowerCase();
      if (seen.has(norm)) return;
      seen.add(norm);
      specs.push(line);
    };

    // 1. Amazon Technical Details & Additional Information tables + Flipkart/Croma/Myntra tables
    const rows = document.querySelectorAll(
      "#productDetails_techSpec_section_1 tr, #productDetails_detailBullets_sections1 tr, #productDetails_feature_div tr, #prodDetails tr, #technicalSpecifications_section_1 tr, .po-break-word, #productFactsDesktopExpander .a-fixed-left-grid, table._0ZhAN9 tr, table._14cfVK tr, div.WJdYP6 tr, div.GNDEQ- tr, div._1UhVsV tr, .index-row, .pdp-specifications tr, [id*='additional'] tr, table tr"
    );
    rows.forEach((row) => {
      if (specs.length >= 16) return;
      if (row.closest("nav, header, footer")) return;
      const cells = row.querySelectorAll("th, td");
      if (cells.length >= 2) {
        addSpec(cells[0].textContent, cells[1].textContent);
      } else {
        const keyEl = row.querySelector(".index-rowKey, .a-text-bold, .a-col-left, dt");
        const valEl = row.querySelector(".index-rowValue, .a-col-right, dd");
        if (keyEl && valEl && keyEl !== valEl) {
          addSpec(keyEl.textContent, valEl.textContent);
        }
      }
    });

    // 2. Amazon Additional Details / Product Details bullet lists (#detailBullets_feature_div)
    document
      .querySelectorAll(
        "#detailBullets_feature_div li, #detailBulletsWrapper_feature_div li, div.Cnl9Jt, div.sBVGvb"
      )
      .forEach((item) => {
        if (specs.length >= 16) return;
        const bold = item.querySelector(".a-text-bold, span:first-child");
        const raw = cleanBidi(item.textContent);
        if (bold) {
          const k = cleanBidi(bold.textContent).replace(/[:：]+$/, "").trim();
          const v = raw.slice(raw.toLowerCase().indexOf(k.toLowerCase()) + k.length).replace(/^[\s:：]+/, "").trim();
          if (k && v) {
            addSpec(k, v);
            return;
          }
        }
        const colonIdx = raw.indexOf(":");
        if (colonIdx > 1 && colonIdx < 50) {
          addSpec(raw.slice(0, colonIdx), raw.slice(colonIdx + 1));
        }
      });

    // 3. Generic <dl> definitions
    document.querySelectorAll("dl").forEach((dl) => {
      if (specs.length >= 16 || dl.closest("nav, header, footer")) return;
      const dts = dl.querySelectorAll("dt");
      const dds = dl.querySelectorAll("dd");
      for (let i = 0; i < Math.min(dts.length, dds.length); i += 1) {
        if (specs.length >= 16) break;
        addSpec(dts[i].textContent, dds[i].textContent);
      }
    });

    return specs.slice(0, 16);
  }

  function extractDescription(jsonLdDesc) {
    const domDesc = queryFirstText([
      "#productDescription",
      "#productDescription p",
      "#aplus_feature_div",
      "div.yN+eNk",
      "div._1mXcCf",
      ".pdp-product-description-content",
      "meta[name='description']",
      "meta[property='og:description']",
    ]);
    const best = domDesc && domDesc.length > (jsonLdDesc || "").length ? domDesc : jsonLdDesc;
    return trimText(best || "", 800);
  }

  function parsePriceInr(rawText) {
    const cleaned = normalizeText(rawText);
    if (!cleaned) return null;
    const match = cleaned.match(/(?:₹|Rs\.?|INR)?\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)/i);
    if (!match) return null;
    const value = Number.parseFloat(match[1].replace(/,/g, ""));
    if (!Number.isFinite(value) || value <= 0) return null;
    return value;
  }

  function extractPriceInr(jsonLdPrice) {
    const directSelectors = [
      "[data-gt-price]",
      "#corePriceDisplay_desktop_feature_div .priceToPay .a-offscreen",
      "#corePriceDisplay_desktop_feature_div .a-price .a-offscreen",
      "#corePrice_feature_div .a-price .a-offscreen",
      ".apexPriceToPay .a-offscreen",
      ".priceToPay .a-price-whole",
      "#priceblock_ourprice",
      "#priceblock_dealprice",
      "div.Nx9bqj.CxhGGd",
      "div.Nx9bqj",
      "div._30jeq3._16Jk6d",
      "div._30jeq3",
      ".pdp-price strong",
      ".new-price",
      ".price",
      "[itemprop='price']",
      "meta[property='product:price:amount']",
      "meta[property='og:price:amount']",
    ];

    for (const selector of directSelectors) {
      const el = document.querySelector(selector);
      if (!el) continue;
      if (el.closest("del, s, .mrp, .a-text-price")) continue;
      const raw =
        el.tagName === "META"
          ? el.getAttribute("content")
          : el.getAttribute("content") || el.textContent;
      const parsed = parsePriceInr(raw);
      if (parsed !== null) return parsed;
    }
    if (jsonLdPrice !== null && jsonLdPrice !== undefined) return jsonLdPrice;

    // Class-independent semantic price scan for modern React/RN-Web pages (e.g., 2026 Flipkart)
    const leafNodes = document.querySelectorAll("div, span, p, strong");
    for (const node of leafNodes) {
      if (node.children.length > 0) continue;
      if (node.closest("nav, header, footer, del, s")) continue;
      const txt = normalizeText(node.textContent);
      if (!/^₹\s*[0-9,]{2,9}$/.test(txt)) continue;
      try {
        const cs = window.getComputedStyle(node);
        if ((cs.textDecorationLine || cs.textDecoration || "").includes("line-through")) continue;
        const rect = node.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0 || rect.top > 1200) continue;
        const fontSize = Number.parseFloat(cs.fontSize || "14");
        if (fontSize < 16) continue;
      } catch (_e) {}
      const parentTxt = normalizeText(node.parentElement ? node.parentElement.textContent : "");
      if (/\b(?:emi|\/month|\/mo|exchange|cashback|off\b|mrp)\b/i.test(parentTxt)) continue;
      const parsed = parsePriceInr(txt);
      if (parsed !== null && parsed >= 50) return parsed;
    }
    return null;
  }

  function extractOverallRating(jsonLdRating, jsonLdCount) {
    let rating = jsonLdRating ?? null;
    let count = jsonLdCount ?? null;

    if (rating === null) {
      const ratingRaw = queryFirstText([
        "#acrPopover .a-size-base.a-color-base",
        "#acrPopover span.a-icon-alt",
        "span[data-hook='rating-out-of-text']",
        "div.XQDdHH",
        "div._3LWZlK",
        ".index-overallRating > div:first-child",
        "[itemprop='ratingValue']",
      ]);
      const rm = ratingRaw.match(/([1-5](?:\.[0-9])?)/);
      if (rm) {
        const val = Number.parseFloat(rm[1]);
        if (Number.isFinite(val) && val >= 1 && val <= 5) {
          rating = Math.round(val * 10) / 10;
        }
      }
    }

    if (count === null) {
      const countRaw = queryFirstText([
        "#acrCustomerReviewText",
        "span[data-hook='total-review-count']",
        "span.Wphh3N",
        "span._2_R_DZ",
        ".index-ratingsCount",
        "[itemprop='reviewCount']",
      ]);
      const cm = countRaw.match(/([0-9][0-9,]{0,8})/);
      if (cm) {
        const c = Number.parseInt(cm[1].replace(/,/g, ""), 10);
        if (Number.isFinite(c) && c > 0) count = c;
      }
    }

    // Class-independent semantic rating scan for modern React/RN-Web pages (e.g., Flipkart "4.5 ★ | 3,894")
    if (rating === null || count === null) {
      const topSample = normalizeText((document.body && document.body.innerText) || "").slice(0, 4000);
      if (rating === null) {
        const m1 = topSample.match(/\b([1-5]\.[0-9])\s*(?:★|⭐|out\s+of\s+5|\/\s*5|\|\s*[0-9,]{1,8})/i);
        if (m1) {
          const val = Number.parseFloat(m1[1]);
          if (Number.isFinite(val) && val >= 1 && val <= 5) rating = Math.round(val * 10) / 10;
        }
      }
      if (count === null) {
        const m2 =
          topSample.match(/([0-9][0-9,]{0,7})\s*(?:ratings?|reviews?)\b/i) ||
          topSample.match(/[1-5]\.[0-9]\s*(?:★|\|)\s*\|?\s*([0-9][0-9,]{0,7})\b/);
        if (m2) {
          const c = Number.parseInt(m2[1].replace(/,/g, ""), 10);
          if (Number.isFinite(c) && c > 0) count = c;
        }
      }
    }

    return { page_rating: rating, page_review_count: count };
  }

  function extractSellerMetadata(jsonLdSeller) {
    let sellerName =
      queryFirstText([
        "[data-gt-seller]",
        "#sellerProfileTriggerId",
        "#merchant-info a",
        "#merchantInfoFeature_feature_div .offer-display-feature-text-message",
        "#tabular-buybox .tabular-buybox-text[tabular-attribute-name='Sold by']",
        "#sellerName span span",
        "#sellerName",
        "div._1RLviY span span",
        ".supplier-productSellerName",
      ]) || jsonLdSeller || "";

    // Class-independent semantic seller scan (e.g., "Sold by XYZ", "Seller: XYZ", "Fulfilled by XYZ")
    if (!sellerName) {
      const bodySample = normalizeText((document.body && document.body.innerText) || "").slice(0, 12000);
      const sm = bodySample.match(/\b(?:sold\s+by|fulfilled\s+by|seller)\s*[:\-]?\s*([A-Za-z0-9][A-Za-z0-9 &.,'-]{2,42}?)(?=\s*(?:\d\.\d|★|\||return|replacement|warranty|gst|in\s+stock|$))/i);
      if (sm && sm[1] && !/^(?:flipkart\s+assured|amazon|become\s+a\s+seller)$/i.test(sm[1].trim())) {
        sellerName = normalizeText(sm[1]);
      }
    }

    const sellerRating = queryFirstText([
      "#sellerName .XQDdHH",
      "#sellerName ._3LWZlK",
      "#seller-rating",
      "#merchant-info .a-color-secondary",
      "[data-gt-seller-rating]",
    ]);

    const badges = [];
    const pageTextSample = normalizeText(
      (document.querySelector("#buybox, #tabular-buybox, #desktop_buybox, #sellerName, .cPHDOP") ||
        document.body
      ).textContent || ""
    ).slice(0, 6000);

    if (/fulfilled\s+by\s+amazon|amazon\s+fulfilled|a-fulfilled/i.test(pageTextSample) || document.querySelector("#SSOFpopoverLink")) {
      badges.push("Amazon Fulfilled");
    }
    if (/flipkart\s+assured|f-assured/i.test(pageTextSample) || document.querySelector("img[src*='fa_62673a'], img[alt*='Assured']")) {
      badges.push("Flipkart Assured");
    }
    if (/\b(?:official\s+(?:brand\s+)?store|authorized\s+seller)\b/i.test(pageTextSample)) {
      badges.push("Official Store");
    }

    return {
      seller_name: sellerName,
      seller_rating: sellerRating,
      seller_badges: badges,
    };
  }

  function extractReturnPolicy(jsonLdReturnPolicy = "") {
    const direct = queryFirstText([
      "[data-gt-return-policy]",
      "#RETURNS_POLICY",
      "[data-name='RETURNS_POLICY']",
      "#returnsInfoFeature_feature_div",
      "div._2MJMLX",
      "li._2-riNZ",
    ]);
    if (direct) return direct;
    if (jsonLdReturnPolicy) return jsonLdReturnPolicy;

    const candidates = document.querySelectorAll(
      "#icon-farm-container .icon-content, #tabular-buybox tr, div._1AtVbE li, div.cPHDOP li, [class*='return']"
    );
    const policyParts = [];
    const policyRegex =
      /\b(return|non-returnable|replacement|service cent(?:er|re)|open[- ]box|refund)\b/i;

    candidates.forEach((el) => {
      const text = normalizeText(el.textContent);
      if (text && text.length <= 220 && policyRegex.test(text)) {
        if (!policyParts.includes(text)) {
          policyParts.push(text);
        }
      }
    });

    if (policyParts.length > 0) return policyParts.slice(0, 3).join(" | ");

    // Semantic fallback from visible page text (catches 2026 Flipkart RN-Web policy lines)
    const bodySample = normalizeText((document.body && document.body.innerText) || "").slice(0, 10000);
    const pm = bodySample.match(
      /(\d+\s*days?\s*(?:service\s*cent(?:re|er)\s*)?(?:replacement|return|exchange)[^.|]{0,45}|non[- ]returnable[^.|]{0,40})/i
    );
    return pm ? normalizeText(pm[1]) : "";
  }

  function parseSingleRating(rawRating) {
    const text = normalizeText(rawRating);
    if (!text) return null;
    const match = text.match(/([1-5](?:\.[0-9])?)/);
    if (!match) return null;
    const val = Number.parseFloat(match[1]);
    return Number.isFinite(val) && val >= 1 && val <= 5 ? val : null;
  }

  function parseHelpfulVotes(rawText) {
    const text = normalizeText(rawText);
    if (!text) return 0;
    if (/\bone\s+person\s+found\b/i.test(text)) return 1;
    const m = text.match(/([0-9][0-9,]*)\s*(?:people|persons?|users?|helpful)?/i);
    if (!m) return 0;
    const n = Number.parseInt(m[1].replace(/,/g, ""), 10);
    return Number.isFinite(n) ? n : 0;
  }

  function extractPageReviews(jsonLdReviews) {
    const reviews = [];
    const seen = new Set();

    const addReview = (obj) => {
      if (reviews.length >= 15) return;
      const body = normalizeText(obj.body || "").replace(/\bREAD\s+MORE\b$/i, "").trim();
      if (!body || body.length < 22) return;
      if (GENERIC_REVIEW_RE.test(body)) return;
      const key = body.slice(0, 80).toLowerCase();
      if (seen.has(key)) return;
      seen.add(key);
      reviews.push({
        rating: obj.rating ?? null,
        title: normalizeText(obj.title || "").slice(0, 100),
        body: trimText(body, 320),
        verified_purchase: Boolean(obj.verified_purchase),
        helpful_votes: Number(obj.helpful_votes || 0),
        date: normalizeText(obj.date || "").slice(0, 40),
      });
    };

    // 1. Demo-page semantic reviews
    document.querySelectorAll("[data-gt-review]").forEach((el) => {
      addReview({
        rating: parseSingleRating(el.getAttribute("data-gt-rating") || ""),
        title: el.getAttribute("data-gt-review-title") || "",
        body: el.textContent,
        verified_purchase: true,
        helpful_votes: parseHelpfulVotes(el.getAttribute("data-gt-helpful") || ""),
        date: el.getAttribute("data-gt-date") || "",
      });
    });

    // 2. Amazon review cards
    const amazonCards = document.querySelectorAll('[data-hook="review"]');
    amazonCards.forEach((card) => {
      const bodyEl = card.querySelector('[data-hook="review-body"], .review-text-content span');
      if (!bodyEl) return;
      const titleEl = card.querySelector('[data-hook="review-title"] span:last-child, [data-hook="review-title"]');
      const ratingEl = card.querySelector('[data-hook="review-star-rating"], [data-hook="cmps-review-star-rating"]');
      const verifiedEl = card.querySelector('[data-hook="avp-badge"]');
      const helpfulEl = card.querySelector('[data-hook="helpful-vote-statement"]');
      const dateEl = card.querySelector('[data-hook="review-date"]');
      addReview({
        rating: parseSingleRating(ratingEl ? ratingEl.textContent : ""),
        title: titleEl ? titleEl.textContent : "",
        body: bodyEl.textContent,
        verified_purchase: Boolean(verifiedEl),
        helpful_votes: parseHelpfulVotes(helpfulEl ? helpfulEl.textContent : ""),
        date: dateEl ? dateEl.textContent : "",
      });
    });

    // 3. Flipkart review blocks
    const flipkartContainers = document.querySelectorAll(
      ".cPHDOP, div.col._2wzgFH, div.RcXBOT, div.EPCmJX"
    );
    flipkartContainers.forEach((container) => {
      const bodyEl = container.querySelector(".ZmyHeo, .t-ZTKy, ._6K-7Co");
      if (!bodyEl) return;
      const titleEl = container.querySelector(".z9E0IG, ._2-N8zT");
      const ratingEl = container.querySelector(".XQDdHH, ._3LWZlK");
      const textAll = normalizeText(container.textContent || "");
      const helpfulEl = container.querySelector("._6kK6mk, ._1LJS6T");
      addReview({
        rating: parseSingleRating(ratingEl ? ratingEl.textContent : ""),
        title: titleEl ? titleEl.textContent : "",
        body: bodyEl.textContent,
        verified_purchase: /certified\s+buyer/i.test(textAll),
        helpful_votes: parseHelpfulVotes(helpfulEl ? helpfulEl.textContent : ""),
        date: "",
      });
    });

    // 4. Generic site reviews + Myntra/Nykaa/Croma
    if (reviews.length < 5) {
      document
        .querySelectorAll(
          ".user-review-reviewTextWrapper, .css-1n0nrdk, [itemprop='review'], [class*='review-text'], [class*='reviewBody']"
        )
        .forEach((el) => {
          addReview({
            rating: null,
            title: "",
            body: el.textContent,
            verified_purchase: /verified/i.test(el.parentElement ? el.parentElement.textContent || "" : ""),
            helpful_votes: 0,
            date: "",
          });
        });
    }

    // 5. Merge JSON-LD reviews (handles lazy-loaded review tabs gracefully!)
    (jsonLdReviews || []).forEach((rev) => addReview(rev));

    // 6. Semantic DOM review fallback (catches 2026 Flipkart RN-Web review cards near Certified Buyer / Verified Purchase)
    if (reviews.length < 4) {
      document.querySelectorAll("div, section, article").forEach((el) => {
        if (reviews.length >= 12) return;
        const txt = normalizeText(el.textContent);
        if (txt.length < 60 || txt.length > 700) return;
        if (!/\b(?:certified\s+buyer|verified\s+purchase|helpful\s+for)\b/i.test(txt)) return;
        // Skip huge parent containers that hold multiple reviews
        const verifiedHits = (txt.match(/\b(?:certified\s+buyer|verified\s+purchase)\b/gi) || []).length;
        if (verifiedHits > 1) return;
        // Pick the longest descriptive text block inside this single review card
        let bestBody = "";
        el.querySelectorAll("div, p, span").forEach((leaf) => {
          if (leaf.children.length > 1) return;
          const lt = normalizeText(leaf.textContent);
          if (
            lt.length > bestBody.length &&
            lt.length >= 30 &&
            lt.length <= 420 &&
            !/\b(?:certified\s+buyer|verified\s+purchase|report\s+abuse|permalink)\b/i.test(lt)
          ) {
            bestBody = lt;
          }
        });
        if (bestBody) {
          addReview({
            rating: parseSingleRating(txt.slice(0, 20)),
            title: "",
            body: bestBody,
            verified_purchase: true,
            helpful_votes: 0,
            date: "",
          });
        }
      });
    }

    return reviews.slice(0, 15);
  }

  function extractProductData() {
    const jsonLd = extractJsonLdProduct();

    const title =
      queryFirstText([
        "[data-gt-title]",
        "#productTitle",
        "#title",
        "h1.product-title-word-break",
        "span.VU-ZEz",
        "span.B_NuCI",
        "h1._6EBuvT",
        "h1.yhB1nd",
        "h1.pdp-title",
        "h1.pdp-name",
        "h1",
        "meta[property='og:title']",
      ]) ||
      jsonLd.title ||
      normalizeText(document.title);

    const bullets = extractBullets(jsonLd.description);
    const specs = extractSpecs();
    const description = extractDescription(jsonLd.description);
    const { page_rating, page_review_count } = extractOverallRating(
      jsonLd.page_rating,
      jsonLd.page_review_count
    );
    const sellerMeta = extractSellerMetadata(jsonLd.seller_name);
    const productCategory = classifyProductCategory(title, bullets, window.location.href);

    return {
      url: window.location.href,
      title,
      bullets,
      description,
      specs,
      page_rating,
      page_review_count,
      page_reviews: extractPageReviews(jsonLd.reviews),
      seller_name: sellerMeta.seller_name,
      seller_rating: sellerMeta.seller_rating,
      seller_badges: sellerMeta.seller_badges,
      return_policy: extractReturnPolicy(jsonLd.return_policy),
      price_inr: extractPriceInr(jsonLd.price_inr),
      product_category: productCategory,
    };
  }

  /* =====================================================================
   * Non-Destructive Floating Shadow-DOM Claim Overlays (ZERO DOM Mutation!)
   * Anchored strictly via getBoundingClientRect() — safe on React/SPA sites.
   * ===================================================================== */
  const overlayState = {
    host: null,
    shadow: null,
    layer: null,
    popover: null,
    anchors: [], // [{ id, element, marker, boxEl, pillEl }]
    activePopoverId: null,
    visible: true,
    rafPending: false,
    listenersAttached: false,
  };

  function tokenSet(str) {
    return new Set((String(str || "").toLowerCase().match(/[a-z0-9]{3,}/g) || []));
  }

  function findClaimElement(exactPageText, usedElements) {
    const targetNorm = normalizeText(exactPageText).toLowerCase();
    if (!targetNorm || targetNorm.length < 6) return null;
    const targetTokens = tokenSet(targetNorm);

    const candidates = document.querySelectorAll(
      "[data-gt-bullet], [data-gt-title], #feature-bullets li, #productTitle, div.xFVion li, div._2418kt li, ul._1xgFaf li, table tr, h1, h2, li, p"
    );

    let bestEl = null;
    let bestScore = 0;

    for (const el of candidates) {
      if (usedElements.has(el)) continue;
      if (el.closest(`#${OVERLAY_HOST_ID}, nav, header, footer, script, style`)) continue;
      const rect = el.getBoundingClientRect();
      if (rect.width < 20 || rect.height < 10) continue;

      const elNorm = normalizeText(el.textContent).toLowerCase();
      if (!elNorm || elNorm.length > 700) continue;

      // Exact or substring match gets top priority
      if (elNorm === targetNorm) {
        return el;
      }
      if (elNorm.includes(targetNorm)) {
        const specificity = targetNorm.length / Math.max(1, elNorm.length);
        const sc = 1.0 + specificity;
        if (sc > bestScore) {
          bestScore = sc;
          bestEl = el;
        }
        continue;
      }
      if (targetNorm.length >= 20 && targetNorm.includes(elNorm) && elNorm.length >= 18) {
        const sc = 0.95;
        if (sc > bestScore) {
          bestScore = sc;
          bestEl = el;
        }
        continue;
      }

      // Fuzzy token overlap fallback (handles minor punctuation/ellipsis diffs)
      if (targetTokens.size >= 3) {
        const elTokens = tokenSet(elNorm);
        let hits = 0;
        targetTokens.forEach((t) => {
          if (elTokens.has(t)) hits += 1;
        });
        const recall = hits / targetTokens.size;
        if (recall >= 0.72 && recall > bestScore) {
          bestScore = recall;
          bestEl = el;
        }
      }
    }

    return bestEl;
  }

  function ensureOverlayHost() {
    if (overlayState.host && document.body.contains(overlayState.host)) {
      return;
    }
    const host = document.createElement("div");
    host.id = OVERLAY_HOST_ID;
    host.style.cssText =
      "position: fixed !important; inset: 0 !important; width: 100vw !important; height: 100vh !important; pointer-events: none !important; z-index: 2147483640 !important; overflow: hidden !important;";

    const shadow = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = `
      :host { all: initial; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
      * { box-sizing: border-box; }
      .gt-layer { position: fixed; inset: 0; pointer-events: none; }
      .gt-layer.hidden { display: none !important; }
      .gt-box {
        position: fixed;
        pointer-events: none;
        border-radius: 6px;
        transition: box-shadow 180ms ease;
      }
      .gt-box-false {
        background: rgba(200, 75, 49, 0.13);
        border: 1.5px solid rgba(200, 75, 49, 0.85);
      }
      .gt-box-caveated {
        background: rgba(183, 121, 31, 0.14);
        border: 1.5px solid rgba(183, 121, 31, 0.85);
      }
      .gt-box-verified {
        background: rgba(36, 122, 89, 0.12);
        border: 1.5px solid rgba(36, 122, 89, 0.82);
      }
      .gt-box.pulse {
        box-shadow: 0 0 0 4px rgba(31, 110, 92, 0.45);
      }
      .gt-pill {
        position: fixed;
        pointer-events: auto;
        cursor: pointer;
        border: none;
        border-radius: 999px;
        padding: 3px 9px;
        font-size: 10.5px;
        font-weight: 800;
        letter-spacing: 0.03em;
        color: #ffffff;
        box-shadow: 0 4px 12px rgba(28, 36, 32, 0.28);
        display: inline-flex;
        align-items: center;
        gap: 4px;
        transform: translateY(-50%);
        transition: transform 120ms ease, filter 120ms ease;
      }
      .gt-pill:hover { filter: brightness(1.08); transform: translateY(-50%) scale(1.04); }
      .gt-pill-false { background: #c84b31; }
      .gt-pill-caveated { background: #b7791f; }
      .gt-pill-verified { background: #247a59; }
      .gt-popover {
        position: fixed;
        pointer-events: auto;
        width: 324px;
        max-width: calc(100vw - 24px);
        background: #ffffff;
        color: #1c2420;
        border: 1px solid #d4ccc0;
        border-radius: 13px;
        padding: 13px 14px;
        box-shadow: 0 14px 36px rgba(28, 36, 32, 0.16), 0 2px 6px rgba(28, 36, 32, 0.07);
        display: flex;
        flex-direction: column;
        gap: 8px;
        z-index: 2;
      }
      .gt-popover.hidden { display: none !important; }
      .gt-pop-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
      }
      .gt-pop-badge {
        padding: 3px 9px;
        border-radius: 999px;
        font-size: 10px;
        font-weight: 800;
        text-transform: uppercase;
        color: #ffffff;
      }
      .gt-pop-close {
        border: 1px solid #e7e2d9;
        background: #faf8f5;
        color: #44514b;
        border-radius: 7px;
        width: 24px;
        height: 24px;
        cursor: pointer;
        font-weight: 700;
      }
      .gt-pop-close:hover { background: #fdf1ee; border-color: #f3c4b8; color: #8e2e1a; }
      .gt-pop-claim {
        margin: 0;
        font-size: 12px;
        font-weight: 700;
        color: #44514b;
        border-left: 3px solid #b8dbd1;
        padding-left: 8px;
      }
      .gt-pop-note {
        margin: 0;
        font-size: 12.5px;
        line-height: 1.45;
        color: #1c2420;
      }
      .gt-pop-excerpt {
        margin: 0;
        font-size: 11.5px;
        line-height: 1.4;
        color: #44514b;
        background: #faf8f5;
        border: 1px solid #e7e2d9;
        border-radius: 8px;
        padding: 7px 9px;
      }
      .gt-pop-links {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
      }
      .gt-pop-link {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        background: #ebf5f2;
        border: 1px solid #b8dbd1;
        color: #1f6e5c;
        border-radius: 999px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 700;
        text-decoration: none;
        cursor: pointer;
      }
      .gt-pop-link:hover { background: #1f6e5c; border-color: #1f6e5c; color: #ffffff; }
    `;

    const layer = document.createElement("div");
    layer.className = "gt-layer";

    const popover = document.createElement("div");
    popover.className = "gt-popover hidden";

    shadow.append(style, layer, popover);
    document.body.appendChild(host);

    overlayState.host = host;
    overlayState.shadow = shadow;
    overlayState.layer = layer;
    overlayState.popover = popover;

    if (!overlayState.listenersAttached) {
      overlayState.listenersAttached = true;
      const scheduleReposition = () => {
        if (overlayState.rafPending) return;
        overlayState.rafPending = true;
        window.requestAnimationFrame(() => {
          overlayState.rafPending = false;
          repositionClaimOverlays();
        });
      };
      window.addEventListener("scroll", scheduleReposition, true);
      window.addEventListener("resize", scheduleReposition, true);
      document.addEventListener("click", (evt) => {
        if (
          overlayState.activePopoverId !== null &&
          evt.target !== overlayState.host
        ) {
          closePopover();
        }
      });
    }
  }

  function closePopover() {
    overlayState.activePopoverId = null;
    if (overlayState.popover) {
      overlayState.popover.classList.add("hidden");
    }
  }

  function openPopoverForAnchor(anchor) {
    if (!overlayState.popover || !anchor) return;
    const { marker, element, id } = anchor;
    overlayState.activePopoverId = id;

    const status = ["false", "caveated", "verified"].includes(marker.status)
      ? marker.status
      : "caveated";
    const statusLabel =
      status === "false"
        ? "CLAIM MISMATCH"
        : status === "verified"
        ? "VERIFIED"
        : "CAVEATED";

    const pop = overlayState.popover;
    pop.textContent = "";

    const top = document.createElement("div");
    top.className = "gt-pop-top";
    const badge = document.createElement("span");
    badge.className = `gt-pop-badge gt-pill-${status}`;
    badge.textContent = `GroundTruth · ${statusLabel}`;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "gt-pop-close";
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      closePopover();
    });
    top.append(badge, closeBtn);
    pop.appendChild(top);

    const claimP = document.createElement("p");
    claimP.className = "gt-pop-claim";
    claimP.textContent = `"${trimText(marker.exact_page_text || "", 150)}"`;
    pop.appendChild(claimP);

    const noteP = document.createElement("p");
    noteP.className = "gt-pop-note";
    noteP.textContent = String(marker.reality_note || "Checked against scraped owner discussions.");
    pop.appendChild(noteP);

    if (marker.evidence_excerpt) {
      const exP = document.createElement("p");
      exP.className = "gt-pop-excerpt";
      exP.textContent = trimText(marker.evidence_excerpt, 200);
      pop.appendChild(exP);
    }

    const citations = Array.isArray(marker.citations) && marker.citations.length > 0
      ? marker.citations
      : marker.source_url && isSafeHttpUrl(marker.source_url)
      ? [{ label: "Open Discussion", url: marker.source_url }]
      : [];

    if (citations.length > 0) {
      const linksRow = document.createElement("div");
      linksRow.className = "gt-pop-links";
      citations.slice(0, 3).forEach((cit) => {
        if (!cit || !isSafeHttpUrl(cit.url)) return;
        const a = document.createElement("a");
        a.className = "gt-pop-link";
        a.href = cit.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = `${cit.label || "Source"} ↗`;
        a.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          openExternalUrl(cit.url);
        });
        linksRow.appendChild(a);
      });
      pop.appendChild(linksRow);
    }

    pop.classList.remove("hidden");
    positionPopoverNearElement(element);
  }

  function positionPopoverNearElement(element) {
    if (!overlayState.popover || !element || !document.body.contains(element)) {
      closePopover();
      return;
    }
    const rect = element.getBoundingClientRect();
    const pop = overlayState.popover;
    const popW = Math.min(320, window.innerWidth - 24);
    const popH = pop.offsetHeight || 190;
    let left = Math.min(Math.max(12, rect.left), window.innerWidth - popW - 12);
    let top = rect.bottom + 8;
    if (top + popH > window.innerHeight - 12) {
      top = Math.max(12, rect.top - popH - 8);
    }
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function repositionClaimOverlays() {
    if (!overlayState.layer) return;
    overlayState.layer.classList.toggle("hidden", !overlayState.visible);
    if (!overlayState.visible) {
      closePopover();
      return;
    }

    const vh = window.innerHeight;
    const vw = window.innerWidth;

    overlayState.anchors.forEach((anchor) => {
      const { element, boxEl, pillEl, id } = anchor;
      if (!element || !document.body.contains(element)) {
        boxEl.style.display = "none";
        pillEl.style.display = "none";
        return;
      }
      const rect = element.getBoundingClientRect();
      const onScreen =
        rect.width >= 15 &&
        rect.height >= 10 &&
        rect.bottom > 0 &&
        rect.top < vh &&
        rect.right > 0 &&
        rect.left < vw;

      if (!onScreen) {
        boxEl.style.display = "none";
        pillEl.style.display = "none";
        if (overlayState.activePopoverId === id) {
          closePopover();
        }
        return;
      }

      boxEl.style.display = "block";
      boxEl.style.left = `${Math.round(rect.left - 3)}px`;
      boxEl.style.top = `${Math.round(rect.top - 2)}px`;
      boxEl.style.width = `${Math.round(rect.width + 6)}px`;
      boxEl.style.height = `${Math.round(rect.height + 4)}px`;

      pillEl.style.display = "inline-flex";
      const pillLeft = Math.min(vw - 110, Math.max(8, rect.right - 92));
      pillEl.style.left = `${Math.round(pillLeft)}px`;
      pillEl.style.top = `${Math.round(Math.max(14, rect.top))}px`;

      if (overlayState.activePopoverId === id) {
        positionPopoverNearElement(element);
      }
    });
  }

  function clearClaimOverlays() {
    closePopover();
    overlayState.anchors = [];
    if (overlayState.layer) {
      overlayState.layer.textContent = "";
    }
  }

  function renderClaimOverlays(claimMarkers) {
    ensureOverlayHost();
    clearClaimOverlays();

    if (!Array.isArray(claimMarkers) || claimMarkers.length === 0) {
      return 0;
    }

    const usedElements = new Set();
    let count = 0;

    claimMarkers.forEach((marker, idx) => {
      if (!marker || typeof marker.exact_page_text !== "string") return;
      const el = findClaimElement(marker.exact_page_text, usedElements);
      if (!el) return;
      usedElements.add(el);

      const status = ["false", "caveated", "verified"].includes(marker.status)
        ? marker.status
        : "caveated";
      const pillLabel =
        status === "false"
          ? "MISMATCH ⓘ"
          : status === "verified"
          ? "VERIFIED ✓"
          : "CAVEAT ⓘ";

      const boxEl = document.createElement("div");
      boxEl.className = `gt-box gt-box-${status}`;

      const pillEl = document.createElement("button");
      pillEl.type = "button";
      pillEl.className = `gt-pill gt-pill-${status}`;
      pillEl.textContent = pillLabel;
      pillEl.title = `GroundTruth: ${marker.reality_note || "Click for source details"}`;

      const anchor = { id: idx, element: el, marker, boxEl, pillEl };
      pillEl.addEventListener("click", (e) => {
        e.stopPropagation();
        if (overlayState.activePopoverId === anchor.id) {
          closePopover();
        } else {
          openPopoverForAnchor(anchor);
        }
      });

      overlayState.layer.append(boxEl, pillEl);
      overlayState.anchors.push(anchor);
      count += 1;
    });

    overlayState.visible = true;
    repositionClaimOverlays();
    return count;
  }

  function scrollToClaim(exactPageText, index) {
    let target = null;
    if (exactPageText) {
      const needle = normalizeText(exactPageText).toLowerCase();
      target =
        overlayState.anchors.find(
          (a) => normalizeText(a.marker.exact_page_text).toLowerCase() === needle
        ) ||
        overlayState.anchors.find((a) => {
          const hay = normalizeText(a.marker.exact_page_text).toLowerCase();
          return hay.includes(needle) || needle.includes(hay);
        });
    }
    if (!target && typeof index === "number" && overlayState.anchors[index]) {
      target = overlayState.anchors[index];
    }
    if (!target) return false;

    overlayState.visible = true;
    target.element.scrollIntoView({ behavior: "smooth", block: "center" });
    window.setTimeout(() => {
      repositionClaimOverlays();
      target.boxEl.classList.add("pulse");
      openPopoverForAnchor(target);
      window.setTimeout(() => target.boxEl.classList.remove("pulse"), 1400);
    }, 350);
    return true;
  }

  /* =====================================================================
   * Extension Message Handlers
   * ===================================================================== */
  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (!message || typeof message.type !== "string") {
      return false;
    }

    if (message.type === "DETECT_PAGE_CONTEXT") {
      try {
        const data = extractProductData();
        sendResponse({
          ok: true,
          data: {
            title: data.title,
            product_category: data.product_category,
          },
        });
      } catch (err) {
        sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) });
      }
      return false;
    }

    if (message.type === "EXTRACT_PRODUCT") {
      try {
        const data = extractProductData();
        sendResponse({ ok: true, data });
      } catch (err) {
        sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) });
      }
      return false;
    }

    if (message.type === "HIGHLIGHT_CLAIMS") {
      try {
        const highlightedCount = renderClaimOverlays(message.claim_markers || []);
        sendResponse({ ok: true, highlightedCount });
      } catch (err) {
        sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) });
      }
      return false;
    }

    if (message.type === "SCROLL_TO_CLAIM") {
      try {
        const found = scrollToClaim(message.exact_page_text || "", message.index);
        sendResponse({ ok: found });
      } catch (err) {
        sendResponse({ ok: false, error: err instanceof Error ? err.message : String(err) });
      }
      return false;
    }

    if (message.type === "TOGGLE_HIGHLIGHTS") {
      overlayState.visible = message.visible !== false;
      repositionClaimOverlays();
      sendResponse({ ok: true, visible: overlayState.visible });
      return false;
    }

    return false;
  });
})();
