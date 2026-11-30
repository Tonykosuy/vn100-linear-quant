/**
 * VN100 Quant Pro — Google Apps Script Connector (Google Sheets + Optional Gmail Backup)
 *
 * HƯỚNG DẪN CÀI ĐẶT NHANH (2 PHÚT):
 * 1. Mở Google Sheets bất kỳ -> Tiện ích mở rộng -> Apps Script.
 * 2. Xóa code mặc định, dán toàn bộ code này vào và nhấn Lưu.
 * 3. Chọn Triển khai (Deploy) -> Triển khai mới (New deployment) -> Loại: Ứng dụng web (Web app).
 *    - Người thực thi (Execute as): Tôi (Me)
 *    - Người có quyền truy cập (Who has access): Bất kỳ ai (Anyone)
 * 4. Copy URL Web App (.../exec) dán vào ô "Google Sheets Web App URL" trong VN100 Quant -> Cài đặt Mail & Sheets!
 */

function doPost(e) {
  try {
    var payload = JSON.parse(e.postData.contents || "{}");
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var nowStr = Utilities.formatDate(new Date(), "Asia/Ho_Chi_Minh", "yyyy-MM-dd HH:mm:ss");

    // 1. Update Portfolio & Cash Sheet
    if (payload.portfolio) {
      var pf = payload.portfolio;
      var shPf = ensureSheet(ss, "Portfolio_Cash", [
        "Thời gian", "Mã CP", "Số lượng", "Giá vốn (K)", "Giá Live (K)",
        "Lãi/Lỗ (VNĐ)", "Lãi/Lỗ %", "Mốc Mua Nhồi (K)", "Mốc Bán Chốt (K)", "Cắt lỗ (K)", "Khuyến nghị"
      ]);
      var sum = pf.summary || {};
      var rows = [];
      rows.push([
        nowStr, "TIEN_MAT_KHA_DUNG", "-", "-", "-",
        sum.cash_vnd || 0, (sum.cash_ratio_pct || 0) + "% NAV",
        "Sức mua: " + (sum.deployable_cash_per_buy_vnd || 0), "-", "-",
        sum.cash_health_label || ""
      ]);
      (pf.holdings || []).forEach(function (h) {
        var bTxt = (h.buy_ladder || []).map(function (b) { return b.price; }).join(" | ");
        var sTxt = (h.sell_ladder || []).map(function (s) { return s.price; }).join(" | ");
        rows.push([
          nowStr, h.symbol, h.shares, h.avg_price, h.current_price,
          h.unrealized_pnl_vnd, h.unrealized_pnl_pct + "%",
          bTxt, sTxt, h.stop_loss || "", h.action_advice || ""
        ]);
      });
      if (shPf.getLastRow() > 1) shPf.getRange(2, 1, shPf.getLastRow() - 1, 11).clearContent();
      shPf.getRange(2, 1, rows.length, 11).setValues(rows);
    }

    // 2. Append Single-Ticker Ladder Signal
    if (payload.signal_ladder) {
      var tl = payload.signal_ladder;
      var shSig = ensureSheet(ss, "Buy_Sell_Signals", [
        "Thời gian", "Mã CP", "Giá Live", "Điểm Tổng hợp", "Kết luận",
        "Mốc Mua Nhồi (1-Decimal)", "Mốc Bán Chốt (1-Decimal)", "Cắt lỗ"
      ]);
      shSig.appendRow([
        nowStr,
        tl.symbol || "",
        tl.current_price || "",
        tl.composite_score || "",
        tl.verdict_label || "",
        (tl.buy_ladder || []).map(function (b) { return b.price + " (" + b.alloc_pct + "%)"; }).join(" -> "),
        (tl.sell_ladder || []).map(function (s) { return s.price + " (" + s.alloc_pct + "%)"; }).join(" -> "),
        (tl.stop_loss_levels || []).map(function (x) { return x.price; }).join(" / ")
      ]);
    }

    // 3. Append Breaking Alerts & News Triggers
    if (Array.isArray(payload.alerts) && payload.alerts.length > 0) {
      var shAl = ensureSheet(ss, "VN_News_Alerts", [
        "Thời gian", "Mức độ", "Mã CP", "Loại Cảnh báo", "Tiêu đề", "Chi tiết / Mốc giá", "Link nguồn"
      ]);
      payload.alerts.forEach(function (al) {
        shAl.appendRow([
          al.triggered_at || nowStr,
          al.priority || "HIGH",
          al.symbol || "",
          al.kind || "",
          al.title || "",
          al.detail || "",
          al.url || ""
        ]);
      });
    }

    return ContentService.createTextOutput(JSON.stringify({ ok: true, synced_at: nowStr }))
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({ ok: false, error: err.toString() }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}

function ensureSheet(ss, name, headers) {
  var sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.getRange(1, 1, 1, headers.length).setValues([headers]).setFontWeight("bold");
  }
  return sh;
}

/**
 * Tạo tab Portfolio_Input để bạn sửa Danh mục & Tiền mặt trực tiếp trên điện thoại/Sheets,
 * đồng thời đồng bộ tự động lên GitHub Actions 24/7 qua URL Web App (?action=portfolio&token=...).
 */
function initializePortfolioInputSheet() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName("Portfolio_Input");
  if (!sh) sh = ss.insertSheet("Portfolio_Input");
  if (sh.getLastRow() === 0) {
    sh.getRange("A1:C1").setValues([["CẤU HÌNH DANH MỤC VN100", "GIÁ TRỊ", "GHI CHÚ"]]).setFontWeight("bold").setBackground("#0f172a").setFontColor("#ffffff");
    sh.getRange("A2:C3").setValues([
      ["Tiền mặt khả dụng (VNĐ)", 100000000, "Ví dụ: 150000000 (150 triệu)"],
      ["Hồ sơ rủi ro", "balanced", "safety / balanced / growth / high_risk"]
    ]);
    sh.getRange("A5:C5").setValues([["Mã CP", "Số lượng (CP)", "Giá vốn (nghìn VNĐ)"]]).setFontWeight("bold").setBackground("#e2e8f0");
    sh.getRange("A6:C7").setValues([
      ["FPT", 1000, 50.0],
      ["VCB", 1000, 60.0]
    ]);
  }
  // Sinh API_TOKEN mặc định nếu chưa có trong Script Properties
  var props = PropertiesService.getScriptProperties();
  if (!props.getProperty("API_TOKEN")) {
    props.setProperty("API_TOKEN", Utilities.getUuid().replace(/-/g, "").slice(0, 24));
  }
  Logger.log("API_TOKEN = " + props.getProperty("API_TOKEN"));
}

function readPortfolioInput_(ss) {
  var sh = ss.getSheetByName("Portfolio_Input");
  if (!sh) return null;
  var cashVnd = Number(sh.getRange("B2").getValue() || 0);
  var riskProfile = String(sh.getRange("B3").getValue() || "balanced").trim();
  var lastRow = sh.getLastRow();
  var holdings = [];
  if (lastRow >= 6) {
    var vals = sh.getRange(6, 1, lastRow - 5, 3).getValues();
    vals.forEach(function (row) {
      var sym = String(row[0] || "").toUpperCase().trim();
      var shares = Number(row[1] || 0);
      var avgP = Number(row[2] || 0);
      if (sym && shares > 0) {
        holdings.push({ symbol: sym, shares: shares, avg_price: avgP });
      }
    });
  }
  return {
    cash_vnd: cashVnd,
    risk_profile: riskProfile,
    holdings: holdings,
    updated_at: Utilities.formatDate(new Date(), "Asia/Ho_Chi_Minh", "yyyy-MM-dd HH:mm:ss")
  };
}

/**
 * API GET (?action=portfolio&token=...) cho GitHub Actions đọc Danh mục mới nhất từ Google Sheets.
 */
function doGet(e) {
  try {
    var params = (e && e.parameter) || {};
    var props = PropertiesService.getScriptProperties();
    var expectedToken = props.getProperty("API_TOKEN") || "";
    if (expectedToken && String(params.token || "") !== expectedToken) {
      return ContentService.createTextOutput(JSON.stringify({ ok: false, error: "Unauthorized token" }))
        .setMimeType(ContentService.MimeType.JSON);
    }
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var pf = readPortfolioInput_(ss);
    if (!pf) {
      return ContentService.createTextOutput(JSON.stringify({ ok: false, error: "Chưa chạy initializePortfolioInputSheet()" }))
        .setMimeType(ContentService.MimeType.JSON);
    }
    return ContentService.createTextOutput(JSON.stringify(pf)).setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService.createTextOutput(JSON.stringify({ ok: false, error: err.toString() }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}

/**
 * Trigger chạy mỗi 5 phút trong giờ giao dịch (09:00-15:00 T2-T6) trên máy chủ miễn phí của Google:
 *  - Tải public VN100 snapshot từ nhánh `market-data` trên GitHub (cache 15 phút)
 *  - Kéo giá Live SSI iBoard VN100
 *  - Bắn MailApp tức thời khi mã Danh mục hoặc Top VN100 chạm vùng <=5% hoặc thị trường có cú sập sàn hàng loạt!
 */
function watchLiveIntraday5Min() {
  var now = new Date();
  var day = Number(Utilities.formatDate(now, "Asia/Ho_Chi_Minh", "u")); // 1=Mon..7=Sun
  var hm = Number(Utilities.formatDate(now, "Asia/Ho_Chi_Minh", "HHmm"));
  if (day > 5 || hm < 855 || hm > 1505) return;

  var cache = CacheService.getScriptCache();
  var snapRaw = cache.get("VN100_PUBLIC_SNAP");
  if (!snapRaw) {
    var snapUrl = PropertiesService.getScriptProperties().getProperty("SNAPSHOT_URL")
      || "https://raw.githubusercontent.com/Tonykosuy/vn100-linear-quant/market-data/vn100_public_snapshot.json";
    var rSnap = UrlFetchApp.fetch(snapUrl, { muteHttpExceptions: true });
    if (rSnap.getResponseCode() !== 200) return;
    snapRaw = rSnap.getContentText();
    if (snapRaw.length < 95000) cache.put("VN100_PUBLIC_SNAP", snapRaw, 900);
  }
  var snap = JSON.parse(snapRaw);
  var ladders = snap.ladders_by_symbol || {};

  var rSsi = UrlFetchApp.fetch("https://iboard-query.ssi.com.vn/stock/group/VN100", {
    headers: { "Origin": "https://iboard.ssi.com.vn", "Referer": "https://iboard.ssi.com.vn/" },
    muteHttpExceptions: true
  });
  if (rSsi.getResponseCode() !== 200) return;
  var ssiData = (JSON.parse(rSsi.getContentText()).data) || [];
  var liveMap = {};
  var floorHits = 0;
  ssiData.forEach(function (it) {
    var sym = String(it.stockSymbol || "").toUpperCase();
    var p = Number(it.matchedPrice || it.refPrice || 0) / 1000.0;
    var chgPct = Number(it.priceChangePercent || 0);
    if (sym && p > 0) {
      liveMap[sym] = { price: p, chgPct: chgPct };
      if (chgPct <= -6.4) floorHits++;
    }
  });

  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var pf = readPortfolioInput_(ss) || { holdings: [] };
  var pfSet = {};
  (pf.holdings || []).forEach(function (h) { pfSet[h.symbol] = true; });

  var alerts = [];
  if (floorHits >= 5 && !cache.get("DEDUP_FLASH_CRASH")) {
    cache.put("DEDUP_FLASH_CRASH", "1", 14400);
    alerts.push("🚨 [CẢNH BÁO SẬP SÀN] Có " + floorHits + " mã VN100 giảm sàn (≤ -6.4%) ngay lúc này!");
  }

  Object.keys(liveMap).forEach(function (sym) {
    var lv = liveMap[sym];
    var lad = ladders[sym];
    if (!lad) return;
    var coreBuy = Number(lad.core_buy || 0);
    var sell1 = Number((lad.sell_ladder || [])[0] || 0);
    var hardSl = Number(lad.hard_sl || 0);
    if (coreBuy <= 0) return;

    var distBuyPct = ((lv.price - coreBuy) / coreBuy) * 100.0;
    var inPf = !!pfSet[sym];

    if (inPf && hardSl > 0 && lv.price <= hardSl * 1.02 && !cache.get("DEDUP_SL_" + sym)) {
      cache.put("DEDUP_SL_" + sym, "1", 14400);
      alerts.push("⛔ [" + sym + " DANH MỤC] Giá " + lv.price.toFixed(1) + "K chạm/thủng Stop-Loss " + hardSl.toFixed(1) + "K!");
    } else if (inPf && distBuyPct <= 5.0 && !cache.get("DEDUP_PFB_" + sym)) {
      cache.put("DEDUP_PFB_" + sym, "1", 14400);
      alerts.push("🟢 [" + sym + " DANH MỤC] Giá " + lv.price.toFixed(1) + "K cách Mốc Nhồi Mua " + coreBuy.toFixed(1) + "K (" + distBuyPct.toFixed(1) + "%)!");
    } else if (inPf && sell1 > 0 && lv.price >= sell1 * 0.98 && !cache.get("DEDUP_PFS_" + sym)) {
      cache.put("DEDUP_PFS_" + sym, "1", 14400);
      alerts.push("🟠 [" + sym + " DANH MỤC] Giá " + lv.price.toFixed(1) + "K áp sát Mốc Chốt Lời 1 (" + sell1.toFixed(1) + "K)!");
    } else if (!inPf && distBuyPct <= 5.0 && Number(lad.score || 0) >= 62 && Number(lad.rr || 0) >= 1.5 && !cache.get("DEDUP_VN100_" + sym)) {
      cache.put("DEDUP_VN100_" + sym, "1", 21600);
      alerts.push("🎯 [VN100 CÁCH ≤5%] " + sym + " giá " + lv.price.toFixed(1) + "K sát Mua 1 " + coreBuy.toFixed(1) + "K (" + distBuyPct.toFixed(1) + "% • Điểm " + lad.score + "/100 • R:R 1:" + lad.rr + ")");
    }
  });

  if (alerts.length > 0) {
    var targetEmail = PropertiesService.getScriptProperties().getProperty("TARGET_EMAIL") || Session.getActiveUser().getEmail();
    if (targetEmail) {
      MailApp.sendEmail({
        to: targetEmail,
        subject: "⚡ [VN100 Radar 5p] " + alerts.length + " tín hiệu khẩn lúc " + Utilities.formatDate(now, "Asia/Ho_Chi_Minh", "HH:mm"),
        htmlBody: "<h3>VN100 Quant — Radar Trực Tiếp 5 Phút</h3><ul><li>" + alerts.join("</li><li>") + "</li></ul><p><small>Nguồn: SSI Live + VN100 Quant Cloud Snapshot</small></p>"
      });
    }
  }
}

function setupFast5MinTriggers() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === "watchLiveIntraday5Min") ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger("watchLiveIntraday5Min").timeBased().everyMinutes(5).create();
  initializePortfolioInputSheet();
  Logger.log("Đã cài trigger 5 phút & tạo sheet Portfolio_Input thành công!");
}
