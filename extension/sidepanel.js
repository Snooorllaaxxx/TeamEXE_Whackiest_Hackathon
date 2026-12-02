(() => {
  const DEFAULT_BACKEND_URL = "https://teamexewhackiesthackathon-production.up.railway.app";
  const LEGACY_LOCAL_BACKEND_URL = "http://127.0.0.1:8000";

  const QUICK_ASK_PRESETS = {
    cooling_appliance: [
      { label: "Cooling", prompt: "How good is real-world cooling performance according to owners?" },
      { label: "Noise", prompt: "Do owners complain about fan or blower noise?" },
      { label: "Pump & Leaks", prompt: "Are there water pump, leakage, or honeycomb pad issues?" },
      { label: "Power", prompt: "What do users say about electricity usage and power draw?" },
      { label: "Service", prompt: "How is after-sales service and warranty support?" },
    ],
    home_appliance: [
      { label: "Performance", prompt: "Does real-world performance match the listing claims?" },
      { label: "Durability", prompt: "How reliable is it after months of daily use?" },
      { label: "Noise", prompt: "Do owners mention noise or vibration problems?" },
      { label: "Power", prompt: "What do users say about energy efficiency?" },
      { label: "Service", prompt: "How is brand service and spare parts availability?" },
    ],
    footwear_apparel: [
      { label: "Comfort", prompt: "How comfortable is it for long daily wear?" },
      { label: "Sizing", prompt: "Does it run true to size, narrow, or small?" },
      { label: "Durability", prompt: "Are there sole peeling, glue, or stitching complaints?" },
      { label: "Grip", prompt: "How is traction and wet-surface grip?" },
      { label: "Quality", prompt: "Do buyers feel the material quality matches the price?" },
    ],
    beauty_personal_care: [
      { label: "Ingredients", prompt: "Do the active ingredients actually work for real users?" },
      { label: "Side Effects", prompt: "Do users report breakouts, redness, or irritation?" },
      { label: "Sensitive Skin", prompt: "Is it safe for sensitive skin according to reviewers?" },
      { label: "Texture", prompt: "What do users say about texture, scent, or white cast?" },
      { label: "Worth It?", prompt: "Is it worth buying or do users recommend an alternative?" },
    ],
    laptop_pc: [
      { label: "Thermals", prompt: "Does it overheat or throttle under sustained load?" },
      { label: "Battery", prompt: "What real-world battery life do owners get?" },
      { label: "Performance", prompt: "How is real-world CPU and GPU performance?" },
      { label: "Display", prompt: "Are there display brightness, color, or backlight bleed complaints?" },
      { label: "Build & Hinges", prompt: "Are there hinge, keyboard, or build quality issues?" },
    ],
    smartphone_tablet: [
      { label: "Battery", prompt: "What real-world battery backup and drain do owners report?" },
      { label: "Camera", prompt: "How is real-world camera quality compared to claims?" },
      { label: "Heating", prompt: "Do owners report heating or throttling issues?" },
      { label: "Display", prompt: "Are there display, green-line, or brightness issues?" },
      { label: "Updates", prompt: "What do users say about software updates and bloatware?" },
    ],
    audio_wearable: [
      { label: "Sound", prompt: "How is the real-world sound quality and bass?" },
      { label: "ANC", prompt: "How effective is active noise cancellation in daily use?" },
      { label: "Build & Hinges", prompt: "Are there hinge cracking, headband, or durability problems?" },
      { label: "Comfort", prompt: "Is it comfortable for long listening sessions?" },
      { label: "Call Mic", prompt: "How clear is the microphone on calls and outdoors?" },
    ],
    camera_tv: [
      { label: "Picture", prompt: "How is real-world picture quality and HDR brightness?" },
      { label: "Panel Issues", prompt: "Do owners report dead pixels, bleed, or overheating?" },
      { label: "Smart OS", prompt: "Is the UI smooth or do users complain about lag and ads?" },
      { label: "Build", prompt: "How is long-term build reliability?" },
      { label: "Warranty", prompt: "What should I check for installation and warranty?" },
    ],
    general_goods: [
      { label: "Build Quality", prompt: "What do real owners say about build quality and materials?" },
      { label: "Common Issues", prompt: "What are the most frequent owner complaints?" },
      { label: "Durability", prompt: "How well does it hold up after long-term use?" },
      { label: "Worth It?", prompt: "Is this product good value or are alternatives better?" },
      { label: "Seller Safety", prompt: "Is this seller and return policy safe to buy from?" },
    ],
  };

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

  const FILLER_WORDS = new Set([
    "a", "an", "and", "are", "about", "any", "can", "could", "did", "do", "does",
    "for", "good", "has", "have", "hey", "hi", "how", "i", "in", "is", "it", "its",
    "just", "know", "like", "me", "my", "of", "on", "or", "please", "product",
    "really", "should", "tell", "that", "the", "there", "this", "to", "was", "what",
    "when", "where", "which", "who", "why", "will", "with", "would", "you",
  ]);

  const el = {
    settingsToggleBtn: document.getElementById("settings-toggle-btn"),
    settingsDrawer: document.getElementById("settings-drawer"),
    backendForm: document.getElementById("backend-form"),
    backendUrlInput: document.getElementById("backend-url"),
    backendStatus: document.getElementById("backend-status"),
    cacheBadge: document.getElementById("cache-badge"),
    toggleHighlightsBtn: document.getElementById("toggle-highlights-btn"),
    closePanelBtn: document.getElementById("close-panel-btn"),
    auditBtn: document.getElementById("audit-btn"),
    auditBtnLabel: document.getElementById("audit-btn-label"),
    errorBanner: document.getElementById("error-banner"),
    emptyState: document.getElementById("empty-state"),
    resultsContainer: document.getElementById("results-container"),
    verdictPill: document.getElementById("verdict-pill"),
    verdictHeadline: document.getElementById("verdict-headline"),
    liveBriefingText: document.getElementById("live-briefing-text"),
    productMeta: document.getElementById("product-meta"),
    playAudioBtn: document.getElementById("play-audio-btn"),
    stopAudioBtn: document.getElementById("stop-audio-btn"),
    audioErrorBanner: document.getElementById("audio-error-banner"),
    quickAskSection: document.getElementById("quick-ask-section"),
    quickAskRow: document.getElementById("quick-ask-row"),
    speakBtn: document.getElementById("speak-btn"),
    speakBtnLabel: document.getElementById("speak-btn-label"),
    askForm: document.getElementById("ask-form"),
    askInput: document.getElementById("ask-input"),
    askSendBtn: document.getElementById("ask-send-btn"),
    chatAnswerBox: document.getElementById("chat-answer-box"),
    chatAnswerText: document.getElementById("chat-answer-text"),
    chatCitations: document.getElementById("chat-citations"),
    playAnswerBtn: document.getElementById("play-answer-btn"),
    micPermissionBar: document.getElementById("mic-permission-bar"),
    micPermissionText: document.getElementById("mic-permission-text"),
    enableMicBtn: document.getElementById("enable-mic-btn"),
    tabBtnOverview: document.getElementById("tab-btn-overview"),
    tabBtnClaims: document.getElementById("tab-btn-claims"),
    tabBtnSimilar: document.getElementById("tab-btn-similar"),
    tabBtnSources: document.getElementById("tab-btn-sources"),
    claimsCount: document.getElementById("claims-count"),
    similarCount: document.getElementById("similar-count"),
    sourcesCount: document.getElementById("sources-count"),
    tabPanelOverview: document.getElementById("tab-panel-overview"),
    tabPanelClaims: document.getElementById("tab-panel-claims"),
    tabPanelSimilar: document.getElementById("tab-panel-similar"),
    tabPanelSources: document.getElementById("tab-panel-sources"),
    appreciateSummaryText: document.getElementById("appreciate-summary-text"),
    complaintSummaryText: document.getElementById("complaint-summary-text"),
    prosList: document.getElementById("pros-list"),
    consList: document.getElementById("cons-list"),
    storeRatingsCard: document.getElementById("store-ratings-card"),
    storesVerifiedBadge: document.getElementById("stores-verified-badge"),
    storeReviewSummary: document.getElementById("store-review-summary"),
    priceVerdictText: document.getElementById("price-verdict-text"),
    storeComparisonsList: document.getElementById("store-comparisons-list"),
    sellerNameText: document.getElementById("seller-name-text"),
    sellerRiskBadge: document.getElementById("seller-risk-badge"),
    sellerTrustScore: document.getElementById("seller-trust-score"),
    sellerBadgesRow: document.getElementById("seller-badges-row"),
    sellerReturnPolicy: document.getElementById("seller-return-policy"),
    sellerPositives: document.getElementById("seller-positives"),
    sellerWarnings: document.getElementById("seller-warnings"),
    claimsSummaryText: document.getElementById("claims-summary-text"),
    claimMarkersList: document.getElementById("claim-markers-list"),
    similarIntroText: document.getElementById("similar-intro-text"),
    alternativesList: document.getElementById("alternatives-list"),
    telScanned: document.getElementById("tel-scanned"),
    telDropped: document.getElementById("tel-dropped"),
    telVerified: document.getElementById("tel-verified"),
    telAuthors: document.getElementById("tel-authors"),
    sourceBreakdownMeta: document.getElementById("source-breakdown-meta"),
    spamFilterMeta: document.getElementById("spam-filter-meta"),
    verifiedSourcesList: document.getElementById("verified-sources-list"),
  };

  let currentCategory = "general_goods";
  let latestProduct = null;
  let currentSummaryText = "";
  let currentAnswerText = "";
  let highlightsVisible = true;
  let voiceController = null;

  let spPort = null;
  let spReqSeq = 0;
  const spPendingRequests = new Map();

  function getOrConnectPort() {
    if (spPort) return spPort;
    const port = chrome.runtime.connect({ name: "groundtruth" });
    port.onMessage.addListener((msg) => {
      if (!msg || !msg.reqId) return;
      const entry = spPendingRequests.get(msg.reqId);
      if (!entry) return;
      spPendingRequests.delete(msg.reqId);
      clearTimeout(entry.timerId);
      entry.resolve(msg);
    });
    port.onDisconnect.addListener(() => {
      const errMsg =
        (chrome.runtime.lastError && chrome.runtime.lastError.message) ||
        "Background port disconnected";
      if (spPort === port) spPort = null;
      for (const [id, entry] of spPendingRequests.entries()) {
        spPendingRequests.delete(id);
        clearTimeout(entry.timerId);
        entry.reject(new Error(errMsg));
      }
    });
    spPort = port;
    return port;
  }

  function callBackgroundOnce(type, payload, timeoutMs = 56000) {
    return new Promise((resolve, reject) => {
      let port;
      try {
        port = getOrConnectPort();
      } catch (err) {
        reject(err instanceof Error ? err : new Error(String(err)));
        return;
      }
      const reqId = `sp_${++spReqSeq}_${Date.now()}`;
      const timerId = setTimeout(() => {
        spPendingRequests.delete(reqId);
        reject(new Error(`Request timed out (${type})`));
      }, timeoutMs);

      spPendingRequests.set(reqId, { resolve, reject, timerId });
      try {
        port.postMessage({ reqId, type, payload: payload || {} });
      } catch (postErr) {
        spPendingRequests.delete(reqId);
        clearTimeout(timerId);
        spPort = null;
        reject(postErr instanceof Error ? postErr : new Error(String(postErr)));
      }
    });
  }

  async function callBackground(type, payload = {}, { retryOnce = true } = {}) {
    try {
      return await callBackgroundOnce(type, payload);
    } catch (firstErr) {
      if (!retryOnce) throw firstErr;
      spPort = null;
      await new Promise((r) => setTimeout(r, 150));
      return callBackgroundOnce(type, payload);
    }
  }

  function normalizeBackendUrl(raw) {
    const cleaned = String(raw || "").trim().replace(/\/+$/, "");
    return cleaned || DEFAULT_BACKEND_URL;
  }

  async function getBackendUrl() {
    try {
      if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
        const stored = await chrome.storage.local.get(["backendUrl", "railwayDefaultMigrated"]);
        const rawSaved = String((stored && stored.backendUrl) || "").trim().replace(/\/+$/, "");
        if (!stored || (!stored.railwayDefaultMigrated && rawSaved === LEGACY_LOCAL_BACKEND_URL)) {
          await chrome.storage.local.set({
            backendUrl: DEFAULT_BACKEND_URL,
            railwayDefaultMigrated: true,
          });
          if (el.backendUrlInput) el.backendUrlInput.value = DEFAULT_BACKEND_URL;
          return DEFAULT_BACKEND_URL;
        }
        if (rawSaved) {
          return normalizeBackendUrl(rawSaved);
        }
      }
    } catch (_err) {}
    return normalizeBackendUrl(el.backendUrlInput && el.backendUrlInput.value);
  }

  function isSafeHttpUrl(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "http:" || parsed.protocol === "https:";
    } catch (_err) {
      return false;
    }
  }

  function openExternalLink(url) {
    if (!isSafeHttpUrl(url)) return;
    try {
      chrome.tabs.create({ url });
    } catch (_err) {
      window.open(url, "_blank", "noopener,noreferrer");
    }
  }

  function makeCitationChip(cit) {
    if (!cit || !isSafeHttpUrl(cit.url)) return null;
    const a = document.createElement("a");
    a.className = "citation-chip";
    a.href = cit.url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = `${cit.label || cit.source_id || "Source"} ↗`;
    a.title = cit.url;
    a.addEventListener("click", (e) => {
      e.preventDefault();
      openExternalLink(cit.url);
    });
    return a;
  }

  function formatVisualStars(rating) {
    const val = Math.max(0, Math.min(5, Number(rating) || 0));
    const full = Math.round(val);
    return `${"★".repeat(full)}${"☆".repeat(Math.max(0, 5 - full))}`;
  }

  function showError(message) {
    if (!message) {
      el.errorBanner.textContent = "";
      el.errorBanner.classList.add("hidden");
      return;
    }
    el.errorBanner.textContent = message;
    el.errorBanner.classList.remove("hidden");
  }

  function showAudioError(message) {
    if (!message) {
      el.audioErrorBanner.textContent = "";
      el.audioErrorBanner.classList.add("hidden");
      return;
    }
    el.audioErrorBanner.textContent = `Audio Error: ${message}`;
    el.audioErrorBanner.classList.remove("hidden");
  }

  function showMicPermissionBar(show, text = "Allow mic access") {
    el.micPermissionBar.classList.toggle("hidden", !show);
    if (text) el.micPermissionText.textContent = text;
  }

  function setAuditLoading(isLoading) {
    el.auditBtn.disabled = isLoading;
    el.auditBtnLabel.textContent = isLoading
      ? "Auditing Reddit, Forums & Stores..."
      : "Audit Current Page";
  }

  function distillUserQuery(query) {
    const matches = String(query || "").toLowerCase().match(/[a-z0-9][a-z0-9+-]*/g) || [];
    const out = [];
    for (const tok of matches) {
      if (tok.length < 2 || FILLER_WORDS.has(tok)) continue;
      if (!out.includes(tok)) out.push(tok);
      if (out.length >= 6) break;
    }
    return out;
  }

  function detectProductCategory(tabTitle, tabUrl) {
    const titleStr = String(tabTitle || "").trim();
    const urlSlug = String(tabUrl || "").toLowerCase().replace(/[^a-z0-9]+/g, " ");
    const combined = `${titleStr} ${urlSlug}`;
    if (!combined.trim()) return "general_goods";
    if (PC_COOLER_GUARD_RE.test(combined)) return "laptop_pc";
    if (COOLING_APPLIANCE_RE.test(combined)) return "cooling_appliance";
    if (HOME_APPLIANCE_RE.test(combined)) return "home_appliance";
    if (FOOTWEAR_APPAREL_RE.test(combined)) return "footwear_apparel";
    if (BEAUTY_PERSONAL_CARE_RE.test(combined)) return "beauty_personal_care";
    if (LAPTOP_PC_RE.test(combined)) return "laptop_pc";
    if (SMARTPHONE_TABLET_RE.test(combined)) return "smartphone_tablet";
    if (AUDIO_WEARABLE_RE.test(combined)) return "audio_wearable";
    if (CAMERA_TV_RE.test(combined)) return "camera_tv";
    return "general_goods";
  }

  function normalizeCategoryName(category) {
    const raw = String(category || "").trim();
    if (raw === "sensitive_beauty") return "beauty_personal_care";
    if (raw === "simple_goods") return "general_goods";
    if (raw === "complex_tech") return "smartphone_tablet";
    if (QUICK_ASK_PRESETS[raw]) {
      return raw;
    }
    return "general_goods";
  }

  function renderQuickAskChips(category) {
    const safeCat = normalizeCategoryName(category);
    currentCategory = safeCat;
    const presets = QUICK_ASK_PRESETS[safeCat] || QUICK_ASK_PRESETS.general_goods;

    el.quickAskRow.textContent = "";
    presets.forEach((item) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "quick-ask-chip";
      btn.textContent = item.label;
      btn.title = item.prompt;
      btn.setAttribute("data-prompt", item.prompt);
      el.quickAskRow.appendChild(btn);
    });
  }

  async function detectAndApplyPageContext() {
    let tabDetected = "general_goods";
    try {
      let tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabs || !tabs[0]) {
        tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
      }
      if (tabs && tabs[0]) {
        tabDetected = detectProductCategory(tabs[0].title || "", tabs[0].url || "");
      }
    } catch (_err) {}

    renderQuickAskChips(tabDetected);
    try {
      const resp = await callBackground("DETECT_PAGE_CONTEXT", {});
      if (resp && resp.ok && resp.data) {
        const bgCat = normalizeCategoryName(resp.data.product_category);
        if (bgCat !== "general_goods" || tabDetected === "general_goods") {
          renderQuickAskChips(bgCat);
        }
      }
    } catch (_err) {}
  }

  /* =====================================================================
   * On-Demand ElevenLabs Audio & Speak Q&A Controller
   * ===================================================================== */
  function updateVoiceUI(state) {
    el.speakBtn.classList.toggle("listening", state === "LISTENING");
    el.speakBtn.classList.toggle("thinking", state === "THINKING");
    el.speakBtn.classList.toggle("speaking", state === "SPEAKING");

    if (state === "LISTENING") {
      el.speakBtnLabel.textContent = "Listening...";
    } else if (state === "THINKING") {
      el.speakBtnLabel.textContent = "Thinking...";
    } else if (state === "SPEAKING") {
      el.speakBtnLabel.textContent = "Speaking";
    } else {
      el.speakBtnLabel.textContent = "Speak";
    }

    el.stopAudioBtn.classList.toggle("hidden", state !== "SPEAKING");
    el.playAudioBtn.disabled = state === "SPEAKING";
  }

  function getVoiceController() {
    if (voiceController) return voiceController;
    if (!window.GroundTruthVoiceLive || !window.GroundTruthVoiceLive.createController) {
      return null;
    }
    voiceController = window.GroundTruthVoiceLive.createController({
      onStateChange: (state) => {
        updateVoiceUI(state);
      },
      onTranscript: (text) => {
        if (el.askInput && text) el.askInput.value = text;
      },
      onQuery: async (queryText) => fetchSidePanelChatReply(queryText),
      getAudioUrl: async (cleanText) => {
        showAudioError("");
        const backendUrl = await getBackendUrl();
        const response = await fetch(`${backendUrl}/audio`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: cleanText, language: "en" }),
        });
        if (!response.ok) {
          let detail = `HTTP ${response.status}`;
          try {
            const errJson = await response.json();
            if (errJson && errJson.detail) detail = String(errJson.detail);
          } catch (_e) {}
          throw new Error(detail);
        }
        const audioBlob = await response.blob();
        if (!audioBlob || audioBlob.size === 0) {
          throw new Error("ElevenLabs returned an empty MP3 stream.");
        }
        return { url: URL.createObjectURL(audioBlob), isBlobUrl: true };
      },
      onMicBlocked: (message) => {
        chrome.tabs.create({ url: chrome.runtime.getURL("permission.html") });
        showMicPermissionBar(true, message);
      },
      onStatusMessage: (message) => {
        showMicPermissionBar(true, message);
      },
      onAudioError: (errMsg) => {
        showAudioError(errMsg);
      },
    });
    return voiceController;
  }

  async function playElevenLabsText(text) {
    const clean = String(text || "").replace(/\s+/g, " ").trim();
    if (!clean) {
      showAudioError("Nothing to play yet — run an audit first.");
      return;
    }
    showAudioError("");
    const vc = getVoiceController();
    if (!vc) {
      showAudioError("Voice module not loaded — reload the extension.");
      return;
    }
    await vc.speak(clean);
  }

  /* =====================================================================
   * Tab Navigation & Rich Rendering (Overview | Claims | Similar | Sources)
   * ===================================================================== */
  function activateTab(tabName) {
    const tabs = [
      { name: "overview", btn: el.tabBtnOverview, panel: el.tabPanelOverview },
      { name: "claims", btn: el.tabBtnClaims, panel: el.tabPanelClaims },
      { name: "similar", btn: el.tabBtnSimilar, panel: el.tabPanelSimilar },
      { name: "sources", btn: el.tabBtnSources, panel: el.tabPanelSources },
    ];
    tabs.forEach(({ name, btn, panel }) => {
      const active = name === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
      panel.classList.toggle("hidden", !active);
    });
  }

  function renderCitedPoints(container, items, kind) {
    container.textContent = "";
    const list = Array.isArray(items) ? items : [];
    if (list.length === 0) {
      const p = document.createElement("p");
      p.className = "meta-caption";
      p.textContent =
        kind === "pro"
          ? "No standout praised features found in scraped discussions yet."
          : "No major recurring complaints surfaced in scraped discussions.";
      container.appendChild(p);
      return;
    }

    list.forEach((pt) => {
      const card = document.createElement("div");
      const sev = String(pt.severity || "medium").toLowerCase();
      card.className =
        kind === "pro"
          ? "point-item point-pro"
          : sev === "high"
          ? "point-item point-con"
          : "point-item point-con-medium";

      const top = document.createElement("div");
      top.className = "point-top";
      const title = document.createElement("h4");
      title.className = "point-title";
      title.textContent = String(pt.title || "");
      top.appendChild(title);

      if (kind === "con") {
        const badge = document.createElement("span");
        badge.className = `pill pill-${sev === "high" ? "high" : sev === "low" ? "low" : "medium"}`;
        badge.textContent = sev === "high" ? "MAJOR" : sev === "low" ? "MINOR" : "NOTABLE";
        top.appendChild(badge);
      }
      card.appendChild(top);

      if (pt.detail) {
        const detail = document.createElement("p");
        detail.className = "point-detail";
        detail.textContent = String(pt.detail);
        card.appendChild(detail);
      }

      const platforms = Array.isArray(pt.platforms) ? pt.platforms.filter(Boolean) : [];
      if (platforms.length > 0) {
        const metaRow = document.createElement("div");
        metaRow.className = "platform-row";
        platforms.slice(0, 4).forEach((plat) => {
          const tag = document.createElement("span");
          tag.className = "platform-tag";
          tag.textContent = String(plat);
          metaRow.appendChild(tag);
        });
        if (typeof pt.mention_count === "number" && pt.mention_count >= 2) {
          const cnt = document.createElement("span");
          cnt.className = "platform-count";
          cnt.textContent = `${pt.mention_count} sources`;
          metaRow.appendChild(cnt);
        }
        card.appendChild(metaRow);
      }

      const citations = Array.isArray(pt.citations) ? pt.citations : [];
      if (citations.length > 0) {
        const row = document.createElement("div");
        row.className = "citation-row";
        citations.forEach((cit) => {
          const chip = makeCitationChip(cit);
          if (chip) row.appendChild(chip);
        });
        if (row.childNodes.length > 0) card.appendChild(row);
      }

      container.appendChild(card);
    });
  }

  function renderCrossStoreRatings(stores, priceVerdict, storeReviewSummary) {
    // Show current store (if rated) AND all competing stores with a rating, price, or review snippet
    const visibleStores = (Array.isArray(stores) ? stores : []).filter((st) => {
      if (!st || !st.store_name) return false;
      const hasRating =
        typeof st.rating === "number" &&
        Number.isFinite(st.rating) &&
        st.rating >= 1 &&
        st.rating <= 5;
      const hasPrice = Boolean(st.price_display && String(st.price_display).trim());
      const hasSnippet = Boolean(st.review_snippet && String(st.review_snippet).trim().length >= 15);
      return hasRating || hasPrice || hasSnippet;
    });

    const otherCount = visibleStores.filter((st) => !/\(current\)/i.test(String(st.store_name || ""))).length;
    el.storesVerifiedBadge.textContent =
      otherCount > 0 ? `${otherCount} other seller${otherCount === 1 ? "" : "s"}` : `${visibleStores.length} listed`;
    const reviewSum = String(storeReviewSummary || "").trim();
    if (el.storeReviewSummary) {
      el.storeReviewSummary.textContent = reviewSum;
      el.storeReviewSummary.classList.toggle("hidden", !reviewSum);
    }
    el.priceVerdictText.textContent = String(priceVerdict || "");
    el.storeComparisonsList.textContent = "";

    if (visibleStores.length === 0) {
      const p = document.createElement("p");
      p.className = "meta-caption";
      p.textContent =
        "No competing online retailers were matched for this exact model.";
      el.storeComparisonsList.appendChild(p);
      return;
    }

    visibleStores.forEach((st) => {
      const card = document.createElement("article");
      const isCurrent = /\(current\)/i.test(String(st.store_name || ""));
      card.className = isCurrent ? "store-card store-card-current" : "store-card";

      const top = document.createElement("div");
      top.className = "store-top";
      const name = document.createElement("h4");
      name.className = "store-name";
      name.textContent = String(st.store_name || "Online Retailer");
      top.appendChild(name);

      const trust = document.createElement("span");
      trust.className =
        st.trust_tier === "Check Seller" ? "pill pill-medium" : "pill pill-low";
      trust.textContent = String(st.trust_tier || "Retailer");
      top.appendChild(trust);
      card.appendChild(top);

      const metrics = document.createElement("div");
      metrics.className = "store-metrics";

      const hasRating =
        typeof st.rating === "number" &&
        Number.isFinite(st.rating) &&
        st.rating >= 1 &&
        st.rating <= 5;
      if (hasRating) {
        const ratingWrap = document.createElement("span");
        ratingWrap.className = "store-stars-wrap";
        const starGlyphs = document.createElement("span");
        starGlyphs.className = "star-glyphs";
        starGlyphs.setAttribute("aria-hidden", "true");
        starGlyphs.textContent = formatVisualStars(st.rating);
        const starNum = document.createElement("span");
        starNum.className = "store-stars";
        starNum.textContent = `${Number(st.rating).toFixed(1)}/5`;
        ratingWrap.append(starGlyphs, starNum);

        if (typeof st.review_count === "number" && st.review_count > 0) {
          const countEl = document.createElement("span");
          countEl.className = "store-review-count";
          countEl.textContent = `(${st.review_count.toLocaleString()} ratings)`;
          ratingWrap.appendChild(countEl);
        }
        metrics.appendChild(ratingWrap);
      } else {
        const noRate = document.createElement("span");
        noRate.className = "store-review-count";
        noRate.textContent = "Matched listing & buyer snippet";
        metrics.appendChild(noRate);
      }

      if (st.price_display && !/^check\s+price$/i.test(String(st.price_display).trim())) {
        const price = document.createElement("span");
        price.className = "store-price";
        price.textContent = String(st.price_display);
        metrics.appendChild(price);
      }
      card.appendChild(metrics);

      if (st.review_snippet && !isCurrent) {
        const snip = document.createElement("p");
        snip.className = "store-snippet";
        snip.textContent = String(st.review_snippet);
        card.appendChild(snip);
      }

      if (st.url && isSafeHttpUrl(st.url) && !isCurrent) {
        const a = document.createElement("a");
        a.className = "citation-chip";
        a.href = st.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = `View on ${st.store_name} ↗`;
        a.addEventListener("click", (e) => {
          e.preventDefault();
          openExternalLink(st.url);
        });
        card.appendChild(a);
      }

      el.storeComparisonsList.appendChild(card);
    });
  }

  function renderSellerReliability(sellerSafety) {
    const s = sellerSafety || {
      seller_name: "Unknown Seller",
      risk_level: "medium",
      trust_score: 60,
      seller_rating: "",
      fulfillment_badges: [],
      return_policy: "",
      positive_signals: [],
      warnings: [],
    };
    const risk = ["low", "medium", "high"].includes(s.risk_level) ? s.risk_level : "medium";
    el.sellerNameText.textContent = s.seller_name || "Unknown Seller";
    el.sellerRiskBadge.className = `seller-pill pill-${risk}`;
    el.sellerRiskBadge.textContent = `${risk.toUpperCase()} RISK`;
    el.sellerTrustScore.textContent = `Trust ${s.trust_score ?? 60}/100`;

    el.sellerBadgesRow.textContent = "";
    if (s.seller_rating) {
      const chip = document.createElement("span");
      chip.className = "signal-chip signal-chip-good";
      chip.textContent = `★ ${s.seller_rating}`;
      el.sellerBadgesRow.appendChild(chip);
    }
    (s.fulfillment_badges || []).forEach((b) => {
      const chip = document.createElement("span");
      chip.className = "signal-chip signal-chip-good";
      chip.textContent = `✓ ${b}`;
      el.sellerBadgesRow.appendChild(chip);
    });

    el.sellerReturnPolicy.textContent = s.return_policy
      ? `Return Policy: ${s.return_policy}`
      : "";

    el.sellerPositives.textContent = "";
    const pos = Array.isArray(s.positive_signals) ? s.positive_signals : [];
    el.sellerPositives.classList.toggle("hidden", pos.length === 0);
    pos.forEach((p) => {
      const li = document.createElement("li");
      li.textContent = String(p);
      el.sellerPositives.appendChild(li);
    });

    el.sellerWarnings.textContent = "";
    const warns = Array.isArray(s.warnings) ? s.warnings : [];
    el.sellerWarnings.classList.toggle("hidden", warns.length === 0);
    warns.forEach((w) => {
      const li = document.createElement("li");
      li.textContent = String(w);
      el.sellerWarnings.appendChild(li);
    });
  }

  function renderClaims(markers, claimsSummary) {
    const items = Array.isArray(markers) ? markers : [];
    el.claimsCount.textContent = String(items.length);

    const falseCount = items.filter((m) => m && m.status === "false").length;
    el.claimsSummaryText.textContent =
      String(claimsSummary || "").trim() ||
      (falseCount > 0
        ? `${falseCount} listing claim${falseCount > 1 ? "s" : ""} contradicted by scraped reviews.`
        : "Listing claims compared against verified owner discussions.");

    el.claimMarkersList.textContent = "";
    if (items.length === 0) {
      const empty = document.createElement("p");
      empty.className = "meta-caption";
      empty.textContent = "No specific product claims were extracted from this page.";
      el.claimMarkersList.appendChild(empty);
      return;
    }

    const rank = { false: 0, caveated: 1, verified: 2 };
    const sorted = [...items].sort((a, b) => (rank[a.status] ?? 1) - (rank[b.status] ?? 1));

    sorted.forEach((marker, idx) => {
      const status = ["false", "caveated", "verified"].includes(marker.status)
        ? marker.status
        : "caveated";
      const card = document.createElement("article");
      card.className = `claim-card claim-${status}`;

      const top = document.createElement("div");
      top.className = "claim-top";
      const headline = document.createElement("p");
      headline.className = "claim-headline";
      headline.textContent = String(marker.exact_page_text || "");
      top.appendChild(headline);

      const badge = document.createElement("span");
      badge.className = `pill pill-${status}`;
      badge.textContent = status === "false" ? "MISMATCH" : status.toUpperCase();
      top.appendChild(badge);
      card.appendChild(top);

      const note = document.createElement("p");
      note.className = "claim-note";
      note.textContent = String(marker.reality_note || "");
      card.appendChild(note);

      if (marker.evidence_excerpt) {
        const ex = document.createElement("p");
        ex.className = "claim-excerpt";
        ex.textContent = `"${marker.evidence_excerpt}"`;
        card.appendChild(ex);
      }

      const actionsRow = document.createElement("div");
      actionsRow.className = "card-actions-row";

      const citRow = document.createElement("div");
      citRow.className = "citation-row";
      const cits =
        Array.isArray(marker.citations) && marker.citations.length > 0
          ? marker.citations
          : marker.source_url && isSafeHttpUrl(marker.source_url)
          ? [{ label: "Source Thread", url: marker.source_url }]
          : [];
      cits.forEach((cit) => {
        const chip = makeCitationChip(cit);
        if (chip) citRow.appendChild(chip);
      });
      actionsRow.appendChild(citRow);

      const locateBtn = document.createElement("button");
      locateBtn.type = "button";
      locateBtn.className = "locate-btn";
      locateBtn.textContent = "Locate on Page";
      locateBtn.addEventListener("click", () => {
        callBackground("SCROLL_TO_CLAIM", {
          exact_page_text: marker.exact_page_text,
          index: idx,
        }).catch(() => {});
      });
      actionsRow.appendChild(locateBtn);

      card.appendChild(actionsRow);
      el.claimMarkersList.appendChild(card);
    });
  }

  function buildStoreSearchLinks(productName) {
    const q = encodeURIComponent(String(productName || "").trim());
    const curUrl = String((latestProduct && latestProduct.url) || "").toLowerCase();
    const isUs =
      curUrl.includes("amazon.com") ||
      curUrl.includes("bestbuy.com") ||
      curUrl.includes("walmart.com");

    if (isUs) {
      return [
        { label: "Amazon.com", url: `https://www.amazon.com/s?k=${q}` },
        { label: "Best Buy", url: `https://www.bestbuy.com/site/searchpage.jsp?st=${q}` },
      ];
    }
    return [
      { label: "Amazon.in", url: `https://www.amazon.in/s?k=${q}` },
      { label: "Flipkart", url: `https://www.flipkart.com/search?q=${q}` },
    ];
  }

  function renderSimilarProducts(alternatives) {
    const altList = Array.isArray(alternatives) ? alternatives : [];
    el.similarCount.textContent = String(altList.length);

    const userMentionedCount = altList.filter(
      (a) => a && a.source_kind === "User Mentioned"
    ).length;
    el.similarIntroText.textContent =
      userMentionedCount > 0
        ? `${userMentionedCount} alternative${userMentionedCount > 1 ? "s" : ""} surfaced directly from buyer discussions, plus reliable peers.`
        : "Reliable alternatives in this exact category to compare before buying.";

    el.alternativesList.textContent = "";
    if (altList.length === 0) {
      const card = document.createElement("div");
      card.className = "card";
      const p = document.createElement("p");
      p.className = "meta-caption";
      p.textContent =
        "No alternative models were returned for this product yet. Try auditing again or ask in Quick Ask.";
      card.appendChild(p);
      el.alternativesList.appendChild(card);
      return;
    }

    altList.forEach((alt) => {
      const card = document.createElement("article");
      card.className = "alt-card";

      const top = document.createElement("div");
      top.className = "alt-top";

      const name = document.createElement("h4");
      name.className = "alt-name";
      name.textContent = String(alt.product_name || "");
      top.appendChild(name);

      const badgesWrap = document.createElement("div");
      badgesWrap.className = "alt-badges";

      const tier = String(alt.price_tier || "Similar");
      const tierBadge = document.createElement("span");
      tierBadge.className = `pill pill-${tier.toLowerCase()}`;
      tierBadge.textContent = tier;
      badgesWrap.appendChild(tierBadge);

      const isMentioned = alt.source_kind === "User Mentioned";
      const kindBadge = document.createElement("span");
      kindBadge.className = isMentioned ? "pill pill-mentioned" : "pill pill-neutral";
      kindBadge.textContent = isMentioned ? "User Mentioned" : "Reliable Peer";
      badgesWrap.appendChild(kindBadge);

      top.appendChild(badgesWrap);
      card.appendChild(top);

      // Reliability score & durability note row
      if (alt.reliability_score != null || alt.reliability_note) {
        const relRow = document.createElement("div");
        relRow.className = "alt-reliability-row";
        if (typeof alt.reliability_score === "number" && Number.isFinite(alt.reliability_score)) {
          const scoreVal = Math.max(0, Math.min(100, Math.round(alt.reliability_score)));
          const relPill = document.createElement("span");
          relPill.className =
            scoreVal >= 80
              ? "pill pill-low"
              : scoreVal >= 60
              ? "pill pill-medium"
              : "pill pill-high";
          relPill.textContent = `Reliability ${scoreVal}/100`;
          relRow.appendChild(relPill);
        }
        if (alt.reliability_note) {
          const relText = document.createElement("span");
          relText.className = "alt-reliability-note";
          relText.textContent = String(alt.reliability_note);
          relRow.appendChild(relText);
        }
        card.appendChild(relRow);
      }

      if (alt.best_for) {
        const bf = document.createElement("p");
        bf.className = "alt-best-for";
        bf.textContent = `Best for: ${String(alt.best_for)}`;
        card.appendChild(bf);
      }

      if (alt.why_community_prefers_it) {
        const reason = document.createElement("p");
        reason.className = "alt-reason";
        reason.textContent = String(alt.why_community_prefers_it);
        card.appendChild(reason);
      }

      if (alt.tradeoff) {
        const tr = document.createElement("p");
        tr.className = "alt-tradeoff";
        tr.textContent = `Tradeoff: ${String(alt.tradeoff)}`;
        card.appendChild(tr);
      }

      // Community proof citations (only shown when genuinely mentioned in scraped sources)
      const cits =
        Array.isArray(alt.citations) && alt.citations.length > 0
          ? alt.citations
          : alt.source_url && isSafeHttpUrl(alt.source_url)
          ? [{ label: "Discussion Thread", url: alt.source_url }]
          : [];
      if (cits.length > 0) {
        const row = document.createElement("div");
        row.className = "citation-row";
        cits.forEach((cit) => {
          const chip = makeCitationChip(cit);
          if (chip) row.appendChild(chip);
        });
        if (row.childNodes.length > 0) card.appendChild(row);
      }

      // Direct Amazon / Flipkart search links
      const storeLinks = buildStoreSearchLinks(alt.product_name);
      const searchRow = document.createElement("div");
      searchRow.className = "alt-search-row";
      storeLinks.forEach((sl) => {
        const a = document.createElement("a");
        a.className = "store-search-btn";
        a.href = sl.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = `Search ${sl.label} ↗`;
        a.addEventListener("click", (e) => {
          e.preventDefault();
          openExternalLink(sl.url);
        });
        searchRow.appendChild(a);
      });
      card.appendChild(searchRow);

      el.alternativesList.appendChild(card);
    });
  }

  function renderVerifiedSources(sources, telemetry, sourceBreakdown) {
    const items = Array.isArray(sources) ? sources : [];
    el.sourcesCount.textContent = String(items.length);

    const tel = telemetry || {};
    el.telScanned.textContent = String(tel.scanned ?? 0);
    el.telDropped.textContent = String(tel.dropped ?? 0);
    el.telVerified.textContent = String(items.length);
    el.telAuthors.textContent = String(tel.authors_checked ?? 0);

    const sb = sourceBreakdown || {};
    const parts = [];
    if (sb.reddit) parts.push(`Reddit: ${sb.reddit}`);
    if (sb.quora) parts.push(`Quora: ${sb.quora}`);
    if (sb.forums || sb.exa) parts.push(`Forums: ${sb.forums || sb.exa}`);
    if (sb.hackernews) parts.push(`HN: ${sb.hackernews}`);
    if (sb.stackexchange) parts.push(`StackExchange: ${sb.stackexchange}`);
    if (sb.stores) parts.push(`Store Reviews: ${sb.stores}`);
    el.sourceBreakdownMeta.textContent =
      parts.length > 0 ? parts.join(" · ") : "Verified genuine owner sources";

    if (el.spamFilterMeta) {
      const removed = Number(tel.spam_removed || 0);
      const sReasons = Array.isArray(tel.spam_reasons) ? tel.spam_reasons.filter(Boolean) : [];
      if (removed > 0) {
        el.spamFilterMeta.textContent =
          `Spam filter removed ${removed} bot/spam post${removed === 1 ? "" : "s"}` +
          (sReasons.length > 0 ? ` (${sReasons.join(", ")})` : "");
        el.spamFilterMeta.classList.remove("hidden");
      } else {
        el.spamFilterMeta.textContent = "";
        el.spamFilterMeta.classList.add("hidden");
      }
    }

    el.verifiedSourcesList.textContent = "";
    if (items.length === 0) {
      const p = document.createElement("p");
      p.className = "meta-caption";
      p.textContent = "No verified discussion sources found for this product.";
      el.verifiedSourcesList.appendChild(p);
      return;
    }

    items.forEach((src) => {
      const card = document.createElement("article");
      card.className = "source-card";

      const top = document.createElement("div");
      top.className = "source-top";
      const title = document.createElement("h4");
      title.className = "source-title";
      title.textContent = `[${src.source_id}] ${src.community || src.platform}`;
      top.appendChild(title);

      const tierCls =
        src.authenticity_tier === "High Trust"
          ? "pill-trust-high"
          : src.authenticity_tier === "Caution"
          ? "pill-trust-caution"
          : "pill-trust-genuine";
      const authPill = document.createElement("span");
      authPill.className = `pill ${tierCls}`;
      authPill.textContent = `${src.authenticity_tier || "Genuine"} · ${src.authenticity_score ?? 60}/100`;
      top.appendChild(authPill);
      card.appendChild(top);

      // Explicit Authenticity Signal Pills
      const sigRow = document.createElement("div");
      sigRow.className = "signal-row";
      const reasons = Array.isArray(src.authenticity_reasons) ? src.authenticity_reasons : [];
      reasons.forEach((r) => {
        const chip = document.createElement("span");
        const isWarn = /new account|low karma|disputed|single-sub|hype|downvoted/i.test(r);
        const isGood = /yr account|mo account|karma|active in|agreeing|replies|long-term|verified purchase|upvotes/i.test(r);
        chip.className = isWarn
          ? "signal-chip signal-chip-warn"
          : isGood
          ? "signal-chip signal-chip-good"
          : "signal-chip";
        chip.textContent = String(r);
        sigRow.appendChild(chip);
      });
      if (sigRow.childNodes.length > 0) card.appendChild(sigRow);

      if (src.author || src.discussion_age_days != null) {
        const metaLine = document.createElement("div");
        metaLine.className = "source-meta-line";
        const bits = [];
        if (src.author) bits.push(`by ${src.author}`);
        if (src.discussion_age_days != null) {
          bits.push(
            src.discussion_age_days >= 365
              ? `${(src.discussion_age_days / 365).toFixed(1)}y ago`
              : `${src.discussion_age_days}d ago`
          );
        }
        metaLine.textContent = bits.join(" · ");
        card.appendChild(metaLine);
      }

      const excerpt = document.createElement("p");
      excerpt.className = "source-excerpt";
      excerpt.textContent = String(src.excerpt || src.title || "");
      card.appendChild(excerpt);

      if (src.llm_authenticity_note) {
        const note = document.createElement("p");
        note.className = "source-llm-note";
        note.textContent = `Authenticity Check: ${src.llm_authenticity_note}`;
        card.appendChild(note);
      }

      if (src.url && isSafeHttpUrl(src.url)) {
        const btn = document.createElement("a");
        btn.className = "open-source-btn";
        btn.href = src.url;
        btn.target = "_blank";
        btn.rel = "noopener noreferrer";
        btn.textContent = "Open Discussion ↗";
        btn.addEventListener("click", (e) => {
          e.preventDefault();
          openExternalLink(src.url);
        });
        card.appendChild(btn);
      }

      el.verifiedSourcesList.appendChild(card);
    });
  }

  function renderAuditState(state) {
    if (!state || !state.audit) {
      el.emptyState.classList.remove("hidden");
      el.resultsContainer.classList.add("hidden");
      el.cacheBadge.className = "pill pill-hidden";
      el.cacheBadge.textContent = "";
      return;
    }

    const { audit, product, highlightedCount } = state;
    latestProduct = product || latestProduct;

    el.emptyState.classList.add("hidden");
    el.resultsContainer.classList.remove("hidden");
    showAudioError("");
    el.chatAnswerBox.classList.add("hidden");

    if (product && product.product_category) {
      renderQuickAskChips(product.product_category);
    } else {
      renderQuickAskChips(currentCategory);
    }

    el.cacheBadge.className = audit.cached ? "pill pill-cached" : "pill pill-live";
    el.cacheBadge.textContent = audit.cached ? "Cached" : "Live";

    const score = Number.isFinite(Number(audit.truth_score))
      ? Math.max(0, Math.min(100, Math.round(Number(audit.truth_score))))
      : 65;

    const rawVerdict = String(audit.verdict || "").toUpperCase();
    const verdict = ["BUY", "CAUTION", "SKIP"].includes(rawVerdict)
      ? rawVerdict
      : score >= 75
      ? "BUY"
      : score >= 50
      ? "CAUTION"
      : "SKIP";
    el.verdictPill.className = `verdict-pill verdict-${verdict.toLowerCase()}`;
    el.verdictPill.textContent = verdict;

    el.verdictHeadline.textContent = String(audit.verdict_headline || "");
    const briefing =
      String(audit.live_briefing || "").trim() ||
      String(audit.audio_summary || "").trim() ||
      String(audit.verdict_headline || "").trim();
    currentSummaryText = briefing;
    el.liveBriefingText.textContent = briefing;

    const metaParts = [];
    if (product && product.title) {
      metaParts.push(
        product.title.length > 48
          ? `${product.title.slice(0, 45).trim()}...`
          : product.title
      );
    }
    if (product && typeof product.price_inr === "number" && product.price_inr > 0) {
      metaParts.push(`₹${Math.round(product.price_inr).toLocaleString("en-IN")}`);
    }
    if (Number(highlightedCount || 0) > 0) {
      metaParts.push(`${highlightedCount} claims marked on page`);
    }
    el.productMeta.textContent = metaParts.join(" · ");

    // Tab 1: Overview (Users Appreciate, Users Complain, Cross-Store Ratings & Reviews, Seller)
    const appSum = String(audit.appreciate_summary || "").trim();
    if (el.appreciateSummaryText) {
      el.appreciateSummaryText.textContent = appSum;
      el.appreciateSummaryText.classList.toggle("hidden", !appSum);
    }
    const compSum = String(audit.complaint_summary || "").trim();
    if (el.complaintSummaryText) {
      el.complaintSummaryText.textContent = compSum;
      el.complaintSummaryText.classList.toggle("hidden", !compSum);
    }
    renderCitedPoints(el.prosList, audit.pros, "pro");
    renderCitedPoints(el.consList, audit.cons, "con");
    const stores =
      Array.isArray(audit.store_comparisons) && audit.store_comparisons.length > 0
        ? audit.store_comparisons
        : audit.price_comparison;
    renderCrossStoreRatings(stores, audit.price_safety_verdict, audit.store_review_summary);
    renderSellerReliability(audit.seller_safety);

    // Tab 2: Claims
    renderClaims(audit.claim_markers, audit.claims_summary);

    // Tab 3: Similar & Better Products
    renderSimilarProducts(audit.alternatives);

    // Tab 4: Sources
    renderVerifiedSources(
      audit.verified_sources,
      audit.telemetry,
      audit.source_breakdown
    );

    activateTab("overview");
  }

  /* =====================================================================
   * Grounded Q&A (/chat) & Quick-Ask Runner
   * ===================================================================== */
  function normalizeTabUrl(url) {
    return String(url || "").trim().replace(/\/+$/, "").toLowerCase();
  }

  async function resolveActiveTabProductContext() {
    let activeTab = null;
    try {
      let tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      if (!tabs || !tabs[0]) {
        tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
      }
      activeTab = (tabs && tabs[0]) || null;
    } catch (_err) {}

    const tabUrl = String((activeTab && activeTab.url) || "");
    const tabTitle = String((activeTab && activeTab.title) || "");
    if (
      latestProduct &&
      tabUrl &&
      normalizeTabUrl(latestProduct.url) === normalizeTabUrl(tabUrl)
    ) {
      return {
        url: tabUrl,
        title: String(latestProduct.title || tabTitle),
        bullets: Array.isArray(latestProduct.bullets) ? latestProduct.bullets.slice(0, 10) : [],
        price_inr: typeof latestProduct.price_inr === "number" ? latestProduct.price_inr : null,
        product_category: String(latestProduct.product_category || currentCategory),
      };
    }

    if (activeTab && typeof activeTab.id === "number" && /^(https?|file):\/\//i.test(tabUrl)) {
      try {
        const extracted = await chrome.tabs.sendMessage(activeTab.id, { type: "EXTRACT_PRODUCT" });
        if (extracted && extracted.ok && extracted.data) {
          const d = extracted.data;
          return {
            url: String(d.url || tabUrl),
            title: String(d.title || tabTitle),
            bullets: Array.isArray(d.bullets) ? d.bullets.slice(0, 10) : [],
            price_inr: typeof d.price_inr === "number" ? d.price_inr : null,
            product_category: String(d.product_category || currentCategory),
          };
        }
      } catch (_e) {}
    }

    return {
      url: tabUrl || (latestProduct && latestProduct.url) || "",
      title: tabTitle || (latestProduct && latestProduct.title) || "Current Product",
      bullets: (latestProduct && latestProduct.bullets) || [],
      price_inr: (latestProduct && latestProduct.price_inr) || null,
      product_category: currentCategory,
    };
  }

  async function fetchSidePanelChatReply(queryText) {
    const query = String(queryText || "").replace(/\s+/g, " ").trim();
    if (!query) return "";

    showError("");
    showAudioError("");
    showMicPermissionBar(false);
    el.askSendBtn.disabled = true;
    el.emptyState.classList.add("hidden");
    el.resultsContainer.classList.remove("hidden");
    el.chatAnswerBox.classList.remove("hidden");
    el.chatAnswerText.textContent = `Checking scraped reviews for "${query}"...`;
    el.chatCitations.textContent = "";

    const backendUrl = await getBackendUrl();

    try {
      const activeProd = await resolveActiveTabProductContext();
      const response = await fetch(`${backendUrl}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: activeProd.url,
          product_title: activeProd.title,
          bullets: activeProd.bullets,
          price_inr: activeProd.price_inr,
          user_query: query.slice(0, 180),
          distilled_keywords: distillUserQuery(query),
          product_category: activeProd.product_category,
        }),
      });

      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errJson = await response.json();
          if (errJson && errJson.detail) detail = String(errJson.detail);
        } catch (_e) {}
        throw new Error(detail);
      }

      const data = await response.json();
      const replyText = String((data && data.reply) || "").trim();
      if (!replyText) throw new Error("Backend returned an empty chat reply.");

      currentAnswerText = replyText;
      el.chatAnswerText.textContent = replyText;
      el.chatCitations.textContent = "";
      (data.citations || []).forEach((cit) => {
        const chip = makeCitationChip(cit);
        if (chip) el.chatCitations.appendChild(chip);
      });
      el.askInput.value = "";
      return replyText;
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      showError(msg);
      el.chatAnswerText.textContent = `Could not answer: ${msg}`;
      throw err;
    } finally {
      el.askSendBtn.disabled = false;
    }
  }

  /* =====================================================================
   * Event Listeners & Initial Hydration
   * ===================================================================== */
  async function loadInitialState() {
    const backendUrl = await getBackendUrl();
    el.backendUrlInput.value = backendUrl;
    const stored = await chrome.storage.local.get([
      "latestAudit",
      "auditStatus",
    ]);

    renderQuickAskChips("general_goods");

    if (stored.latestAudit) {
      // Strictly never auto-play audio when loading cached state
      renderAuditState(stored.latestAudit);
    }
    if (stored.auditStatus && stored.auditStatus.state === "error" && stored.auditStatus.error) {
      showError(stored.auditStatus.error);
    }

    await detectAndApplyPageContext();
  }

  // 1-Click Post-Audit Quick-Ask Chips
  el.quickAskRow.addEventListener("click", async (event) => {
    const chip = event.target.closest(".quick-ask-chip");
    if (!chip) return;
    const prompt = chip.getAttribute("data-prompt");
    if (!prompt) return;

    el.quickAskRow.querySelectorAll(".quick-ask-chip").forEach((c) => {
      c.classList.toggle("active", c === chip);
    });
    el.askInput.value = prompt;

    const vc = getVoiceController();
    if (vc) {
      await vc.sendTextQuery(prompt, { speakReply: false });
    } else {
      await fetchSidePanelChatReply(prompt).catch(() => {});
    }
  });

  [el.tabBtnOverview, el.tabBtnClaims, el.tabBtnSimilar, el.tabBtnSources].forEach((btn) => {
    btn.addEventListener("click", () => {
      const tabName = btn.getAttribute("data-tab");
      if (tabName) activateTab(tabName);
    });
  });

  // Strictly On-Demand Audio: Play button triggers ElevenLabs /audio ONLY when clicked
  el.playAudioBtn.addEventListener("click", () => {
    playElevenLabsText(currentSummaryText || el.liveBriefingText.textContent);
  });

  el.playAnswerBtn.addEventListener("click", () => {
    playElevenLabsText(currentAnswerText || el.chatAnswerText.textContent);
  });

  el.stopAudioBtn.addEventListener("click", () => {
    if (voiceController) voiceController.stop();
  });

  // Speak button triggers voice capture -> grounded /chat -> ElevenLabs spoken reply
  el.speakBtn.addEventListener("click", () => {
    showMicPermissionBar(false);
    showAudioError("");
    const vc = getVoiceController();
    if (!vc) {
      showAudioError("Voice engine unavailable — reload extension.");
      return;
    }
    vc.toggle();
  });

  el.enableMicBtn.addEventListener("click", () => {
    chrome.tabs.create({ url: chrome.runtime.getURL("permission.html") });
  });

  el.askForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const q = el.askInput.value;
    el.quickAskRow.querySelectorAll(".quick-ask-chip.active").forEach((c) => {
      c.classList.remove("active");
    });
    const vc = getVoiceController();
    if (vc) {
      await vc.sendTextQuery(q, { speakReply: false });
    } else {
      await fetchSidePanelChatReply(q).catch(() => {});
    }
  });

  el.settingsToggleBtn.addEventListener("click", () => {
    const isHidden = el.settingsDrawer.classList.toggle("hidden");
    el.settingsToggleBtn.setAttribute("aria-expanded", isHidden ? "false" : "true");
  });

  el.backendForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const normalized = normalizeBackendUrl(el.backendUrlInput.value);
    el.backendUrlInput.value = normalized;
    await chrome.storage.local.set({ backendUrl: normalized, railwayDefaultMigrated: true });
    el.backendStatus.textContent = `Saved backend URL: ${normalized}`;
    window.setTimeout(() => {
      el.backendStatus.textContent = "";
    }, 2500);
  });

  el.auditBtn.addEventListener("click", async () => {
    showError("");
    showAudioError("");
    setAuditLoading(true);
    if (voiceController) voiceController.stop();

    const typedVal = String(el.backendUrlInput.value || "").trim();
    const backendUrl = typedVal ? normalizeBackendUrl(typedVal) : await getBackendUrl();
    el.backendUrlInput.value = backendUrl;
    await chrome.storage.local.set({ backendUrl, railwayDefaultMigrated: true });

    try {
      const response = await callBackground("RUN_AUDIT", {
        backendUrl,
        productCategory: currentCategory,
      });

      if (!response || !response.ok) {
        showError((response && response.error) || "Audit request failed.");
        return;
      }

      // Strictly NO auto-play audio; user clicks Listen whenever they want ElevenLabs audio
      renderAuditState(response);
    } catch (err) {
      showError(err instanceof Error ? err.message : String(err));
    } finally {
      setAuditLoading(false);
    }
  });

  el.toggleHighlightsBtn.addEventListener("click", () => {
    highlightsVisible = !highlightsVisible;
    el.toggleHighlightsBtn.textContent = highlightsVisible ? "Marks: On" : "Marks: Off";
    el.toggleHighlightsBtn.classList.toggle("bar-off", !highlightsVisible);
    el.toggleHighlightsBtn.setAttribute("aria-pressed", highlightsVisible ? "true" : "false");
    callBackground("TOGGLE_HIGHLIGHTS", { visible: highlightsVisible }, { retryOnce: false }).catch(
      () => {}
    );
  });

  el.closePanelBtn.addEventListener("click", () => {
    if (voiceController) voiceController.stop();
    window.close();
  });

  if (chrome.tabs && chrome.tabs.onActivated) {
    chrome.tabs.onActivated.addListener(() => {
      detectAndApplyPageContext().catch(() => {});
    });
  }
  if (chrome.tabs && chrome.tabs.onUpdated) {
    chrome.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
      if (tab && tab.active && (changeInfo.status === "complete" || changeInfo.url)) {
        detectAndApplyPageContext().catch(() => {});
      }
    });
  }

  window.addEventListener("unload", () => {
    if (voiceController) voiceController.stop();
  });

  document.addEventListener("DOMContentLoaded", () => {
    loadInitialState().catch((err) => {
      showError(err instanceof Error ? err.message : String(err));
    });
  });
})();
