/* ============================================================================
   VN100 QUANT PRO v5 — CLIENT ENGINE
   Pro Chart (31 Searchable Indicators + Draw/Delete Lines + Fixed Future Cone)
   2D Order Ladder • 3D 6-Stage Funnel & 6x6 Synergy • Mega 60K+ Trials • 5s 250+ News Hub
   ============================================================================ */

"use strict";

let CURRENT_SYMBOL = "FPT";
let CURRENT_TF = "1M";
let CURRENT_RES = "AUTO";
let CURRENT_GROUPS = 5;
let CURRENT_CTYPE = "candle";
let CURRENT_MAIN_TAB = "analysis";
let CURRENT_PROOF_TAB = "funnel";

let VN100_STOCKS = [];
let TICKER_SORT = "symbol";
let ANALYSIS_DATA = null;
let NEWS_DATA = { items: [], sources_stats: [], top_tickers: [], tier_breakdown: {} };
let PORTFOLIO_DATA = null;
let PORTFOLIO_STATE = {
  cash_vnd: 150000000,
  risk_profile: "balanced",
  holdings: [
    { symbol: "FPT", shares: 1200, avg_price: 46.5 },
    { symbol: "VCB", shares: 1500, avg_price: 57.0 },
    { symbol: "HPG", shares: 3000, avg_price: 25.8 }
  ]
};

let NEWS_FILTER = "all";
let REFRESH_TIMER = null;
let NEWS_5S_TIMER = null;
let MEGA_STAGE_HORIZON = "ALL";

function setMegaStageHorizon(hk) {
  MEGA_STAGE_HORIZON = hk || "ALL";
  if (ANALYSIS_DATA) renderProofDeck(ANALYSIS_DATA);
}

// Chart zoom, drawing tool & 31-indicator state
const CHART_ZOOM = { startIdx: 0, endIdx: -1, hoveredIdx: -1 };
let DRAW_MODE = "pan"; // pan | trendline | hline | box | select
let SELECTED_DRAW_ID = null;
let DRAW_DRAFT = null; // temporary rubber-band during mouse drag
let IND_GROUP_FILTER = "all";

const CHART_IND_CATALOG = [
  // Overlays on price pane
  { key: "ols", label: "Hồi quy OLS (y=ax+b)", group: "overlay", color: "#0284c7", def: true },
  { key: "sigma1", label: "Dải ±1σ Độ lệch Chuẩn", group: "overlay", color: "#38bdf8", def: false },
  { key: "trendlines", label: "Auto-Trendline Pivot", group: "overlay", color: "#7c3aed", def: true },
  { key: "ema10", label: "EMA 10 (Nhanh)", group: "overlay", color: "#f97316", def: false },
  { key: "ema20", label: "EMA 20 (Ngắn hạn)", group: "overlay", color: "#0ea5e9", def: true },
  { key: "sma20", label: "SMA 20", group: "overlay", color: "#14b8a6", def: false },
  { key: "sma50", label: "SMA 50 (Trung hạn)", group: "overlay", color: "#a855f7", def: false },
  { key: "sma200", label: "SMA 200 (Dài hạn)", group: "overlay", color: "#dc2626", def: false },
  { key: "bb", label: "Bollinger Bands (20, 2σ)", group: "overlay", color: "#6366f1", def: false },
  { key: "keltner", label: "Keltner Channel (20, 2ATR)", group: "overlay", color: "#8b5cf6", def: false },
  { key: "psar", label: "Parabolic SAR", group: "overlay", color: "#d97706", def: false },
  { key: "ichimoku", label: "Ichimoku Cloud (Mây Kumo)", group: "overlay", color: "#10b981", def: false },
  { key: "mtf6", label: "Hội tụ 6 Khung OLS (1W–1Y)", group: "overlay", color: "#475569", def: false },

  // Levels, signals & forecast cone
  { key: "quartiles", label: "Đường Tứ Phân Vị Q1–Q2–Q3", group: "signal", color: "#059669", def: true },
  { key: "mean_line", label: "Trung bình Mẫu (x̄)", group: "signal", color: "#64748b", def: false },
  { key: "sr", label: "Vùng Hỗ trợ / Kháng cự (S/R)", group: "signal", color: "#0d9488", def: true },
  { key: "ladders", label: "Mốc Nhồi Lệnh Mua/Bán (1 số)", group: "signal", color: "#047857", def: true },
  { key: "signals", label: "Tín hiệu Mua/Bán Hội tụ", group: "signal", color: "#0284c7", def: true },
  { key: "future_cone", label: "Hình nón Dự báo Tương lai", group: "signal", color: "#0284c7", def: true },
  { key: "volume", label: "Khối lượng Giao dịch + MA20", group: "signal", color: "#3b82f6", def: true },

  // Oscillators & flow in lower sub-pane
  { key: "rsi", label: "RSI (14 Kỳ)", group: "oscillator", color: "#7c3aed", def: true },
  { key: "macd", label: "MACD (12, 26, 9)", group: "oscillator", color: "#0284c7", def: false },
  { key: "stoch", label: "Stochastic (%K / %D)", group: "oscillator", color: "#0d9488", def: false },
  { key: "willr", label: "Williams %R (14)", group: "oscillator", color: "#ea580c", def: false },
  { key: "cci", label: "CCI (20 Kỳ)", group: "oscillator", color: "#2563eb", def: false },
  { key: "adx", label: "ADX (14) & +DI/-DI", group: "oscillator", color: "#db2777", def: false },
  { key: "atr", label: "ATR (14) Biên độ", group: "oscillator", color: "#65a30d", def: false },
  { key: "obv", label: "OBV Dòng tiền Tích lũy", group: "oscillator", color: "#059669", def: false },
  { key: "mfi", label: "MFI (14) Chỉ số Dòng tiền", group: "oscillator", color: "#ca8a04", def: false },
  { key: "cmf", label: "Chaikin Money Flow (CMF 20)", group: "oscillator", color: "#0891b2", def: false },
  { key: "sentiment", label: "Tâm lý (Fear&Greed / VIX / PSY / NHNL)", group: "oscillator", color: "#9333ea", def: false }
];

const ACTIVE_INDICATORS = new Set(CHART_IND_CATALOG.filter(x => x.def).map(x => x.key));

// ============================================================================
// UTILITIES, STORAGE & FORMATTERS
// ============================================================================

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtPrice(v, dec = 2) {
  if (v == null || !Number.isFinite(Number(v))) return "--";
  return Number(v).toFixed(dec);
}

function fmtVnd(v) {
  if (v == null || !Number.isFinite(Number(v))) return "--";
  return Math.round(Number(v)).toLocaleString("en-US") + " đ";
}

function fmtVol(v) {
  const n = Number(v || 0);
  if (n >= 1e6) return (n / 1e6).toFixed(2) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(1) + "K";
  return String(Math.round(n));
}

function vnPriceClass(price, ref, ceil, floor) {
  const p = Number(price || 0);
  const r = Number(ref || 0);
  if (!r || !p) return "";
  if (ceil && p >= Number(ceil) - 0.01) return "c-ceil";
  if (floor && p <= Number(floor) + 0.01) return "c-floor";
  if (p > r + 0.005) return "c-up";
  if (p < r - 0.005) return "c-down";
  return "c-ref";
}

function showToast(msg, ms = 3600) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(window.__QUANT_TOAST__);
  window.__QUANT_TOAST__ = setTimeout(() => el.classList.remove("show"), ms);
}

async function apiJson(url, opts = undefined) {
  const r = await fetch(url, opts);
  const d = await r.json();
  if (!r.ok || d.ok === false) {
    throw new Error(d.error || `HTTP ${r.status}`);
  }
  return d;
}

function getDrawingsKey(sym) {
  return `vn100_quant_drawings_v5_${sym}`;
}

function loadDrawingsForSymbol(sym) {
  try {
    const raw = localStorage.getItem(getDrawingsKey(sym));
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr : [];
  } catch (e) {
    return [];
  }
}

function saveDrawingsForSymbol(sym, arr) {
  try {
    localStorage.setItem(getDrawingsKey(sym), JSON.stringify(arr));
  } catch (e) {}
  const cntEl = document.getElementById("drawnLinesCount");
  if (cntEl) cntEl.textContent = String(arr.length);
  const delBtn = document.getElementById("btnDeleteSelectedLine");
  if (delBtn) delBtn.classList.toggle("hidden", !SELECTED_DRAW_ID);
}

// ============================================================================
// MAIN 2-TAB NAVIGATION
// ============================================================================

function switchMainTab(tabName) {
  CURRENT_MAIN_TAB = tabName === "portfolio" ? "portfolio" : "analysis";
  document.querySelectorAll(".main-tab-btn").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.mainTab === CURRENT_MAIN_TAB);
  });
  document.getElementById("tab-analysis")?.classList.toggle("hidden", CURRENT_MAIN_TAB !== "analysis");
  document.getElementById("tab-portfolio")?.classList.toggle("hidden", CURRENT_MAIN_TAB !== "portfolio");

  if (CURRENT_MAIN_TAB === "portfolio") {
    requestAnimationFrame(() => {
      if (PORTFOLIO_DATA) renderPortfolioTab(PORTFOLIO_DATA);
      else loadPortfolioAnalysis(false);
    });
  } else {
    requestAnimationFrame(() => {
      if (ANALYSIS_DATA) renderAnalysisTab(ANALYSIS_DATA);
    });
  }
}

function switchProofTab(ptab) {
  CURRENT_PROOF_TAB = ptab;
  document.querySelectorAll("#proofTabBar .proof-tab-btn").forEach(b => {
    b.classList.toggle("active", b.dataset.ptab === ptab);
  });
  ["funnel", "quant", "timemachine", "ols", "orderbook"].forEach(k => {
    document.getElementById(`proof-pane-${k}`)?.classList.toggle("hidden", k !== ptab);
  });
  if (ptab === "timemachine") {
    const tmBox = document.getElementById("timeMachineResultBox");
    if (tmBox && !tmBox.dataset.loaded) {
      runTimeMachine();
    }
  }
}

// ============================================================================
// VN100 BOARD & TICKER PICKER MODAL
// ============================================================================

async function fetchVn100Board() {
  try {
    const res = await apiJson("/api/vn100");
    VN100_STOCKS = res.stocks || [];
    const dl = document.getElementById("vn100Datalist");
    if (dl) {
      dl.innerHTML = VN100_STOCKS.map(s => `<option value="${esc(s.symbol)}">${esc(s.company_vi || s.symbol)}</option>`).join("");
    }
    renderTickerModalList();
    updateHeaderTickerChip();
  } catch (err) {
    console.warn("VN100 board fetch failed:", err);
  }
}

function updateHeaderTickerChip() {
  const lbl = document.getElementById("hdrTickerLabel");
  const prEl = document.getElementById("hdrTickerPrice");
  const s = VN100_STOCKS.find(x => x.symbol === CURRENT_SYMBOL);
  if (lbl) lbl.textContent = CURRENT_SYMBOL;
  if (prEl && s) {
    const cls = vnPriceClass(s.price, s.ref_price, s.ceiling, s.floor);
    prEl.className = `mono ${cls}`;
    prEl.textContent = `${fmtPrice(s.price, 1)} (${s.change_pct >= 0 ? "+" : ""}${fmtPrice(s.change_pct, 2)}%)`;
  }
}

function renderTickerModalList() {
  const grid = document.getElementById("stockList");
  if (!grid) return;
  const q = (document.getElementById("stockSearch")?.value || "").trim().toLowerCase();
  let rows = VN100_STOCKS.filter(s => {
    if (!q) return true;
    return `${s.symbol} ${s.company_vi || ""} ${s.company_en || ""}`.toLowerCase().includes(q);
  });
  rows = [...rows].sort((a, b) => {
    if (TICKER_SORT === "change_pct") return (b.change_pct || 0) - (a.change_pct || 0);
    if (TICKER_SORT === "total_vol") return (b.total_vol || 0) - (a.total_vol || 0);
    return String(a.symbol).localeCompare(String(b.symbol));
  });

  grid.innerHTML = rows.map(s => {
    const cls = vnPriceClass(s.price, s.ref_price, s.ceiling, s.floor);
    const active = s.symbol === CURRENT_SYMBOL ? "active" : "";
    return `
      <button type="button" class="ticker-tile ${active}" onclick="selectTicker('${esc(s.symbol)}')">
        <div style="display:flex; justify-content:space-between; align-items:center;">
          <strong style="font-size:0.95rem;">${esc(s.symbol)}</strong>
          <span class="mono ${cls}" style="font-weight:800;">${fmtPrice(s.price, 2)} (${s.change_pct >= 0 ? "+" : ""}${fmtPrice(s.change_pct, 2)}%)</span>
        </div>
        <div style="font-size:0.72rem; color:#64748b; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; margin-top:2px;">
          ${esc(s.company_vi || s.exchange)}
        </div>
        <div style="font-size:0.7rem; color:#64748b; margin-top:3px;">
          KL: ${fmtVol(s.total_vol)} • ${esc(s.exchange || "HOSE")}
        </div>
      </button>
    `;
  }).join("");
}

function selectTicker(sym) {
  CURRENT_SYMBOL = sym.toUpperCase().trim();
  SELECTED_DRAW_ID = null;
  document.getElementById("ticker-picker-backdrop")?.classList.remove("open");
  const tmBox = document.getElementById("timeMachineResultBox");
  if (tmBox) delete tmBox.dataset.loaded;
  updateHeaderTickerChip();
  saveDrawingsForSymbol(CURRENT_SYMBOL, loadDrawingsForSymbol(CURRENT_SYMBOL));
  if (CURRENT_MAIN_TAB !== "analysis") switchMainTab("analysis");
  loadAnalysis(false, true);
}

// ============================================================================
// TAB 1: LOAD & RENDER SINGLE-TICKER DEEP ANALYSIS
// ============================================================================

async function loadAnalysis(silent = false, resetZoom = false) {
  if (!silent) {
    const vb = document.getElementById("heroVerdictBadge");
    if (vb) vb.textContent = `Đang phân tích ${CURRENT_SYMBOL}...`;
  }
  try {
    const qs = new URLSearchParams({
      symbol: CURRENT_SYMBOL,
      timeframe: CURRENT_TF,
      resolution: CURRENT_RES,
      num_groups: String(CURRENT_GROUPS)
    });
    const d = await apiJson(`/api/analyze?${qs.toString()}`);
    ANALYSIS_DATA = d;
    if (resetZoom || CHART_ZOOM.endIdx < 0 || CHART_ZOOM.endIdx >= (d.observations || []).length) {
      CHART_ZOOM.startIdx = 0;
      CHART_ZOOM.endIdx = Math.max(0, (d.observations || []).length - 1);
    }
    const clock = document.getElementById("lastUpdatedTime");
    if (clock) clock.textContent = (d.generated_at || "").slice(11, 19) || new Date().toTimeString().slice(0, 8);
    updateHeaderTickerChip();
    saveDrawingsForSymbol(CURRENT_SYMBOL, loadDrawingsForSymbol(CURRENT_SYMBOL));
    renderAnalysisTab(d);
  } catch (err) {
    showToast(`Lỗi tải phân tích ${CURRENT_SYMBOL}: ${err.message}`, 4500);
  }
}

async function retrainCurrentSymbol() {
  const btn = document.getElementById("btnRetrainModel");
  if (btn) { btn.disabled = true; btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang train...`; }
  try {
    const d = await apiJson("/api/train", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: CURRENT_SYMBOL, timeframe: CURRENT_TF })
    });
    ANALYSIS_DATA = d;
    renderAnalysisTab(d);
    const totT = d.mega_model?.total_trials || 0;
    showToast(`Đã tự train lại Mega Model (${totT.toLocaleString("en-US")} phép thử) cho ${CURRENT_SYMBOL}!`);
  } catch (err) {
    showToast("Lỗi tự train mô hình: " + err.message);
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-brain"></i> Tự Train Lại`; }
  }
}

async function runMegaTrainNow() {
  const btn = document.getElementById("btnRunMegaTrainNow");
  if (btn) { btn.disabled = true; btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang chạy 60K+ thử...`; }
  try {
    const megaRes = await apiJson("/api/mega-train", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ symbol: CURRENT_SYMBOL, force: true })
    });
    if (ANALYSIS_DATA) {
      ANALYSIS_DATA.mega_model = megaRes;
      renderAnalysisKpis(ANALYSIS_DATA);
      render3DFunnelAndSynergy(ANALYSIS_DATA);
      renderProofDeck(ANALYSIS_DATA);
    }
    showToast(`Hoàn tất ${Number(megaRes.total_trials || 0).toLocaleString("en-US")} phép thử trên ${megaRes.total_history_bars} phiên cho ${CURRENT_SYMBOL}!`, 4500);
  } catch (err) {
    showToast("Lỗi Mega Train: " + err.message, 4500);
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-bolt"></i> Train Lại Mega Toàn Lịch Sử`; }
  }
}

function renderAnalysisTab(d) {
  renderHeroAndLadder(d);
  renderAnalysisKpis(d);
  renderIndicatorChecklist();
  renderActiveIndicatorChips();
  renderMainChart();
  render3DFunnelAndSynergy(d);
  renderFundamentalsAndNews(d);
  renderProofDeck(d);
}

// ============================================================================
// HERO, 1-DECIMAL ORDER LADDERS & 2D PYRAMIDING CHART
// ============================================================================

function renderHeroAndLadder(d) {
  const q = d.quote || {};
  const fund = d.fundamentals || {};
  const tl = d.trade_ladder || {};
  const cls = vnPriceClass(q.price, q.ref_price, q.ceiling, q.floor);

  const setTxt = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
  setTxt("heroSymbol", d.symbol);
  setTxt("heroExchange", q.exchange || "HOSE");
  setTxt("heroSector", fund.sector || "VN100");
  setTxt("heroSession", q.session || "LIVE");
  setTxt("heroCompany", fund.name_vi || q.company_vi || q.company_en || d.symbol);
  setTxt("heroFloor", fmtPrice(q.floor, 2));
  setTxt("heroRef", fmtPrice(q.ref_price, 2));
  setTxt("heroCeil", fmtPrice(q.ceiling, 2));
  setTxt("heroVol", fmtVol(q.total_vol));
  setTxt("heroOpen", fmtPrice(q.open, 2));
  setTxt("heroHighLow", `${fmtPrice(q.high, 2)} / ${fmtPrice(q.low, 2)}`);
  setTxt("heroForeign", `${fmtVol(q.foreign_buy_vol)} / ${fmtVol(q.foreign_sell_vol)}`);

  const pEl = document.getElementById("heroPrice");
  const cEl = document.getElementById("heroChange");
  if (pEl) { pEl.className = `hero-price-lg ${cls}`; pEl.textContent = fmtPrice(q.price, 2); }
  if (cEl) {
    cEl.className = `mono ${cls}`;
    cEl.textContent = `${q.change >= 0 ? "+" : ""}${fmtPrice(q.change, 2)} (${q.change_pct >= 0 ? "+" : ""}${fmtPrice(q.change_pct, 2)}%)`;
  }

  setTxt("heroCompositeScore", `${tl.composite_score || "--"}/100`);
  const vb = document.getElementById("heroVerdictBadge");
  if (vb) {
    const code = tl.verdict_code || "";
    vb.className = `verdict-banner-pill badge-pill ${code.includes("BUY") || code === "ACCUMULATE" ? "ok" : (code.includes("SELL") ? "bad" : "sky")}`;
    vb.textContent = tl.verdict_label || "THEO DÕI";
  }

  const pdfHref = `/api/report/pdf?symbol=${encodeURIComponent(d.symbol)}`;
  const hPdf = document.getElementById("btnHeroDownloadPdf");
  const mPdf = document.getElementById("btnDownloadPdfRulebook");
  if (hPdf) hPdf.href = pdfHref;
  if (mPdf) mPdf.href = pdfHref;
  setTxt("pdfSymBadge", d.symbol);

  const csvBtn = document.getElementById("btnExportSignalsCsv");
  if (csvBtn) csvBtn.href = `/api/export/signals.csv?symbol=${encodeURIComponent(d.symbol)}`;

  // 2D Pyramiding Order Strategy Chart (replaces 3D ladder per user request)
  render2DLadderChart(
    document.getElementById("canvasLadderChart"),
    tl,
    d.grouped_stats,
    document.getElementById("tipLadderChart")
  );

  setTxt("ladderRRSummary", `Tỷ lệ Lời/Lỗ R:R = 1 : ${tl.risk_reward_ratio || "--"}`);
  const bRange = tl.buy_zone_range || [];
  const sRange = tl.sell_zone_range || [];
  setTxt("buyRangeBadge", `Vùng ${bRange[0] || "--"} – ${bRange[1] || "--"}`);
  setTxt("sellRangeBadge", `Vùng ${sRange[0] || "--"} – ${sRange[1] || "--"}`);

  const cashAvail = Number(PORTFOLIO_STATE.cash_vnd || 0);
  const buyList = document.getElementById("buyLadderList");
  if (buyList) {
    buyList.innerHTML = (tl.buy_ladder || []).map(b => {
      const cashUse = Math.round(cashAvail * 0.25 * (b.alloc_pct / 100));
      const estShares = b.price > 0 ? Math.floor(cashUse / (b.price * 1000) / 100) * 100 : 0;
      return `
        <div class="ladder-row buy">
          <div class="ladder-row-top">
            <strong style="font-size:0.81rem;">${esc(b.label)}</strong>
            <span class="ladder-price">${Number(b.price).toFixed(1)}</span>
          </div>
          <div style="display:flex; justify-content:space-between; font-size:0.74rem; color:#475569;">
            <span>Nhồi <strong>${b.alloc_pct}%</strong> (~${estShares.toLocaleString("en-US")} cp từ Tiền mặt)</span>
            <span>${b.distance_pct}% • Win <strong>${b.win_prob_pct}%</strong></span>
          </div>
          <div style="font-size:0.71rem; color:#64748b;">${esc(b.reason)}</div>
        </div>
      `;
    }).join("");
  }

  const sellList = document.getElementById("sellLadderList");
  if (sellList) {
    sellList.innerHTML = (tl.sell_ladder || []).map(s => `
      <div class="ladder-row sell">
        <div class="ladder-row-top">
          <strong style="font-size:0.81rem;">${esc(s.label)}</strong>
          <span class="ladder-price">${Number(s.price).toFixed(1)}</span>
        </div>
        <div style="display:flex; justify-content:space-between; font-size:0.74rem; color:#475569;">
          <span>Chốt <strong>${s.alloc_pct}%</strong> vị thế</span>
          <span class="c-up">+${s.upside_pct}% • XS chạm <strong>${s.hit_prob_pct}%</strong></span>
        </div>
        <div style="font-size:0.71rem; color:#64748b;">${esc(s.reason)}</div>
      </div>
    `).join("");
  }

  const slStrip = document.getElementById("stopLossStrip");
  if (slStrip) {
    slStrip.innerHTML = (tl.stop_loss_levels || []).map(sl =>
      `<span><i class="fa-solid fa-shield-halved"></i> <strong>${esc(sl.label)}:</strong> <code class="mono" style="font-weight:800;">${Number(sl.price).toFixed(1)}</code> (${sl.pct_vs_current}%)</span>`
    ).join(" &nbsp;|&nbsp; ");
  }
}

function render2DLadderChart(canvas, tl, grp, tipEl) {
  if (!canvas || !tl) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const W = Math.max(360, Math.round(rect.width || 520));
  const H = 375;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr;
    canvas.height = H * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const rows = [];
  (tl.sell_ladder || []).slice().reverse().forEach(s => rows.push({
    tag: `Bán ${s.level_no}`,
    price: Number(s.price),
    alloc: Number(s.alloc_pct || 25),
    col: "#d97706",
    bg: "#fffbeb",
    rightTxt: `+${s.upside_pct}% | XS ${s.hit_prob_pct}%`,
    tip: `<strong>${esc(s.label)}</strong><br>Chốt lời: <b>${Number(s.price).toFixed(1)}K</b> (+${s.upside_pct}%)<br>Tỷ trọng: <b>${s.alloc_pct}%</b> • XS chạm: <b>${s.hit_prob_pct}%</b><br>${esc(s.reason)}`
  }));

  const curP = Number(tl.current_price || 0);
  rows.push({
    tag: "GIÁ LIVE",
    price: curP,
    alloc: 100,
    col: "#0284c7",
    bg: "#e0f2fe",
    isLive: true,
    rightTxt: `Q1 ${fmtPrice(grp?.q1, 1)} | Q2 ${fmtPrice(grp?.q2, 1)} | Q3 ${fmtPrice(grp?.q3, 1)}`,
    tip: `<strong>Giá Live (${esc(tl.symbol)})</strong><br>Hiện tại: <b>${curP.toFixed(1)}K</b><br>Điểm tổng hợp: <b>${tl.composite_score}/100</b>`
  });

  (tl.buy_ladder || []).forEach(b => rows.push({
    tag: `Mua ${b.level_no}`,
    price: Number(b.price),
    alloc: Number(b.alloc_pct || 25),
    col: "#059669",
    bg: "#ecfdf5",
    rightTxt: `${b.distance_pct}% | Win ${b.win_prob_pct}%`,
    tip: `<strong>${esc(b.label)}</strong><br>Nhồi lệnh: <b>${Number(b.price).toFixed(1)}K</b> (${b.distance_pct}%)<br>Tỷ trọng: <b>${b.alloc_pct}%</b> • Winrate: <b>${b.win_prob_pct}%</b><br>${esc(b.reason)}`
  }));

  const slMain = (tl.stop_loss_levels || [])[1] || (tl.stop_loss_levels || [])[0];
  if (slMain) {
    rows.push({
      tag: "Cắt lỗ SL",
      price: Number(slMain.price),
      alloc: 100,
      col: "#dc2626",
      bg: "#fef2f2",
      isSL: true,
      rightTxt: `${slMain.pct_vs_current}% (Kỷ luật)`,
      tip: `<strong>${esc(slMain.label)}</strong><br>Mốc SL: <b>${Number(slMain.price).toFixed(1)}K</b> (${slMain.pct_vs_current}%)`
    });
  }

  const padX = 14, padY = 14;
  const rowH = Math.floor((H - padY * 2) / Math.max(1, rows.length));
  const barX0 = padX + 128;
  const barMaxW = Math.max(80, W - barX0 - 155);
  const hitZones = [];

  rows.forEach((r, idx) => {
    const ry = padY + idx * rowH;
    // Alternating band background
    ctx.fillStyle = r.bg;
    ctx.fillRect(padX, ry + 2, W - padX * 2, rowH - 4);
    ctx.strokeStyle = r.isLive ? "#38bdf8" : "#e2e8f0";
    ctx.lineWidth = r.isLive ? 1.5 : 1;
    ctx.strokeRect(padX, ry + 2, W - padX * 2, rowH - 4);

    // Left tag + 1-decimal price
    ctx.font = "700 11.5px 'Inter', sans-serif";
    ctx.fillStyle = r.col;
    ctx.fillText(r.tag, padX + 8, ry + rowH * 0.62);
    ctx.font = "800 12.5px 'JetBrains Mono', monospace";
    ctx.fillText(r.price.toFixed(1), padX + 76, ry + rowH * 0.62);

    // Horizontal Allocation / Marker Bar
    if (r.isLive) {
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = "#0284c7";
      ctx.beginPath(); ctx.moveTo(barX0, ry + rowH / 2); ctx.lineTo(barX0 + barMaxW, ry + rowH / 2); ctx.stroke();
      ctx.setLineDash([]);
    } else if (r.isSL) {
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = "#dc2626";
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(barX0, ry + rowH / 2); ctx.lineTo(barX0 + barMaxW * 0.85, ry + rowH / 2); ctx.stroke();
      ctx.setLineDash([]);
    } else {
      const bw = Math.max(18, (r.alloc / 50) * barMaxW * 0.88);
      ctx.fillStyle = r.col;
      ctx.fillRect(barX0, ry + 7, Math.min(barMaxW, bw), Math.max(10, rowH - 14));
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      if (bw > 32) ctx.fillText(`${r.alloc}%`, barX0 + 6, ry + rowH * 0.61);
    }

    // Right outcome text
    ctx.font = "600 10.5px 'Inter', sans-serif";
    ctx.fillStyle = "#334155";
    ctx.fillText(r.rightTxt, W - 148, ry + rowH * 0.61);

    hitZones.push({ y0: ry, y1: ry + rowH, tip: r.tip });
  });

  if (!canvas.dataset.bound2d) {
    canvas.dataset.bound2d = "1";
    canvas.addEventListener("pointermove", e => {
      const rc = canvas.getBoundingClientRect();
      const my = e.clientY - rc.top;
      const mx = e.clientX - rc.left;
      const hz = (canvas.__hitZones || []).find(z => my >= z.y0 && my <= z.y1);
      if (tipEl && hz) {
        tipEl.innerHTML = hz.tip;
        tipEl.style.left = Math.min(rc.width - 230, Math.max(10, mx + 12)) + "px";
        tipEl.style.top = Math.min(rc.height - 95, Math.max(8, my - 10)) + "px";
        tipEl.classList.remove("hidden");
      } else if (tipEl) {
        tipEl.classList.add("hidden");
      }
    });
    canvas.addEventListener("pointerleave", () => tipEl?.classList.add("hidden"));
  }
  canvas.__hitZones = hitZones;
}

function renderAnalysisKpis(d) {
  const reg = d.regression || {};
  const grp = d.grouped_stats || {};
  const megaInner = d.mega_model?.mega_model || {};
  const fallbackStm = d.intelligence?.self_trained_model || {};
  const tp = megaInner.target_prices || {};

  document.getElementById("kpiTfLabel").textContent = d.timeframe || CURRENT_TF;
  document.getElementById("kpiEquation").textContent = reg.equation_short || "y = --";
  document.getElementById("kpiSlopeDesc").textContent = `R²=${fmtPrice(reg.r_squared, 3)} • ${reg.trend_label || "--"}`;
  document.getElementById("kpiQ1").textContent = fmtPrice(grp.q1, 2);
  document.getElementById("kpiQ1Interval").textContent = `Nhóm: ${grp.q1_interval || "--"}`;
  document.getElementById("kpiQ2").textContent = fmtPrice(grp.q2, 2);
  document.getElementById("kpiQ2Interval").textContent = `Nhóm: ${grp.q2_interval || "--"}`;
  document.getElementById("kpiQ3").textContent = fmtPrice(grp.q3, 2);
  document.getElementById("kpiQ3Interval").textContent = `Nhóm: ${grp.q3_interval || "--"}`;

  const pUp = megaInner.prob_up_10d_pct ?? fallbackStm.prob_up_10d_pct ?? "--";
  const expR = megaInner.expected_return_10d_pct ?? fallbackStm.expected_return_10d_pct;
  document.getElementById("kpiProb10d").textContent = `${pUp}% Tăng${expR != null ? ` (${expR >= 0 ? "+" : ""}${expR}%)` : ""}`;
  document.getElementById("kpiQuantiles10d").textContent = tp.p50_10d
    ? `P25 / P50 / P75: ${tp.p25_10d} / ${tp.p50_10d} / ${tp.p75_10d}`
    : "--";

  const tlLine = document.getElementById("trendlineStatusLine");
  if (tlLine && d.trendlines) {
    tlLine.textContent = `Auto-Trendline: ${d.trendlines.breakout_status} • Đang dùng 31 chỉ báo & công cụ tìm kiếm nhanh + Vẽ/Xóa đường trực tiếp.`;
  }
}

// ============================================================================
// SEARCHABLE 31-INDICATOR PICKER + MAIN PRO INTERACTIVE CHART + DRAWING TOOLS
// ============================================================================

function renderIndicatorChecklist() {
  const grid = document.getElementById("indChecklistGrid");
  const q = (document.getElementById("chartIndSearch")?.value || "").trim().toLowerCase();
  const cntEl = document.getElementById("activeIndCount");
  if (cntEl) cntEl.textContent = String(ACTIVE_INDICATORS.size);
  if (!grid) return;

  const items = CHART_IND_CATALOG.filter(item => {
    if (IND_GROUP_FILTER !== "all" && item.group !== IND_GROUP_FILTER) return false;
    if (q && !`${item.label} ${item.key}`.toLowerCase().includes(q)) return false;
    return true;
  });

  grid.innerHTML = items.map(item => `
    <label class="ind-chk-item">
      <input type="checkbox" ${ACTIVE_INDICATORS.has(item.key) ? "checked" : ""} onchange="toggleIndicatorItem('${item.key}', this.checked)" />
      <span class="ind-chk-dot" style="background:${item.color};"></span>
      <span>${esc(item.label)}</span>
    </label>
  `).join("");
}

function toggleIndicatorItem(key, checked) {
  if (checked) ACTIVE_INDICATORS.add(key);
  else ACTIVE_INDICATORS.delete(key);
  const cntEl = document.getElementById("activeIndCount");
  if (cntEl) cntEl.textContent = String(ACTIVE_INDICATORS.size);
  renderIndicatorChecklist();
  renderActiveIndicatorChips();
  renderMainChart();
}

function renderActiveIndicatorChips() {
  const bar = document.getElementById("activeIndicatorsBar");
  if (!bar) return;
  const activeItems = CHART_IND_CATALOG.filter(x => ACTIVE_INDICATORS.has(x.key));
  bar.innerHTML = activeItems.map(x => `
    <button type="button" class="active-ind-chip" onclick="toggleIndicatorItem('${x.key}', false)" title="Bấm để tắt ${esc(x.label)}">
      <span class="ind-chk-dot" style="background:${x.color};"></span>
      <span>${esc(x.label)}</span>
      <span style="color:#64748b;">&times;</span>
    </button>
  `).join("");
}

function setDrawMode(mode) {
  DRAW_MODE = mode;
  DRAW_DRAFT = null;
  if (mode !== "select") SELECTED_DRAW_ID = null;
  document.querySelectorAll("#chartDrawToolbar .draw-tool-btn").forEach(b => {
    b.classList.toggle("active", b.dataset.drawmode === mode);
  });
  const delBtn = document.getElementById("btnDeleteSelectedLine");
  if (delBtn) delBtn.classList.toggle("hidden", !SELECTED_DRAW_ID);
  const canvas = document.getElementById("mainChartCanvas");
  if (canvas) {
    canvas.style.cursor = mode === "pan" ? "grab" : (mode === "select" ? "pointer" : "crosshair");
  }
  renderMainChart();
}

function renderMainChart() {
  const canvas = document.getElementById("mainChartCanvas");
  if (!canvas || !ANALYSIS_DATA) return;

  const obs = ANALYSIS_DATA.observations || [];
  if (obs.length === 0) return;

  const sIdx = Math.max(0, Math.min(Math.max(0, obs.length - 10), CHART_ZOOM.startIdx));
  const eIdx = CHART_ZOOM.endIdx >= sIdx ? Math.min(obs.length - 1, CHART_ZOOM.endIdx) : obs.length - 1;
  const vis = obs.slice(sIdx, eIdx + 1);
  const ci = ANALYSIS_DATA.chart_indicators || {};

  // FIXED Future Forecast Cone: reads `forecast_cone_63d` (shows up to 21 sessions cleanly)
  const rawCone = ANALYSIS_DATA.quant_models?.forecast_cone_63d || [];
  const futCone = ACTIVE_INDICATORS.has("future_cone") && rawCone.length > 0 ? rawCone.slice(0, 21) : [];
  const futBars = futCone.length;

  // Update Future Cone summary badge
  const fBadge = document.getElementById("futureConeSummaryBadge");
  if (fBadge) {
    if (rawCone.length > 0) {
      const endPt = rawCone[Math.min(20, rawCone.length - 1)];
      fBadge.textContent = `Hình nón +21P: ${Number(endPt.ensemble).toFixed(1)}K (95%: ${Number(endPt.low_95).toFixed(1)}–${Number(endPt.high_95).toFixed(1)})`;
    } else {
      fBadge.textContent = "Hình nón Tương lai: Sẵn sàng";
    }
  }

  // Determine active panes (Main Price + optional Volume + optional Oscillators)
  const showVol = ACTIVE_INDICATORS.has("volume");
  const oscKeys = ["rsi", "macd", "stoch", "willr", "cci", "adx", "atr", "obv", "mfi", "cmf", "sentiment"]
    .filter(k => ACTIVE_INDICATORS.has(k));
  const showOsc = oscKeys.length > 0;

  const H = 440 + (showVol ? 60 : 0) + (showOsc ? 120 : 0);
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const W = Math.max(380, Math.round(rect.width || 900));
  canvas.style.height = `${H}px`;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr;
    canvas.height = H * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const padL = 16, padR = 82, padT = 22, padB = 26;
  const volH = showVol ? 62 : 0;
  const oscH = showOsc ? 116 : 0;
  const gapPane = 10;
  const priceTop = padT;
  const priceH = Math.max(220, H - padT - padB - (showVol ? volH + gapPane : 0) - (showOsc ? oscH + gapPane : 0));
  const volTop = priceTop + priceH + (showVol ? gapPane : 0);
  const oscTop = volTop + (showVol ? volH : 0) + (showOsc ? gapPane : 0);

  const plotW = W - padL - padR;
  const totalSlots = vis.length + futBars;
  const xOf = idxInTotal => padL + ((idxInTotal + 0.5) / Math.max(1, totalSlots)) * plotW;
  const xToGlobalIdx = mx => Math.round(((mx - padL) / Math.max(1, plotW)) * totalSlots - 0.5) + sIdx;

  // Gather visible Y range across candlesticks, overlays, ladders & future cone
  const prices = [];
  vis.forEach(b => { prices.push(b.h, b.l, b.y_hat); });
  if (ACTIVE_INDICATORS.has("bb") && ci.bb_up) {
    for (let i = sIdx; i <= eIdx; i++) {
      if (ci.bb_up[i] != null) prices.push(ci.bb_up[i], ci.bb_low[i]);
    }
  }
  if (ACTIVE_INDICATORS.has("keltner") && ci.kc_up) {
    for (let i = sIdx; i <= eIdx; i++) {
      if (ci.kc_up[i] != null) prices.push(ci.kc_up[i], ci.kc_low[i]);
    }
  }
  if (ACTIVE_INDICATORS.has("ladders") && ANALYSIS_DATA.trade_ladder) {
    (ANALYSIS_DATA.trade_ladder.buy_ladder || []).forEach(b => prices.push(b.price));
    (ANALYSIS_DATA.trade_ladder.sell_ladder || []).forEach(s => prices.push(s.price));
  }
  if (futBars > 0) {
    futCone.forEach(pt => {
      if (Number.isFinite(pt.high_95)) prices.push(pt.high_95);
      if (Number.isFinite(pt.low_95)) prices.push(pt.low_95);
    });
  }

  const pMin = Math.min(...prices) * 0.988;
  const pMax = Math.max(...prices) * 1.012;
  const pSpan = Math.max(0.25, pMax - pMin);
  const yOf = p => priceTop + (1 - (p - pMin) / pSpan) * priceH;
  const yToPrice = py => pMin + (1 - (py - priceTop) / Math.max(1, priceH)) * pSpan;

  // Store transform metrics for mouse/drawing hit-tests
  canvas.__chartGeom = { padL, padR, plotW, priceTop, priceH, sIdx, eIdx, totalSlots, xOf, yOf, xToGlobalIdx, yToPrice };

  // 1. Price Grid & Right Price Axis
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.font = "600 11px 'JetBrains Mono', monospace";
  ctx.fillStyle = "#64748b";
  for (let g = 0; g <= 5; g++) {
    const py = priceTop + (g / 5) * priceH;
    const pv = pMax - (g / 5) * pSpan;
    ctx.beginPath(); ctx.moveTo(padL, py); ctx.lineTo(W - padR, py); ctx.stroke();
    ctx.fillText(pv.toFixed(1), W - padR + 7, py + 4);
  }

  // Helper to stroke any series[sIdx..eIdx]
  const drawSeriesLine = (arr, color, width = 1.6, dash = []) => {
    if (!Array.isArray(arr)) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    if (dash.length) ctx.setLineDash(dash);
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < vis.length; i++) {
      const val = arr[sIdx + i];
      if (val == null || !Number.isFinite(Number(val))) continue;
      const x = xOf(i), y = yOf(Number(val));
      if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
    }
    if (started) ctx.stroke();
    ctx.restore();
  };

  // 2. Ichimoku Kumo Cloud fill (behind candles)
  if (ACTIVE_INDICATORS.has("ichimoku") && ci.ichi_span_a && ci.ichi_span_b) {
    ctx.save();
    for (let i = 1; i < vis.length; i++) {
      const a0 = ci.ichi_span_a[sIdx + i - 1], b0 = ci.ichi_span_b[sIdx + i - 1];
      const a1 = ci.ichi_span_a[sIdx + i], b1 = ci.ichi_span_b[sIdx + i];
      if (a0 == null || b0 == null || a1 == null || b1 == null) continue;
      ctx.fillStyle = a1 >= b1 ? "rgba(16, 185, 129, 0.14)" : "rgba(239, 68, 68, 0.13)";
      ctx.beginPath();
      ctx.moveTo(xOf(i - 1), yOf(a0));
      ctx.lineTo(xOf(i), yOf(a1));
      ctx.lineTo(xOf(i), yOf(b1));
      ctx.lineTo(xOf(i - 1), yOf(b0));
      ctx.closePath();
      ctx.fill();
    }
    ctx.restore();
    drawSeriesLine(ci.ichi_span_a, "#10b981", 1.1);
    drawSeriesLine(ci.ichi_span_b, "#ef4444", 1.1);
  }

  // 3. Bollinger & Keltner channel fills & bounds
  if (ACTIVE_INDICATORS.has("bb") && ci.bb_up && ci.bb_low) {
    ctx.save();
    ctx.fillStyle = "rgba(99, 102, 241, 0.08)";
    ctx.beginPath();
    vis.forEach((_, i) => {
      const v = ci.bb_up[sIdx + i];
      if (i === 0) ctx.moveTo(xOf(i), yOf(v)); else ctx.lineTo(xOf(i), yOf(v));
    });
    for (let i = vis.length - 1; i >= 0; i--) {
      ctx.lineTo(xOf(i), yOf(ci.bb_low[sIdx + i]));
    }
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    drawSeriesLine(ci.bb_up, "#6366f1", 1.25);
    drawSeriesLine(ci.bb_mid, "#6366f1", 1.0, [4, 3]);
    drawSeriesLine(ci.bb_low, "#6366f1", 1.25);
  }

  if (ACTIVE_INDICATORS.has("keltner") && ci.kc_up && ci.kc_low) {
    drawSeriesLine(ci.kc_up, "#8b5cf6", 1.2, [3, 3]);
    drawSeriesLine(ci.kc_low, "#8b5cf6", 1.2, [3, 3]);
  }

  // 4. Horizontal Quartiles Q1, Q2, Q3 & Mean
  if (ACTIVE_INDICATORS.has("quartiles") && ANALYSIS_DATA.grouped_stats) {
    const grp = ANALYSIS_DATA.grouped_stats;
    [[grp.q1, "#059669", "Q1"], [grp.q2, "#d97706", "Q2"], [grp.q3, "#dc2626", "Q3"]].forEach(([val, col, lbl]) => {
      if (!val) return;
      const y = yOf(val);
      if (y < priceTop || y > priceTop + priceH) return;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = col;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      ctx.fillStyle = col;
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      ctx.fillText(`${lbl} ${Number(val).toFixed(1)}`, padL + 4, y - 3);
      ctx.restore();
    });
  }

  if (ACTIVE_INDICATORS.has("mean_line") && ANALYSIS_DATA.grouped_stats?.exact_mean) {
    const ym = yOf(ANALYSIS_DATA.grouped_stats.exact_mean);
    if (ym >= priceTop && ym <= priceTop + priceH) {
      ctx.save();
      ctx.setLineDash([2, 4]);
      ctx.strokeStyle = "#64748b";
      ctx.beginPath(); ctx.moveTo(padL, ym); ctx.lineTo(W - padR, ym); ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.fillText(`x̄ ${Number(ANALYSIS_DATA.grouped_stats.exact_mean).toFixed(1)}`, padL + 90, ym - 3);
      ctx.restore();
    }
  }

  // 5. Horizontal Support / Resistance
  if (ACTIVE_INDICATORS.has("sr") && ANALYSIS_DATA.support_resistance) {
    (ANALYSIS_DATA.support_resistance.supports || []).slice(0, 3).forEach(lv => {
      const y = yOf(lv.price);
      if (y < priceTop || y > priceTop + priceH) return;
      ctx.strokeStyle = "rgba(5, 150, 105, 0.38)";
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    });
    (ANALYSIS_DATA.support_resistance.resistances || []).slice(0, 3).forEach(lv => {
      const y = yOf(lv.price);
      if (y < priceTop || y > priceTop + priceH) return;
      ctx.strokeStyle = "rgba(220, 38, 38, 0.38)";
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    });
  }

  // 6. Horizontal 1-Decimal Order Ladders on right axis
  if (ACTIVE_INDICATORS.has("ladders") && ANALYSIS_DATA.trade_ladder) {
    const tl = ANALYSIS_DATA.trade_ladder;
    (tl.buy_ladder || []).forEach(b => {
      const y = yOf(b.price);
      if (y < priceTop || y > priceTop + priceH) return;
      ctx.save();
      ctx.setLineDash([2, 3]);
      ctx.strokeStyle = "rgba(5, 150, 105, 0.50)";
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      ctx.fillStyle = "#059669";
      ctx.fillRect(W - padR + 2, y - 8, 74, 16);
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      ctx.fillText(`M${b.level_no} ${Number(b.price).toFixed(1)}`, W - padR + 5, y + 4);
      ctx.restore();
    });
    (tl.sell_ladder || []).forEach(s => {
      const y = yOf(s.price);
      if (y < priceTop || y > priceTop + priceH) return;
      ctx.save();
      ctx.setLineDash([2, 3]);
      ctx.strokeStyle = "rgba(217, 119, 6, 0.50)";
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      ctx.fillStyle = "#d97706";
      ctx.fillRect(W - padR + 2, y - 8, 74, 16);
      ctx.fillStyle = "#ffffff";
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      ctx.fillText(`B${s.level_no} ${Number(s.price).toFixed(1)}`, W - padR + 5, y + 4);
      ctx.restore();
    });
  }

  // 7. Candlesticks or Line
  const bw = Math.max(2.5, Math.min(13, (plotW / Math.max(1, totalSlots)) * 0.66));
  if (CURRENT_CTYPE === "candle") {
    vis.forEach((b, idx) => {
      const x = xOf(idx);
      const isUp = b.c >= b.o;
      const col = isUp ? "#059669" : "#dc2626";
      ctx.strokeStyle = col;
      ctx.fillStyle = col;
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(x, yOf(b.h)); ctx.lineTo(x, yOf(b.l)); ctx.stroke();
      const yt = yOf(Math.max(b.o, b.c));
      const yb = yOf(Math.min(b.o, b.c));
      ctx.fillRect(x - bw / 2, yt, bw, Math.max(1.5, yb - yt));
    });
  } else {
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 2;
    ctx.beginPath();
    vis.forEach((b, idx) => {
      const x = xOf(idx), y = yOf(b.c);
      if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  // 8. MA / EMA / PSAR Overlays
  if (ACTIVE_INDICATORS.has("ema10")) drawSeriesLine(ci.ema10, "#f97316", 1.4);
  if (ACTIVE_INDICATORS.has("ema20")) drawSeriesLine(ci.ema20, "#0ea5e9", 1.6);
  if (ACTIVE_INDICATORS.has("sma20")) drawSeriesLine(ci.sma20, "#14b8a6", 1.4);
  if (ACTIVE_INDICATORS.has("sma50")) drawSeriesLine(ci.sma50, "#a855f7", 1.7);
  if (ACTIVE_INDICATORS.has("sma200")) drawSeriesLine(ci.sma200, "#dc2626", 1.8);

  if (ACTIVE_INDICATORS.has("psar") && ci.psar) {
    vis.forEach((b, i) => {
      const pv = ci.psar[sIdx + i];
      if (pv == null) return;
      ctx.fillStyle = pv <= b.c ? "#059669" : "#dc2626";
      ctx.beginPath(); ctx.arc(xOf(i), yOf(pv), 2.3, 0, Math.PI * 2); ctx.fill();
    });
  }

  // 9. OLS Linear Regression & ±1 Sigma Channel
  if (ACTIVE_INDICATORS.has("ols") && vis.length > 1) {
    ctx.strokeStyle = "#0284c7";
    ctx.lineWidth = 2;
    ctx.beginPath();
    vis.forEach((b, idx) => {
      const x = xOf(idx), y = yOf(b.y_hat);
      if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
  }

  if (ACTIVE_INDICATORS.has("sigma1") && ANALYSIS_DATA.regression?.residual_std && vis.length > 1) {
    const rStd = Number(ANALYSIS_DATA.regression.residual_std);
    ctx.save();
    ctx.setLineDash([4, 4]);
    ctx.strokeStyle = "#38bdf8";
    ctx.beginPath();
    vis.forEach((b, idx) => idx === 0 ? ctx.moveTo(xOf(idx), yOf(b.y_hat + rStd)) : ctx.lineTo(xOf(idx), yOf(b.y_hat + rStd)));
    ctx.stroke();
    ctx.beginPath();
    vis.forEach((b, idx) => idx === 0 ? ctx.moveTo(xOf(idx), yOf(b.y_hat - rStd)) : ctx.lineTo(xOf(idx), yOf(b.y_hat - rStd)));
    ctx.stroke();
    ctx.restore();
  }

  // 10. 6-Timeframe Comparison OLS Lines
  if (ACTIVE_INDICATORS.has("mtf6") && ANALYSIS_DATA.multi_timeframe) {
    const cols = ["#ec4899", "#f59e0b", "#10b981", "#06b6d4", "#6366f1", "#475569"];
    Object.values(ANALYSIS_DATA.multi_timeframe).forEach((mt, mi) => {
      const pts = mt.line_overlay || [];
      if (pts.length < 2) return;
      ctx.save();
      ctx.strokeStyle = cols[mi % cols.length];
      ctx.lineWidth = 1.25;
      ctx.setLineDash([5, 3]);
      ctx.beginPath();
      let started = false;
      pts.forEach(p => {
        if (p.x >= sIdx && p.x <= eIdx) {
          const xx = xOf(p.x - sIdx), yy = yOf(p.y_hat);
          if (!started) { ctx.moveTo(xx, yy); started = true; } else ctx.lineTo(xx, yy);
        }
      });
      if (started) ctx.stroke();
      ctx.restore();
    });
  }

  // 11. Auto-Trendlines
  if (ACTIVE_INDICATORS.has("trendlines") && ANALYSIS_DATA.trendlines) {
    const drawTL = (tlObj, col) => {
      if (!tlObj || !tlObj.points || tlObj.points.length < 2) return;
      const p0 = tlObj.points[0], p1 = tlObj.points[1];
      ctx.save();
      ctx.strokeStyle = col;
      ctx.lineWidth = 2.1;
      ctx.beginPath();
      ctx.moveTo(xOf(p0.x - sIdx), yOf(p0.y));
      ctx.lineTo(xOf(p1.x - sIdx), yOf(p1.y));
      ctx.stroke();
      ctx.restore();
    };
    drawTL(ANALYSIS_DATA.trendlines.resistance_short, "#7c3aed");
    drawTL(ANALYSIS_DATA.trendlines.support_short, "#0d9488");
  }

  // 12. Convergent BUY / SELL Signal Markers
  if (ACTIVE_INDICATORS.has("signals") && Array.isArray(ci.signal_markers)) {
    ci.signal_markers.forEach(mk => {
      if (mk.x < sIdx || mk.x > eIdx) return;
      const iVis = mk.x - sIdx;
      const x = xOf(iVis);
      const isBuy = mk.side === "BUY";
      const y = isBuy ? Math.min(priceTop + priceH - 6, yOf(mk.price) + 12) : Math.max(priceTop + 10, yOf(mk.price) - 12);
      ctx.fillStyle = isBuy ? "#059669" : "#dc2626";
      ctx.beginPath();
      if (isBuy) {
        ctx.moveTo(x, y - 7); ctx.lineTo(x - 5, y + 3); ctx.lineTo(x + 5, y + 3);
      } else {
        ctx.moveTo(x, y + 7); ctx.lineTo(x - 5, y - 3); ctx.lineTo(x + 5, y - 3);
      }
      ctx.closePath();
      ctx.fill();
    });
  }

  // 13. FIXED FUTURE FORECAST CONE (reads `quant_models.forecast_cone_63d`)
  if (futBars > 0) {
    const baseIdx = vis.length - 1;
    const lastC = vis[vis.length - 1].c;
    ctx.save();
    // Vertical separator "Hôm nay -> Tương lai"
    ctx.strokeStyle = "rgba(2, 132, 199, 0.35)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(xOf(baseIdx), priceTop); ctx.lineTo(xOf(baseIdx), priceTop + priceH); ctx.stroke();
    ctx.setLineDash([]);

    // 95% outer band
    ctx.fillStyle = "rgba(2, 132, 199, 0.11)";
    ctx.beginPath();
    ctx.moveTo(xOf(baseIdx), yOf(lastC));
    for (let f = 0; f < futBars; f++) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].high_95));
    for (let f = futBars - 1; f >= 0; f--) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].low_95));
    ctx.closePath();
    ctx.fill();

    // 68% inner band
    ctx.fillStyle = "rgba(2, 132, 199, 0.22)";
    ctx.beginPath();
    ctx.moveTo(xOf(baseIdx), yOf(lastC));
    for (let f = 0; f < futBars; f++) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].high_68));
    for (let f = futBars - 1; f >= 0; f--) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].low_68));
    ctx.closePath();
    ctx.fill();

    // Ensemble central forecast dashed trajectory
    ctx.setLineDash([5, 3]);
    ctx.strokeStyle = "#0284c7";
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    ctx.moveTo(xOf(baseIdx), yOf(lastC));
    for (let f = 0; f < futBars; f++) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].ensemble));
    ctx.stroke();

    // Optional LSTM subtle path
    ctx.strokeStyle = "#7c3aed";
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(xOf(baseIdx), yOf(lastC));
    for (let f = 0; f < futBars; f++) ctx.lineTo(xOf(vis.length + f), yOf(futCone[f].lstm || futCone[f].ensemble));
    ctx.stroke();
    ctx.setLineDash([]);

    // End target badge
    const endPt = futCone[futBars - 1];
    const endY = Math.max(priceTop + 10, Math.min(priceTop + priceH - 10, yOf(endPt.ensemble)));
    ctx.fillStyle = "#0284c7";
    ctx.fillRect(W - padR + 2, endY - 9, 76, 18);
    ctx.fillStyle = "#ffffff";
    ctx.font = "700 10px 'JetBrains Mono', monospace";
    ctx.fillText(`+${futBars}P ${Number(endPt.ensemble).toFixed(1)}`, W - padR + 5, endY + 3);
    ctx.restore();
  }

  // 14. User-Drawn Lines, Horizontal Levels & Boxes (+ live draft)
  const drawings = loadDrawingsForSymbol(CURRENT_SYMBOL);
  const renderOneDrawing = (drw, isDraft = false) => {
    const isSel = drw.id && drw.id === SELECTED_DRAW_ID;
    ctx.save();
    ctx.strokeStyle = isSel ? "#e11d48" : (drw.color || "#0f172a");
    ctx.lineWidth = isSel ? 2.8 : 2.0;
    if (isDraft) ctx.setLineDash([4, 3]);
    if (drw.kind === "hline") {
      const y = yOf(drw.p1);
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
      ctx.fillStyle = isSel ? "#e11d48" : "#0f172a";
      ctx.fillRect(W - padR + 2, y - 8, 72, 16);
      ctx.fillStyle = "#fff";
      ctx.font = "700 10px 'JetBrains Mono', monospace";
      ctx.fillText(`~${Number(drw.p1).toFixed(1)}`, W - padR + 5, y + 3);
    } else if (drw.kind === "trendline") {
      const x1 = xOf(drw.x1 - sIdx), y1 = yOf(drw.p1);
      const x2 = xOf(drw.x2 - sIdx), y2 = yOf(drw.p2);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      [ [x1, y1], [x2, y2] ].forEach(([hx, hy]) => {
        ctx.fillStyle = isSel ? "#e11d48" : "#0284c7";
        ctx.beginPath(); ctx.arc(hx, hy, isSel ? 5 : 3.5, 0, Math.PI * 2); ctx.fill();
      });
    } else if (drw.kind === "box") {
      const x1 = xOf(drw.x1 - sIdx), y1 = yOf(drw.p1);
      const x2 = xOf(drw.x2 - sIdx), y2 = yOf(drw.p2);
      const bx = Math.min(x1, x2), by = Math.min(y1, y2);
      const bww = Math.abs(x2 - x1), bhh = Math.abs(y2 - y1);
      ctx.fillStyle = isSel ? "rgba(225, 29, 72, 0.14)" : "rgba(2, 132, 199, 0.12)";
      ctx.fillRect(bx, by, bww, bhh);
      ctx.strokeRect(bx, by, bww, bhh);
    }
    ctx.restore();
  };
  drawings.forEach(d => renderOneDrawing(d, false));
  if (DRAW_DRAFT) renderOneDrawing(DRAW_DRAFT, true);

  // 15. Volume Sub-Pane
  if (showVol) {
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath(); ctx.moveTo(padL, volTop); ctx.lineTo(W - padR, volTop); ctx.stroke();
    const maxV = Math.max(1, ...vis.map(b => Number(b.v || 0)));
    vis.forEach((b, i) => {
      const x = xOf(i);
      const hV = (Number(b.v || 0) / maxV) * (volH - 12);
      ctx.fillStyle = b.c >= b.o ? "rgba(5, 150, 105, 0.45)" : "rgba(220, 38, 38, 0.45)";
      ctx.fillRect(x - bw / 2, volTop + volH - hV, bw, hV);
    });
    if (ci.vol_ma20) {
      ctx.strokeStyle = "#0284c7";
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      vis.forEach((_, i) => {
        const vv = Number(ci.vol_ma20[sIdx + i] || 0);
        const yv = volTop + volH - (vv / maxV) * (volH - 12);
        if (i === 0) ctx.moveTo(xOf(i), yv); else ctx.lineTo(xOf(i), yv);
      });
      ctx.stroke();
    }
    ctx.font = "700 10px 'Inter', sans-serif";
    ctx.fillStyle = "#64748b";
    ctx.fillText("Khối lượng", padL + 4, volTop + 12);
  }

  // 16. Oscillator & Flow Sub-Pane
  if (showOsc) {
    ctx.strokeStyle = "#cbd5e1";
    ctx.beginPath(); ctx.moveTo(padL, oscTop); ctx.lineTo(W - padR, oscTop); ctx.stroke();
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(padL, oscTop + 1, plotW, oscH - 2);

    const plotNormLine = (arr, col, labelStr, vMinOpt = null, vMaxOpt = null) => {
      if (!Array.isArray(arr)) return;
      const slice = [];
      for (let i = sIdx; i <= eIdx; i++) if (arr[i] != null) slice.push(Number(arr[i]));
      if (!slice.length) return;
      const lo = vMinOpt != null ? vMinOpt : Math.min(...slice);
      const hi = vMaxOpt != null ? vMaxOpt : Math.max(...slice);
      const sp = Math.max(1e-5, hi - lo);
      const yOsc = v => oscTop + 14 + (1 - (v - lo) / sp) * (oscH - 22);
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.6;
      ctx.beginPath();
      let st = false;
      for (let i = 0; i < vis.length; i++) {
        const val = arr[sIdx + i];
        if (val == null) continue;
        const x = xOf(i), y = yOsc(Number(val));
        if (!st) { ctx.moveTo(x, y); st = true; } else ctx.lineTo(x, y);
      }
      if (st) ctx.stroke();
      return `${labelStr}: ${Number(arr[eIdx] ?? 0).toFixed(1)}`;
    };

    const legends = [];
    // Bounded 0..100 reference lines when any bounded oscillator active
    if (oscKeys.some(k => ["rsi", "stoch", "mfi", "sentiment"].includes(k))) {
      [70, 30].forEach(lvl => {
        const yl = oscTop + 14 + (1 - lvl / 100) * (oscH - 22);
        ctx.save();
        ctx.setLineDash([3, 3]);
        ctx.strokeStyle = "#cbd5e1";
        ctx.beginPath(); ctx.moveTo(padL, yl); ctx.lineTo(W - padR, yl); ctx.stroke();
        ctx.fillStyle = "#94a3b8";
        ctx.font = "600 9px 'JetBrains Mono', monospace";
        ctx.fillText(String(lvl), W - padR + 6, yl + 3);
        ctx.restore();
      });
    }

    if (oscKeys.includes("rsi")) legends.push([plotNormLine(ci.rsi14, "#7c3aed", "RSI", 0, 100), "#7c3aed"]);
    if (oscKeys.includes("macd")) {
      if (ci.macd_hist) {
        const maxH = Math.max(0.05, ...ci.macd_hist.slice(sIdx, eIdx + 1).map(v => Math.abs(v || 0)));
        const y0 = oscTop + 14 + 0.5 * (oscH - 22);
        vis.forEach((_, i) => {
          const hv = Number(ci.macd_hist[sIdx + i] || 0);
          const barH = (hv / maxH) * ((oscH - 24) * 0.45);
          ctx.fillStyle = hv >= 0 ? "rgba(5, 150, 105, 0.4)" : "rgba(220, 38, 38, 0.4)";
          ctx.fillRect(xOf(i) - bw / 2, barH >= 0 ? y0 - barH : y0, bw, Math.abs(barH));
        });
      }
      legends.push([plotNormLine(ci.macd_line, "#0284c7", "MACD"), "#0284c7"]);
      plotNormLine(ci.macd_sig, "#f97316", "Sig");
    }
    if (oscKeys.includes("stoch")) {
      legends.push([plotNormLine(ci.stoch_k, "#0d9488", "%K", 0, 100), "#0d9488"]);
      plotNormLine(ci.stoch_d, "#f59e0b", "%D", 0, 100);
    }
    if (oscKeys.includes("willr")) legends.push([plotNormLine(ci.willr, "#ea580c", "%R", -100, 0), "#ea580c"]);
    if (oscKeys.includes("cci")) legends.push([plotNormLine(ci.cci, "#2563eb", "CCI"), "#2563eb"]);
    if (oscKeys.includes("adx")) {
      legends.push([plotNormLine(ci.adx14, "#db2777", "ADX", 0, 65), "#db2777"]);
      plotNormLine(ci.plus_di, "#059669", "+DI", 0, 65);
      plotNormLine(ci.minus_di, "#dc2626", "-DI", 0, 65);
    }
    if (oscKeys.includes("atr")) legends.push([plotNormLine(ci.atr14, "#65a30d", "ATR"), "#65a30d"]);
    if (oscKeys.includes("obv")) legends.push([plotNormLine(ci.obv, "#059669", "OBV"), "#059669"]);
    if (oscKeys.includes("mfi")) legends.push([plotNormLine(ci.mfi14, "#ca8a04", "MFI", 0, 100), "#ca8a04"]);
    if (oscKeys.includes("cmf")) legends.push([plotNormLine(ci.cmf20, "#0891b2", "CMF", -0.4, 0.4), "#0891b2"]);
    if (oscKeys.includes("sentiment")) {
      legends.push([plotNormLine(ci.fear_greed, "#9333ea", "F&G", 0, 100), "#9333ea"]);
      plotNormLine(ci.psy12, "#0284c7", "PSY", 0, 100);
    }

    // Draw top-left oscillator legend
    let lx = padL + 6;
    ctx.font = "700 10px 'JetBrains Mono', monospace";
    legends.slice(0, 5).forEach(([txt, col]) => {
      if (!txt) return;
      ctx.fillStyle = col;
      ctx.fillText(txt, lx, oscTop + 12);
      lx += ctx.measureText(txt).width + 12;
    });
  }

  // 17. X-axis date ticks & Zoom status
  ctx.fillStyle = "#64748b";
  ctx.font = "500 10px 'Inter', sans-serif";
  const step = Math.max(1, Math.floor(vis.length / 7));
  for (let i = 0; i < vis.length; i += step) {
    ctx.fillText((vis[i].date || "").slice(5), xOf(i) - 14, H - 8);
  }
  const pct = Math.round(((eIdx - sIdx + 1) / Math.max(1, obs.length)) * 100);
  const zLbl = document.getElementById("zoomStatusLabel");
  if (zLbl) zLbl.textContent = `${pct}% (${vis.length} nến)`;
}

function _distToSegment(px, py, x1, y1, x2, y2) {
  const dx = x2 - x1, dy = y2 - y1;
  const l2 = dx * dx + dy * dy;
  if (l2 === 0) return Math.hypot(px - x1, py - y1);
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / l2));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function setupMainChartEvents() {
  const canvas = document.getElementById("mainChartCanvas");
  const tip = document.getElementById("chartTooltip");
  if (!canvas) return;
  let dragging = false, startClientX = 0;

  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    if (!ANALYSIS_DATA) return;
    const obs = ANALYSIS_DATA.observations || [];
    if (obs.length < 15) return;
    const s = CHART_ZOOM.startIdx;
    const end = CHART_ZOOM.endIdx >= s ? CHART_ZOOM.endIdx : obs.length - 1;
    const span = end - s + 1;
    const delta = e.deltaY > 0 ? Math.ceil(span * 0.14) : -Math.ceil(span * 0.14);
    const nextSpan = Math.max(15, Math.min(obs.length, span + delta));
    CHART_ZOOM.endIdx = end;
    CHART_ZOOM.startIdx = Math.max(0, end - nextSpan + 1);
    renderMainChart();
  }, { passive: false });

  canvas.addEventListener("pointerdown", e => {
    if (!ANALYSIS_DATA || !canvas.__chartGeom) return;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const g = canvas.__chartGeom;

    if (DRAW_MODE === "hline") {
      if (my >= g.priceTop && my <= g.priceTop + g.priceH) {
        const price = Number(g.yToPrice(my).toFixed(2));
        const list = loadDrawingsForSymbol(CURRENT_SYMBOL);
        list.push({ id: `d_${Date.now()}`, kind: "hline", p1: price, color: "#0284c7" });
        saveDrawingsForSymbol(CURRENT_SYMBOL, list);
        renderMainChart();
        showToast(`Đã đặt đường giá ngang tại ${price.toFixed(1)}K`);
      }
      return;
    }

    if (DRAW_MODE === "trendline" || DRAW_MODE === "box") {
      dragging = true;
      const gx = g.xToGlobalIdx(mx);
      const pr = Number(g.yToPrice(my).toFixed(2));
      DRAW_DRAFT = { id: "draft", kind: DRAW_MODE, x1: gx, p1: pr, x2: gx, p2: pr, color: "#0284c7" };
      canvas.setPointerCapture?.(e.pointerId);
      return;
    }

    if (DRAW_MODE === "select") {
      const list = loadDrawingsForSymbol(CURRENT_SYMBOL);
      let foundId = null;
      for (let i = list.length - 1; i >= 0; i--) {
        const d = list[i];
        if (d.kind === "hline") {
          if (Math.abs(my - g.yOf(d.p1)) <= 9) { foundId = d.id; break; }
        } else if (d.kind === "trendline") {
          const dist = _distToSegment(mx, my, g.xOf(d.x1 - g.sIdx), g.yOf(d.p1), g.xOf(d.x2 - g.sIdx), g.yOf(d.p2));
          if (dist <= 9) { foundId = d.id; break; }
        } else if (d.kind === "box") {
          const x1 = g.xOf(d.x1 - g.sIdx), y1 = g.yOf(d.p1), x2 = g.xOf(d.x2 - g.sIdx), y2 = g.yOf(d.p2);
          if (mx >= Math.min(x1, x2) - 5 && mx <= Math.max(x1, x2) + 5 && my >= Math.min(y1, y2) - 5 && my <= Math.max(y1, y2) + 5) {
            foundId = d.id; break;
          }
        }
      }
      SELECTED_DRAW_ID = foundId;
      saveDrawingsForSymbol(CURRENT_SYMBOL, list);
      renderMainChart();
      return;
    }

    dragging = true;
    startClientX = e.clientX;
  });

  window.addEventListener("pointerup", () => {
    if (!dragging) return;
    dragging = false;
    if (DRAW_DRAFT && (DRAW_MODE === "trendline" || DRAW_MODE === "box")) {
      const list = loadDrawingsForSymbol(CURRENT_SYMBOL);
      if (Math.abs(DRAW_DRAFT.x2 - DRAW_DRAFT.x1) >= 1 || Math.abs(DRAW_DRAFT.p2 - DRAW_DRAFT.p1) > 0.05) {
        list.push({ ...DRAW_DRAFT, id: `d_${Date.now()}` });
        saveDrawingsForSymbol(CURRENT_SYMBOL, list);
      }
      DRAW_DRAFT = null;
      renderMainChart();
    }
  });

  canvas.addEventListener("pointermove", e => {
    if (!ANALYSIS_DATA) return;
    const obs = ANALYSIS_DATA.observations || [];
    if (obs.length === 0) return;
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const g = canvas.__chartGeom;

    if (dragging && DRAW_DRAFT && g) {
      DRAW_DRAFT.x2 = g.xToGlobalIdx(mx);
      DRAW_DRAFT.p2 = Number(g.yToPrice(my).toFixed(2));
      renderMainChart();
      return;
    }

    if (dragging && DRAW_MODE === "pan") {
      const dx = e.clientX - startClientX;
      if (Math.abs(dx) > 14) {
        const shift = dx > 0 ? -3 : 3;
        const s = CHART_ZOOM.startIdx, end = CHART_ZOOM.endIdx >= s ? CHART_ZOOM.endIdx : obs.length - 1;
        const span = end - s;
        const ns = Math.max(0, Math.min(obs.length - 1 - span, s + shift));
        CHART_ZOOM.startIdx = ns;
        CHART_ZOOM.endIdx = ns + span;
        startClientX = e.clientX;
        renderMainChart();
      }
      return;
    }

    if (!tip || !g) return;
    const idxVis = Math.floor(((mx - g.padL) / Math.max(1, g.plotW)) * g.totalSlots);
    const vis = obs.slice(g.sIdx, g.eIdx + 1);
    const ci = ANALYSIS_DATA.chart_indicators || {};
    if (idxVis >= 0 && idxVis < vis.length) {
      const b = vis[idxVis];
      const gi = g.sIdx + idxVis;
      const extraLines = [];
      if (ACTIVE_INDICATORS.has("ema20") && ci.ema20?.[gi] != null) extraLines.push(`EMA20: ${Number(ci.ema20[gi]).toFixed(2)}`);
      if (ACTIVE_INDICATORS.has("rsi") && ci.rsi14?.[gi] != null) extraLines.push(`RSI: ${Number(ci.rsi14[gi]).toFixed(1)}`);
      if (ACTIVE_INDICATORS.has("macd") && ci.macd_line?.[gi] != null) extraLines.push(`MACD: ${Number(ci.macd_line[gi]).toFixed(2)}`);
      tip.innerHTML = `<strong>${esc(b.date)}</strong> • KL ${fmtVol(b.v)}<br>M: ${b.o} | C: ${b.h} | T: ${b.l} | <b>Đ: ${b.c}</b><br>OLS ŷ: ${Number(b.y_hat).toFixed(2)}${extraLines.length ? "<br>" + extraLines.join(" • ") : ""}`;
      tip.style.left = Math.min(rect.width - 215, Math.max(10, mx + 12)) + "px";
      tip.style.top = "14px";
      tip.classList.remove("hidden");
    } else {
      const fIdx = idxVis - vis.length;
      const cone = ANALYSIS_DATA.quant_models?.forecast_cone_63d || [];
      if (ACTIVE_INDICATORS.has("future_cone") && fIdx >= 0 && fIdx < Math.min(21, cone.length)) {
        const pt = cone[fIdx];
        tip.innerHTML = `<strong>Dự báo Phiên +${pt.step}</strong><br>Ensemble: <b>${Number(pt.ensemble).toFixed(2)}K</b><br>Dải 68%: ${Number(pt.low_68).toFixed(1)}–${Number(pt.high_68).toFixed(1)}K<br>Dải 95%: ${Number(pt.low_95).toFixed(1)}–${Number(pt.high_95).toFixed(1)}K`;
        tip.style.left = Math.min(rect.width - 215, Math.max(10, mx - 190)) + "px";
        tip.style.top = "14px";
        tip.classList.remove("hidden");
      } else {
        tip.classList.add("hidden");
      }
    }
  });

  canvas.addEventListener("pointerleave", () => tip?.classList.add("hidden"));
}

// ============================================================================
// 3D 6-STAGE VERIFICATION FUNNEL + 3D 6x6 SYNERGY + MEGA MODEL PLAYBOOK
// ============================================================================

function render3DFunnelAndSynergy(d) {
  const mega = d.mega_model || {};
  const stagesAudit = mega.stages_audit || [];
  const funnel = d.indicator_funnel?.funnel || {};

  const totTrialsBadge = document.getElementById("funnelTotalTrialsBadge");
  if (totTrialsBadge) {
    const tt = Number(mega.total_trials || 0);
    const hCnt = (mega.horizons_trained || []).length || 8;
    totTrialsBadge.textContent = tt > 0 ? `${tt.toLocaleString("en-US")} phép thử (${hCnt} khung 1D–1Y)` : "--";
  }

  if (window.VN100Quant3D) {
    window.VN100Quant3D.render3DFunnel6Stages(
      document.getElementById("canvas3dFunnel"),
      funnel,
      mega,
      document.getElementById("tip3dFunnel")
    );
    window.VN100Quant3D.render3DInterStageSynergy(
      document.getElementById("canvas3dSynergy"),
      mega,
      document.getElementById("tip3dSynergy")
    );
  }

  // Stage quick badges under 3D Funnel
  const pillsWrap = document.getElementById("pillarsBreakdownRow");
  if (pillsWrap) {
    pillsWrap.innerHTML = stagesAudit.map(s => {
      const cls = s.passed ? "ok" : (s.current_signal <= -0.15 ? "bad" : "sky");
      const mCnt = Number(s.trials_count || 0) >= 1e6 ? `${(s.trials_count / 1e6).toFixed(2)}M` : `${(s.trials_count / 1e3).toFixed(0)}K`;
      return `<span class="badge-pill ${cls}">${esc(s.short_name)}: <b>TB ${s.avg_oos_winrate_pct || s.oos_winrate_pct}%</b> (${mCnt} thử · Trội ${esc(s.best_horizon)})</span>`;
    }).join("");
  }

  // Inter-stage synergy law badges under 3D Synergy Matrix
  const lawsStrip = document.getElementById("interStageLawsStrip");
  if (lawsStrip) {
    const laws = (mega.rulebook?.inter_stage_laws || []).slice(0, 4);
    lawsStrip.innerHTML = laws.map(l =>
      `<span class="badge-pill ${l.active_now ? "ok" : "sky"}" title="${esc(l.description)}">${l.active_now ? "● " : ""}${esc(l.pair)}: <b>Win ${l.joint_winrate_pct}%</b> (${l.lift_pct >= 0 ? "+" : ""}${l.lift_pct}%)</span>`
    ).join("");
  }

  // Mega Model Summary + Rulebook
  const megaInner = mega.mega_model || {};
  const rb = mega.rulebook || {};
  const metaEl = document.getElementById("selfTrainMetaSub");
  if (metaEl && mega.ok) {
    metaEl.textContent = `Train trên ${Number(mega.total_history_bars || 0).toLocaleString("en-US")} phiên (${mega.history_start} → ${mega.history_end}) • ${Number(mega.total_trials || 0).toLocaleString("en-US")} phép thử trên ${(mega.horizons_trained || []).length || 8} khung (1D→1Y) • Thời gian tính ${mega.compute_seconds}s`;
  }

  const execBox = document.getElementById("megaExecSummaryBox");
  if (execBox) execBox.textContent = rb.executive_summary || "Đang tổng hợp sổ tay quy tắc từ toàn bộ lịch sử niêm yết...";

  const sumBox = document.getElementById("selfTrainSummaryBox");
  if (sumBox && megaInner.available) {
    const tp = megaInner.target_prices || {};
    const oos = megaInner.oos_summary || {};
    sumBox.innerHTML = `
      <div class="fund-grid" style="margin-bottom:8px;">
        <div class="fund-cell"><div class="lbl">TB OOS 8 Khung (1D–1Y)</div><div class="val c-up">${megaInner.all_horizons_avg_oos_winrate_pct || oos.winrate_pct || "--"}% (PF ${megaInner.all_horizons_avg_pf || oos.profit_factor || "--"})</div></div>
        <div class="fund-cell"><div class="lbl">Mega XS Tăng +10D</div><div class="val" style="color:#0284c7;">${megaInner.prob_up_10d_pct}%</div></div>
        <div class="fund-cell"><div class="lbl">Kỳ vọng +10D</div><div class="val ${megaInner.expected_return_10d_pct >= 0 ? "c-up" : "c-down"}">${megaInner.expected_return_10d_pct >= 0 ? "+" : ""}${megaInner.expected_return_10d_pct}% (${tp["10d"]}K)</div></div>
        <div class="fund-cell"><div class="lbl">Khoảng P25–P75</div><div class="val">${tp.p25_10d || "--"} – ${tp.p75_10d || "--"}K</div></div>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:5px;">
        ${(megaInner.feature_importances || []).slice(0, 6).map(fw =>
          `<span class="badge-pill">${esc(fw.feature)}: <b>${fw.importance_pct}%</b> (${fw.ridge_sign})</span>`
        ).join("")}
      </div>
    `;
  }

  const archBox = document.getElementById("megaArchTableBox");
  if (archBox && Array.isArray(megaInner.architecture_leaderboard)) {
    const byH = megaInner.by_horizon || {};
    const hOrder = ["1D", "3D", "1W", "2W", "1M", "3M", "6M", "1Y"].filter(hk => byH[hk]);
    const multiHorizonHtml = hOrder.length ? `
      <div class="table-wrap" style="margin-bottom:10px;">
        <table class="data-table">
          <thead><tr><th>Khung Train</th><th>XS Tăng</th><th>Mục tiêu (P25–P75)</th><th>OOS Win (Ens)</th><th>GBDT / Ridge / Log</th><th>PF OOS</th></tr></thead>
          <tbody>
            ${hOrder.map(hk => {
              const hv = byH[hk];
              const up = hv.expected_return_pct >= 0;
              return `
                <tr>
                  <td><strong>${esc(hk)}</strong> <span style="font-size:0.7rem;color:#64748b;">(${hv.bars}P)</span></td>
                  <td class="mono">${hv.prob_up_pct}%</td>
                  <td class="mono ${up ? "c-up" : "c-down"}"><b>${hv.target_price}K</b> (${up ? "+" : ""}${hv.expected_return_pct}%) <span style="font-size:0.7rem;color:#64748b;">[${hv.p25_price}–${hv.p75_price}]</span></td>
                  <td class="mono c-up"><b>${hv.oos_winrate_pct}%</b></td>
                  <td class="mono" style="font-size:0.74rem;">${hv.gbdt_winrate_pct}% / ${hv.ridge_winrate_pct}% / ${hv.logistic_winrate_pct}%</td>
                  <td class="mono">${hv.oos_profit_factor}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
    ` : "";

    archBox.innerHTML = multiHorizonHtml + `
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Kiến trúc (Mốc 2W/10D)</th><th>Đúng hướng %</th><th>OOS Win %</th><th>PF</th><th>Sharpe</th></tr></thead>
          <tbody>
            ${megaInner.architecture_leaderboard.map(a => `
              <tr>
                <td><strong>${esc(a.name)}</strong></td>
                <td class="mono">${a.dir_acc_pct}%</td>
                <td class="mono c-up"><b>${a.winrate_pct}%</b></td>
                <td class="mono">${a.profit_factor}</td>
                <td class="mono">${a.sharpe}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // 10-indicator Correlation Matrix
  const disc = d.intelligence?.correlation_discovery || {};
  const corrBox = document.getElementById("correlationMatrixBox");
  if (corrBox && disc.available && disc.matrix && disc.labels) {
    const lbls = disc.labels.map(l => l.split(" ")[0].slice(0, 6));
    corrBox.innerHTML = `
      <table class="corr-grid">
        <thead><tr><th></th>${lbls.map(l => `<th>${esc(l)}</th>`).join("")}</tr></thead>
        <tbody>
          ${disc.matrix.map((row, i) => `
            <tr>
              <th>${esc(lbls[i])}</th>
              ${row.map(v => {
                const alpha = Math.min(0.42, Math.abs(v) * 0.42);
                const bg = v >= 0 ? `rgba(2, 132, 199, ${alpha})` : `rgba(220, 38, 38, ${alpha})`;
                return `<td style="background:${bg}; font-family:'JetBrains Mono',monospace;">${v.toFixed(1)}</td>`;
              }).join("")}
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;
  }

  // Distilled BUY & SELL rules + Checklist
  const buyRulesBox = document.getElementById("megaBuyRulesBox");
  if (buyRulesBox) {
    buyRulesBox.innerHTML = (rb.buy_rules || []).slice(0, 5).map(r => `
      <div class="rule-card ${r.active_now ? "active-buy" : ""}">
        <div>
          ${r.active_now ? `<span class="badge-pill ok" style="margin-right:4px;">ĐANG KHỚP</span>` : ""}
          <span class="badge-pill sky">Tầng ${r.stage} · ${esc(r.horizon)}</span>
          <strong>${esc(r.rule)}</strong>
        </div>
        <div class="mono" style="white-space:nowrap; text-align:right;">
          <div><b class="c-up">Win ${r.winrate_pct}%</b> • PF ${r.profit_factor}</div>
          <div style="font-size:0.7rem; color:#64748b;">${r.avg_return_pct >= 0 ? "+" : ""}${r.avg_return_pct}% (${r.samples} mẫu)</div>
        </div>
      </div>
    `).join("") || `<div style="color:#64748b;">Chưa có quy tắc MUA nổi bật.</div>`;
  }

  const sellRulesBox = document.getElementById("megaSellRulesBox");
  if (sellRulesBox) {
    sellRulesBox.innerHTML = (rb.sell_risk_rules || []).slice(0, 4).map(r => `
      <div class="rule-card ${r.active_now ? "active-sell" : ""}">
        <div>
          ${r.active_now ? `<span class="badge-pill bad" style="margin-right:4px;">CẢNH BÁO</span>` : ""}
          <span class="badge-pill warn">Tầng ${r.stage} · ${esc(r.horizon)}</span>
          <strong>${esc(r.rule)}</strong>
        </div>
        <div class="mono" style="white-space:nowrap; text-align:right;">
          <div><b class="c-down">${r.winrate_pct}%</b> • PF ${r.profit_factor}</div>
          <div style="font-size:0.7rem; color:#64748b;">Biên ${r.avg_return_pct}% (${r.samples} mẫu)</div>
        </div>
      </div>
    `).join("") || `<div style="color:#64748b;">Chưa có cảnh báo BÁN nổi bật.</div>`;
  }

  const chkBox = document.getElementById("megaChecklistBox");
  if (chkBox) {
    chkBox.innerHTML = (rb.golden_checklist || []).map(c =>
      `<div style="padding:6px 10px; border-left:3px solid #059669; background:#ecfdf5; border-radius:0 8px 8px 0; margin-bottom:5px; font-size:0.76rem; color:#065f46;">${esc(c)}</div>`
    ).join("");
  }
}

// ============================================================================
// FUNDAMENTALS & TICKER NEWS
// ============================================================================

function renderFundamentalsAndNews(d) {
  const f = d.fundamentals || {};
  const fb = document.getElementById("fundamentalsBox");
  const fBadge = document.getElementById("fundScoreBadge");
  const fSub = document.getElementById("fundSubLabel");
  if (fBadge) fBadge.textContent = `${f.fundamental_score || 52}/100`;
  if (fSub) fSub.textContent = `${f.industry || f.sector || ""} • ${f.valuation_label || ""}`;
  if (fb) {
    if (!f.available) {
      fb.innerHTML = `<div style="padding:16px; color:#64748b;">Tạm thời chưa tải được dữ liệu cơ bản cho ${esc(d.symbol)}.</div>`;
    } else {
      const r5 = f.ratings_5 || {};
      fb.innerHTML = `
        <div class="fund-grid" style="margin-bottom:10px;">
          <div class="fund-cell"><div class="lbl">P/E Ratio</div><div class="val">${f.pe}x</div></div>
          <div class="fund-cell"><div class="lbl">P/B Ratio</div><div class="val">${f.pb}x</div></div>
          <div class="fund-cell"><div class="lbl">ROE</div><div class="val c-up">${f.roe_pct}%</div></div>
          <div class="fund-cell"><div class="lbl">ROA</div><div class="val">${f.roa_pct}%</div></div>
          <div class="fund-cell"><div class="lbl">EPS (VNĐ)</div><div class="val">${Number(f.eps_vnd || 0).toLocaleString("en-US")}</div></div>
          <div class="fund-cell"><div class="lbl">Cổ tức %</div><div class="val">${f.dividend_yield_pct}%</div></div>
          <div class="fund-cell"><div class="lbl">Tăng trưởng DT 5Y</div><div class="val ${f.revenue_5y_growth_pct >= 0 ? "c-up" : "c-down"}">${f.revenue_5y_growth_pct}%</div></div>
          <div class="fund-cell"><div class="lbl">Giá trị hợp lý (Ước)</div><div class="val" style="color:#0284c7;">${f.fair_value_k ? f.fair_value_k + "K" : "--"} (${f.margin_of_safety_pct >= 0 ? "+" : ""}${f.margin_of_safety_pct}%)</div></div>
        </div>
        <div style="display:flex; flex-wrap:wrap; gap:6px; font-size:0.75rem;">
          <span class="badge-pill">Vốn hóa: <b>${Number(f.market_cap_bil || 0).toLocaleString("en-US")} Tỷ</b></span>
          <span class="badge-pill">Beta 5Y: <b>${f.beta_5y}</b></span>
          <span class="badge-pill">Định giá: <b>${r5.valuation}/5⭐</b></span>
          <span class="badge-pill">Tăng trưởng: <b>${r5.growth}/5⭐</b></span>
          <span class="badge-pill">Sức khỏe TC: <b>${r5.health}/5⭐</b></span>
        </div>
      `;
    }
  }

  const nc = d.news_context || {};
  document.getElementById("tickerNewsSymLabel").textContent = d.symbol;
  const nSub = document.getElementById("tickerNewsSub");
  if (nSub) {
    nSub.textContent = `Điểm tin: ${nc.news_score_0_100 || 50}/100 (Sentiment ${nc.sentiment_avg >= 0 ? "+" : ""}${nc.sentiment_avg || 0}) • ${(nc.channels_total || 258)}+ kênh VN quét mỗi 5s`;
  }
  const nList = document.getElementById("tickerNewsList");
  if (nList) {
    const arts = nc.articles || [];
    nList.innerHTML = arts.length === 0
      ? `<div style="padding:16px; color:#64748b;">Chưa có tin riêng nổi bật gần đây cho ${esc(d.symbol)}.</div>`
      : arts.map(renderNewsArticleHtml).join("");
  }
}

function renderNewsArticleHtml(a) {
  const sc = Number(a.sentiment_score || 0);
  const cls = sc >= 14 ? "pos" : (sc <= -14 ? "neg" : "");
  const badgeCls = sc >= 14 ? "ok" : (sc <= -14 ? "bad" : "");
  const tkBadges = (a.tickers || []).map(tk =>
    `<button type="button" class="badge-pill sky" style="cursor:pointer;" onclick="selectTicker('${esc(tk)}')">${esc(tk)}</button>`
  ).join("");
  return `
    <div class="news-item-card ${cls} ${a.in_portfolio ? "in-pf" : ""}">
      <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap; margin-bottom:4px;">
        <div style="display:flex; gap:5px; flex-wrap:wrap; align-items:center;">
          ${a.urgency === "BREAKING" ? `<span class="badge-pill bad">🔥 NÓNG</span>` : ""}
          <span class="badge-pill ${badgeCls}">${esc(a.sentiment_label)} (${sc >= 0 ? "+" : ""}${sc})</span>
          <span class="badge-pill">${esc(a.source)}</span>
          ${tkBadges}
        </div>
        <span style="font-size:0.72rem; color:#64748b;">${esc(a.published_at || "")}</span>
      </div>
      <div style="font-weight:700; font-size:0.86rem; margin-bottom:3px;">
        <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a>
      </div>
      <div style="font-size:0.76rem; color:#475569;">${esc(a.summary || "")}</div>
    </div>
  `;
}

// ============================================================================
// DEEP PROOF DECK (FIXED ZERO UNDEFINED + 60,000+ TRIALS + TIME MACHINE + FULL TEST)
// ============================================================================

function renderProofDeck(d) {
  const inf = d.indicator_funnel || {};
  const qm = d.quant_models || {};
  const mega = d.mega_model || {};
  const stagesAudit = mega.stages_audit || [];
  const casc = mega.inter_stage?.cascade_progression || [];

  // 1. 6-Stage >= 100,000 Trials/Stage across ALL 8 Core Timeframes (1D..1Y) + Cascade + 26 Indicators
  const pFun = document.getElementById("proof-pane-funnel");
  if (pFun) {
    const inds = inf.indicators_backtest || [];
    const hTabs = ["ALL", "1D", "3D", "1W", "2W", "1M", "3M", "6M", "1Y"];
    const selH = MEGA_STAGE_HORIZON || "ALL";
    pFun.innerHTML = `
      <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px; margin-bottom:10px;">
        <h4 style="margin:0; font-size:0.88rem;">Kiểm Định 6 Tầng Tất Cả Khung Thời Gian — Tổng ${Number(mega.total_trials || 0).toLocaleString("en-US")} Phép Thử (${mega.horizons_evaluated_total || 20} Chu Kỳ Nắm Giữ)</h4>
        <div class="pill-row">
          ${hTabs.map(hk => `<button type="button" class="pill-btn ${selH === hk ? "active" : ""}" onclick="setMegaStageHorizon('${hk}')">${hk === "ALL" ? "Tất cả 8 Khung (1D–1Y)" : hk}</button>`).join("")}
        </div>
      </div>
      <div class="table-wrap" style="margin-bottom:14px;">
        <table class="data-table">
          <thead><tr><th>Tầng</th><th>Số Phép Thử</th><th>IS Win %</th><th>OOS Win %</th><th>PF</th><th>Khung</th><th>Biến Thể Vô Địch &amp; Từng Khung</th><th>Tích Lũy Cascade</th><th>Live</th></tr></thead>
          <tbody>
            ${stagesAudit.map(s => {
              const bh = s.by_horizon || {};
              const hRec = selH !== "ALL" && bh[selH] ? bh[selH] : null;
              const rowTrials = hRec ? Number(hRec.trials || s.trials_count) : Number(s.trials_count || 0);
              const rowIs = hRec ? hRec.is_winrate_pct : (s.avg_is_winrate_pct || s.is_winrate_pct);
              const rowOos = hRec ? hRec.oos_winrate_pct : (s.avg_oos_winrate_pct || s.oos_winrate_pct);
              const rowPf = hRec ? hRec.profit_factor : (s.avg_profit_factor || s.profit_factor);
              const rowH = hRec ? selH : `TB 8K (Trội ${esc(s.best_horizon)})`;
              const rowVar = hRec ? hRec.best_variant_name : s.best_variant_name;
              const miniAllH = selH === "ALL"
                ? `<div style="display:flex;flex-wrap:wrap;gap:3px;margin-top:4px;">${["1D","3D","1W","2W","1M","3M","6M","1Y"].map(k => bh[k] ? `<span class="badge-pill ${bh[k].oos_winrate_pct >= 54 ? "ok" : ""}" style="font-size:0.66rem;padding:1px 5px;">${k}:${bh[k].oos_winrate_pct}%</span>` : "").join("")}</div>`
                : `<div style="font-size:0.7rem;color:#64748b;margin-top:2px;">Lãi TB ${hRec.horizon}: ${hRec.avg_return_pct >= 0 ? "+" : ""}${hRec.avg_return_pct}% • Sharpe ${hRec.sharpe_ann}</div>`;
              return `
                <tr>
                  <td><strong>Tầng ${s.stage}: ${esc(s.short_name)}</strong><div style="font-size:0.7rem;color:#64748b;">${s.variants_tested || "--"} biến thể</div></td>
                  <td class="mono"><b style="color:#7c3aed;">${rowTrials.toLocaleString("en-US")}</b></td>
                  <td class="mono">${rowIs}%</td>
                  <td class="mono c-up"><b>${rowOos}%</b></td>
                  <td class="mono">${rowPf}</td>
                  <td class="mono">${rowH}</td>
                  <td style="font-size:0.76rem;max-width:330px;">${esc(rowVar)}${miniAllH}</td>
                  <td class="mono">${s.cumulative_winrate_pct}% (${Number(s.cumulative_samples || 0).toLocaleString("en-US")} mẫu)</td>
                  <td><span class="badge-pill ${s.passed ? "ok" : "warn"}">${s.passed ? "ĐẠT" : "CHỜ"}</span></td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:12px;">
        ${casc.map(c => `<span class="badge-pill sky">${esc(c.label)}: <b>${c.winrate_pct}%</b> (TB ${c.avg_return_10d_pct >= 0 ? "+" : ""}${c.avg_return_10d_pct}% · PF ${c.profit_factor})</span>`).join("")}
      </div>
      <div class="table-wrap max-h-360">
        <table class="data-table">
          <thead><tr><th>#</th><th>Chỉ báo / Mô hình</th><th>Nhóm</th><th>Giá trị</th><th>Tín hiệu</th><th>% Winrate</th><th>Kỳ vọng %</th><th>PF</th></tr></thead>
          <tbody>
            ${inds.map((r, i) => `
              <tr>
                <td>${i + 1}</td>
                <td><strong>${esc(r.name)}</strong></td>
                <td>${esc(r.group_label || r.group_key)}</td>
                <td class="mono">${esc(r.current_value_str)}</td>
                <td><span class="badge-pill ${r.current_signal_num > 0 ? "ok" : (r.current_signal_num < 0 ? "bad" : "")}">${esc(r.current_signal_label)}</span></td>
                <td class="mono"><b>${r.winrate_pct}%</b></td>
                <td class="mono">${r.avg_return_pct >= 0 ? "+" : ""}${r.avg_return_pct}%</td>
                <td class="mono">${r.profit_factor}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // 2. FIXED 6 Quant Models Leaderboard (zero undefined) + Future Outlook + Full-Listing Button
  const pQuant = document.getElementById("proof-pane-quant");
  if (pQuant) {
    const ext = qm.extended_forecasts || {};
    const tb = qm.thousands_backtest || {};
    const lb = tb.models_leaderboard || [];
    const fo = qm.future_outlook || {};
    pQuant.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:12px;">
        <div style="font-size:0.81rem;">
          Lịch sử Backtest: <strong>${esc(tb.history_start || "--")} → ${esc(tb.history_end || "--")}</strong> (${Number(tb.total_backtest_runs || 0).toLocaleString("en-US")} phép thử + ${Number(tb.monte_carlo_paths || 0).toLocaleString("en-US")} Monte Carlo)
        </div>
        <button id="btnRunFullListingTest" class="btn btn-sm btn-accent" type="button" onclick="runFullListingTest()">
          <i class="fa-solid fa-clock-rotate-left"></i> Chạy Kiểm Định Toàn Lịch Sử Niêm Yết (${esc(d.symbol)})
        </button>
      </div>
      <div id="fullListingTestResult" style="margin-bottom:12px;"></div>
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(230px, 1fr)); gap:10px; margin-bottom:12px;">
        ${["short_term", "medium_term", "long_term"].map(tk => {
          const it = fo[tk];
          if (!it) return "";
          return `
            <div class="fund-cell" style="background:#f8fafc;">
              <div class="lbl">${esc(it.title)}</div>
              <div class="val ${it.direction === "UP" ? "c-up" : "c-down"}">${it.target_close ? Number(it.target_close).toFixed(1) : "--"}K (${it.expected_return_pct >= 0 ? "+" : ""}${it.expected_return_pct}%)</div>
              <div style="font-size:0.72rem; color:#475569;">${esc(it.direction_label)} • P(Tăng): <b>${it.prob_up_pct}%</b></div>
            </div>
          `;
        }).join("")}
      </div>
      <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(175px, 1fr)); gap:8px; margin-bottom:14px;">
        ${["1D", "3D", "1W", "2W", "1M", "3M"].map(hk => {
          const ens = (ext[hk] && ext[hk].ensemble) || {};
          const rPct = Number(ens.expected_return_pct ?? 0);
          return `
            <div class="fund-cell">
              <div class="lbl">Khung ${hk}</div>
              <div class="val ${rPct >= 0 ? "c-up" : "c-down"}">${ens.expected_close ? Number(ens.expected_close).toFixed(1) : "--"} (${rPct >= 0 ? "+" : ""}${rPct.toFixed(2)}%)</div>
              <div style="font-size:0.72rem; color:#64748b;">P(Tăng): ${ens.prob_up_pct ?? "--"}%</div>
            </div>
          `;
        }).join("")}
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Hạng</th><th>Mô hình Kinh tế lượng / ML</th><th>Điểm Chuẩn Hóa</th><th>Đúng Hướng TB</th><th>Chuẩn Giá %</th><th>Cov 95%</th><th>1W Hướng</th><th>1M Hướng</th><th>3M Hướng</th><th>Số Phép Thử</th></tr></thead>
          <tbody>
            ${lb.map((m, idx) => `
              <tr>
                <td>#${idx + 1}</td>
                <td><strong>${esc(m.model_name || m.model_key)}</strong></td>
                <td class="mono"><b>${fmtPrice(m.composite_accuracy_pct, 1)}</b></td>
                <td class="mono c-up"><b>${fmtPrice(m.overall_direction_acc_pct, 1)}%</b></td>
                <td class="mono">${fmtPrice(m.overall_price_acc_pct, 2)}% (MAPE ${fmtPrice(m.overall_mape_pct, 2)}%)</td>
                <td class="mono">${fmtPrice(m.overall_cov95_pct, 1)}%</td>
                <td class="mono">${fmtPrice(m.by_horizon?.["1W"]?.direction_acc_pct, 1)}%</td>
                <td class="mono">${fmtPrice(m.by_horizon?.["1M"]?.direction_acc_pct, 1)}%</td>
                <td class="mono">${fmtPrice(m.by_horizon?.["3M"]?.direction_acc_pct, 1)}%</td>
                <td class="mono">${Number(m.total_tests || 0).toLocaleString("en-US")}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // 4. OLS & Grouped Quartiles
  const pOls = document.getElementById("proof-pane-ols");
  if (pOls) {
    const grp = d.grouped_stats || {};
    const mtf = d.multi_timeframe || {};
    pOls.innerHTML = `
      <div class="table-wrap" style="margin-bottom:12px;">
        <table class="data-table">
          <thead><tr><th>Mốc</th><th>Số phiên</th><th>Phương trình ŷ=ax+b</th><th>R²</th><th>Xu hướng</th><th>Q1 / Q2 / Q3</th></tr></thead>
          <tbody>
            ${Object.values(mtf).map(r => `
              <tr>
                <td><strong>${esc(r.timeframe)}</strong></td>
                <td class="mono">${r.n}</td>
                <td class="mono">${esc(r.equation_short)}</td>
                <td class="mono">${fmtPrice(r.r_squared, 3)}</td>
                <td>${esc(r.trend_label)}</td>
                <td class="mono">${fmtPrice(r.q1, 1)} / ${fmtPrice(r.q2, 1)} / ${fmtPrice(r.q3, 1)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
      <div class="table-wrap">
        <table class="data-table">
          <thead><tr><th>Nhóm</th><th>Khoảng giá</th><th>Đại diện cⱼ</th><th>Tần số nⱼ</th><th>Tần suất fⱼ</th><th>Tích lũy cfⱼ</th></tr></thead>
          <tbody>
            ${(grp.classes || []).map(c => `
              <tr>
                <td>Nhóm ${c.index}</td>
                <td class="mono">${esc(c.interval_str)}</td>
                <td class="mono">${fmtPrice(c.midpoint, 2)}</td>
                <td class="mono">${c.freq}</td>
                <td class="mono">${c.rel_freq_pct}%</td>
                <td class="mono">${c.cum_freq}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  // 5. SSI Orderbook & S/R
  const pOb = document.getElementById("proof-pane-orderbook");
  if (pOb) {
    const q = d.quote || {};
    const sr = d.support_resistance || {};
    const bids = q.bids || [];
    const asks = q.asks || [];
    pOb.innerHTML = `
      <div class="grid-2-equal" style="margin-bottom:0;">
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Cấp</th><th>Giá Mua</th><th>KL Mua</th><th>Giá Bán</th><th>KL Bán</th></tr></thead>
            <tbody>
              ${[0, 1, 2].map(i => `
                <tr>
                  <td>Bước ${i + 1}</td>
                  <td class="mono c-up">${fmtPrice(bids[i]?.price, 2)}</td>
                  <td class="mono">${fmtVol(bids[i]?.vol)}</td>
                  <td class="mono c-down">${fmtPrice(asks[i]?.price, 2)}</td>
                  <td class="mono">${fmtVol(asks[i]?.vol)}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Vùng S/R</th><th>Loại</th><th>Giá trung tâm</th><th>Chạm</th><th>Độ mạnh</th></tr></thead>
            <tbody>
              ${[...(sr.resistances || []), ...(sr.supports || [])].map(lv => `
                <tr>
                  <td><strong>${esc(lv.label)}</strong></td>
                  <td>${lv.type === "support" ? "Hỗ trợ" : "Kháng cự"}</td>
                  <td class="mono"><b>${fmtPrice(lv.price, 2)}</b></td>
                  <td class="mono">${lv.touches}</td>
                  <td class="mono">${lv.strength}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }
}

async function runFullListingTest() {
  const box = document.getElementById("fullListingTestResult");
  const btn = document.getElementById("btnRunFullListingTest");
  if (btn) { btn.disabled = true; btn.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Đang chạy toàn lịch sử...`; }
  try {
    const res = await apiJson(`/api/fulltest?symbol=${encodeURIComponent(CURRENT_SYMBOL)}`);
    const rk = res.ranking || [];
    const verdicts = res.verdict || [];
    if (box) {
      box.innerHTML = `
        <div style="padding:11px 14px; border-radius:10px; border:1px solid #6ee7b7; background:#ecfdf5;">
          <div style="font-size:0.82rem; margin-bottom:8px;">
            ✔ <strong>Kiểm định Toàn Lịch Sử Niêm Yết (${esc(res.symbol)})</strong>: ${esc(res.listing_date)} → ${esc(res.last_date)} (${res.years} năm) • <b>${Number(res.total_bars || 0).toLocaleString("en-US")} phiên</b> • <b>${Number(res.total_samples || 0).toLocaleString("en-US")} mẫu rolling</b> qua ${res.checkpoints || 400} mốc (${res.compute_seconds}s)
          </div>
          <div style="display:flex; flex-wrap:wrap; gap:6px; margin-bottom:8px;">
            ${rk.map((m, i) => `<span class="badge-pill ok">#${i + 1} ${esc(m.model)}: <b>${fmtPrice(m.avg_direction_acc_pct, 1)}% đúng hướng</b> • MAPE ${fmtPrice(m.avg_mape_pct, 2)}%</span>`).join("")}
          </div>
          ${verdicts.length ? `<div style="font-size:0.76rem; color:#065f46;">${verdicts.map(v => `• ${esc(v)}`).join("<br>")}</div>` : ""}
        </div>
      `;
    }
  } catch (err) {
    if (box) box.innerHTML = `<div class="badge-pill bad">${esc(err.message)}</div>`;
  } finally {
    if (btn) { btn.disabled = false; btn.innerHTML = `<i class="fa-solid fa-clock-rotate-left"></i> Chạy Kiểm Định Toàn Lịch Sử Niêm Yết (${esc(CURRENT_SYMBOL)})`; }
  }
}

async function runTimeMachine() {
  const anchor = document.getElementById("tmAnchorDate")?.value || "2024-03-31";
  const tf = document.getElementById("tmTrainTf")?.value || "3M";
  const box = document.getElementById("timeMachineResultBox");
  if (box) box.innerHTML = `<div class="badge-pill">Đang chạy Time-Machine cutoff tại ${esc(anchor)} trên toàn lịch sử...</div>`;
  try {
    const d = await apiJson(`/api/backtest?symbol=${encodeURIComponent(CURRENT_SYMBOL)}&train_timeframe=${tf}&anchor_date=${anchor}`);
    const bt = d.backtest || {};
    const rows = Object.entries(bt.horizons || {}).map(([hk, hv]) => {
      const pred = hv.predicted || {};
      const act = hv.actual || {};
      const predRet = Number(pred.ensemble_return_pct ?? 0);
      const actRet = Number(act.actual_return_pct ?? 0);
      const hit = act.available ? ((predRet >= 0) === (actRet >= 0)) : null;
      return `
        <tr>
          <td><strong>${esc(hv.label || hk)}</strong></td>
          <td class="mono">${esc(act.date || hv.target_date || "--")}</td>
          <td class="mono">${act.available ? `${fmtPrice(act.close, 2)}K (${actRet >= 0 ? "+" : ""}${fmtPrice(actRet, 2)}%)` : "Chưa tới ngày"}</td>
          <td class="mono">${fmtPrice(pred.ensemble_close, 2)}K (${predRet >= 0 ? "+" : ""}${fmtPrice(predRet, 2)}%)</td>
          <td class="mono">${act.available ? `MAPE ${fmtPrice(act.mape_pct, 2)}% • ${act.inside_95_band ? "Trong dải 95%" : "Ngoài dải"}` : "--"}</td>
          <td>${hit === null ? `<span class="badge-pill">Chờ thực tế</span>` : `<span class="badge-pill ${hit ? "ok" : "bad"}">${hit ? "ĐÚNG HƯỚNG" : "LỆCH"}</span>`}</td>
        </tr>
      `;
    }).join("");

    if (box) {
      box.dataset.loaded = "1";
      box.innerHTML = `
        <div style="margin-bottom:8px; font-size:0.8rem;">
          Khóa tập train <strong>${esc(bt.train_start_date)} → ${esc(bt.train_end_date)}</strong> (${bt.train_bars} phiên, giá gốc <strong>${fmtPrice(bt.anchor_price, 2)}K</strong>) — đối chiếu đường đi thực tế sau ngày cắt:
        </div>
        <div class="table-wrap" style="margin-bottom:12px;">
          <table class="data-table">
            <thead><tr><th>Khung</th><th>Ngày thực</th><th>Giá thực tế</th><th>Dự báo Ensemble</th><th>Sai số &amp; Dải 95%</th><th>Kết quả</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
        <canvas id="tmCompareCanvas" style="width:100%; height:220px; display:block; border:1px solid #e2e8f0; border-radius:10px; background:#fff;"></canvas>
      `;
      drawTimeMachineChart(document.getElementById("tmCompareCanvas"), bt.daily_comparison || []);
    }
  } catch (err) {
    if (box) box.innerHTML = `<div class="badge-pill bad">${esc(err.message)}</div>`;
  }
}

function drawTimeMachineChart(canvas, comp) {
  if (!canvas || !Array.isArray(comp) || comp.length === 0) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const W = Math.max(360, Math.round(rect.width || 720));
  const H = 220;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr; canvas.height = H * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const vals = [];
  comp.forEach(p => {
    vals.push(p.low_95, p.high_95, p.ensemble_price);
    if (p.actual_close != null) vals.push(p.actual_close);
  });
  const vMin = Math.min(...vals) * 0.99, vMax = Math.max(...vals) * 1.01;
  const vSpan = Math.max(0.2, vMax - vMin);
  const padL = 52, padR = 16, padT = 22, padB = 24;
  const xOf = i => padL + (i / Math.max(1, comp.length - 1)) * (W - padL - padR);
  const yOf = v => padT + (1 - (v - vMin) / vSpan) * (H - padT - padB);

  // Shaded 95% predicted cone
  ctx.fillStyle = "rgba(2, 132, 199, 0.13)";
  ctx.beginPath();
  comp.forEach((p, i) => i === 0 ? ctx.moveTo(xOf(i), yOf(p.high_95)) : ctx.lineTo(xOf(i), yOf(p.high_95)));
  for (let i = comp.length - 1; i >= 0; i--) ctx.lineTo(xOf(i), yOf(comp[i].low_95));
  ctx.closePath();
  ctx.fill();

  // Predicted ensemble dashed
  ctx.strokeStyle = "#0284c7";
  ctx.lineWidth = 2;
  ctx.setLineDash([4, 3]);
  ctx.beginPath();
  comp.forEach((p, i) => i === 0 ? ctx.moveTo(xOf(i), yOf(p.ensemble_price)) : ctx.lineTo(xOf(i), yOf(p.ensemble_price)));
  ctx.stroke();
  ctx.setLineDash([]);

  // Actual realized close
  ctx.strokeStyle = "#059669";
  ctx.lineWidth = 2.4;
  ctx.beginPath();
  let started = false;
  comp.forEach((p, i) => {
    if (p.actual_close == null) return;
    if (!started) { ctx.moveTo(xOf(i), yOf(p.actual_close)); started = true; }
    else ctx.lineTo(xOf(i), yOf(p.actual_close));
  });
  if (started) ctx.stroke();

  ctx.font = "700 10.5px 'Inter', sans-serif";
  ctx.fillStyle = "#0284c7"; ctx.fillText("--- Dự báo Ensemble (Dải 95%)", padL + 8, 14);
  ctx.fillStyle = "#059669"; ctx.fillText("━━ Giá Thực Tế Xảy Ra", padL + 215, 14);
  ctx.fillStyle = "#64748b";
  ctx.fillText(vMax.toFixed(1), 6, padT + 8);
  ctx.fillText(vMin.toFixed(1), 6, H - padB);
}

// ============================================================================
// TAB 2: PORTFOLIO, DEDICATED CASH VAULT & WEALTH PROJECTIONS
// ============================================================================

async function loadPortfolioStateFromServer() {
  try {
    const res = await apiJson("/api/portfolio/state");
    if (res.portfolio) {
      PORTFOLIO_STATE = res.portfolio;
      const cashEl = document.getElementById("pfCashInput");
      if (cashEl) cashEl.value = String(Math.round(PORTFOLIO_STATE.cash_vnd || 0));
      const rSel = document.getElementById("pfRiskSelect");
      if (rSel) rSel.value = PORTFOLIO_STATE.risk_profile || "balanced";
    }
  } catch (e) {}
}

async function loadPortfolioAnalysis(silent = true) {
  try {
    const cashVal = Number(document.getElementById("pfCashInput")?.value ?? PORTFOLIO_STATE.cash_vnd ?? 0);
    const riskVal = document.getElementById("pfRiskSelect")?.value || PORTFOLIO_STATE.risk_profile || "balanced";
    PORTFOLIO_STATE.cash_vnd = Math.max(0, cashVal);
    PORTFOLIO_STATE.risk_profile = riskVal;

    const pf = await apiJson("/api/portfolio/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(PORTFOLIO_STATE)
    });
    PORTFOLIO_DATA = pf;
    if (CURRENT_MAIN_TAB === "portfolio") {
      renderPortfolioTab(pf);
    }
  } catch (err) {
    if (!silent) showToast("Lỗi phân tích danh mục: " + err.message);
  }
}

function adjustCashQuick(deltaVnd) {
  const el = document.getElementById("pfCashInput");
  if (!el) return;
  const next = Math.max(0, Number(el.value || 0) + deltaVnd);
  el.value = String(next);
  PORTFOLIO_STATE.cash_vnd = next;
  loadPortfolioAnalysis(false);
}

function addOrUpdateHolding() {
  const sym = (document.getElementById("pfSymbolInput")?.value || "").toUpperCase().trim();
  const shares = Number(document.getElementById("pfSharesInput")?.value || 0);
  const avgP = Number(document.getElementById("pfAvgPriceInput")?.value || 0);
  const deduct = Boolean(document.getElementById("pfDeductCashChk")?.checked);

  if (!sym || shares <= 0 || avgP <= 0) {
    showToast("Vui lòng nhập Mã CP, Khối lượng (>0) và Giá vốn TB (>0).");
    return;
  }

  const avgK = avgP > 1000 ? avgP / 1000 : avgP;
  if (deduct) {
    const costVnd = shares * avgK * 1000;
    const nextCash = Math.max(0, Number(PORTFOLIO_STATE.cash_vnd || 0) - costVnd);
    PORTFOLIO_STATE.cash_vnd = nextCash;
    document.getElementById("pfCashInput").value = String(Math.round(nextCash));
  }

  const idx = PORTFOLIO_STATE.holdings.findIndex(h => h.symbol === sym);
  if (idx >= 0) PORTFOLIO_STATE.holdings[idx] = { symbol: sym, shares, avg_price: avgK };
  else PORTFOLIO_STATE.holdings.push({ symbol: sym, shares, avg_price: avgK });

  loadPortfolioAnalysis(false);
  showToast(`Đã lưu ${sym} (${shares} CP @ ${avgK.toFixed(1)}K) vào danh mục!`);
}

function removeHolding(sym) {
  PORTFOLIO_STATE.holdings = PORTFOLIO_STATE.holdings.filter(h => h.symbol !== sym);
  loadPortfolioAnalysis(false);
}

function renderPortfolioTab(pf) {
  const sum = pf.summary || {};
  const setTxt = (id, t) => { const el = document.getElementById(id); if (el) el.textContent = t; };

  setTxt("pfCashDisplay", fmtVnd(sum.cash_vnd));
  setTxt("pfCashHealthDesc", sum.cash_health_label || "Tiền mặt dự phòng chưa mua cổ trong tài khoản.");
  setTxt("pfNavVal", fmtVnd(sum.total_nav_vnd));
  setTxt("pfNavSub", `Tiền mặt ${sum.cash_ratio_pct || 0}% + Cổ phiếu ${sum.stock_ratio_pct || 0}%`);
  setTxt("pfStockMvVal", fmtVnd(sum.stock_market_value_vnd));
  setTxt("pfStockSub", `Giá vốn gốc: ${fmtVnd(sum.stock_cost_vnd)} (${sum.holdings_count || 0} mã)`);

  const pnlEl = document.getElementById("pfPnlVal");
  if (pnlEl) {
    const pos = Number(sum.total_unrealized_pnl_vnd || 0) >= 0;
    pnlEl.className = `kpi-val mono ${pos ? "c-up" : "c-down"}`;
    pnlEl.textContent = `${pos ? "+" : ""}${fmtVnd(sum.total_unrealized_pnl_vnd)}`;
  }
  setTxt("pfPnlSub", `Biến động: ${sum.total_unrealized_pnl_pct >= 0 ? "+" : ""}${sum.total_unrealized_pnl_pct || 0}% • Phiên nay: ${fmtVnd(sum.total_intraday_pnl_vnd)}`);
  setTxt("pfHealthVal", `${sum.portfolio_winrate_pct || "--"}% Win`);
  setTxt("pfDeployableSub", `1 nhịp nhồi gợi ý (25% Tiền mặt): ${fmtVnd(sum.deployable_cash_per_buy_vnd)}`);

  if (window.VN100Quant3D) {
    window.VN100Quant3D.render3DPortfolioAllocation(
      document.getElementById("canvas3dPortfolio"),
      pf,
      document.getElementById("tip3dPortfolio")
    );
  }

  const fCards = document.getElementById("pfFutureCards");
  const fProj = pf.future_projections || {};
  if (fCards) {
    fCards.innerHTML = ["1D", "3D", "1W", "2W", "1M", "3M"].map(hk => {
      const p = fProj[hk] || {};
      const pos = (p.expected_profit_pct || 0) >= 0;
      return `
        <div class="fund-cell">
          <div class="lbl">${hk} (${p.prob_profit_pct || "--"}% lãi)</div>
          <div class="val ${pos ? "c-up" : "c-down"}" style="font-size:0.86rem;">${Math.round((p.expected_nav_vnd || 0) / 1e6).toLocaleString("en-US")} tr</div>
          <div style="font-size:0.7rem; color:#64748b;">${pos ? "+" : ""}${p.expected_profit_pct || 0}%</div>
        </div>
      `;
    }).join("");
  }
  drawPortfolioWealthChart(pf);

  const tbody = document.getElementById("pfHoldingsBody");
  if (tbody) {
    const rows = pf.holdings || [];
    tbody.innerHTML = rows.length === 0
      ? `<tr><td colspan="9" style="text-align:center; padding:24px; color:#64748b;">Tài khoản hiện đang nắm giữ 100% Tiền mặt (${fmtVnd(sum.cash_vnd)}). Hãy thêm mã hoặc xem mục Phân Tích Mã!</td></tr>`
      : rows.map(h => {
        const pnlPos = Number(h.unrealized_pnl_vnd || 0) >= 0;
        const bStr = (h.buy_ladder || []).map(x => `<span class="badge-pill ok mono">${Number(x.price).toFixed(1)}</span>`).join(" ");
        const sStr = (h.sell_ladder || []).map(x => `<span class="badge-pill warn mono">${Number(x.price).toFixed(1)}</span>`).join(" ");
        return `
          <tr>
            <td><strong>${esc(h.symbol)}</strong><div style="font-size:0.71rem;color:#64748b;">${h.weight_pct || 0}% NAV</div></td>
            <td class="mono">${Number(h.shares).toLocaleString("en-US")}</td>
            <td class="mono">${fmtPrice(h.avg_price, 1)} / <b>${fmtPrice(h.current_price, 1)}</b></td>
            <td class="mono ${pnlPos ? "c-up" : "c-down"}"><b>${pnlPos ? "+" : ""}${fmtVnd(h.unrealized_pnl_vnd)}</b><div>(${pnlPos ? "+" : ""}${h.unrealized_pnl_pct}%)</div></td>
            <td>
              <span class="badge-pill sky">CB: ${h.fundamental_score || "--"}</span>
              <span class="badge-pill">Tin: ${h.news_score || "--"}</span>
              ${h.latest_news_title ? `<div style="font-size:0.71rem;color:#475569;margin-top:3px;max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(h.latest_news_title)}">${esc(h.latest_news_title)}</div>` : ""}
            </td>
            <td><div style="display:flex;flex-wrap:wrap;gap:3px;">${bStr}</div></td>
            <td><div style="display:flex;flex-wrap:wrap;gap:3px;">${sStr}</div><div style="font-size:0.69rem;color:#dc2626;">SL: ${h.stop_loss ? Number(h.stop_loss).toFixed(1) : "--"}</div></td>
            <td style="font-size:0.75rem; max-width:170px;"><strong>${esc(h.action_advice || h.verdict_label)}</strong></td>
            <td>
              <div style="display:flex; gap:5px;">
                <button class="btn btn-xs btn-primary" type="button" onclick="selectTicker('${esc(h.symbol)}')">Phân tích</button>
                <button class="btn btn-xs btn-danger" type="button" onclick="removeHolding('${esc(h.symbol)}')">Xóa</button>
              </div>
            </td>
          </tr>
        `;
      }).join("");
  }

  renderPortfolioNewsStrip();
}

function drawPortfolioWealthChart(pf) {
  const canvas = document.getElementById("pfWealthChartCanvas");
  if (!canvas || !pf) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const W = Math.max(320, Math.round(rect.width || 500));
  const H = 225;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr; canvas.height = H * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const curNav = Number(pf.summary?.total_nav_vnd || 0);
  const fProj = pf.future_projections || {};
  const pts = [
    { lbl: "Hôm nay", exp: curNav, lo: curNav, hi: curNav },
    ...["1D", "3D", "1W", "2W", "1M", "3M"].map(hk => ({
      lbl: hk,
      exp: Number(fProj[hk]?.expected_nav_vnd || curNav),
      lo: Number(fProj[hk]?.low_68_nav_vnd || curNav),
      hi: Number(fProj[hk]?.high_68_nav_vnd || curNav)
    }))
  ];

  const vals = pts.flatMap(p => [p.lo, p.hi, p.exp]);
  const vMin = Math.min(...vals) * 0.99, vMax = Math.max(...vals) * 1.01;
  const vSpan = Math.max(1e5, vMax - vMin);
  const padL = 62, padR = 16, padT = 16, padB = 26;
  const xOf = i => padL + (i / (pts.length - 1)) * (W - padL - padR);
  const yOf = v => padT + (1 - (v - vMin) / vSpan) * (H - padT - padB);

  ctx.fillStyle = "rgba(2, 132, 199, 0.14)";
  ctx.beginPath();
  pts.forEach((p, i) => i === 0 ? ctx.moveTo(xOf(i), yOf(p.hi)) : ctx.lineTo(xOf(i), yOf(p.hi)));
  for (let i = pts.length - 1; i >= 0; i--) ctx.lineTo(xOf(i), yOf(pts[i].lo));
  ctx.closePath();
  ctx.fill();

  ctx.strokeStyle = "#0284c7";
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  pts.forEach((p, i) => i === 0 ? ctx.moveTo(xOf(i), yOf(p.exp)) : ctx.lineTo(xOf(i), yOf(p.exp)));
  ctx.stroke();

  ctx.font = "600 10px 'JetBrains Mono', monospace";
  ctx.fillStyle = "#475569";
  pts.forEach((p, i) => {
    const x = xOf(i), y = yOf(p.exp);
    ctx.beginPath(); ctx.arc(x, y, 4, 0, Math.PI * 2); ctx.fillStyle = "#0284c7"; ctx.fill();
    ctx.fillStyle = "#475569";
    ctx.fillText(p.lbl, x - 14, H - 8);
  });
  ctx.fillText(`${Math.round(vMax / 1e6)}M`, 6, padT + 8);
  ctx.fillText(`${Math.round(vMin / 1e6)}M`, 6, H - padB);
}

// ============================================================================
// 250+ CHANNEL 5-SECOND LIVE VN NEWS HUB
// ============================================================================

async function fetchGlobalVnNews(force = false) {
  try {
    const syms = (PORTFOLIO_STATE.holdings || []).map(h => h.symbol).join(",");
    const url = force ? `/api/news?force=1&portfolio=${encodeURIComponent(syms)}` : `/api/news/live?portfolio=${encodeURIComponent(syms)}`;
    const res = await apiJson(url);
    NEWS_DATA = res;
    const badge = document.getElementById("hdr-news-badge");
    if (badge) badge.textContent = String(res.total || res.breaking_count || 0);
    renderNewsHubList();
    renderPortfolioNewsStrip();
  } catch (err) {
    console.warn("News poll warning:", err);
  }
}

function renderPortfolioNewsStrip() {
  const wrap = document.getElementById("pfNewsStrip");
  if (!wrap) return;
  const pfSyms = new Set((PORTFOLIO_STATE.holdings || []).map(h => h.symbol));
  const items = (NEWS_DATA.items || []).filter(it => (it.tickers || []).some(t => pfSyms.has(t))).slice(0, 8);
  if (items.length === 0) {
    wrap.innerHTML = `<div style="padding:14px; color:#64748b;">Chưa có tin nóng riêng cho danh mục. Bấm "Hub Tin 5s" để xem toàn thị trường (${NEWS_DATA.total || 0} tin từ ${NEWS_DATA.channels_total || 258} kênh).</div>`;
    return;
  }
  wrap.innerHTML = items.map(renderNewsArticleHtml).join("");
}

function renderNewsHubList() {
  const listEl = document.getElementById("newsHubList");
  const statsEl = document.getElementById("newsHubStatsLine");
  const pulseEl = document.getElementById("news5sPulseBar");
  const tierEl = document.getElementById("newsTierPillsWrap");
  const topTkEl = document.getElementById("newsTopTickersStrip");
  if (!listEl) return;

  const chTot = NEWS_DATA.channels_total || NEWS_DATA.sources_total || 258;
  const chScanned = NEWS_DATA.channels_scanned_count || NEWS_DATA.sources_ok || 0;
  const chOk = NEWS_DATA.channels_ok_count || NEWS_DATA.sources_ok || 0;

  if (statsEl) {
    statsEl.textContent = `Mạng lưới ${chTot} kênh (Đã quét ${chScanned}, Xác thực ${chOk}) • Chu kỳ 5s (Tick #${NEWS_DATA.scan_ticks || 0}) • ${NEWS_DATA.total || 0} tin • Vĩ mô: ${NEWS_DATA.macro_sentiment_score >= 0 ? "+" : ""}${NEWS_DATA.macro_sentiment_score || 0}`;
  }

  if (pulseEl && pulseEl.firstElementChild) {
    pulseEl.firstElementChild.innerHTML = `<span class="pulse-dot" style="display:inline-block;margin-right:6px;"></span><strong>Đang quét liên tục ${chTot} kênh mỗi 5s</strong> • Tick #${NEWS_DATA.scan_ticks || 0} (${NEWS_DATA.last_tick_at || "--"}, ${NEWS_DATA.elapsed_ms || 0}ms, +${NEWS_DATA.new_items_last_tick || 0} tin mới)`;
  }

  if (tierEl && NEWS_DATA.tier_breakdown) {
    const tb = NEWS_DATA.tier_breakdown;
    tierEl.innerHTML = `
      <span class="badge-pill ok">T1 Báo Trực Tiếp: ${tb.tier1_direct_rss || 30}</span>
      <span class="badge-pill sky">T2 Vĩ Mô & Ngành: ${tb.tier2_macro_policy || 35}</span>
      <span class="badge-pill purple">T3 VN100 DN: ${tb.tier3_vn100_simplize || 130}</span>
      <span class="badge-pill warn">T4 Bluechips: ${tb.tier4_bluechip_streams || 60}</span>
    `;
  }

  if (topTkEl) {
    topTkEl.innerHTML = `<span style="font-size:0.75rem; font-weight:700; color:#475569;">Mã nhắc nhiều:</span> ` +
      (NEWS_DATA.top_tickers || []).map(t =>
        `<button type="button" class="badge-pill sky" style="cursor:pointer;" onclick="document.getElementById('newsSearchInput').value='${esc(t.symbol)}'; renderNewsHubList();">${esc(t.symbol)} (${t.count})</button>`
      ).join("");
  }

  const q = (document.getElementById("newsSearchInput")?.value || "").trim().toLowerCase();
  const filtered = (NEWS_DATA.items || []).filter(it => {
    if (NEWS_FILTER === "portfolio" && !it.in_portfolio) return false;
    else if (NEWS_FILTER === "breaking" && it.urgency !== "BREAKING") return false;
    else if (NEWS_FILTER === "pos" && Number(it.sentiment_score || 0) < 14) return false;
    else if (NEWS_FILTER === "neg" && Number(it.sentiment_score || 0) > -14) return false;
    else if (!["all", "portfolio", "breaking", "pos", "neg"].includes(NEWS_FILTER) && it.category !== NEWS_FILTER) return false;

    if (q) {
      const hay = `${it.title} ${it.summary} ${(it.tickers || []).join(" ")} ${it.source}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (filtered.length === 0) {
    listEl.innerHTML = `<div style="padding:24px; text-align:center; color:#64748b;">Không có tin nào khớp bộ lọc.</div>`;
    return;
  }
  listEl.innerHTML = filtered.slice(0, 90).map(renderNewsArticleHtml).join("");
}

// ============================================================================
// REAL-TIME ALERTS & GOOGLE SHEETS / WEBHOOKS MODAL
// ============================================================================

async function loadAlertsConfigAndLog() {
  try {
    const cfg = await apiJson("/api/alerts/config");
    const hist = await apiJson("/api/alerts/history");
    document.getElementById("alTargetEmail").value = cfg.target_email || "";
    document.getElementById("alSenderEmail").value = cfg.sender_email || "";
    document.getElementById("alPollInterval").value = String(cfg.poll_interval_sec || 90);
    document.getElementById("alEnabledChk").checked = Boolean(cfg.enabled);
    document.getElementById("alPfNewsChk").checked = Boolean(cfg.alert_on_portfolio_news);
    document.getElementById("alPfTrancheChk").checked = Boolean(cfg.alert_on_portfolio_tranche);
    document.getElementById("alOppChk").checked = Boolean(cfg.alert_on_vn100_opportunity);
    document.getElementById("alGsheetsUrl").value = cfg.gsheets_webhook_url || "";
    document.getElementById("alGenericWebhook").value = cfg.generic_webhook_url || "";
    document.getElementById("alTgChatId").value = cfg.telegram_chat_id || "";

    const dot = document.getElementById("hdr-alert-dot");
    if (dot) {
      dot.textContent = cfg.enabled ? "Đang bật" : "Tắt";
      dot.className = `badge-pill ${cfg.enabled ? "ok" : ""}`;
    }

    const line = document.getElementById("alCredentialStatusLine");
    if (line) {
      line.innerHTML = cfg.has_app_password
        ? `<span class="c-up"><strong>✔ Đã sẵn sàng Gmail App Password (${esc(cfg.masked_password)})</strong> — sẵn sàng gửi mail ngay khi có biến động!</span>`
        : `<span class="c-down">Chưa có App Password. Bấm <b>"Nạp Gmail Từ Job Hub Local"</b> hoặc nhập App Password 16 ký tự ở trên.</span>`;
    }

    const histBox = document.getElementById("alertsHistoryList");
    if (histBox) {
      const items = hist.alerts || [];
      histBox.innerHTML = items.length === 0
        ? `<div style="font-size:0.78rem; color:#64748b;">Chưa có cảnh báo nào được kích hoạt.</div>`
        : items.slice(0, 20).map(al => `
          <div style="border:1px solid #e2e8f0; border-radius:8px; padding:7px 10px; margin-bottom:5px; font-size:0.77rem;">
            <div style="display:flex; justify-content:space-between;">
              <strong>[${esc(al.symbol)}] ${esc(al.kind)}</strong>
              <span style="color:#64748b;">${esc(al.triggered_at || "")}</span>
            </div>
            <div>${esc(al.title)}</div>
            <div style="color:#475569; font-size:0.73rem;">${esc(al.detail)}</div>
          </div>
        `).join("");
    }
  } catch (err) {}
}

async function saveAlertsConfigAction(importJobHub = false) {
  const payload = {
    import_from_job_hub: importJobHub,
    enabled: Boolean(document.getElementById("alEnabledChk")?.checked),
    poll_interval_sec: Number(document.getElementById("alPollInterval")?.value || 90),
    target_email: document.getElementById("alTargetEmail")?.value.trim(),
    sender_email: document.getElementById("alSenderEmail")?.value.trim(),
    alert_on_portfolio_news: Boolean(document.getElementById("alPfNewsChk")?.checked),
    alert_on_portfolio_tranche: Boolean(document.getElementById("alPfTrancheChk")?.checked),
    alert_on_vn100_opportunity: Boolean(document.getElementById("alOppChk")?.checked),
    gsheets_webhook_url: document.getElementById("alGsheetsUrl")?.value.trim(),
    generic_webhook_url: document.getElementById("alGenericWebhook")?.value.trim(),
    telegram_chat_id: document.getElementById("alTgChatId")?.value.trim()
  };
  const pass = document.getElementById("alAppPassword")?.value.trim();
  if (pass) payload.app_password = pass;

  try {
    await apiJson("/api/alerts/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    document.getElementById("alAppPassword").value = "";
    await loadAlertsConfigAndLog();
    showToast(importJobHub ? "Đã nạp Gmail & App Password từ Job Hub local!" : "Đã lưu cấu hình cảnh báo & tích hợp!");
  } catch (err) {
    showToast("Lỗi lưu cấu hình: " + err.message);
  }
}

async function scanAlertsNowAction(sendReal = true) {
  showToast("Đang quét 250+ kênh tin VN + giá live các mã danh mục...");
  try {
    const res = await apiJson("/api/alerts/scan-now", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ portfolio: PORTFOLIO_STATE, send_notifications: sendReal })
    });
    await loadAlertsConfigAndLog();
    showToast(`Quét xong ${res.news_checked} tin: phát hiện ${res.fresh_alerts_sent} cảnh báo mới!`, 4500);
  } catch (err) {
    showToast("Lỗi quét cảnh báo: " + err.message);
  }
}

async function syncGsheetsNowAction() {
  const url = (document.getElementById("alGsheetsUrl")?.value || "").trim();
  try {
    await apiJson("/api/integrations/gsheets/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ webhook_url: url, symbol: CURRENT_SYMBOL, portfolio: PORTFOLIO_STATE })
    });
    showToast("Đã đồng bộ Danh mục, Tiền mặt & Mốc Mua/Bán lên Google Sheets!");
  } catch (err) {
    showToast("Google Sheets sync: " + err.message, 4500);
  }
}

// ============================================================================
// BOOT & EVENT BINDINGS
// ============================================================================

function resetAutoRefresh() {
  clearInterval(REFRESH_TIMER);
  const ms = Number(document.getElementById("refreshInterval")?.value || 30000);
  if (ms > 0) {
    REFRESH_TIMER = setInterval(() => {
      loadAnalysis(true, false);
      if (CURRENT_MAIN_TAB === "portfolio") loadPortfolioAnalysis(true);
    }, ms);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".main-tab-btn").forEach(btn => {
    btn.addEventListener("click", () => switchMainTab(btn.dataset.mainTab));
  });
  document.querySelectorAll("#proofTabBar .proof-tab-btn").forEach(btn => {
    btn.addEventListener("click", () => switchProofTab(btn.dataset.ptab));
  });

  document.getElementById("btnRefreshNow")?.addEventListener("click", () => {
    fetchVn100Board();
    loadAnalysis(false, false);
    if (CURRENT_MAIN_TAB === "portfolio") loadPortfolioAnalysis(false);
  });
  document.getElementById("refreshInterval")?.addEventListener("change", resetAutoRefresh);

  // Ticker Picker modal
  document.getElementById("btn-ticker-picker")?.addEventListener("click", () => {
    renderTickerModalList();
    document.getElementById("ticker-picker-backdrop")?.classList.add("open");
    document.getElementById("stockSearch")?.focus();
  });
  document.getElementById("close-ticker-picker-btn")?.addEventListener("click", () => {
    document.getElementById("ticker-picker-backdrop")?.classList.remove("open");
  });
  document.getElementById("stockSearch")?.addEventListener("input", renderTickerModalList);
  document.querySelectorAll("#tickerSortBtns .pill-btn").forEach(b => {
    b.addEventListener("click", () => {
      TICKER_SORT = b.dataset.sort;
      document.querySelectorAll("#tickerSortBtns .pill-btn").forEach(x => x.classList.toggle("active", x === b));
      renderTickerModalList();
    });
  });

  // Timeframe, Resolution, Groups, Chart Type
  document.querySelectorAll("#timeframeBtns .pill-btn").forEach(b => {
    b.addEventListener("click", () => {
      CURRENT_TF = b.dataset.tf;
      document.querySelectorAll("#timeframeBtns .pill-btn").forEach(x => x.classList.toggle("active", x === b));
      loadAnalysis(false, true);
    });
  });
  document.getElementById("resolutionSelect")?.addEventListener("change", e => { CURRENT_RES = e.target.value; loadAnalysis(false, true); });
  document.getElementById("numGroupsSelect")?.addEventListener("change", e => { CURRENT_GROUPS = Number(e.target.value) || 5; loadAnalysis(false, false); });
  document.querySelectorAll("#chartTypeBtns .pill-btn").forEach(b => {
    b.addEventListener("click", () => {
      CURRENT_CTYPE = b.dataset.ctype;
      document.querySelectorAll("#chartTypeBtns .pill-btn").forEach(x => x.classList.toggle("active", x === b));
      renderMainChart();
    });
  });

  // Searchable Indicator Picker controls
  document.getElementById("btnToggleIndPicker")?.addEventListener("click", () => {
    const pop = document.getElementById("indPickerPopover");
    if (pop) {
      pop.classList.toggle("hidden");
      if (!pop.classList.contains("hidden")) {
        renderIndicatorChecklist();
        document.getElementById("chartIndSearch")?.focus();
      }
    }
  });
  document.getElementById("chartIndSearch")?.addEventListener("input", renderIndicatorChecklist);
  document.querySelectorAll("#indGroupFilterRow .pill-btn").forEach(b => {
    b.addEventListener("click", () => {
      IND_GROUP_FILTER = b.dataset.indgrp || "all";
      document.querySelectorAll("#indGroupFilterRow .pill-btn").forEach(x => x.classList.toggle("active", x === b));
      renderIndicatorChecklist();
    });
  });
  document.getElementById("btnIndPresetDefault")?.addEventListener("click", () => {
    ACTIVE_INDICATORS.clear();
    CHART_IND_CATALOG.filter(x => x.def).forEach(x => ACTIVE_INDICATORS.add(x.key));
    renderIndicatorChecklist(); renderActiveIndicatorChips(); renderMainChart();
  });
  document.getElementById("btnIndEnableAllOverlays")?.addEventListener("click", () => {
    CHART_IND_CATALOG.filter(x => x.group === "overlay" || x.group === "signal").forEach(x => ACTIVE_INDICATORS.add(x.key));
    renderIndicatorChecklist(); renderActiveIndicatorChips(); renderMainChart();
  });
  document.getElementById("btnIndClearAll")?.addEventListener("click", () => {
    ACTIVE_INDICATORS.clear();
    renderIndicatorChecklist(); renderActiveIndicatorChips(); renderMainChart();
  });

  // Drawing Toolbar Controls
  document.querySelectorAll("#chartDrawToolbar .draw-tool-btn").forEach(b => {
    b.addEventListener("click", () => setDrawMode(b.dataset.drawmode));
  });
  document.getElementById("btnUndoLine")?.addEventListener("click", () => {
    const list = loadDrawingsForSymbol(CURRENT_SYMBOL);
    list.pop();
    SELECTED_DRAW_ID = null;
    saveDrawingsForSymbol(CURRENT_SYMBOL, list);
    renderMainChart();
  });
  document.getElementById("btnDeleteSelectedLine")?.addEventListener("click", () => {
    if (!SELECTED_DRAW_ID) return;
    const list = loadDrawingsForSymbol(CURRENT_SYMBOL).filter(x => x.id !== SELECTED_DRAW_ID);
    SELECTED_DRAW_ID = null;
    saveDrawingsForSymbol(CURRENT_SYMBOL, list);
    renderMainChart();
    showToast("Đã xóa đường vừa chọn.");
  });
  document.getElementById("btnClearLines")?.addEventListener("click", () => {
    SELECTED_DRAW_ID = null;
    saveDrawingsForSymbol(CURRENT_SYMBOL, []);
    renderMainChart();
    showToast(`Đã xóa sạch toàn bộ nét vẽ của ${CURRENT_SYMBOL}.`);
  });

  // Zoom buttons
  document.getElementById("btnZoomIn")?.addEventListener("click", () => {
    const obs = ANALYSIS_DATA?.observations || []; if (!obs.length) return;
    const s = CHART_ZOOM.startIdx, e = CHART_ZOOM.endIdx >= s ? CHART_ZOOM.endIdx : obs.length - 1;
    const span = Math.max(12, Math.floor((e - s) * 0.72));
    CHART_ZOOM.endIdx = e; CHART_ZOOM.startIdx = Math.max(0, e - span);
    renderMainChart();
  });
  document.getElementById("btnZoomOut")?.addEventListener("click", () => {
    const obs = ANALYSIS_DATA?.observations || []; if (!obs.length) return;
    const s = CHART_ZOOM.startIdx, e = CHART_ZOOM.endIdx >= s ? CHART_ZOOM.endIdx : obs.length - 1;
    const span = Math.min(obs.length - 1, Math.ceil((e - s) * 1.4));
    CHART_ZOOM.endIdx = e; CHART_ZOOM.startIdx = Math.max(0, e - span);
    renderMainChart();
  });
  document.getElementById("btnPanLeft")?.addEventListener("click", () => {
    const s = CHART_ZOOM.startIdx, e = CHART_ZOOM.endIdx;
    const delta = Math.max(3, Math.floor((e - s) * 0.25));
    const ns = Math.max(0, s - delta);
    CHART_ZOOM.endIdx = ns + (e - s); CHART_ZOOM.startIdx = ns;
    renderMainChart();
  });
  document.getElementById("btnPanRight")?.addEventListener("click", () => {
    const obs = ANALYSIS_DATA?.observations || []; if (!obs.length) return;
    const s = CHART_ZOOM.startIdx, e = CHART_ZOOM.endIdx >= s ? CHART_ZOOM.endIdx : obs.length - 1;
    const span = e - s, delta = Math.max(3, Math.floor(span * 0.25));
    const ne = Math.min(obs.length - 1, e + delta);
    CHART_ZOOM.endIdx = ne; CHART_ZOOM.startIdx = ne - span;
    renderMainChart();
  });
  document.getElementById("btnZoomReset")?.addEventListener("click", () => {
    const obs = ANALYSIS_DATA?.observations || [];
    CHART_ZOOM.startIdx = 0; CHART_ZOOM.endIdx = Math.max(0, obs.length - 1);
    renderMainChart();
  });

  document.getElementById("btnRetrainModel")?.addEventListener("click", retrainCurrentSymbol);
  document.getElementById("btnRunMegaTrainNow")?.addEventListener("click", runMegaTrainNow);
  document.getElementById("btnRunTimeMachine")?.addEventListener("click", runTimeMachine);
  setupMainChartEvents();

  // Portfolio bindings
  document.getElementById("btnSaveCashOnly")?.addEventListener("click", () => loadPortfolioAnalysis(false));
  document.getElementById("pfRiskSelect")?.addEventListener("change", () => loadPortfolioAnalysis(false));
  document.getElementById("btnPfAddHolding")?.addEventListener("click", addOrUpdateHolding);
  document.getElementById("btnPfResetDemo")?.addEventListener("click", () => {
    PORTFOLIO_STATE = {
      cash_vnd: 150000000,
      risk_profile: "balanced",
      holdings: [
        { symbol: "FPT", shares: 1200, avg_price: 46.5 },
        { symbol: "VCB", shares: 1500, avg_price: 57.0 },
        { symbol: "HPG", shares: 3000, avg_price: 25.8 }
      ]
    };
    document.getElementById("pfCashInput").value = "150000000";
    loadPortfolioAnalysis(false);
  });
  document.getElementById("btnPfSyncGsheets")?.addEventListener("click", () => {
    document.getElementById("alerts-modal-backdrop")?.classList.add("open");
    loadAlertsConfigAndLog();
  });
  document.getElementById("btnPfScanAlertsNow")?.addEventListener("click", () => scanAlertsNowAction(true));

  // News Hub modal
  const openNewsFn = () => {
    document.getElementById("news-hub-backdrop")?.classList.add("open");
    fetchGlobalVnNews(false);
  };
  document.getElementById("btn-open-news-hub")?.addEventListener("click", openNewsFn);
  document.getElementById("btnTickerOpenNewsHub")?.addEventListener("click", openNewsFn);
  document.getElementById("close-news-hub-btn")?.addEventListener("click", () => document.getElementById("news-hub-backdrop")?.classList.remove("open"));
  document.getElementById("btnForceNewsRefresh")?.addEventListener("click", () => fetchGlobalVnNews(true));
  document.getElementById("btnNewsTriggerAlertScan")?.addEventListener("click", () => scanAlertsNowAction(true));
  document.getElementById("newsSearchInput")?.addEventListener("input", renderNewsHubList);
  document.querySelectorAll("#newsFilterPills .pill-btn").forEach(b => {
    b.addEventListener("click", () => {
      NEWS_FILTER = b.dataset.nf;
      document.querySelectorAll("#newsFilterPills .pill-btn").forEach(x => x.classList.toggle("active", x === b));
      renderNewsHubList();
    });
  });

  // Alerts & Google Sheets modal
  async function loadCloudRegimeStrip() {
    const el = document.getElementById("alRegimeStatusStrip");
    if (!el) return;
    el.textContent = "Đang quét 100 mã VN100 & 8 quy luật sập...";
    try {
      const r = await apiJson("/api/market/regime");
      const reg = r.regime || {};
      const cnt = r.counts || {};
      const nearTotal = (cnt.in_buy_zone || 0) + (cnt.near_buy_5pct || 0);
      el.innerHTML = `Rủi ro Sập: <strong>${Number(reg.crash_risk_score || 0).toFixed(1)}/100</strong> • Sóng Tăng: <strong>${Number(reg.rally_opportunity_score || 0).toFixed(1)}/100</strong> • Vùng mua ≤5%: <strong>${nearTotal} mã</strong>`;
    } catch (err) {
      el.textContent = "Chưa tải được radar thị trường.";
    }
  }
  async function triggerCloudEmailDigest(mode, label) {
    showToast(`Đang quét toàn bộ 100 mã VN100 & gửi ${label}...`, 4000);
    try {
      const r = await apiJson("/api/email/send-digest", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode, dry_run: false, force: true })
      });
      const em = r.email_result || {};
      if (em.ok) {
        showToast(`✔ Đã gửi ${label} thành công (${r.elapsed_sec}s)!`, 5000);
      } else if (mode === "intraday" && Number(r.fresh_events_count || 0) === 0) {
        showToast(`Đã quét 100 mã (${r.elapsed_sec}s): chưa có biến động khẩn mới.`, 4500);
      } else {
        showToast(`Hoàn tất (${r.elapsed_sec}s) — Email: ${em.error || "đã bỏ qua"}`, 5000);
      }
      loadCloudRegimeStrip();
    } catch (err) {
      showToast(`Lỗi ${label}: ${err.message}`, 5000);
    }
  }
  document.getElementById("btn-open-alerts-modal")?.addEventListener("click", () => {
    loadAlertsConfigAndLog();
    loadCloudRegimeStrip();
    document.getElementById("alerts-modal-backdrop")?.classList.add("open");
  });
  document.getElementById("btnSendMorningEmail")?.addEventListener("click", () => triggerCloudEmailDigest("morning", "Báo Sáng VN100"));
  document.getElementById("btnSendEodEmail")?.addEventListener("click", () => triggerCloudEmailDigest("eod", "Báo cáo Lãi/Lỗ EOD"));
  document.getElementById("btnScan100NearBuy")?.addEventListener("click", () => triggerCloudEmailDigest("intraday", "Radar Khẩn 100 Mã (≤5%)"));
  document.getElementById("close-alerts-btn")?.addEventListener("click", () => document.getElementById("alerts-modal-backdrop")?.classList.remove("open"));
  document.getElementById("btnImportJobHubGmail")?.addEventListener("click", () => saveAlertsConfigAction(true));
  document.getElementById("btnSaveAlertConfig")?.addEventListener("click", () => saveAlertsConfigAction(false));
  document.getElementById("btnSendTestEmail")?.addEventListener("click", async () => {
    showToast("Đang gửi email test qua Gmail SMTP...");
    try {
      const r = await apiJson("/api/alerts/test-email", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: CURRENT_SYMBOL })
      });
      showToast(`Đã gửi Mail Test thành công tới ${r.to}!`, 4500);
    } catch (err) {
      showToast("Gửi mail thất bại: " + err.message, 5000);
    }
  });
  document.getElementById("btnScanAlertsManual")?.addEventListener("click", () => scanAlertsNowAction(true));
  document.getElementById("btnSyncGsheetsNow")?.addEventListener("click", syncGsheetsNowAction);
  document.getElementById("btnCopyAppsScript")?.addEventListener("click", async () => {
    try {
      const d = await apiJson("/api/integrations/gsheets/script");
      await navigator.clipboard?.writeText(d.script || "");
      showToast("Đã copy toàn bộ Google Apps Script (.gs)! Dán vào Tiện ích mở rộng -> Apps Script trên Google Sheets.");
    } catch (err) {
      showToast("Lỗi copy script: " + err.message);
    }
  });

  // Backdrop click / Escape / Delete line shortcuts
  ["ticker-picker-backdrop", "news-hub-backdrop", "alerts-modal-backdrop"].forEach(id => {
    document.getElementById(id)?.addEventListener("click", e => {
      if (e.target && e.target.id === id) e.target.classList.remove("open");
    });
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      ["ticker-picker-backdrop", "news-hub-backdrop", "alerts-modal-backdrop"].forEach(id => {
        document.getElementById(id)?.classList.remove("open");
      });
    } else if ((e.key === "Delete" || e.key === "Backspace") && SELECTED_DRAW_ID && document.activeElement?.tagName !== "INPUT") {
      const list = loadDrawingsForSymbol(CURRENT_SYMBOL).filter(x => x.id !== SELECTED_DRAW_ID);
      SELECTED_DRAW_ID = null;
      saveDrawingsForSymbol(CURRENT_SYMBOL, list);
      renderMainChart();
      showToast("Đã xóa đường vẽ bằng phím Delete.");
    }
  });

  // Boot initial fetches & start continuous 5-second live news polling
  await loadPortfolioStateFromServer();
  fetchVn100Board();
  renderIndicatorChecklist();
  renderActiveIndicatorChips();
  loadAnalysis(false, true);
  loadPortfolioAnalysis(true);
  fetchGlobalVnNews(false);
  loadAlertsConfigAndLog();
  resetAutoRefresh();
  clearInterval(NEWS_5S_TIMER);
  NEWS_5S_TIMER = setInterval(() => fetchGlobalVnNews(false), 5000);
});
