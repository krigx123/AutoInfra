"""
AutoInfra Agent 1: Anomaly Interpretation Agent
Decomposes reconstruction errors across vibration features (RMS, Kurtosis, Peak-to-Peak),
identifies dominant physical failure signatures, detects DAQ sensor clipping,
and formulates diagnostic hypotheses bounded by strict empirical uncertainty.
"""

from typing import Dict, Any, List
from agents.base_agent import BaseAgent


class AnomalyInterpretationAgent(BaseAgent):
    """Interprets physical dynamics and feature attribution for vibration anomalies."""

    def __init__(self):
        super().__init__(
            name="Anomaly Interpretation Agent",
            role="Physical Telemetry & Feature Error Decomposition Specialist",
        )

    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Context inputs:
        - machine_id, component_id, timestamp, reconstruction_error, threshold,
          feature_errors (dict of rms, kurtosis, peak_to_peak), clipping_flag
        """
        rec_error = context.get("reconstruction_error", 0.0)
        threshold = context.get("threshold", 0.5)
        feature_errors = context.get("feature_errors", {})
        clipping_flag = context.get("clipping_flag", False)
        component_id = context.get("component_id", "BRG-01")

        err_rms = feature_errors.get("rms", feature_errors.get("error_rms", 0.0))
        err_kurt = feature_errors.get("kurtosis", feature_errors.get("error_kurtosis", 0.0))
        err_p2p = feature_errors.get("peak_to_peak", feature_errors.get("error_peak_to_peak", 0.0))

        # 1. Error magnitude ratio
        ratio = rec_error / max(threshold, 1e-6)
        if ratio >= 3.0:
            severity_desc = "CRITICAL DEGRADATION"
        elif ratio >= 1.5:
            severity_desc = "SEVERE VIBRATION ELEVATION"
        elif ratio >= 1.0:
            severity_desc = "MODERATE ANOMALOUS DRIFT"
        else:
            severity_desc = "NOMINAL BASELINE"

        # 2. Dominant error driver
        errors_map = {"Kurtosis": err_kurt, "RMS": err_rms, "Peak-to-Peak": err_p2p}
        dominant_feature = max(errors_map, key=errors_map.get)
        dominant_val = errors_map[dominant_feature]

        total_err = max(sum(errors_map.values()), 1e-6)
        attribution = {k: round((v / total_err) * 100, 1) for k, v in errors_map.items()}

        # 3. Physical dynamics inference
        hypotheses: List[str] = []
        if dominant_feature == "Kurtosis" or err_kurt > 0.5:
            hypotheses.append(
                f"Localized raceway defect on {component_id}: Dominant kurtosis error ({attribution.get('Kurtosis')}%) "
                "signifies repetitive impulsive shock transients consistent with early-stage fatigue flaking/micro-spalling."
            )

        if dominant_feature == "RMS" or err_rms > 0.5:
            hypotheses.append(
                f"Generalized mechanical energy elevation on {component_id}: Elevated RMS contribution ({attribution.get('RMS')}%) "
                "indicates broadband vibration energy from shaft unbalance, angular misalignment, or lubrication breakdown."
            )

        if dominant_feature == "Peak-to-Peak" or err_p2p > 0.5:
            hypotheses.append(
                f"High-amplitude impact excursions on {component_id}: Peak-to-Peak spikes ({attribution.get('Peak-to-Peak')}%) "
                "point to intermittent heavy shock loading or excessive radial internal clearance."
            )

        if not hypotheses:
            hypotheses.append(
                f"Slight statistical drift observed on {component_id} without single-attribute dominance."
            )

        # 4. Sensor clipping validation
        clipping_warning = None
        if clipping_flag:
            clipping_warning = (
                "CRITICAL DAQ INTEGRITY ALERT: Accelerometer voltage clipped at +-5.0 V saturation limit. "
                "Observed kurtosis and peak-to-peak metrics are mechanically truncated by the acquisition hardware. "
                "Actual vibration severity is substantially higher than digital telemetry records."
            )
            hypotheses.insert(0, clipping_warning)

        # 5. Uncertainty bounding
        uncertainty_statement = (
            f"Empirical Uncertainty Bound: Diagnosis for {component_id} is derived exclusively from single-channel "
            "accelerometer telemetry. Fault confirmation strictly requires physical stethoscopy, borescopic "
            "inspection of raceways, and lubricant ferrography analysis."
        )

        return {
            "severity_classification": severity_desc,
            "error_ratio": round(ratio, 2),
            "dominant_feature": dominant_feature,
            "feature_attribution_pct": attribution,
            "clipping_warning": clipping_warning,
            "diagnostic_hypotheses": hypotheses,
            "uncertainty_statement": uncertainty_statement,
        }
