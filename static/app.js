/**
 * VN100 Linear Quant & Grouped Quartile Analyzer - Frontend Controller & Chart Renderer
 */

const state = {
  vn100: [],
  boardProof: null,
  selectedSymbol: 'FPT',
  timeframe: '1M',
  resolution: 'AUTO',
  numGroups: 5,
  priceField: 'close',
  chartType: 'candle',
  searchQuery: '',
  sortBy: 'symbol',
  refreshMs: 5000,
  refreshTimer: null,
  analysis: null,
  hoverIdx: -1,
  zoom: {
    viewStart: 0,
    viewEnd: -1,
    isDragging: false,
    dragStartX: 0,
    dragStartViewStart: 0,
    dragStartViewEnd: 0,
  },
  layers: {
    linear: true,
    channel: true,
    sr: true,
    signals: true,
    zones: true,
    quartiles: true,
    mean: true,
    allTfs: false,
  },
};

const TF_COLORS = {
  '1W': '#a78bfa',
  '1M': '#38bdf8',
  '3M': '#10b981',
  '6M': '#f472b6',
  '1Y': '#fbbf24',
};

function fmtPrice(v, decimals = 2) {
  if (v === null || v === undefined || Number.isNaN(v)) return '--';
  return Number(v).toFixed(decimals);
}

function fmtVol(v) {
  if (!v && v !== 0) return '--';
  if (v >= 1_000_000) return (v / 1_000_000).toFixed(2) + 'M';
  if (v >= 1_000) return (v / 1_000).toFixed(1) + 'K';
  return Number(v).toLocaleString('vi-VN');
}

function getVnPriceClass(price, ref, ceil, floor) {
  if (!price || !ref) return 'c-ref';
  if (ceil && price >= ceil - 0.001) return 'c-ceil';
  if (floor && price <= floor + 0.001) return 'c-floor';
  if (price > ref + 0.001) return 'c-up';
  if (price < ref - 0.001) return 'c-down';
  return 'c-ref';
}

function showError(msg) {
  const toast = document.getElementById('errorToast');
  toast.textContent = msg;
  toast.classList.remove('hidden');
  setTimeout(() => toast.classList.add('hidden'), 5000);
}

async function fetchVn100List() {
  try {
    const res = await fetch('/api/vn100');
    const json = await res.json();
    if (!json.ok) throw new Error(json.error || 'Lỗi tải danh sách VN100');
    state.vn100 = json.stocks || [];
    state.boardProof = json.proof;
    document.getElementById('vn100Count').textContent = state.vn100.length;
    renderStockList();
  } catch (err) {
    showError('Không tải được rổ VN100: ' + err.message);
  }
}

function renderStockList() {
  const container = document.getElementById('stockList');
  const q = state.searchQuery.trim().toLowerCase();

  let list = state.vn100.filter((s) => {
    if (!q) return true;
    return (
      s.symbol.toLowerCase().includes(q) ||
      (s.company_vi && s.company_vi.toLowerCase().includes(q)) ||
      (s.company_en && s.company_en.toLowerCase().includes(q))
    );
  });

  if (state.sortBy === 'symbol') {
    list.sort((a, b) => a.symbol.localeCompare(b.symbol));
  } else if (state.sortBy === 'change_pct') {
    list.sort((a, b) => (b.change_pct || 0) - (a.change_pct || 0));
  } else if (state.sortBy === 'total_vol') {
    list.sort((a, b) => (b.total_vol || 0) - (a.total_vol || 0));
  }

  if (!list.length) {
    container.innerHTML = '<div class="loading-placeholder">Không tìm thấy mã phù hợp trong VN100</div>';
    return;
  }

  container.innerHTML = list
    .map((s) => {
      const cls = getVnPriceClass(s.price, s.ref_price, s.ceiling, s.floor);
      const active = s.symbol === state.selectedSymbol ? 'active' : '';
      const sign = s.change_pct > 0 ? '+' : '';
      return `
        <div class="stock-item ${active}" data-symbol="${s.symbol}">
          <div class="stock-item-left">
            <span class="stock-sym ${cls}">${s.symbol}</span>
            <span class="stock-name" title="${s.company_vi}">${s.company_vi || s.company_en || ''}</span>
          </div>
          <div class="stock-item-right">
            <div class="stock-price ${cls}">${fmtPrice(s.price)}</div>
            <div class="stock-pct ${cls}">${sign}${fmtPrice(s.change_pct)}%</div>
          </div>
        </div>
      `;
    })
    .join('');

  container.querySelectorAll('.stock-item').forEach((el) => {
    el.addEventListener('click', () => {
      const sym = el.getAttribute('data-symbol');
      if (sym && sym !== state.selectedSymbol) {
        state.selectedSymbol = sym;
        renderStockList();
        loadAnalysis(false, true);
      }
    });
  });
}

async function loadAnalysis(silent = false, resetZoom = false) {
  const params = new URLSearchParams({
    symbol: state.selectedSymbol,
    timeframe: state.timeframe,
    resolution: state.resolution,
    num_groups: String(state.numGroups),
    price_field: state.priceField,
  });

  try {
    const res = await fetch('/api/analyze?' + params.toString());
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'Lỗi phân tích dữ liệu');
    const prevN = state.analysis && state.analysis.observations ? state.analysis.observations.length : 0;
    state.analysis = data;
    const newN = (data.observations && data.observations.length) || 0;
    if (resetZoom || state.zoom.viewEnd < 0 || state.zoom.viewEnd >= newN || prevN === 0) {
      resetChartZoom(false);
    } else if (newN > prevN && state.zoom.viewEnd === prevN - 1) {
      // Stick to right edge if new live bar arrives while user was anchored at latest bar
      const span = state.zoom.viewEnd - state.zoom.viewStart;
      state.zoom.viewEnd = newN - 1;
      state.zoom.viewStart = Math.max(0, state.zoom.viewEnd - span);
    }
    updateQuoteInSidebar(data.quote);
    renderAll();
  } catch (err) {
    if (!silent) showError(err.message);
  }
}

function updateQuoteInSidebar(quote) {
  if (!quote) return;
  const idx = state.vn100.findIndex((s) => s.symbol === quote.symbol);
  if (idx >= 0) {
    state.vn100[idx] = quote;
    renderStockList();
  }
}

function renderAll() {
  const d = state.analysis;
  if (!d) return;

  document.getElementById('lastUpdatedTime').textContent = d.generated_at;
  renderHero(d);
  renderKpis(d);
  renderMainChart();
  renderZoneSummaryBar(d.grouped_stats);
  renderSupportResistanceSection(d);
  renderScientificSignalsSection(d);
  renderRegressionDetails(d);
  renderGroupedDetails(d);
  renderProofSection(d);
}

function renderScientificSignalsSection(d) {
  const sci = d.scientific_signals;
  if (!sci) return;

  const tp = sci.trade_plan;
  const st = sci.stats;
  const badge = document.getElementById('tradeStanceBadge');
  badge.textContent = tp.stance;
  if (tp.stance_code === 'BUY_ZONE') {
    badge.style.color = '#34d399';
    badge.style.borderColor = 'rgba(16,185,129,0.5)';
  } else if (tp.stance_code === 'SELL_ZONE') {
    badge.style.color = '#fb7185';
    badge.style.borderColor = 'rgba(244,63,94,0.5)';
  } else {
    badge.style.color = '#fbbf24';
    badge.style.borderColor = 'rgba(245,158,11,0.45)';
  }

  document.getElementById('tradePlanGrid').innerHTML = `
    <div class="trade-plan-card" style="border-color:rgba(16,185,129,0.4);">
      <div class="kpi-title">Vùng Mua Khoa Học (Q1)</div>
      <div class="mono c-green" style="font-size:16px; font-weight:800;">${fmtPrice(tp.optimal_buy)}</div>
      <div class="muted-label mono">Biên Q1: [${fmtPrice(tp.buy_zone[0])} – ${fmtPrice(tp.buy_zone[1])}]</div>
    </div>
    <div class="trade-plan-card" style="border-color:rgba(245,158,11,0.45);">
      <div class="kpi-title">Chốt lời 1 (Dải Siêu Hẹp Q2)</div>
      <div class="mono c-amber" style="font-size:16px; font-weight:800;">[${fmtPrice(tp.target_q2_narrow[0])} – ${fmtPrice(tp.target_q2_narrow[1])}]</div>
      <div class="muted-label mono">Tâm cân bằng Trung vị Me</div>
    </div>
    <div class="trade-plan-card" style="border-color:rgba(244,63,94,0.45);">
      <div class="kpi-title">Chốt lời 2 / Điểm Bán (Q3)</div>
      <div class="mono c-rose" style="font-size:16px; font-weight:800;">${fmtPrice(tp.target_q3_zone[0])} → ${fmtPrice(tp.target_q3_zone[1])}</div>
      <div class="muted-label mono">R/R (Q1→Q3) = 1:${tp.risk_reward.toFixed(2)}</div>
    </div>
    <div class="trade-plan-card">
      <div class="kpi-title">Cắt Lỗ (1.5 × ATR) &amp; VaR 95%</div>
      <div class="mono c-down" style="font-size:16px; font-weight:800;">${fmtPrice(tp.stop_loss)}</div>
      <div class="muted-label mono">ATR=${st.atr.toFixed(2)} • VaR95=${st.var_95_pct.toFixed(2)}%</div>
    </div>
    <div class="trade-plan-card">
      <div class="kpi-title">Xác Suất Bayes &amp; Half-Kelly</div>
      <div class="mono accent-cyan" style="font-size:16px; font-weight:800;">P(Tăng|Q1): ${st.bayes_p_buy_q1.toFixed(1)}%</div>
      <div class="muted-label mono">P(Giảm|Q3): ${st.bayes_p_sell_q3.toFixed(1)}% • Vốn: ${tp.half_kelly_pct.toFixed(1)}% NAV</div>
    </div>
    <div class="trade-plan-card">
      <div class="kpi-title">Số Tín Hiệu Đã Xác Thực</div>
      <div class="mono" style="font-size:16px; font-weight:800;"><span class="c-green">${st.buy_count} Mua</span> / <span class="c-rose">${st.sell_count} Bán</span></div>
      <div class="muted-label mono">Winrate Q1: ${st.buy_win_rate_pct.toFixed(1)}% • Q3: ${st.sell_win_rate_pct.toFixed(1)}%</div>
    </div>
  `;

  document.getElementById('methodsResearchGrid').innerHTML = (sci.methods_research || [])
    .map(
      (m) => `
      <div class="method-card">
        <div class="method-title">${m.title}</div>
        <div class="method-formula">${m.formula}</div>
        <div class="method-metric">${m.metric_text}</div>
        <div class="method-rule">${m.rule}</div>
      </div>
    `
    )
    .join('');

  const tbody = document.getElementById('signalsTableBody');
  const sigs = [...(sci.signals || [])].reverse();
  if (!sigs.length) {
    tbody.innerHTML =
      '<tr><td colspan="9" class="loading-placeholder">Trong khung thời gian ngắn này chưa có phiên nào hội tụ đủ ≥ 60/100 điểm khoa học (hãy thử mốc 3M, 6M hoặc 1Y).</td></tr>';
    return;
  }

  tbody.innerHTML = sigs
    .map((s) => {
      const isBuy = s.type === 'BUY_Q1';
      const badgeCls = isBuy ? 'sig-badge-buy' : 'sig-badge-sell';
      const fwd3Cls = (isBuy ? s.fwd_3d_pct > 0 : s.fwd_3d_pct < 0) ? 'c-up' : 'c-down';
      const fwd5Cls = (isBuy ? s.fwd_5d_pct > 0 : s.fwd_5d_pct < 0) ? 'c-up' : 'c-down';
      const fwdHtml = s.is_evaluated
        ? `<span class="${fwd3Cls}">${s.fwd_3d_pct >= 0 ? '+' : ''}${s.fwd_3d_pct.toFixed(2)}%</span> / <span class="${fwd5Cls}">${s.fwd_5d_pct >= 0 ? '+' : ''}${s.fwd_5d_pct.toFixed(2)}%</span>`
        : '<span class="accent-cyan">Phiên hiện tại</span>';
      return `
        <tr>
          <td><span class="${badgeCls}">${s.label}</span></td>
          <td class="mono">${s.date} (x=${s.x})</td>
          <td class="mono"><strong>${fmtPrice(s.price)}</strong></td>
          <td class="mono"><strong class="accent-cyan">${s.score}/100</strong></td>
          <td class="mono">${s.z_reg >= 0 ? '+' : ''}${s.z_reg.toFixed(2)}σ</td>
          <td class="mono">${s.rsi.toFixed(1)}</td>
          <td class="mono">CLV ${s.clv.toFixed(2)} | V ${s.z_vol >= 0 ? '+' : ''}${s.z_vol.toFixed(1)}σ</td>
          <td class="mono">${fwdHtml}</td>
          <td style="white-space:normal; min-width:260px;">${(s.reasons || []).join(' • ')}</td>
        </tr>
      `;
    })
    .join('');
}

function renderSupportResistanceSection(d) {
  const sr = d.support_resistance;
  if (!sr) return;

  const badge = document.getElementById('srSummaryBadge');
  badge.textContent = `Cửa sổ Pivot w=${sr.window} • Dung sai ±${sr.tolerance.toFixed(2)} • Đỉnh ${fmtPrice(sr.period_high)} / Đáy ${fmtPrice(sr.period_low)}`;

  const cardsEl = document.getElementById('srCardsGrid');
  const ordered = [...sr.resistances.slice().reverse(), ...sr.supports];
  cardsEl.innerHTML = ordered
    .map((lv) => {
      const isSup = lv.type === 'SUPPORT';
      const cls = isSup ? 'c-up' : 'c-rose';
      const cardCls = isSup ? 'sr-card-sup' : 'sr-card-res';
      const sign = lv.distance_pct > 0 ? '+' : '';
      return `
        <div class="sr-card ${cardCls}">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <strong class="${cls}">${lv.name}</strong>
            <span class="mono ${cls}" style="font-size:11px;">${sign}${lv.distance_pct.toFixed(2)}%</span>
          </div>
          <div class="mono ${cls}" style="font-size:16px; font-weight:800; margin:2px 0;">${fmtPrice(lv.price)}</div>
          <div class="muted-label mono">Vùng [${fmtPrice(lv.zone_low)} – ${fmtPrice(lv.zone_high)}]</div>
          <div class="muted-label">${lv.touches} lần chạm • ${lv.strength_label}</div>
        </div>
      `;
    })
    .join('');

  const tbody = document.getElementById('srTableBody');
  tbody.innerHTML = ordered
    .map((lv) => {
      const isSup = lv.type === 'SUPPORT';
      const cls = isSup ? 'c-up' : 'c-rose';
      const barColor = isSup ? '#22c55e' : '#f43f5e';
      const sign = lv.distance_pct > 0 ? '+' : '';
      return `
        <tr>
          <td class="mono"><strong class="${cls}">${lv.code}</strong></td>
          <td><span class="q-badge" style="background:${barColor}22; color:${barColor};">${isSup ? 'Hỗ trợ' : 'Kháng cự'}</span></td>
          <td class="mono ${cls}"><strong>${fmtPrice(lv.price)}</strong></td>
          <td class="mono">[${fmtPrice(lv.zone_low)} ; ${fmtPrice(lv.zone_high)}]</td>
          <td class="mono ${cls}">${sign}${lv.distance_abs.toFixed(2)} (${sign}${lv.distance_pct.toFixed(2)}%)</td>
          <td class="mono">${lv.touches} lần (${lv.pivot_hits} pivot)</td>
          <td class="mono">${lv.last_touch_date}</td>
          <td>
            <span class="sr-strength-bar"><span class="sr-strength-fill" style="width:${lv.strength_score}%; background:${barColor};"></span></span>
            <span class="mono">${lv.strength_score}% (${lv.strength_label})</span>
          </td>
        </tr>
      `;
    })
    .join('');
}

function renderHero(d) {
  const q = d.quote;
  const cls = getVnPriceClass(q.price, q.ref_price, q.ceiling, q.floor);

  document.getElementById('heroSymbol').textContent = q.symbol;
  document.getElementById('heroSymbol').className = 'hero-symbol ' + cls;
  document.getElementById('heroExchange').textContent = q.exchange;
  document.getElementById('heroSession').textContent = 'Phiên: ' + (q.session || 'Đóng cửa');
  document.getElementById('heroZoneBadge').textContent = d.grouped_stats.current_zone_short;
  document.getElementById('heroCompany').textContent = q.company_vi || q.company_en;
  document.getElementById('heroIsin').textContent = q.isin || '--';
  document.getElementById('heroFloor').textContent = fmtPrice(q.floor);
  document.getElementById('heroRef').textContent = fmtPrice(q.ref_price);
  document.getElementById('heroCeil').textContent = fmtPrice(q.ceiling);

  const priceEl = document.getElementById('heroPrice');
  priceEl.textContent = fmtPrice(q.price);
  priceEl.className = 'hero-price ' + cls;

  const sign = q.change > 0 ? '+' : '';
  const chgEl = document.getElementById('heroChange');
  chgEl.textContent = `${sign}${fmtPrice(q.change)} (${sign}${fmtPrice(q.change_pct)}%)`;
  chgEl.className = 'hero-change ' + cls;

  document.getElementById('heroOpen').textContent = fmtPrice(q.open || q.ref_price);
  document.getElementById('heroHigh').textContent = fmtPrice(q.high || q.price);
  document.getElementById('heroLow').textContent = fmtPrice(q.low || q.price);
  document.getElementById('heroVol').textContent = fmtVol(q.total_vol);
}

function renderKpis(d) {
  const reg = d.regression;
  const grp = d.grouped_stats;

  document.getElementById('kpiTfLabel').textContent = d.timeframe;
  document.getElementById('kpiEquation').textContent = reg.equation_short;
  document.getElementById('kpiSlopeDesc').textContent =
    `${reg.trend_label} • a = ${reg.a >= 0 ? '+' : ''}${reg.a.toFixed(4)}/phiên • R² = ${(reg.r_squared * 100).toFixed(1)}%`;

  document.getElementById('kpiQ1').textContent = fmtPrice(grp.q1);
  document.getElementById('kpiQ1Interval').textContent =
    `Nhóm chứa Q1: ${grp.quartile_details.Q1.group_label}`;

  document.getElementById('kpiQ2').textContent = fmtPrice(grp.q2);
  document.getElementById('kpiQ2Interval').textContent = grp.q2_narrow_band
    ? `Dải siêu hẹp Q2: [${fmtPrice(grp.q2_narrow_band[0])}–${fmtPrice(grp.q2_narrow_band[1])}]`
    : `Nhóm chứa Q2: ${grp.quartile_details.Q2.group_label}`;

  document.getElementById('kpiQ3').textContent = fmtPrice(grp.q3);
  document.getElementById('kpiQ3Interval').textContent =
    `Nhóm chứa Q3: ${grp.quartile_details.Q3.group_label}`;

  document.getElementById('kpiMean').textContent = fmtPrice(grp.grouped_mean);
  document.getElementById('kpiExactMean').textContent =
    `Trung bình cộng (x̄ chính xác): ${fmtPrice(grp.exact_mean)}`;
}

function renderZoneSummaryBar(grp) {
  const container = document.getElementById('zoneSummaryBar');
  container.innerHTML = grp.zones
    .map(
      (z) => `
      <div class="zone-chip" style="background:${z.color}; border-color:${z.border_color}55;">
        <span style="font-weight:700; color:${z.border_color};">${z.name}</span>
        <span class="mono" style="font-size:12px;">[${fmtPrice(z.min)} → ${fmtPrice(z.max)}] • ${z.count}/${grp.n} phiên</span>
      </div>
    `
    )
    .join('');
}

function renderRegressionDetails(d) {
  const reg = d.regression;
  document.getElementById('regR2Badge').textContent = `R² = ${reg.r_squared.toFixed(4)} | r = ${reg.pearson_r.toFixed(4)}`;
  document.getElementById('eqTfName').textContent = `${d.timeframe_label} (${d.timeframe}, n = ${reg.n})`;
  document.getElementById('eqHeroFormula').textContent = reg.equation;

  const dirText =
    reg.a >= 0
      ? `Hệ số góc dương (a = +${reg.a.toFixed(5)}): Trung bình mỗi mốc thời gian x tăng 1 đơn vị, giá kỳ vọng tăng ${(reg.a * 1000).toFixed(1)} VNĐ/cổ phiếu.`
      : `Hệ số góc âm (a = ${reg.a.toFixed(5)}): Trung bình mỗi mốc thời gian x tăng 1 đơn vị, giá kỳ vọng giảm ${(Math.abs(reg.a) * 1000).toFixed(1)} VNĐ/cổ phiếu.`;

  document.getElementById('eqMeaning').textContent = dirText;

  document.getElementById('regressionSteps').innerHTML = `
    <div><strong>Minh chứng tính hệ số góc a và tung độ gốc b (Phương pháp Bình phương Tối thiểu OLS):</strong></div>
    <div>• Tập mẫu: <code>n = ${reg.n}</code> | <code>x̄ = ${reg.x_bar.toFixed(2)}</code> | <code>ȳ = ${reg.y_bar.toFixed(4)}</code></div>
    <div>• Tổng thống kê: <code>Σx = ${reg.sum_x.toFixed(0)}</code> | <code>Σy = ${reg.sum_y.toFixed(2)}</code> | <code>Σxy = ${reg.sum_xy.toFixed(2)}</code> | <code>Σx² = ${reg.sum_x2.toFixed(0)}</code></div>
    <div>• <code>S_xx = Σx² - (Σx)²/n = ${reg.s_xx.toFixed(4)}</code> | <code>S_xy = Σxy - (Σx·Σy)/n = ${reg.s_xy.toFixed(4)}</code></div>
    <div>• <code>a = S_xy / S_xx = ${reg.s_xy.toFixed(4)} / ${reg.s_xx.toFixed(4)} = ${reg.a.toFixed(6)}</code></div>
    <div>• <code>b = ȳ - a·x̄ = ${reg.y_bar.toFixed(4)} - (${reg.a.toFixed(6)})·(${reg.x_bar.toFixed(2)}) = ${reg.b.toFixed(4)}</code></div>
    <div>• Giá trị đường hồi quy: Đầu kỳ <code>ŷ(0) = ${reg.start_hat.toFixed(2)}</code> → Hiện tại <code>ŷ(${reg.n - 1}) = ${reg.end_hat.toFixed(2)}</code> (Thực tế: <code>${reg.last_actual.toFixed(2)}</code>, độ lệch <code>${reg.last_residual >= 0 ? '+' : ''}${reg.last_residual.toFixed(2)}</code>) → Dự báo phiên kế <code>ŷ(${reg.n}) = ${reg.next_hat.toFixed(2)}</code></div>
  `;

  const tbody = document.getElementById('multiTfBody');
  tbody.innerHTML = ['1W', '1M', '3M', '6M', '1Y']
    .map((key) => {
      const m = d.multi_timeframe[key];
      if (!m) return '';
      const isAct = key === d.timeframe ? 'active-row' : '';
      const slopeCls = m.a > 0.005 ? 'c-up' : m.a < -0.005 ? 'c-down' : 'c-ref';
      return `
        <tr class="${isAct}">
          <td><strong>${m.label} (${key})</strong></td>
          <td class="mono">${m.n}</td>
          <td class="mono accent-cyan">${m.equation_short}</td>
          <td class="mono ${slopeCls}">${m.a >= 0 ? '+' : ''}${m.a.toFixed(5)}</td>
          <td class="mono">${m.r_squared.toFixed(3)}</td>
          <td class="${slopeCls}">${m.trend_label}</td>
          <td class="mono">${fmtPrice(m.next_hat)}</td>
        </tr>
      `;
    })
    .join('');
}

function renderGroupedDetails(d) {
  const grp = d.grouped_stats;
  document.getElementById('iqrBadge').textContent = `IQR (Q3 - Q1) = ${grp.iqr.toFixed(2)}`;

  const qCards = document.getElementById('quartileIntervalCards');
  const cardDefs = [
    { key: 'Q1', color: '#10b981', name: 'Khoảng Q1 (25%)' },
    { key: 'Q2', color: '#f59e0b', name: 'Trung vị Q2 = Me (50%)' },
    { key: 'Q3', color: '#f43f5e', name: 'Khoảng Q3 (75%)' },
  ];
  qCards.innerHTML = cardDefs
    .map((cd) => {
      const qd = grp.quartile_details[cd.key];
      return `
        <div class="q-detail-card" style="border-color:${cd.color}55;">
          <div class="q-tag" style="color:${cd.color};">${cd.name}</div>
          <div class="q-val" style="color:${cd.color};">${fmtPrice(qd.value)}</div>
          <div class="q-grp">Nhóm ${qd.group_index}: <code>${qd.group_label}</code></div>
          <div class="q-grp">Vị trí r·n/4 = <code>${qd.position}</code> (cf₋₁=${qd.cf_prev}, nₘ=${qd.n_m})</div>
        </div>
      `;
    })
    .join('');

  const tbody = document.getElementById('groupedTableBody');
  tbody.innerHTML = grp.groups
    .map((g) => {
      const badges = g.quartile_tags
        .map((tag) => `<span class="q-badge q-badge-${tag}">${tag}</span>`)
        .join('');
      return `
        <tr class="${g.quartile_tags.length ? 'active-row' : ''}">
          <td class="mono">Nhóm ${g.index}</td>
          <td class="mono">${g.label}</td>
          <td class="mono">${g.midpoint.toFixed(3)}</td>
          <td class="mono"><strong>${g.freq}</strong></td>
          <td class="mono">${g.rel_freq_pct.toFixed(1)}%</td>
          <td class="mono">${g.cum_freq}</td>
          <td>${badges || '<span class="muted-label">—</span>'}</td>
        </tr>
      `;
    })
    .join('');

  const q1d = grp.quartile_details.Q1;
  const q2d = grp.quartile_details.Q2;
  const q3d = grp.quartile_details.Q3;
  document.getElementById('groupedFormulaSteps').innerHTML = `
    <div><strong>Công thức tính Mẫu số liệu Ghép nhóm (n = ${grp.n}, k = ${grp.k} nhóm, độ dài h = ${grp.class_width.toFixed(3)}):</strong></div>
    <div>• Số trung bình ghép nhóm: <code>x̄ = (1/n)·Σ(nⱼ·cⱼ) = ${grp.grouped_mean.toFixed(4)}</code> (Trung bình chính xác từng phiên: <code>${grp.exact_mean.toFixed(4)}</code>)</div>
    <div>• <strong>Q1</strong> ∈ Nhóm ${q1d.group_index} <code>${q1d.group_label}</code>: <code>Q1 = ${q1d.formula_step}</code></div>
    <div>• <strong>Q2 (Trung vị Me)</strong> ∈ Nhóm ${q2d.group_index} <code>${q2d.group_label}</code>: <code>Q2 = ${q2d.formula_step}</code></div>
    <div>• <strong>Q3</strong> ∈ Nhóm ${q3d.group_index} <code>${q3d.group_label}</code>: <code>Q3 = ${q3d.formula_step}</code></div>
  `;

  renderHistogramCanvas(grp);
}

function renderProofSection(d) {
  const p = d.proof;
  const ssi = p.ssi_history;
  const ent = p.entrade_history;
  const board = p.board_api;
  const cc = p.cross_check;

  document.getElementById('apiProofDetails').innerHTML = `
    <div class="proof-row"><span>Bảng giá Live VN100:</span><strong>${board.source} (${board.status} • ${board.latency_ms}ms)</strong></div>
    <div class="proof-url">${board.url}</div>
    <div class="proof-row"><span>Dữ liệu lịch sử chính:</span><strong>${p.primary_history_source} (${ssi.bars} nến • ${ssi.latency_ms}ms)</strong></div>
    <div class="proof-url">${ssi.url}</div>
    <div class="proof-row"><span>Đối chiếu chéo Entrade/DNSE:</span><strong>${ent.ok ? `HTTP ${ent.status} (${ent.bars} nến • ${ent.latency_ms}ms)` : ent.error}</strong></div>
    <div class="proof-row"><span>Kết quả đối chiếu giá:</span><strong class="c-teal">${cc.note || 'Đã xác thực'}</strong></div>
    <div class="proof-row"><span>Thời gian đồng bộ Server:</span><strong class="mono">${d.generated_at}</strong></div>
  `;

  const q = d.quote;
  const bidsHtml = (q.bids || [])
    .map(
      (b) => `
      <div class="ob-row">
        <span class="c-up">Mua ${b.level}: ${fmtPrice(b.price)}</span>
        <span>${fmtVol(b.vol)}</span>
      </div>
    `
    )
    .join('');

  const asksHtml = (q.asks || [])
    .map(
      (a) => `
      <div class="ob-row">
        <span class="c-down">Bán ${a.level}: ${fmtPrice(a.price)}</span>
        <span>${fmtVol(a.vol)}</span>
      </div>
    `
    )
    .join('');

  document.getElementById('orderbookBox').innerHTML = `
    <div>
      <div class="ob-col-title">Dư Mua Tốt Nhất</div>
      ${bidsHtml}
    </div>
    <div>
      <div class="ob-col-title">Dư Bán Tốt Nhất</div>
      ${asksHtml}
    </div>
  `;

  document.getElementById('rawJsonPre').textContent = JSON.stringify(
    {
      symbol: d.symbol,
      timeframe: d.timeframe,
      generated_at: d.generated_at,
      quote: d.quote,
      regression: { ...d.regression, y_hat: `[${d.regression.y_hat.length} points]` },
      grouped_stats: d.grouped_stats,
      proof: d.proof,
    },
    null,
    2
  );

  const obsBody = document.getElementById('observationsBody');
  const rows = [...d.observations].reverse();
  obsBody.innerHTML = rows
    .map((r) => {
      const resCls = r.residual >= 0 ? 'c-up' : 'c-down';
      const liveTag = r.is_live ? ' <span class="q-badge q-badge-Q1">LIVE</span>' : '';
      return `
        <tr>
          <td class="mono">x = ${r.x}</td>
          <td class="mono">${r.datetime}${liveTag}</td>
          <td class="mono">${fmtPrice(r.o)}</td>
          <td class="mono">${fmtPrice(r.h)}</td>
          <td class="mono">${fmtPrice(r.l)}</td>
          <td class="mono"><strong>${fmtPrice(r.c)}</strong></td>
          <td class="mono accent-cyan">${fmtPrice(r.y)}</td>
          <td class="mono">${fmtPrice(r.y_hat)}</td>
          <td class="mono ${resCls}">${r.residual >= 0 ? '+' : ''}${fmtPrice(r.residual)}</td>
          <td class="mono">${fmtVol(r.v)}</td>
        </tr>
      `;
    })
    .join('');
}

/* ===========================
 * ZOOM & PAN VIEWPORT HELPERS
 * =========================== */
function getVisibleBounds() {
  const obs = (state.analysis && state.analysis.observations) || [];
  const total = obs.length;
  if (total === 0) return { start: 0, end: -1, count: 0, total: 0 };
  let start = Math.max(0, Math.min(total - 1, state.zoom.viewStart));
  let end = state.zoom.viewEnd < 0 ? total - 1 : Math.max(start, Math.min(total - 1, state.zoom.viewEnd));
  if (end - start + 1 < Math.min(4, total)) {
    end = Math.min(total - 1, start + Math.min(4, total) - 1);
    start = Math.max(0, end - Math.min(4, total) + 1);
  }
  return { start, end, count: end - start + 1, total };
}

function updateZoomStatusUI() {
  const lbl = document.getElementById('zoomStatusLabel');
  if (!lbl) return;
  const { start, end, count, total } = getVisibleBounds();
  if (total === 0) {
    lbl.textContent = '--';
    return;
  }
  const pct = Math.round((total / Math.max(1, count)) * 100);
  if (start === 0 && end === total - 1) {
    lbl.textContent = `100% • Toàn bộ (${total} phiên)`;
  } else {
    lbl.textContent = `${pct}% • Xem ${count}/${total} phiên [${start}→${end}]`;
  }
}

function resetChartZoom(shouldRender = true) {
  const obs = (state.analysis && state.analysis.observations) || [];
  state.zoom.viewStart = 0;
  state.zoom.viewEnd = Math.max(-1, obs.length - 1);
  updateZoomStatusUI();
  if (shouldRender) renderMainChart();
}

function zoomChartAt(factor, anchorRatio = 0.7) {
  const obs = (state.analysis && state.analysis.observations) || [];
  const total = obs.length;
  if (total <= 4) return;
  const { start, end, count } = getVisibleBounds();
  const minBars = Math.min(5, total);
  const newCount = Math.max(minBars, Math.min(total, Math.round(count * factor)));
  if (newCount === count) return;

  const anchorIdx = start + anchorRatio * count;
  let newStart = Math.round(anchorIdx - anchorRatio * newCount);
  let newEnd = newStart + newCount - 1;
  if (newStart < 0) {
    newStart = 0;
    newEnd = Math.min(total - 1, newCount - 1);
  }
  if (newEnd >= total) {
    newEnd = total - 1;
    newStart = Math.max(0, newEnd - newCount + 1);
  }
  state.zoom.viewStart = newStart;
  state.zoom.viewEnd = newEnd;
  updateZoomStatusUI();
  renderMainChart();
}

function panChartBy(deltaBars) {
  const obs = (state.analysis && state.analysis.observations) || [];
  const total = obs.length;
  if (total === 0) return;
  const { start, end, count } = getVisibleBounds();
  let newStart = start + deltaBars;
  let newEnd = end + deltaBars;
  if (newStart < 0) {
    newStart = 0;
    newEnd = count - 1;
  }
  if (newEnd >= total) {
    newEnd = total - 1;
    newStart = Math.max(0, newEnd - count + 1);
  }
  state.zoom.viewStart = newStart;
  state.zoom.viewEnd = newEnd;
  updateZoomStatusUI();
  renderMainChart();
}

/* ===========================
 * INTERACTIVE MAIN CHART (HTML5 High-DPI Canvas)
 * =========================== */
function renderMainChart() {
  const canvas = document.getElementById('mainChartCanvas');
  const d = state.analysis;
  if (!canvas || !d || !d.observations.length) return;

  updateZoomStatusUI();

  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(400, Math.floor(rect.width));
  const height = Math.max(300, Math.floor(rect.height));
  canvas.width = width * dpr;
  canvas.height = height * dpr;

  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const pad = { top: 24, right: 98, bottom: 38, left: 16 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const obs = d.observations;
  const totalN = obs.length;
  const { start: vStart, end: vEnd, count: visN } = getVisibleBounds();
  const reg = d.regression;
  const grp = d.grouped_stats;
  const sr = d.support_resistance;

  // Determine Y bounds across visible window + active statistical overlays
  let yMin = Infinity;
  let yMax = -Infinity;
  for (let i = vStart; i <= vEnd; i++) {
    const o = obs[i];
    yMin = Math.min(yMin, o.l, o.y);
    yMax = Math.max(yMax, o.h, o.y);
    if (state.layers.linear) {
      yMin = Math.min(yMin, reg.y_hat[i]);
      yMax = Math.max(yMax, reg.y_hat[i]);
    }
    if (state.layers.channel) {
      yMin = Math.min(yMin, reg.lower_band[i]);
      yMax = Math.max(yMax, reg.upper_band[i]);
    }
  }
  if (state.layers.quartiles) {
    yMin = Math.min(yMin, grp.q1, grp.q2, grp.q3);
    yMax = Math.max(yMax, grp.q1, grp.q2, grp.q3);
  }
  if (state.layers.mean) {
    yMin = Math.min(yMin, grp.grouped_mean);
    yMax = Math.max(yMax, grp.grouped_mean);
  }
  if (state.layers.sr && sr) {
    (sr.supports || []).forEach((lv) => {
      yMin = Math.min(yMin, lv.zone_low);
      yMax = Math.max(yMax, lv.zone_high);
    });
    (sr.resistances || []).forEach((lv) => {
      yMin = Math.min(yMin, lv.zone_low);
      yMax = Math.max(yMax, lv.zone_high);
    });
  }

  const span = Math.max(0.1, yMax - yMin);
  yMin -= span * 0.09;
  yMax += span * 0.09;

  const xToPx = (i) => {
    if (visN === 1) return pad.left + plotW / 2;
    const step = plotW / visN;
    return pad.left + step * (i - vStart + 0.5);
  };

  const yToPx = (val) => {
    return pad.top + ((yMax - val) / (yMax - yMin)) * plotH;
  };

  // Clip plot area for zoom/pan safety
  ctx.save();
  ctx.beginPath();
  ctx.rect(pad.left, pad.top, plotW, plotH);
  ctx.clip();

  // 1. Background Quartile Zones: Q1 (Buy), Ultra-Narrow Q2 (Equilibrium), Q3 (Sell)
  if (state.layers.zones) {
    grp.zones.forEach((z) => {
      const yTop = yToPx(z.max);
      const yBot = yToPx(z.min);
      const bandH = Math.max(2, yBot - yTop);
      ctx.fillStyle = z.color;
      ctx.fillRect(pad.left, yTop, plotW, bandH);

      if (z.id === 'Z2') {
        ctx.save();
        ctx.strokeStyle = 'rgba(245, 158, 11, 0.7)';
        ctx.lineWidth = 1;
        ctx.setLineDash([2, 2]);
        ctx.strokeRect(pad.left, yTop, plotW, bandH);
        ctx.fillStyle = '#fbbf24';
        ctx.font = '700 10px "Be Vietnam Pro", sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(`Dải Q2 siêu hẹp [${z.min.toFixed(2)}–${z.max.toFixed(2)}]`, pad.left + 8, yTop - 4);
        ctx.restore();
      } else if (bandH > 16) {
        ctx.fillStyle = z.border_color;
        ctx.globalAlpha = 0.78;
        ctx.font = '600 10.5px "Be Vietnam Pro", sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(z.short_name, pad.left + 8, yTop + 14);
        ctx.globalAlpha = 1.0;
      }
    });
  }

  // 1b. Auto Support & Resistance Zones + Pivot Bands
  if (state.layers.sr && sr) {
    const drawSRZone = (lv, fillRgba, strokeHex, tagPrefix) => {
      const yTop = yToPx(lv.zone_high);
      const yBot = yToPx(lv.zone_low);
      const yMid = yToPx(lv.price);
      const bandH = Math.max(3, yBot - yTop);

      ctx.fillStyle = fillRgba;
      ctx.fillRect(pad.left, yTop, plotW, bandH);

      ctx.save();
      ctx.strokeStyle = strokeHex;
      ctx.lineWidth = 1.5;
      ctx.setLineDash([8, 4]);
      ctx.beginPath();
      ctx.moveTo(pad.left, yMid);
      ctx.lineTo(pad.left + plotW, yMid);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = strokeHex;
      ctx.font = '700 10px "JetBrains Mono", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(
        `${tagPrefix} ${lv.code}: ${lv.price.toFixed(2)} (${lv.touches} chạm)`,
        pad.left + plotW - 8,
        yMid - 4
      );
    };

    (sr.supports || []).forEach((lv) => {
      drawSRZone(lv, 'rgba(34, 197, 94, 0.12)', '#22c55e', 'Hỗ trợ');
    });
    (sr.resistances || []).forEach((lv) => {
      drawSRZone(lv, 'rgba(244, 63, 94, 0.12)', '#f43f5e', 'Kháng cự');
    });
  }

  ctx.restore(); // end initial plot clip for grids & axis labels below

  // 2. Grid lines & Y-axis labels
  ctx.strokeStyle = 'rgba(148, 163, 184, 0.1)';
  ctx.lineWidth = 1;
  const gridRows = 6;
  ctx.font = '500 11px "JetBrains Mono", monospace';
  ctx.textAlign = 'left';
  for (let g = 0; g <= gridRows; g++) {
    const val = yMin + ((yMax - yMin) * g) / gridRows;
    const py = yToPx(val);
    ctx.beginPath();
    ctx.moveTo(pad.left, py);
    ctx.lineTo(pad.left + plotW, py);
    ctx.stroke();

    ctx.fillStyle = '#64748b';
    ctx.fillText(val.toFixed(2), pad.left + plotW + 8, py + 4);
  }

  // X-axis date ticks across visible range
  const tickCount = Math.min(7, visN);
  ctx.textAlign = 'center';
  for (let t = 0; t < tickCount; t++) {
    const idx =
      tickCount === 1
        ? vStart
        : Math.round(vStart + (t * (visN - 1)) / (tickCount - 1));
    const px = xToPx(idx);
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.08)';
    ctx.beginPath();
    ctx.moveTo(px, pad.top);
    ctx.lineTo(px, pad.top + plotH);
    ctx.stroke();

    ctx.fillStyle = '#64748b';
    const label = obs[idx].date.slice(5);
    ctx.fillText(label, px, pad.top + plotH + 18);
  }

  // 3. Horizontal Reference Lines: Q1, Q2 (Median), Q3, Mean (x̄) + S/R right tags
  const rightTags = [];
  function drawHLine(value, color, label, dash = []) {
    const py = yToPx(value);
    if (py < pad.top - 5 || py > pad.top + plotH + 5) return;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.6;
    ctx.setLineDash(dash);
    ctx.beginPath();
    ctx.moveTo(pad.left, py);
    ctx.lineTo(pad.left + plotW, py);
    ctx.stroke();
    ctx.restore();
    rightTags.push({ py, value, color, label });
  }

  if (state.layers.quartiles) {
    drawHLine(grp.q1, '#10b981', `Q1 ${grp.q1.toFixed(2)}`, [5, 4]);
    drawHLine(grp.q2, '#f59e0b', `Q2(Me) ${grp.q2.toFixed(2)}`, []);
    drawHLine(grp.q3, '#f43f5e', `Q3 ${grp.q3.toFixed(2)}`, [5, 4]);
  }
  if (state.layers.mean) {
    drawHLine(grp.grouped_mean, '#2dd4bf', `TB(x̄) ${grp.grouped_mean.toFixed(2)}`, [2, 3]);
  }
  if (state.layers.sr && sr) {
    (sr.supports || []).slice(0, 2).forEach((lv) => {
      rightTags.push({
        py: yToPx(lv.price),
        value: lv.price,
        color: '#4ade80',
        label: `${lv.code} ${lv.price.toFixed(2)}`,
        darkText: true,
      });
    });
    (sr.resistances || []).slice(0, 2).forEach((lv) => {
      rightTags.push({
        py: yToPx(lv.price),
        value: lv.price,
        color: '#fb7185',
        label: `${lv.code} ${lv.price.toFixed(2)}`,
        darkText: true,
      });
    });
  }

  // Re-clip plot area for candles, channels, pivots, and regression lines
  ctx.save();
  ctx.beginPath();
  ctx.rect(pad.left, pad.top, plotW, plotH);
  ctx.clip();

  // 4. Regression ±1σ Channel
  if (state.layers.channel && visN >= 2) {
    ctx.save();
    ctx.fillStyle = 'rgba(56, 189, 248, 0.08)';
    ctx.beginPath();
    for (let i = vStart; i <= vEnd; i++) {
      const px = xToPx(i);
      const py = yToPx(reg.upper_band[i]);
      if (i === vStart) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    for (let i = vEnd; i >= vStart; i--) {
      ctx.lineTo(xToPx(i), yToPx(reg.lower_band[i]));
    }
    ctx.closePath();
    ctx.fill();

    ctx.strokeStyle = 'rgba(56, 189, 248, 0.42)';
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ['upper_band', 'lower_band'].forEach((bandKey) => {
      ctx.beginPath();
      for (let i = vStart; i <= vEnd; i++) {
        const px = xToPx(i);
        const py = yToPx(reg[bandKey][i]);
        if (i === vStart) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.stroke();
    });
    ctx.restore();
  }

  // 5. Price Candles OR Line Chart
  const barW = Math.max(2, Math.min(22, (plotW / Math.max(1, visN)) * 0.62));
  if (state.chartType === 'candle') {
    for (let i = vStart; i <= vEnd; i++) {
      const b = obs[i];
      const cx = xToPx(i);
      const yO = yToPx(b.o);
      const yC = yToPx(b.c);
      const yH = yToPx(b.h);
      const yL = yToPx(b.l);
      const isUp = b.c >= b.o;
      const color = isUp ? '#22c55e' : '#ef4444';

      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(cx, yH);
      ctx.lineTo(cx, yL);
      ctx.stroke();

      ctx.fillStyle = color;
      const top = Math.min(yO, yC);
      const bodyH = Math.max(1.5, Math.abs(yC - yO));
      ctx.fillRect(cx - barW / 2, top, barW, bodyH);
    }
  } else {
    ctx.save();
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    grad.addColorStop(0, 'rgba(56, 189, 248, 0.25)');
    grad.addColorStop(1, 'rgba(56, 189, 248, 0.01)');

    ctx.beginPath();
    for (let i = vStart; i <= vEnd; i++) {
      const px = xToPx(i);
      const py = yToPx(obs[i].y);
      if (i === vStart) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.lineTo(xToPx(vEnd), pad.top + plotH);
    ctx.lineTo(xToPx(vStart), pad.top + plotH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.strokeStyle = '#e2e8f0';
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let i = vStart; i <= vEnd; i++) {
      const px = xToPx(i);
      const py = yToPx(obs[i].y);
      if (i === vStart) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.stroke();
    ctx.restore();
  }

  // 5b. Pivot High/Low markers when S/R layer is active
  if (state.layers.sr && sr && sr.pivot_points) {
    ctx.save();
    ctx.font = '700 10px "Be Vietnam Pro", sans-serif';
    ctx.textAlign = 'center';
    sr.pivot_points.forEach((pt) => {
      if (pt.x < vStart || pt.x > vEnd) return;
      const px = xToPx(pt.x);
      const py = yToPx(pt.price);
      if (pt.kind === 'HIGH') {
        ctx.fillStyle = '#fb7185';
        ctx.fillText('▼', px, Math.max(pad.top + 10, py - 5));
      } else {
        ctx.fillStyle = '#4ade80';
        ctx.fillText('▲', px, Math.min(pad.top + plotH - 4, py + 12));
      }
    });
    ctx.restore();
  }

  // 5c. Scientific BUY_Q1 & SELL_Q3 Signals
  const sci = d.scientific_signals;
  if (state.layers.signals && sci && sci.signals) {
    ctx.save();
    sci.signals.forEach((sig) => {
      if (sig.x < vStart || sig.x > vEnd) return;
      const px = xToPx(sig.x);
      const isBuy = sig.type === 'BUY_Q1';
      const pyAnchor = isBuy ? yToPx(sig.low) : yToPx(sig.high);
      const pyCircle = isBuy
        ? Math.min(pad.top + plotH - 18, pyAnchor + 14)
        : Math.max(pad.top + 18, pyAnchor - 14);
      const color = isBuy ? '#10b981' : '#f43f5e';
      const txt = isBuy ? `MUA Q1 (${sig.score})` : `BÁN Q3 (${sig.score})`;

      // Vertical marker dot at actual candle close
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(px, yToPx(sig.price), 4.2, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#070b14';
      ctx.lineWidth = 1.2;
      ctx.stroke();

      // Badge pill above/below candle
      ctx.font = '700 9.5px "JetBrains Mono", monospace';
      const bw = ctx.measureText(txt).width + 10;
      const bx = Math.max(pad.left + 2, Math.min(pad.left + plotW - bw - 2, px - bw / 2));
      const by = isBuy ? pyCircle : pyCircle - 16;

      ctx.fillStyle = isBuy ? 'rgba(6, 78, 59, 0.92)' : 'rgba(136, 19, 55, 0.92)';
      ctx.strokeStyle = color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, 16, 4);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = isBuy ? '#6ee7b7' : '#fda4af';
      ctx.textAlign = 'center';
      ctx.fillText(txt, bx + bw / 2, by + 11.5);
    });
    ctx.restore();
  }

  // 6. Multi-timeframe overlay lines (1W, 1M, 3M, 6M, 1Y) if toggled
  if (state.layers.allTfs) {
    const labelBoxes = [];
    ['1Y', '6M', '3M', '1M', '1W'].forEach((tfKey) => {
      const m = d.multi_timeframe[tfKey];
      if (!m || !m.line_overlay || m.line_overlay.length < 2) return;
      const visPts = m.line_overlay.filter((pt) => pt.x >= vStart && pt.x <= vEnd);
      if (visPts.length < 2) return;
      ctx.save();
      ctx.strokeStyle = TF_COLORS[tfKey];
      ctx.lineWidth = 2;
      ctx.setLineDash(tfKey === d.timeframe ? [] : [6, 3]);
      ctx.beginPath();
      visPts.forEach((pt, idx) => {
        const px = xToPx(pt.x);
        const py = yToPx(pt.y_hat);
        if (idx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.stroke();

      const lastPt = visPts[visPts.length - 1];
      let ly = yToPx(lastPt.y_hat) - 6;
      for (const prevY of labelBoxes) {
        if (Math.abs(ly - prevY) < 14) ly = prevY - 14;
      }
      labelBoxes.push(ly);

      ctx.fillStyle = TF_COLORS[tfKey];
      ctx.font = '700 10.5px "JetBrains Mono", monospace';
      ctx.textAlign = 'right';
      ctx.fillText(`${tfKey}: a=${m.a >= 0 ? '+' : ''}${m.a.toFixed(3)}`, xToPx(lastPt.x) - 4, ly);
      ctx.restore();
    });
  }

  // 7. Primary Active Linear Regression Line y = a*x + b
  if (state.layers.linear && visN >= 2) {
    const x0 = xToPx(vStart);
    const y0 = yToPx(reg.y_hat[vStart]);
    const x1 = xToPx(vEnd);
    const y1 = yToPx(reg.y_hat[vEnd]);

    ctx.save();
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 2.6;
    ctx.shadowColor = 'rgba(56, 189, 248, 0.55)';
    ctx.shadowBlur = 8;
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.restore();

    // Equation pill floating on chart
    const eqBadgeText = `${d.timeframe}: ${reg.equation_short} (R²=${reg.r_squared.toFixed(2)})`;
    ctx.save();
    ctx.font = '700 11.5px "JetBrains Mono", monospace';
    const tw = ctx.measureText(eqBadgeText).width + 16;
    const bx = pad.left + 10;
    const by = pad.top + 8;
    ctx.fillStyle = 'rgba(8, 15, 30, 0.88)';
    ctx.strokeStyle = '#38bdf8';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(bx, by, tw, 24, 6);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#38bdf8';
    ctx.textAlign = 'left';
    ctx.fillText(eqBadgeText, bx + 8, by + 16);
    ctx.restore();

    rightTags.push({
      py: y1,
      value: reg.y_hat[vEnd],
      color: '#38bdf8',
      label: `ŷ ${reg.y_hat[vEnd].toFixed(2)}`,
    });
  }

  ctx.restore(); // end plot clip

  // Latest visible price tag
  const lastVisIdx = vEnd;
  const lastY = obs[lastVisIdx].y;
  rightTags.push({
    py: yToPx(lastY),
    value: lastY,
    color: '#e2e8f0',
    label: `Giá ${lastY.toFixed(2)}`,
    darkText: true,
  });

  // De-overlap & draw right-axis pills
  rightTags.sort((a, b) => a.py - b.py);
  for (let i = 1; i < rightTags.length; i++) {
    if (rightTags[i].py - rightTags[i - 1].py < 18) {
      rightTags[i].py = rightTags[i - 1].py + 18;
    }
  }
  rightTags.forEach((tag) => {
    const ty = Math.max(pad.top + 8, Math.min(pad.top + plotH - 8, tag.py));
    ctx.fillStyle = tag.color;
    ctx.beginPath();
    ctx.roundRect(pad.left + plotW + 3, ty - 9, pad.right - 6, 18, 4);
    ctx.fill();
    ctx.fillStyle = tag.darkText ? '#070b14' : '#030712';
    ctx.font = '700 10.5px "JetBrains Mono", monospace';
    ctx.textAlign = 'left';
    ctx.fillText(tag.label, pad.left + plotW + 7, ty + 3.5);
  });

  // 8. Hover Crosshair
  if (state.hoverIdx >= vStart && state.hoverIdx <= vEnd && state.hoverIdx < totalN) {
    const hx = xToPx(state.hoverIdx);
    const hy = yToPx(obs[state.hoverIdx].y);
    ctx.save();
    ctx.strokeStyle = 'rgba(226, 232, 240, 0.35)';
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(hx, pad.top);
    ctx.lineTo(hx, pad.top + plotH);
    ctx.moveTo(pad.left, hy);
    ctx.lineTo(pad.left + plotW, hy);
    ctx.stroke();

    ctx.fillStyle = '#38bdf8';
    ctx.beginPath();
    ctx.arc(hx, yToPx(reg.y_hat[state.hoverIdx]), 4, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#f8fafc';
    ctx.beginPath();
    ctx.arc(hx, hy, 4, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  // Save geometry for mouse interaction
  canvas._chartMeta = { pad, plotW, plotH, vStart, vEnd, visN, totalN, xToPx };
}

function renderHistogramCanvas(grp) {
  const canvas = document.getElementById('histogramCanvas');
  if (!canvas || !grp || !grp.groups.length) return;

  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const width = Math.max(280, Math.floor(rect.width - 24));
  const height = 175;
  canvas.width = width * dpr;
  canvas.height = height * dpr;

  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);

  const pad = { top: 22, right: 14, bottom: 30, left: 34 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const groups = grp.groups;
  const maxFreq = Math.max(1, ...groups.map((g) => g.freq));
  const colW = plotW / groups.length;

  // Draw bars
  groups.forEach((g, idx) => {
    const barH = (g.freq / maxFreq) * plotH;
    const x = pad.left + idx * colW + 4;
    const w = Math.max(6, colW - 8);
    const y = pad.top + plotH - barH;

    let fill = 'rgba(56, 189, 248, 0.45)';
    let stroke = '#38bdf8';
    if (g.quartile_tags.includes('Q2')) {
      fill = 'rgba(245, 158, 11, 0.5)';
      stroke = '#f59e0b';
    } else if (g.quartile_tags.includes('Q1')) {
      fill = 'rgba(16, 185, 129, 0.5)';
      stroke = '#10b981';
    } else if (g.quartile_tags.includes('Q3')) {
      fill = 'rgba(244, 63, 94, 0.5)';
      stroke = '#f43f5e';
    }

    ctx.fillStyle = fill;
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 1.2;
    ctx.fillRect(x, y, w, barH);
    ctx.strokeRect(x, y, w, barH);

    // Count above bar
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '700 10.5px "JetBrains Mono", monospace';
    ctx.textAlign = 'center';
    ctx.fillText(String(g.freq), x + w / 2, Math.max(12, y - 4));

    // Range label below
    ctx.fillStyle = '#94a3b8';
    ctx.font = '500 9.5px "JetBrains Mono", monospace';
    ctx.fillText(`${g.lower.toFixed(1)}-${g.upper.toFixed(1)}`, x + w / 2, pad.top + plotH + 14);
  });

  // Vertical markers for Q1, Q2, Q3, Mean on continuous price scale
  const uMin = groups[0].lower;
  const uMax = groups[groups.length - 1].upper;
  const span = Math.max(0.001, uMax - uMin);
  const priceToX = (p) => pad.left + ((p - uMin) / span) * plotW;

  const markers = [
    { val: grp.q1, color: '#10b981', lbl: 'Q1' },
    { val: grp.q2, color: '#f59e0b', lbl: 'Q2' },
    { val: grp.grouped_mean, color: '#2dd4bf', lbl: 'x̄' },
    { val: grp.q3, color: '#f43f5e', lbl: 'Q3' },
  ];

  markers.forEach((m, i) => {
    const mx = Math.max(pad.left, Math.min(pad.left + plotW, priceToX(m.val)));
    ctx.save();
    ctx.strokeStyle = m.color;
    ctx.lineWidth = 1.8;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(mx, pad.top);
    ctx.lineTo(mx, pad.top + plotH);
    ctx.stroke();
    ctx.fillStyle = m.color;
    ctx.font = '700 10px "JetBrains Mono", monospace';
    ctx.textAlign = 'center';
    ctx.fillText(m.lbl, mx, i % 2 === 0 ? 10 : 20);
    ctx.restore();
  });
}

function setupChartInteractions() {
  const canvas = document.getElementById('mainChartCanvas');
  const tooltip = document.getElementById('chartTooltip');

  canvas.addEventListener(
    'wheel',
    (e) => {
      const meta = canvas._chartMeta;
      if (!meta || !state.analysis) return;
      e.preventDefault();
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const anchorRatio = Math.max(0, Math.min(1, (mx - meta.pad.left) / meta.plotW));
      const factor = e.deltaY < 0 ? 0.78 : 1.28;
      zoomChartAt(factor, anchorRatio);
    },
    { passive: false }
  );

  canvas.addEventListener('mousedown', (e) => {
    if (e.button !== 0 || !state.analysis) return;
    const { start, end, count, total } = getVisibleBounds();
    if (count >= total) return;
    state.zoom.isDragging = true;
    state.zoom.dragStartX = e.clientX;
    state.zoom.dragStartViewStart = start;
    state.zoom.dragStartViewEnd = end;
    canvas.style.cursor = 'grabbing';
  });

  window.addEventListener('mouseup', () => {
    if (state.zoom.isDragging) {
      state.zoom.isDragging = false;
      canvas.style.cursor = 'crosshair';
    }
  });

  canvas.addEventListener('mousemove', (e) => {
    const d = state.analysis;
    const meta = canvas._chartMeta;
    if (!d || !meta) return;

    if (state.zoom.isDragging) {
      tooltip.classList.add('hidden');
      const dx = e.clientX - state.zoom.dragStartX;
      const barsPerPx = meta.visN / Math.max(1, meta.plotW);
      const shift = Math.round(-dx * barsPerPx);
      const span = state.zoom.dragStartViewEnd - state.zoom.dragStartViewStart;
      let newStart = state.zoom.dragStartViewStart + shift;
      let newEnd = newStart + span;
      if (newStart < 0) {
        newStart = 0;
        newEnd = span;
      }
      if (newEnd >= meta.totalN) {
        newEnd = meta.totalN - 1;
        newStart = Math.max(0, newEnd - span);
      }
      if (newStart !== state.zoom.viewStart || newEnd !== state.zoom.viewEnd) {
        state.zoom.viewStart = newStart;
        state.zoom.viewEnd = newEnd;
        updateZoomStatusUI();
        renderMainChart();
      }
      return;
    }

    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (mx < meta.pad.left || mx > meta.pad.left + meta.plotW) {
      state.hoverIdx = -1;
      tooltip.classList.add('hidden');
      renderMainChart();
      return;
    }

    const ratio = (mx - meta.pad.left) / meta.plotW;
    const relIdx = Math.max(0, Math.min(meta.visN - 1, Math.floor(ratio * meta.visN)));
    const idx = meta.vStart + relIdx;
    if (idx !== state.hoverIdx) {
      state.hoverIdx = idx;
      renderMainChart();
    }

    const obs = d.observations[idx];
    const grp = d.grouped_stats;
    const q2Band = grp.q2_narrow_band || [grp.q2, grp.q2];
    let zoneText = '';
    if (obs.y <= grp.q1) zoneText = 'Khoảng Q1 (Vùng Mua)';
    else if (obs.y >= q2Band[0] && obs.y <= q2Band[1]) zoneText = 'Dải Q2 Siêu Hẹp (Cân bằng)';
    else if (obs.y < q2Band[0]) zoneText = 'Q1 → Q2 (Dưới Trung vị)';
    else if (obs.y < grp.q3) zoneText = 'Q2 → Q3 (Trên Trung vị)';
    else zoneText = 'Khoảng Q3 (Vùng Bán)';

    const matchedSig =
      d.scientific_signals && d.scientific_signals.signals
        ? d.scientific_signals.signals.find((s) => s.x === idx)
        : null;
    const sigHtml = matchedSig
      ? `<div style="margin-top:4px; padding-top:4px; border-top:1px dashed rgba(148,163,184,0.3); color:${
          matchedSig.type === 'BUY_Q1' ? '#34d399' : '#fb7185'
        };">
          <strong>${matchedSig.label} (${matchedSig.score}/100)</strong><br/>
          <span style="font-size:10.5px; color:#cbd5e1;">${matchedSig.reasons.join(' • ')}</span>
         </div>`
      : '';

    tooltip.innerHTML = `
      <div style="font-weight:700; color:#38bdf8; margin-bottom:4px;">${obs.datetime} • Biến x = ${obs.x}</div>
      <div class="mono">O: ${fmtPrice(obs.o)} | H: ${fmtPrice(obs.h)}</div>
      <div class="mono">L: ${fmtPrice(obs.l)} | C: <strong>${fmtPrice(obs.c)}</strong></div>
      <div class="mono" style="margin-top:3px;">Biến giá y: <strong>${fmtPrice(obs.y)}</strong></div>
      <div class="mono" style="color:#38bdf8;">Tuyến tính ŷ: ${fmtPrice(obs.y_hat)}</div>
      <div class="mono">Độ lệch (y - ŷ): ${obs.residual >= 0 ? '+' : ''}${fmtPrice(obs.residual)}</div>
      <div style="margin-top:3px; color:#fbbf24;">Khoảng: ${zoneText}</div>
      <div class="mono" style="color:#94a3b8;">KL: ${fmtVol(obs.v)}</div>
      ${sigHtml}
    `;

    tooltip.classList.remove('hidden');
    const tw = tooltip.offsetWidth || 220;
    const th = tooltip.offsetHeight || 150;
    let tx = mx + 16;
    if (tx + tw > rect.width - 8) tx = mx - tw - 16;
    let ty = Math.max(8, Math.min(rect.height - th - 8, my - 24));
    tooltip.style.left = tx + 'px';
    tooltip.style.top = ty + 'px';
  });

  canvas.addEventListener('mouseleave', () => {
    state.hoverIdx = -1;
    tooltip.classList.add('hidden');
    renderMainChart();
  });
}

function resetAutoRefreshTimer() {
  if (state.refreshTimer) {
    clearInterval(state.refreshTimer);
    state.refreshTimer = null;
  }
  if (state.refreshMs > 0) {
    state.refreshTimer = setInterval(() => {
      loadAnalysis(true);
    }, state.refreshMs);
  }
}

function bindEvents() {
  document.getElementById('stockSearch').addEventListener('input', (e) => {
    state.searchQuery = e.target.value;
    renderStockList();
  });

  document.querySelectorAll('.sort-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.sort-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.sortBy = btn.getAttribute('data-sort');
      renderStockList();
    });
  });

  document.querySelectorAll('#timeframeBtns .pill-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#timeframeBtns .pill-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.timeframe = btn.getAttribute('data-tf');
      loadAnalysis(false, true);
    });
  });

  document.querySelectorAll('#chartTypeBtns .pill-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#chartTypeBtns .pill-btn').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.chartType = btn.getAttribute('data-ctype');
      renderMainChart();
    });
  });

  document.getElementById('resolutionSelect').addEventListener('change', (e) => {
    state.resolution = e.target.value;
    loadAnalysis(false, true);
  });

  document.getElementById('numGroupsSelect').addEventListener('change', (e) => {
    state.numGroups = parseInt(e.target.value, 10) || 5;
    loadAnalysis();
  });

  document.getElementById('priceFieldSelect').addEventListener('change', (e) => {
    state.priceField = e.target.value;
    loadAnalysis();
  });

  document.getElementById('refreshInterval').addEventListener('change', (e) => {
    state.refreshMs = parseInt(e.target.value, 10) || 0;
    resetAutoRefreshTimer();
  });

  document.getElementById('btnRefreshNow').addEventListener('click', () => {
    fetchVn100List();
    loadAnalysis();
  });

  document.getElementById('btnZoomIn').addEventListener('click', () => zoomChartAt(0.7, 0.7));
  document.getElementById('btnZoomOut').addEventListener('click', () => zoomChartAt(1.4, 0.7));
  document.getElementById('btnPanLeft').addEventListener('click', () => {
    const { count } = getVisibleBounds();
    panChartBy(-Math.max(1, Math.round(count * 0.25)));
  });
  document.getElementById('btnPanRight').addEventListener('click', () => {
    const { count } = getVisibleBounds();
    panChartBy(Math.max(1, Math.round(count * 0.25)));
  });
  document.getElementById('btnZoomReset').addEventListener('click', () => resetChartZoom(true));

  const layerMap = {
    chkLinear: 'linear',
    chkChannel: 'channel',
    chkSR: 'sr',
    chkSignals: 'signals',
    chkZones: 'zones',
    chkQuartiles: 'quartiles',
    chkMean: 'mean',
    chkAllTfs: 'allTfs',
  };
  Object.entries(layerMap).forEach(([id, key]) => {
    document.getElementById(id).addEventListener('change', (e) => {
      state.layers[key] = e.target.checked;
      renderMainChart();
    });
  });

  document.getElementById('btnToggleRawJson').addEventListener('click', () => {
    document.getElementById('rawJsonPre').classList.toggle('hidden');
  });

  document.getElementById('btnExportCsv').addEventListener('click', () => {
    const d = state.analysis;
    if (!d) return;
    const header = 'x,datetime,open,high,low,close,y,y_hat,residual,volume\n';
    const rows = d.observations
      .map((r) => `${r.x},"${r.datetime}",${r.o},${r.h},${r.l},${r.c},${r.y},${r.y_hat},${r.residual},${r.v}`)
      .join('\n');
    const blob = new Blob([header + rows], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${d.symbol}_${d.timeframe}_linear_quant.csv`;
    a.click();
    URL.revokeObjectURL(url);
  });

  window.addEventListener('resize', () => {
    renderMainChart();
    if (state.analysis) renderHistogramCanvas(state.analysis.grouped_stats);
  });
}

async function init() {
  bindEvents();
  setupChartInteractions();
  await fetchVn100List();
  await loadAnalysis();
  resetAutoRefreshTimer();
}

document.addEventListener('DOMContentLoaded', init);
