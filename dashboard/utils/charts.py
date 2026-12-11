"""
AutoInfra: Dashboard Plotly Visualizations Helper
Engineers high-resolution interactive charts for telemetry timelines,
autoencoder reconstruction error, feature error attribution, and ISO compliance.
"""

from typing import Dict, Any, Optional
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


def apply_dark_theme(fig: go.Figure) -> go.Figure:
    """Applies a clean, high-contrast engineering theme to Plotly figures."""
    fig.update_layout(
        template="plotly_dark",
        margin=dict(l=40, r=40, t=50, b=40),
        font=dict(family="Arial, sans-serif", size=12),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
    )
    return fig


def create_vibration_timeline_chart(df: pd.DataFrame, bearing_id: str) -> go.Figure:
    """Creates a multi-metric vibration telemetry plot (RMS, Kurtosis, Peak-to-Peak)."""
    fig = go.Figure()

    fig.add_trace(go.Scatter(
        x=df["timestamp"],
        y=df["rms"],
        mode="lines",
        name="RMS Acceleration (g)",
        line=dict(color="#00D2FF", width=1.8),
    ))

    fig.add_trace(go.Scatter(
        x=df["timestamp"],
        y=df["kurtosis"],
        mode="lines",
        name="Kurtosis (Excess Peakedness)",
        line=dict(color="#FFB300", width=1.8),
    ))

    fig.add_trace(go.Scatter(
        x=df["timestamp"],
        y=df["peak_to_peak"],
        mode="lines",
        name="Peak-to-Peak (g)",
        line=dict(color="#E040FB", width=1.5, dash="dot"),
    ))

    fig.update_layout(
        title=f"Vibration Telemetry Evolution — {bearing_id}",
        xaxis_title="UTC Timestamp",
        yaxis_title="Metric Amplitude",
    )
    return apply_dark_theme(fig)


def create_reconstruction_error_chart(
    df: pd.DataFrame,
    bearing_id: str,
    threshold: float = 0.589656,
) -> go.Figure:
    """
    Plots PyTorch Autoencoder Reconstruction Error (MSE) vs. Q99 Calibrated Threshold,
    marking detected anomalies and split boundaries.
    """
    fig = go.Figure()

    # Normal points
    normal_mask = df["anomaly_status"] == "NORMAL"
    fig.add_trace(go.Scatter(
        x=df.loc[normal_mask, "timestamp"],
        y=df.loc[normal_mask, "reconstruction_error"],
        mode="lines+markers",
        name="Normal Telemetry (MSE)",
        line=dict(color="#00E676", width=1.5),
        marker=dict(size=3, color="#00E676"),
    ))

    # Anomaly points
    anomaly_mask = df["anomaly_status"] == "POTENTIAL_ANOMALY"
    if anomaly_mask.any():
        fig.add_trace(go.Scatter(
            x=df.loc[anomaly_mask, "timestamp"],
            y=df.loc[anomaly_mask, "reconstruction_error"],
            mode="markers",
            name="Flagged Anomaly (MSE > Q99)",
            marker=dict(size=7, color="#FF1744", symbol="x"),
        ))

    # Threshold horizontal line
    fig.add_hline(
        y=threshold,
        line_dash="dash",
        line_color="#FF9100",
        annotation_text=f"Q99 Threshold (τ = {threshold:.4f})",
        annotation_position="top left",
    )

    # Highlight chronological split transitions if split column exists
    if "split" in df.columns:
        splits = df.drop_duplicates(subset=["split"], keep="first")
        for _, row in splits.iterrows():
            split_name = str(row["split"]).upper()
            fig.add_vline(
                x=row["timestamp"],
                line_width=1,
                line_dash="dot",
                line_color="#90A4AE",
                annotation_text=f"Split: {split_name}",
                annotation_position="bottom right",
            )

    fig.update_layout(
        title=f"PyTorch Autoencoder Reconstruction MSE & Threshold Boundary — {bearing_id}",
        xaxis_title="UTC Timestamp",
        yaxis_title="Reconstruction MSE",
        yaxis_type="log",  # Logarithmic scale for wide error range
    )
    return apply_dark_theme(fig)


def create_feature_error_bar(feature_errors: Dict[str, float]) -> go.Figure:
    """Horizontal bar chart showing relative feature error contributions."""
    features = list(feature_errors.keys())
    values = list(feature_errors.values())

    fig = go.Figure(go.Bar(
        x=values,
        y=features,
        orientation="h",
        marker=dict(
            color=["#FF5252", "#FFB300", "#40C4FF"][:len(features)],
        ),
    ))

    fig.update_layout(
        title="Reconstruction Error Decomposition by Feature",
        xaxis_title="Feature Squared Error",
        yaxis_title="Feature",
        height=280,
    )
    return apply_dark_theme(fig)


def create_iso_zone_indicator(rms_velocity: float, zone: str, rating: str, color: str) -> go.Figure:
    """Gauge/Indicator for ISO 10816-3 Vibration Severity Zone."""
    color_map = {"green": "#00E676", "blue": "#2979FF", "orange": "#FF9100", "red": "#FF1744"}
    bar_color = color_map.get(color, "#2979FF")

    fig = go.Figure(go.Indicator(
        mode="gauge+number+delta",
        value=rms_velocity,
        domain={"x": [0, 1], "y": [0, 1]},
        title={"text": f"ISO 10816-3 Severity: {zone} ({rating})", "font": {"size": 18}},
        gauge={
            "axis": {"range": [0, 12], "tickwidth": 1, "tickcolor": "white"},
            "bar": {"color": bar_color},
            "steps": [
                {"range": [0, 1.4], "color": "rgba(0, 230, 118, 0.2)"},
                {"range": [1.4, 2.8], "color": "rgba(41, 121, 255, 0.2)"},
                {"range": [2.8, 4.5], "color": "rgba(255, 145, 0, 0.2)"},
                {"range": [4.5, 12], "color": "rgba(255, 23, 68, 0.2)"},
            ],
            "threshold": {
                "line": {"color": "red", "width": 4},
                "thickness": 0.75,
                "value": 4.5,
            },
        },
    ))
    fig.update_layout(height=260, template="plotly_dark", margin=dict(l=30, r=30, t=50, b=20))
    return fig


def create_iso_velocity_timeline(df: pd.DataFrame, bearing_id: str, machine_group: int = 2) -> go.Figure:
    """Estimated RMS velocity over time with ISO 10816-3 zone bands (indicative)."""
    from services.iso_estimator import ISO_BOUNDARIES_MMS

    ab, bc, cd = ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2])
    ymax = max(cd * 1.4, float(df["velocity_mms"].max(skipna=True) or 0) * 1.1)
    fig = go.Figure()
    for lo, hi, col, name in [
        (0, ab, "rgba(0,230,118,0.10)", "A"), (ab, bc, "rgba(41,121,255,0.10)", "B"),
        (bc, cd, "rgba(255,145,0,0.12)", "C"), (cd, ymax, "rgba(255,23,68,0.12)", "D"),
    ]:
        fig.add_hrect(y0=lo, y1=hi, fillcolor=col, line_width=0, annotation_text=f"Zone {name}",
                      annotation_position="top left")
    fig.add_trace(go.Scatter(x=df["timestamp"], y=df["velocity_mms"], mode="lines",
                             name="Estimated velocity RMS (mm/s)", line=dict(color="#00D2FF", width=1.6)))
    fig.update_layout(title=f"Indicative ISO 10816-3 velocity (estimated from acceleration) — {bearing_id}",
                      xaxis_title="UTC Timestamp", yaxis_title="mm/s RMS", yaxis_range=[0, ymax], height=320)
    return apply_dark_theme(fig)
