/* ============================================================================
   VN100 QUANT PRO v5 — INTERACTIVE 3D CANVAS ENGINE (ZERO EXTERNAL LIBRARIES)
   Dedicated 3D Visualizations:
     1. 3D 6-Stage Scientific Verification Tapered Funnel (>= 10,000 trials/stage)
     2. 3D 6x6 Inter-Stage Synergy & Correlation Terrain
     3. 3D Portfolio Cash vs Stock Vault Allocation (Tab 2)
   ============================================================================ */

(function (global) {
  "use strict";

  const CAMERA_STATE = new WeakMap();

  function setupCanvasHiDpi(canvas) {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(320, Math.round(rect.width || canvas.parentElement?.clientWidth || 540));
    const h = Math.max(320, Math.round(rect.height || 410));
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
  }

  function getCam(canvas, defYaw = 0.58, defPitch = 0.42) {
    if (!CAMERA_STATE.has(canvas)) {
      CAMERA_STATE.set(canvas, {
        yaw: defYaw,
        pitch: defPitch,
        hitBoxes: [],
        renderFn: null
      });
    }
    return CAMERA_STATE.get(canvas);
  }

  function bind3DInteractions(canvas, tooltipEl, renderFn) {
    const cam = getCam(canvas);
    cam.renderFn = renderFn;
    if (canvas.dataset.bound3d) return;
    canvas.dataset.bound3d = "1";

    let dragging = false;
    let lastX = 0;
    let lastY = 0;

    canvas.addEventListener("pointerdown", e => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
      canvas.setPointerCapture?.(e.pointerId);
    });

    window.addEventListener("pointerup", () => { dragging = false; });

    canvas.addEventListener("pointermove", e => {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;

      if (dragging) {
        const dx = e.clientX - lastX;
        const dy = e.clientY - lastY;
        lastX = e.clientX;
        lastY = e.clientY;
        cam.yaw += dx * 0.008;
        cam.pitch = Math.max(0.14, Math.min(1.18, cam.pitch + dy * 0.006));
        cam.renderFn?.();
        return;
      }

      const hits = cam.hitBoxes || [];
      let found = null;
      for (let i = hits.length - 1; i >= 0; i--) {
        const hb = hits[i];
        if (mx >= hb.x0 && mx <= hb.x1 && my >= hb.y0 && my <= hb.y1) {
          found = hb;
          break;
        }
      }
      if (tooltipEl) {
        if (found) {
          tooltipEl.innerHTML = found.html;
          tooltipEl.style.left = Math.min(rect.width - 250, Math.max(10, mx + 12)) + "px";
          tooltipEl.style.top = Math.min(rect.height - 105, Math.max(10, my - 12)) + "px";
          tooltipEl.classList.remove("hidden");
        } else {
          tooltipEl.classList.add("hidden");
        }
      }
    });

    canvas.addEventListener("pointerleave", () => {
      if (tooltipEl) tooltipEl.classList.add("hidden");
    });
  }

  function project3D(x, y, z, cam, cx, cy, scale) {
    const cyaw = Math.cos(cam.yaw);
    const syaw = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch);
    const sp = Math.sin(cam.pitch);

    const xr = x * cyaw - z * syaw;
    const zr = x * syaw + z * cyaw;
    const yr = y * cp - zr * sp;
    // Viewer looks along (-sp*y - cp*zr): larger (y*sp + zr*cp) is closer -> smaller depth
    const depth = 8.8 - (y * sp + zr * cp);
    const persp = 9.0 / Math.max(2.6, depth);
    return {
      sx: cx + xr * scale * persp,
      sy: cy - yr * scale * persp,
      depth
    };
  }

  function shadeColor(hex, factor, alpha = 1.0) {
    const c = hex.replace("#", "");
    const r = Math.max(0, Math.min(255, Math.round(parseInt(c.slice(0, 2), 16) * factor)));
    const g = Math.max(0, Math.min(255, Math.round(parseInt(c.slice(2, 4), 16) * factor)));
    const b = Math.max(0, Math.min(255, Math.round(parseInt(c.slice(4, 6), 16) * factor)));
    return alpha < 0.999 ? `rgba(${r},${g},${b},${alpha})` : `rgb(${r},${g},${b})`;
  }

  function drawPoly(ctx, pts, fill, stroke = "rgba(15,23,42,0.16)") {
    if (!pts || pts.length < 3) return;
    ctx.beginPath();
    ctx.moveTo(pts[0].sx, pts[0].sy);
    for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].sx, pts[i].sy);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  function buildCuboidFaces(x0, x1, y0, y1, z0, z1, baseHex, label, tooltipHtml, cam, cx, cy, scale, labelSide = "right") {
    const verts = [
      [x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1],
      [x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]
    ].map(v => project3D(v[0], v[1], v[2], cam, cx, cy, scale));

    const faces = [
      { ids: [4, 5, 6, 7], shade: 1.10 },
      { ids: [0, 1, 5, 4], shade: 0.90 },
      { ids: [1, 2, 6, 5], shade: 0.78 },
      { ids: [2, 3, 7, 6], shade: 0.94 },
      { ids: [3, 0, 4, 7], shade: 0.83 }
    ];

    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    verts.forEach(p => {
      minX = Math.min(minX, p.sx); maxX = Math.max(maxX, p.sx);
      minY = Math.min(minY, p.sy); maxY = Math.max(maxY, p.sy);
    });
    const centerDepth = verts.reduce((s, v) => s + v.depth, 0) / verts.length;

    return {
      depth: centerDepth,
      label,
      labelSide,
      labelColor: baseHex,
      anchorLeft: verts[7],
      anchorRight: verts[5],
      hitBox: { x0: minX, x1: maxX, y0: minY, y1: maxY, html: tooltipHtml },
      draw(ctx) {
        const sortedF = faces.map(f => {
          const pts = f.ids.map(i => verts[i]);
          const avgD = pts.reduce((s, p) => s + p.depth, 0) / pts.length;
          return { ...f, pts, avgD };
        }).sort((a, b) => b.avgD - a.avgD);
        sortedF.slice(-3).forEach(f => drawPoly(ctx, f.pts, shadeColor(baseHex, f.shade)));
      }
    };
  }

  function drawNonOverlappingLabels(ctx, blocks, boxW = 0) {
    const rightLabels = [];
    const leftLabels = [];
    blocks.forEach(b => {
      if (!b.label) return;
      if (b.labelSide === "left") {
        leftLabels.push({ ax: b.anchorLeft.sx, ay: b.anchorLeft.sy, y: b.anchorLeft.sy, text: b.label, color: b.labelColor });
      } else {
        rightLabels.push({ ax: b.anchorRight.sx, ay: b.anchorRight.sy, y: b.anchorRight.sy, text: b.label, color: b.labelColor });
      }
    });

    const spaceOut = list => {
      list.sort((a, b) => a.ay - b.ay);
      for (let i = 1; i < list.length; i++) {
        if (list[i].y < list[i - 1].y + 20) list[i].y = list[i - 1].y + 20;
      }
    };
    spaceOut(rightLabels);
    spaceOut(leftLabels);

    ctx.font = "700 10.5px 'JetBrains Mono', monospace";
    rightLabels.forEach(lb => {
      const tx = Math.round(lb.ax + 14);
      const ty = Math.round(lb.y);
      ctx.strokeStyle = lb.color;
      ctx.lineWidth = 1.3;
      ctx.beginPath(); ctx.moveTo(lb.ax + 2, lb.ay); ctx.lineTo(tx - 4, ty); ctx.stroke();
      const tw = ctx.measureText(lb.text).width + 12;
      const rx = boxW > 0 ? Math.min(tx, boxW - tw - 6) : tx;
      ctx.fillStyle = "rgba(255,255,255,0.92)";
      ctx.strokeStyle = lb.color;
      ctx.fillRect(rx, ty - 9, tw, 18);
      ctx.strokeRect(rx, ty - 9, tw, 18);
      ctx.fillStyle = "#0f172a";
      ctx.fillText(lb.text, rx + 6, ty + 3);
    });

    leftLabels.forEach(lb => {
      const tw = ctx.measureText(lb.text).width + 12;
      const tx = Math.max(6, Math.round(lb.ax - tw - 14));
      const ty = Math.round(lb.y);
      ctx.strokeStyle = lb.color;
      ctx.lineWidth = 1.3;
      ctx.beginPath(); ctx.moveTo(lb.ax - 2, lb.ay); ctx.lineTo(tx + tw, ty); ctx.stroke();
      ctx.fillStyle = lb.color;
      ctx.fillRect(tx, ty - 9, tw, 18);
      ctx.fillStyle = "#ffffff";
      ctx.fillText(lb.text, tx + 6, ty + 3);
    });
  }

  function drawGroundGrid(ctx, cam, cx, cy, scale, half = 2.4, step = 0.8, yLevel = -2.0) {
    ctx.strokeStyle = "rgba(148, 163, 184, 0.25)";
    ctx.lineWidth = 1;
    for (let g = -half; g <= half + 0.01; g += step) {
      const a = project3D(g, yLevel, -half, cam, cx, cy, scale);
      const b = project3D(g, yLevel, half, cam, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();

      const c = project3D(-half, yLevel, g, cam, cx, cy, scale);
      const d = project3D(half, yLevel, g, cam, cx, cy, scale);
      ctx.beginPath(); ctx.moveTo(c.sx, c.sy); ctx.lineTo(d.sx, d.sy); ctx.stroke();
    }
  }

  // -------------------------------------------------------------------------
  // 1. 3D 6-STAGE VERIFICATION TAPERED FUNNEL (>= 10,000 TRIALS / STAGE)
  // -------------------------------------------------------------------------
  function render3DFunnel6Stages(canvas, funnelData, megaResult, tooltipEl) {
    if (!canvas) return;
    const draw = () => {
      const { ctx, w, h } = setupCanvasHiDpi(canvas);
      const cam = getCam(canvas, 0.48, 0.34);
      ctx.clearRect(0, 0, w, h);

      const cx = w * 0.50;
      const cy = h * 0.48;
      const scale = Math.min(w, h) * 0.145;

      const megaStages = (megaResult && megaResult.stages_audit) || [];
      const liveStages = (funnelData && funnelData.stages) || [];
      const sides = 10;

      // Subtle base glow plane
      drawGroundGrid(ctx, cam, cx, cy, scale, 2.2, 0.73, -2.15);

      const ringObjs = [];
      for (let i = 0; i < 6; i++) {
        const ms = megaStages[i] || {};
        const ls = liveStages[i] || {};
        const stageNo = i + 1;
        const passed = typeof ms.passed === "boolean" ? ms.passed : Boolean(ls.passed);
        const curSig = Number(ms.current_signal ?? 0);

        const yTop = 2.05 - i * 0.61;
        const yBot = yTop - 0.50;
        const rTop = 2.15 - i * 0.255;
        const rBot = rTop - 0.21;

        const topPts = [];
        const botPts = [];
        for (let s = 0; s < sides; s++) {
          const ang = (s / sides) * Math.PI * 2;
          const ca = Math.cos(ang), sa = Math.sin(ang);
          topPts.push(project3D(ca * rTop, yTop, sa * rTop, cam, cx, cy, scale));
          botPts.push(project3D(ca * rBot, yBot, sa * rBot, cam, cx, cy, scale));
        }

        const baseHex = passed ? "#059669" : (curSig <= -0.15 ? "#dc2626" : "#0284c7");
        const sideQuads = [];
        let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
        topPts.concat(botPts).forEach(p => {
          minX = Math.min(minX, p.sx); maxX = Math.max(maxX, p.sx);
          minY = Math.min(minY, p.sy); maxY = Math.max(maxY, p.sy);
        });

        for (let s = 0; s < sides; s++) {
          const nxt = (s + 1) % sides;
          const quad = [topPts[s], topPts[nxt], botPts[nxt], botPts[s]];
          const avgD = quad.reduce((acc, p) => acc + p.depth, 0) / 4;
          const light = 0.72 + 0.36 * (0.5 + 0.5 * Math.cos((s / sides) * Math.PI * 2 - cam.yaw + 0.6));
          sideQuads.push({ quad, avgD, light });
        }

        const trialsStr = ms.trials_count ? `${(ms.trials_count / 1000).toFixed(1)}K thử` : "Backtest";
        const wrVal = ms.oos_winrate_pct || ls.cumulative_winrate_pct || 54;
        const cumWr = ms.cumulative_winrate_pct || ls.cumulative_winrate_pct || wrVal;
        const statusTag = passed ? "ĐẠT" : "CHỜ";
        const shortN = (ms.short_name || `T${stageNo}`).replace(/^T\d\s*/, "");
        const label = `T${stageNo} ${shortN} (${statusTag}) • ${trialsStr} • Win ${wrVal}%`;

        const tooltipHtml = `
          <strong>Tầng ${stageNo}: ${ms.name || ls.name || ""}</strong><br>
          Trạng thái Live: <b style="color:${passed ? "#34d399" : "#fbbf24"}">${statusTag}</b> (Điểm ${ms.current_score_0_100 || ls.score_pct || "--"}/100)<br>
          Phép thử toàn lịch sử: <b>${Number(ms.trials_count || 10000).toLocaleString("en-US")}</b><br>
          OOS Winrate: <b>${wrVal}%</b> • PF: <b>${ms.profit_factor || "--"}</b><br>
          Hội tụ tích lũy T1→T${stageNo}: <b>${cumWr}% Win</b><br>
          <span style="color:#94a3b8;">Tối ưu: ${ms.best_variant_name || ls.passed_items || ""}</span>
        `;

        // Find leftmost and rightmost projected rim vertices for clean callout leader
        let leftP = topPts[0], rightP = topPts[0];
        topPts.forEach(p => {
          if (p.sx < leftP.sx) leftP = p;
          if (p.sx > rightP.sx) rightP = p;
        });

        ringObjs.push({
          depth: topPts.reduce((acc, p) => acc + p.depth, 0) / sides,
          label,
          labelSide: i % 2 === 0 ? "right" : "left",
          labelColor: baseHex,
          anchorLeft: leftP,
          anchorRight: rightP,
          hitBox: { x0: minX, x1: maxX, y0: minY, y1: maxY, html: tooltipHtml },
          draw(c2d) {
            sideQuads.sort((a, b) => b.avgD - a.avgD);
            sideQuads.forEach(q => {
              drawPoly(c2d, q.quad, shadeColor(baseHex, q.light, 0.90), "rgba(255,255,255,0.42)");
            });
            drawPoly(c2d, topPts, shadeColor(baseHex, 1.12, 0.34), shadeColor(baseHex, 0.85, 0.80));
          }
        });
      }

      // Decision Output Octahedron Tip below Tầng 6
      const passedCount = megaResult ? Number(megaResult.stages_passed_count ?? 0) : Number(funnelData?.stages_passed_count ?? 0);
      const tipHex = passedCount >= 4 ? "#059669" : (passedCount >= 2 ? "#0284c7" : "#d97706");
      const tipObj = buildCuboidFaces(
        -0.46, 0.46, -2.05, -1.60, -0.46, 0.46,
        tipHex,
        `KẾT LUẬN: ĐẠT ${passedCount}/6 TẦNG`,
        `<strong>Đầu Ra Phễu 6 Tầng</strong><br>Đạt: <b>${passedCount}/6 Tầng</b><br>Xác suất Mega +10D: <b>${megaResult?.mega_model?.prob_up_10d_pct || "--"}%</b>`,
        cam, cx, cy, scale, "right"
      );
      ringObjs.push(tipObj);

      // Paint rings from highest camera depth or bottom-up (since pitch > 0, top rings sit higher & are seen from above)
      cam.hitBoxes = ringObjs.map(b => b.hitBox);
      for (let i = ringObjs.length - 1; i >= 0; i--) {
        ringObjs[i].draw(ctx);
      }
      drawNonOverlappingLabels(ctx, ringObjs, w);
    };

    bind3DInteractions(canvas, tooltipEl, draw);
    draw();
  }

  // -------------------------------------------------------------------------
  // 2. 3D 6x6 INTER-STAGE SYNERGY & CORRELATION TERRAIN
  // -------------------------------------------------------------------------
  function render3DInterStageSynergy(canvas, megaResult, tooltipEl) {
    if (!canvas) return;
    const inter = (megaResult && megaResult.inter_stage) || {};
    const jmat = inter.joint_winrate_matrix || null;
    const lmat = inter.synergy_lift_matrix || null;
    const cmat = inter.corr_matrix || null;
    const labels = inter.stage_labels || ["T1", "T2", "T3", "T4", "T5", "T6"];

    const draw = () => {
      const { ctx, w, h } = setupCanvasHiDpi(canvas);
      const cam = getCam(canvas, 0.68, 0.48);
      ctx.clearRect(0, 0, w, h);

      const cx = w * 0.49;
      const cy = h * 0.56;
      const scale = Math.min(w, h) * 0.145;

      drawGroundGrid(ctx, cam, cx, cy, scale, 2.55, 0.85, -1.8);

      if (!jmat || !lmat) {
        ctx.fillStyle = "#64748b";
        ctx.font = "600 13px 'Inter', sans-serif";
        ctx.fillText("Đang tổng hợp ma trận liên kết 6×6...", w * 0.25, h * 0.5);
        return;
      }

      let minJwr = Infinity, maxJwr = -Infinity;
      for (let i = 0; i < 6; i++) {
        for (let j = 0; j < 6; j++) {
          const v = Number(jmat[i]?.[j] ?? 52);
          if (v < minJwr) minJwr = v;
          if (v > maxJwr) maxJwr = v;
        }
      }
      const loJ = minJwr - 1.5;
      const spanJ = Math.max(2.5, (maxJwr + 0.5) - loJ);

      const blocks = [];
      let bestPair = { i: 0, j: 1, lift: -99, wr: 50 };

      for (let i = 0; i < 6; i++) {
        for (let j = 0; j < 6; j++) {
          const jwr = Number(jmat[i]?.[j] ?? 52);
          const lift = Number(lmat[i]?.[j] ?? 0);
          const corr = Number(cmat?.[i]?.[j] ?? 0);
          if (i < j && (lift > bestPair.lift || (lift === bestPair.lift && jwr > bestPair.wr))) {
            bestPair = { i, j, lift, wr: jwr };
          }
          const px = (i - 2.5) * 0.80;
          const pz = (j - 2.5) * 0.80;
          const normH = Math.max(0.32, Math.min(3.15, 0.35 + ((jwr - loJ) / spanJ) * 2.70));
          const col = (i === j)
            ? "#64748b"
            : (lift >= 0.4 ? "#059669" : (lift >= 0.05 ? "#0284c7" : (lift >= -0.45 ? "#f59e0b" : "#e11d48")));

          const tipHtml = i === j
            ? `<strong>${labels[i]} (Đơn lẻ)</strong><br>Solo Winrate 10D: <b>${jwr.toFixed(1)}%</b>`
            : `<strong>Cộng hưởng T${i + 1} × T${j + 1}</strong><br>${labels[i]} × ${labels[j]}<br>Joint Winrate 10D: <b>${jwr.toFixed(1)}%</b><br>Synergy Lift: <b>${lift >= 0 ? "+" : ""}${lift.toFixed(1)} điểm %</b><br>Tương quan r = <b>${corr.toFixed(2)}</b>`;

          blocks.push(buildCuboidFaces(
            px - 0.30, px + 0.30, -1.8, -1.8 + normH, pz - 0.30, pz + 0.30,
            col, "", tipHtml, cam, cx, cy, scale
          ));
        }
      }

      blocks.sort((a, b) => b.depth - a.depth);
      cam.hitBoxes = blocks.map(b => b.hitBox);
      blocks.forEach(b => b.draw(ctx));

      // Project crisp axis ticks T1..T6 along floor rims
      ctx.font = "700 10.5px 'JetBrains Mono', monospace";
      ctx.fillStyle = "#334155";
      for (let k = 0; k < 6; k++) {
        const pRow = project3D((k - 2.5) * 0.80, -1.85, 2.75, cam, cx, cy, scale);
        ctx.fillText(`T${k + 1}`, pRow.sx - 7, pRow.sy + 4);
        const pCol = project3D(-2.78, -1.85, (k - 2.5) * 0.80, cam, cx, cy, scale);
        ctx.fillText(`T${k + 1}`, pCol.sx - 9, pCol.sy + 4);
      }

      // Highlight top synergy badge on canvas corner
      ctx.fillStyle = "rgba(236, 253, 245, 0.94)";
      ctx.strokeStyle = "#10b981";
      ctx.fillRect(10, 10, Math.min(w - 20, 320), 26);
      ctx.strokeRect(10, 10, Math.min(w - 20, 320), 26);
      ctx.fillStyle = "#065f46";
      ctx.font = "700 11px 'Inter', sans-serif";
      ctx.fillText(
        `Đỉnh cộng hưởng: T${bestPair.i + 1}×T${bestPair.j + 1} • Win ${bestPair.wr.toFixed(1)}% (${bestPair.lift >= 0 ? "+" : ""}${bestPair.lift.toFixed(1)}%)`,
        18, 27
      );
    };

    bind3DInteractions(canvas, tooltipEl, draw);
    draw();
  }

  // -------------------------------------------------------------------------
  // 3. 3D PORTFOLIO & CASH ALLOCATION VAULT (TAB 2)
  // -------------------------------------------------------------------------
  function render3DPortfolioAllocation(canvas, portfolioData, tooltipEl) {
    if (!canvas || !portfolioData) return;
    const draw = () => {
      const { ctx, w, h } = setupCanvasHiDpi(canvas);
      const cam = getCam(canvas, 0.52, 0.44);
      ctx.clearRect(0, 0, w, h);
      const cx = w * 0.48;
      const cy = h * 0.60;
      const scale = Math.min(w, h) * 0.145;

      drawGroundGrid(ctx, cam, cx, cy, scale);

      const sum = portfolioData.summary || {};
      const cashVnd = Number(sum.cash_vnd || 0);
      const navVnd = Math.max(1, Number(sum.total_nav_vnd || 1));
      const items = [
        {
          label: `TIỀN MẶT ${(sum.cash_ratio_pct || 0)}%`,
          val: cashVnd,
          color: "#059669",
          tooltip: `<b>Tiền mặt chưa mua cổ</b><br>Số dư: <b>${Math.round(cashVnd).toLocaleString("en-US")} VNĐ</b><br>Tỷ trọng NAV: <b>${sum.cash_ratio_pct || 0}%</b>`
        },
        ...(portfolioData.holdings || []).slice(0, 7).map(hd => ({
          label: `${hd.symbol} ${hd.weight_pct || 0}%`,
          val: Number(hd.market_value_vnd || 0),
          color: Number(hd.unrealized_pnl_pct || 0) >= 0 ? "#0284c7" : "#dc2626",
          tooltip: `<b>${hd.symbol}</b> (${hd.shares} CP)<br>Giá trị: <b>${Math.round(hd.market_value_vnd || 0).toLocaleString("en-US")} VNĐ</b><br>Lãi/Lỗ: <b>${hd.unrealized_pnl_pct >= 0 ? "+" : ""}${hd.unrealized_pnl_pct}%</b>`
        }))
      ];

      const maxVal = Math.max(navVnd * 0.2, ...items.map(i => i.val));
      const count = items.length;
      const blocks = items.map((it, idx) => {
        const px = (idx - (count - 1) / 2) * 1.1;
        const pz = (idx % 2 === 0 ? -0.35 : 0.35);
        const hBar = Math.max(0.35, (it.val / maxVal) * 3.4);
        return buildCuboidFaces(
          px - 0.38, px + 0.38, -2.0, -2.0 + hBar, pz - 0.38, pz + 0.38,
          it.color, it.label, it.tooltip, cam, cx, cy, scale
        );
      });

      blocks.sort((a, b) => b.depth - a.depth);
      cam.hitBoxes = blocks.map(b => b.hitBox);
      blocks.forEach(b => b.draw(ctx));
      drawNonOverlappingLabels(ctx, blocks, w);
    };

    bind3DInteractions(canvas, tooltipEl, draw);
    draw();
  }

  global.VN100Quant3D = {
    render3DFunnel6Stages,
    render3DInterStageSynergy,
    render3DPortfolioAllocation
  };
})(window);
