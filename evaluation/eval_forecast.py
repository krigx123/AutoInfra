"""
Backtest of the time-to-Zone-C forecast (services/forecast.py) and of the fleet-context rule
(services/fleet_context.py). Writes outputs/evaluation_phase6/forecast/ and .../fleet_context/.

Forecast backtest
  * Truth: BRG-01 first reaches the indicative Zone C level (RMS 0.424 g) at a known snapshot.
  * At every BRG-01 snapshot from its sustained-alarm onset to that time, issue a forecast using only the
    readings up to then, and compare it with the hours that actually remained.
  * Reported per window length: how often a forecast was issued, median absolute error, the share of forecasts
    that were optimistic (said more time was left than there was: the dangerous direction), and how often the
    truth fell inside the stated range.
  * Controls: on BRG-02..04 count forecasts that said Zone C within 72 h; none of them ever reached Zone C.
  This is one run-to-failure. The numbers show how the method behaved here, not how it generalises.

Fleet-context comparison
  * Same notification rules with and without the follower cap; P1 readings and first-P1 time per bearing.
  * Diagnosis confidence on flagged, valid snapshots of the control bearings, with and without the factor.

Run: python -m evaluation.eval_forecast
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import out_dir, run_metadata, write_json  # noqa: E402
from services import fleet_context, forecast  # noqa: E402
from services.history_service import derive_fault_episodes, load_series  # noqa: E402

BEARINGS = ["BRG-01", "BRG-02", "BRG-03", "BRG-04"]
WINDOWS = [6.0, 12.0, 24.0]


def _series(b):
    s, _ = load_series(b)
    return s.sort_values("timestamp").reset_index(drop=True)


def forecast_backtest():
    out = out_dir("forecast")
    target = forecast.zone_c_rms_g()
    s1 = _series("BRG-01")
    valid = s1[s1.rms >= forecast.CONFIG["signal_loss_rms_g"]]
    hit = valid[valid.rms >= target]
    truth = pd.Timestamp(hit.timestamp.iloc[0])
    onset = fleet_context.alarm_onsets(s1).dropna().iloc[0]
    issue = valid[(pd.to_datetime(valid.timestamp, utc=True) >= onset) & (pd.to_datetime(valid.timestamp, utc=True) < truth)]
    controls = {b: _series(b) for b in BEARINGS[1:]}
    default = forecast.CONFIG["window_hours"]
    rows, summary = [], []
    for w in WINDOWS:
        forecast.CONFIG["window_hours"] = w
        recs = []
        for ts in issue.timestamp:
            f = forecast.forecast_at(s1, ts)
            actual = (truth - pd.Timestamp(ts)).total_seconds() / 3600
            rec = {"window_h": w, "issued": pd.Timestamp(ts).isoformat(), "actual_h": round(actual, 2), "status": f["status"],
                   "pred_h": f["hours_to_zone_c"], "fast_h": (f["range_hours"] or [None, None])[0], "slow_h": (f["range_hours"] or [None, None])[1]}
            recs.append(rec)
        df = pd.DataFrame(recs)
        made = df[df.status == "forecast"]
        err = (made.pred_h - made.actual_h)
        inside = ((made.fast_h <= made.actual_h) & ((made.slow_h.isna()) | (made.actual_h <= made.slow_h)))
        fast_err = (made.fast_h - made.actual_h)
        false_alarms = 0
        control_forecasts = 0
        for b, s in controls.items():
            v = s[s.rms >= forecast.CONFIG["signal_loss_rms_g"]]
            for ts in v.timestamp.iloc[::6]:  # hourly
                f = forecast.forecast_at(s, ts)
                if f["status"] == "forecast":
                    control_forecasts += 1
                    if f["hours_to_zone_c"] is not None and f["hours_to_zone_c"] <= 72:
                        false_alarms += 1
        summary.append({
            "window_h": w,
            "issue_points": int(len(df)),
            "forecasts_made": int(len(made)),
            "coverage_share": round(len(made) / max(len(df), 1), 3),
            "median_abs_error_h": round(float(err.abs().median()), 1) if len(made) else None,
            "optimistic_share": round(float((err > 0).mean()), 3) if len(made) else None,
            "fast_bound_median_abs_error_h": round(float(fast_err.abs().median()), 1) if len(made) else None,
            "fast_bound_optimistic_share": round(float((fast_err > 0).mean()), 3) if len(made) else None,
            "truth_inside_range_share": round(float(inside.mean()), 3) if len(made) else None,
            "control_hourly_forecasts": control_forecasts,
            "control_zone_c_within_72h": false_alarms,
        })
        rows.extend(recs)
    forecast.CONFIG["window_hours"] = default
    detail = pd.DataFrame(rows)
    detail.to_csv(out / "forecast_backtest_BRG01.csv", index=False)
    pd.DataFrame(summary).to_csv(out / "forecast_summary.csv", index=False)

    fig, ax = plt.subplots(figsize=(9, 4.5))
    d = detail[(detail.window_h == default) & (detail.status == "forecast")]
    x = pd.to_datetime(d.issued)
    ax.plot(pd.to_datetime(detail[detail.window_h == default].issued), detail[detail.window_h == default].actual_h, color="black", lw=1.5, label="Hours actually left")
    ax.scatter(x, d.pred_h, s=8, color="#d9822b", label=f"Forecast ({default:.0f} h window)")
    ax.vlines(x, d.fast_h, d.slow_h.fillna(forecast.CONFIG["max_horizon_hours"]), color="#d9822b", alpha=0.15, lw=1)
    ax.set_ylim(0, 200)
    ax.set_ylabel("Hours until indicative Zone C")
    ax.set_xlabel("Forecast issued (UTC), BRG-01")
    ax.set_title("Time-to-Zone-C forecast vs what happened (BRG-01, one run)")
    ax.legend(loc="upper right")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out / "forecast_backtest_BRG01.png", dpi=150)
    plt.close(fig)
    return {"truth_zone_c_at": truth.isoformat(), "onset": onset.isoformat(), "target_rms_g": round(target, 4),
            "default_window_h": default, "by_window": summary}


def fleet_context_comparison():
    from agents.diagnostic_agent import DiagnosticAgent
    from services import notification_service as ns

    out = out_dir("fleet_context")
    fleet_context.invalidate()
    onsets = fleet_context._fleet_onsets()
    rows = []
    for b in BEARINGS:
        s = _series(b)
        eps, _ = derive_fault_episodes(s, b)
        for label, ctx in (("before", None), ("after", onsets)):
            pr = [ns.evaluate_index(s, b, i, eps, ctx).priority for i in range(len(s))]
            p1 = [s.timestamp.iloc[i] for i, p in enumerate(pr) if p == "P1"]
            p2 = [s.timestamp.iloc[i] for i, p in enumerate(pr) if p == "P2"]
            rows.append({"bearing": b, "variant": label, "p1_readings": len(p1), "p2_readings": len(p2),
                         "first_p1": pd.Timestamp(p1[0]).isoformat() if p1 else None,
                         "first_p2": pd.Timestamp(p2[0]).isoformat() if p2 else None})
    notif = pd.DataFrame(rows)
    notif.to_csv(out / "notification_priority_before_after.csv", index=False)

    agent = DiagnosticAgent()
    conf = []
    factor = fleet_context.CONFIG["follower_confidence"]
    for b in BEARINGS:
        s = _series(b)
        flagged = s[(s.anomaly_status == "POTENTIAL_ANOMALY") & (s.rms >= 0.01) & (pd.to_datetime(s.timestamp, utc=True) >= pd.Timestamp("2004-02-18T00:00Z"))]
        for _, r in flagged.iloc[::3].iterrows():
            ctx = {"component_id": b, "timestamp": pd.Timestamp(r.timestamp).isoformat(), "reconstruction_error": r.reconstruction_error,
                   "threshold": r.selected_threshold, "anomaly_status": r.anomaly_status, "clipping_flag": bool(r.get("clipping_flag", False)),
                   "recent_anomalous": [], "telemetry": {k: r[k] for k in ("rms", "kurtosis", "peak_to_peak") if k in r}}
            fleet_context.CONFIG["follower_confidence"] = 1.0
            before = agent.execute(ctx)["diagnosis"]
            fleet_context.CONFIG["follower_confidence"] = factor
            after = agent.execute(ctx)["diagnosis"]
            conf.append({"bearing": b, "timestamp": ctx["timestamp"], "fault_code": after.fault_code,
                         "confidence_before": before.confidence, "confidence_after": after.confidence})
    fleet_context.CONFIG["follower_confidence"] = factor
    cdf = pd.DataFrame(conf)
    cdf.to_csv(out / "diagnosis_confidence_before_after.csv", index=False)
    agg = cdf.groupby("bearing").agg(n=("confidence_after", "size"), before_max=("confidence_before", "max"),
                                     before_median=("confidence_before", "median"), after_max=("confidence_after", "max"),
                                     after_median=("confidence_after", "median")).round(3).reset_index()
    return {"notifications": notif.to_dict(orient="records"), "diagnosis_confidence_from_18_feb": agg.to_dict(orient="records"),
            "config": fleet_context.CONFIG}


def main():
    fc = forecast_backtest()
    write_json(out_dir("forecast") / "forecast_summary.json", {"result": fc, "run": run_metadata()})
    fl = fleet_context_comparison()
    write_json(out_dir("fleet_context") / "fleet_context_summary.json", {"result": fl, "run": run_metadata()})
    print(pd.DataFrame(fc["by_window"]).to_string(index=False))
    print(pd.DataFrame(fl["notifications"]).to_string(index=False))
    print(pd.DataFrame(fl["diagnosis_confidence_from_18_feb"]).to_string(index=False))


if __name__ == "__main__":
    main()
