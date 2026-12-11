"""
AutoInfra: Dashboard Plotly charts.
One Plotly template ("autoinfra") matching the annunciator-HMI theme: graphite background,
muted grid, Barlow type; series colours are neutral, state colours appear only for thresholds,
alarms and severity bands.
"""

from typing import Dict, Optional

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

INK = "#DCE2E8"
MUTED = "#8995A1"
GRID = "#2E363E"
PANEL = "#1A1F24"
SERIES = ["#A9B8C6", "#6F9FD8", "#B39DDB", "#80CBC4"]   # neutral first; blue for the primary measure
NORMAL, ADVISORY, CRITICAL, INDETERMINATE, INFO = "#7FA89B", "#D9A441", "#E0524F", "#9A8FBF", "#6F9FD8"

pio.templates["autoinfra"] = go.layout.Template(
    layout=go.Layout(
        paper_bgcolor=PANEL,
        plot_bgcolor=PANEL,
        font=dict(family="Barlow, 'Segoe UI', sans-serif", size=13, color=INK),
        title=dict(font=dict(family="'Barlow Semi Condensed', Barlow, sans-serif", size=17, color=INK), x=0, xanchor="left"),
        colorway=SERIES,
        xaxis=dict(gridcolor=GRID, zerolinecolor=GRID, linecolor="#3A444E", tickfont=dict(color=MUTED), title_font=dict(color=MUTED)),
        yaxis=dict(gridcolor=GRID, zerolinecolor=GRID, linecolor="#3A444E", tickfont=dict(color=MUTED), title_font=dict(color=MUTED)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(color=MUTED)),
        hoverlabel=dict(bgcolor="#2A323A", bordercolor="#3A444E", font=dict(color=INK, family="Barlow")),
        margin=dict(l=56, r=24, t=64, b=48),
        hovermode="x unified",
    )
)
pio.templates.default = "autoinfra"


def apply_dark_theme(fig: go.Figure) -> go.Figure:
    """Apply the shared AutoInfra template (name kept for backwards compatibility)."""
    fig.update_layout(template="autoinfra")
    return fig


def create_vibration_timeline_chart(df: pd.DataFrame, bearing_id: str) -> go.Figure:
    """RMS and peak-to-peak (g) on the left axis, excess kurtosis on the right axis."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["rms"], mode="lines", name="RMS acceleration (g)",
                             line=dict(color=INFO, width=1.8)))
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["peak_to_peak"], mode="lines", name="Peak-to-peak (g)",
                             line=dict(color="#A9B8C6", width=1.1)))
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["kurtosis"], mode="lines", name="Excess kurtosis",
                             line=dict(color="#B39DDB", width=1.1, dash="dot"), yaxis="y2"))
    fig.update_layout(
        title=f"{bearing_id} vibration features", xaxis_title="UTC", yaxis_title="g",
        yaxis2=dict(title="Excess kurtosis", overlaying="y", side="right", showgrid=False,
                    tickfont=dict(color=MUTED), title_font=dict(color=MUTED)),
        height=380,
    )
    return apply_dark_theme(fig)


def create_reconstruction_error_chart(df: pd.DataFrame, bearing_id: str, threshold: float = 0.589656) -> go.Figure:
    """Reconstruction error (log scale) with the Q99 threshold line and anomaly markers."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["reconstruction_error"], mode="lines", name="Reconstruction error",
                             line=dict(color="#A9B8C6", width=1.2)))
    anomaly_mask = df["anomaly_status"] == "POTENTIAL_ANOMALY"
    if anomaly_mask.any():
        fig.add_trace(go.Scatter(x=df.loc[anomaly_mask, "timestamp"], y=df.loc[anomaly_mask, "reconstruction_error"],
                                 mode="markers", name="Above threshold",
                                 marker=dict(size=5, color=CRITICAL, line=dict(width=0))))
    if "clipping_flag" in df.columns and df["clipping_flag"].astype(bool).any():
        cm = df["clipping_flag"].astype(bool)
        fig.add_trace(go.Scatter(x=df.loc[cm, "timestamp"], y=df.loc[cm, "reconstruction_error"], mode="markers",
                                 name="DAQ clipping", marker=dict(size=12, symbol="diamond-open", color=ADVISORY, line=dict(width=2))))
    fig.add_hline(y=threshold, line_dash="dash", line_color=ADVISORY, line_width=1.5,
                  annotation_text=f"Q99 threshold {threshold:.4f}", annotation_position="top left",
                  annotation_font_color=ADVISORY)
    if "split" in df.columns:
        for _, row in df.drop_duplicates(subset=["split"], keep="first").iloc[1:].iterrows():
            fig.add_vline(x=row["timestamp"], line_width=1, line_dash="dot", line_color=MUTED)
            fig.add_annotation(x=row["timestamp"], y=1, yref="paper", text=f"{str(row['split'])} split starts",
                               showarrow=False, xanchor="left", font=dict(color=MUTED, size=11))
    fig.update_layout(title=f"{bearing_id} autoencoder reconstruction error", xaxis_title="UTC",
                      yaxis_title="Reconstruction MSE (log)", yaxis_type="log", height=400)
    return apply_dark_theme(fig)


def create_feature_error_bar(feature_errors: Dict[str, float]) -> go.Figure:
    """Horizontal bar of per-feature squared error (which feature the model failed to reconstruct)."""
    items = sorted(feature_errors.items(), key=lambda kv: kv[1])
    fig = go.Figure(go.Bar(x=[v for _, v in items], y=[k for k, _ in items], orientation="h",
                           marker=dict(color=[INFO if i == len(items) - 1 else "#5A6672" for i in range(len(items))]),
                           text=[f"{v:.3g}" for _, v in items], textposition="outside", cliponaxis=False))
    fig.update_layout(title="Reconstruction error by feature", xaxis_title="Squared error", height=280, hovermode="closest")
    return apply_dark_theme(fig)


_ZONE_STATE = {"green": NORMAL, "blue": NORMAL, "orange": ADVISORY, "red": CRITICAL, "grey": INDETERMINATE}


def create_iso_zone_indicator(rms_velocity: float, zone: str, rating: str, color: str, boundaries=(1.4, 2.8, 4.5)) -> go.Figure:
    """Gauge for the indicative ISO 10816-3 velocity (mm/s) with zone bands."""
    ab, bc, cd = boundaries
    top = max(cd * 2, rms_velocity * 1.15, 1.0)
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=rms_velocity, number=dict(suffix=" mm/s", font=dict(size=34, family="Barlow Semi Condensed")),
        title={"text": f"{zone}, {rating.lower()}", "font": {"size": 15, "color": MUTED}},
        gauge={
            "axis": {"range": [0, top], "tickcolor": MUTED, "tickfont": {"color": MUTED}},
            "bar": {"color": _ZONE_STATE.get(color, INFO), "thickness": 0.28},
            "bgcolor": "#232A31", "borderwidth": 0,
            "steps": [
                {"range": [0, ab], "color": "rgba(127,168,155,0.22)"},
                {"range": [ab, bc], "color": "rgba(127,168,155,0.10)"},
                {"range": [bc, cd], "color": "rgba(217,164,65,0.22)"},
                {"range": [cd, top], "color": "rgba(224,82,79,0.22)"},
            ],
        },
    ))
    fig.update_layout(height=270, margin=dict(l=30, r=30, t=60, b=10))
    return apply_dark_theme(fig)


def create_iso_velocity_timeline(df: pd.DataFrame, bearing_id: str, machine_group: int = 2) -> go.Figure:
    """Estimated RMS velocity over time with ISO 10816-3 zone bands (indicative)."""
    from services.iso_estimator import ISO_BOUNDARIES_MMS

    ab, bc, cd = ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2])
    ymax = max(cd * 1.4, float(df["velocity_mms"].max(skipna=True) or 0) * 1.1)
    fig = go.Figure()
    for lo, hi, col, name in [(0, ab, "rgba(127,168,155,0.10)", "A"), (ab, bc, "rgba(127,168,155,0.04)", "B"),
                              (bc, cd, "rgba(217,164,65,0.10)", "C"), (cd, ymax, "rgba(224,82,79,0.10)", "D")]:
        fig.add_hrect(y0=lo, y1=hi, fillcolor=col, line_width=0, annotation_text=f"Zone {name}",
                      annotation_position="top left", annotation_font_color=MUTED)
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["velocity_mms"], mode="lines", name="Estimated velocity RMS",
                             line=dict(color=INFO, width=1.6)))
    fig.update_layout(title=f"{bearing_id} indicative ISO 10816-3 velocity (estimated from acceleration)",
                      xaxis_title="UTC", yaxis_title="mm/s RMS", yaxis_range=[0, ymax], height=320)
    return apply_dark_theme(fig)


LEVEL_BANDS = [(0, 25, NORMAL, "Low"), (25, 50, ADVISORY, "Medium"), (50, 75, CRITICAL, "High"), (75, 100, CRITICAL, "Critical")]


def create_risk_gauge(score: float, level: str) -> go.Figure:
    color = {"LOW": NORMAL, "MEDIUM": ADVISORY}.get(level, CRITICAL)
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score, number=dict(suffix=" / 100", font=dict(size=36, family="Barlow Semi Condensed")),
        title={"text": f"Risk level: {level.title()}", "font": {"size": 15, "color": MUTED}},
        gauge={
            "axis": {"range": [0, 100], "tickvals": [0, 25, 50, 75, 100], "tickcolor": MUTED, "tickfont": {"color": MUTED}},
            "bar": {"color": color, "thickness": 0.28}, "bgcolor": "#232A31", "borderwidth": 0,
            "steps": [{"range": [a, b], "color": f"rgba({int(c[1:3],16)},{int(c[3:5],16)},{int(c[5:7],16)},{0.10 + 0.05 * i})"}
                      for i, (a, b, c, _) in enumerate(LEVEL_BANDS)],
        },
    ))
    fig.update_layout(height=270, margin=dict(l=30, r=30, t=60, b=10))
    return apply_dark_theme(fig)


def create_risk_factor_bar(factors) -> go.Figure:
    """Points contributed by each factor vs. the maximum it could contribute (its weight x 100)."""
    names = [f.name.replace("_", " ") for f in factors]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=names, x=[f.weight * 100 for f in factors], orientation="h", name="Maximum (weight)",
                         marker=dict(color="#2E363E"), hoverinfo="skip"))
    fig.add_trace(go.Bar(y=names, x=[f.contribution for f in factors], orientation="h", name="Contribution",
                         marker=dict(color=[INFO if f.contribution > 0 else "#5A6672" for f in factors]),
                         text=[f"{f.contribution:.1f}" for f in factors], textposition="outside"))
    fig.update_layout(barmode="overlay", title="Points by factor", xaxis_title="Points of the 0–100 score",
                      height=300, hovermode="closest", yaxis=dict(autorange="reversed"))
    return apply_dark_theme(fig)


def create_risk_trend(trend: pd.DataFrame, bearing_id: str, marker_ts: Optional[pd.Timestamp] = None) -> go.Figure:
    fig = go.Figure()
    for a, b, c, name in LEVEL_BANDS:
        fig.add_hrect(y0=a, y1=b, fillcolor=c, opacity=0.06 if name in ("Low", "Medium") else 0.09, line_width=0,
                      annotation_text=name, annotation_position="top left", annotation_font_color=MUTED)
    fig.add_trace(go.Scatter(x=trend["timestamp"], y=trend["score"], mode="lines", name="Risk score",
                             line=dict(color=INK, width=1.6)))
    if "data_quality" in trend.columns:
        sl = trend["data_quality"] == "SIGNAL_LOSS"
        if sl.any():
            fig.add_trace(go.Scatter(x=trend.loc[sl, "timestamp"], y=trend.loc[sl, "score"], mode="markers",
                                     name="Signal loss", marker=dict(color=INDETERMINATE, size=9, symbol="x")))
    if marker_ts is not None:
        fig.add_vline(x=marker_ts, line_color=INFO, line_width=1.5, line_dash="dot")
    fig.update_layout(title=f"{bearing_id} risk score over the run", xaxis_title="UTC", yaxis_title="Score",
                      yaxis_range=[0, 100], height=330)
    return apply_dark_theme(fig)
