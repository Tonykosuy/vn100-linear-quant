"""
Full-history backtest report generator.

Usage:
    py backtest_report.py                    # default symbols
    py backtest_report.py FPT VCB HPG        # custom symbols
    py backtest_report.py --all              # all VN100 (slow)

Outputs (folder backtest_results/):
    <SYM>_summary.json          econometric tests (ADF, ARCH-LM, Kupiec) + model params
    <SYM>_walk_forward.csv      matrix: train window x forecast horizon -> MAPE, RMSE, direction, coverage
    <SYM>_time_machine.csv      Q1/2024 -> Apr/2024+, etc: predicted vs actual for 1W/2W/1M
    ALL_walk_forward.csv        concatenation across symbols (for tuning / training)
"""

import csv
import json
import os
import sys
import time

import quant_engine
import quant_models as qm

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_results")
CHECKPOINTS = 80  # walk-forward anchor points across the full history (more = more samples per cell)
DEFAULT = ["FPT", "VCB", "HPG", "ACB", "VNM", "MWG", "SSI", "VIC"]
PRESETS = [
    ("3M", "2024-03-31"), ("6M", "2024-06-30"), ("1Y", "2024-12-31"),
    ("3M", "2025-03-31"), ("3M", "2025-06-30"), ("1M", "2025-09-30"),
]


def run_symbol(sym, all_rows, tm_all):
    now = int(time.time())
    candles = quant_engine.fetch_ohlcv_with_proof(sym, "1D", now - 5 * 365 * 86400, now)["candles"]
    print(f"[{sym}] {len(candles)} bars {candles[0]['date']} -> {candles[-1]['date']}")

    suite = qm.compute_quant_forecast_suite(candles[-91:], candles, "3M", "2024-03-31")
    wf = qm.run_walk_forward_backtest_matrix(candles, num_checkpoints=CHECKPOINTS)

    with open(os.path.join(OUT, f"{sym}_summary.json"), "w", encoding="utf-8") as f:
        slim = dict(suite)
        slim["models_detail"] = {k: {kk: vv for kk, vv in v.items() if kk not in ("trajectory", "cone_series", "sample_paths")}
                                 for k, v in suite["models_detail"].items()}
        json.dump(slim, f, ensure_ascii=False, indent=2)

    wf_rows = []
    for tf, t in wf.get("timeframes", {}).items():
        for hk, h in t["horizons"].items():
            row = {"symbol": sym, "train_window": tf, "horizon": hk, "samples": h["samples"],
                   "close_mape_pct": h["ensemble_mape_pct"], "open_mape_pct": h["open_price_mape_pct"],
                   "amplitude_mae_pct": h["amplitude_mae_pct"], "rmse": h["rmse"],
                   "direction_acc_pct": h["direction_accuracy_pct"],
                   "coverage68_pct": h["coverage_68_pct"], "coverage95_pct": h["coverage_95_pct"],
                   "best_model": h["best_model"]}
            row.update({f"mape_{k}": v for k, v in h["model_mape"].items()})
            wf_rows.append(row)
    write_csv(os.path.join(OUT, f"{sym}_walk_forward.csv"), wf_rows)
    all_rows.extend(wf_rows)

    tm_rows = []
    for tf, d in PRESETS:
        try:
            bt = qm.run_historical_cutoff_forecast(candles, tf, d)
        except Exception as exc:
            print(f"  skip {tf}@{d}: {exc}")
            continue
        for hk, h in bt["horizons"].items():
            a, p = h["actual"], h["predicted"]
            if not a["available"]:
                continue
            tm_rows.append({
                "symbol": sym, "train_window": tf, "anchor_date": bt["anchor_date"], "horizon": hk,
                "target_date": a["date"], "anchor_price": h["anchor_price"],
                "pred_open": p["ensemble_open"], "act_open": a["open"],
                "pred_close": p["ensemble_close"], "act_close": a["close"],
                "pred_band68_lo": p["band_68"][0], "pred_band68_hi": p["band_68"][1],
                "pred_band95_lo": p["band_95"][0], "pred_band95_hi": p["band_95"][1],
                "pred_amp_pct": p["pred_amplitude_pct"], "act_amp_pct": a["actual_amplitude_pct"],
                "mape_pct": a["mape_pct"], "in68": a["inside_68_band"], "in95": a["inside_95_band"],
                "direction_ok": a["direction_correct"], "best_model": a["best_model"],
            })
    write_csv(os.path.join(OUT, f"{sym}_time_machine.csv"), tm_rows)
    tm_all.extend(tm_rows)


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main():
    os.makedirs(OUT, exist_ok=True)
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--all" in sys.argv:
        args = [s["symbol"] for s in quant_engine.fetch_vn100_board()["stocks"]]
    symbols = [s.upper() for s in args] or DEFAULT
    all_rows, tm_all = [], []
    for s in symbols:
        try:
            run_symbol(s, all_rows, tm_all)
        except Exception as exc:
            print(f"[{s}] FAILED: {exc}")
    write_csv(os.path.join(OUT, "ALL_walk_forward.csv"), all_rows)
    write_csv(os.path.join(OUT, "ALL_time_machine.csv"), tm_all)
    print(f"Done. Files in: {OUT}")


if __name__ == "__main__":
    main()
