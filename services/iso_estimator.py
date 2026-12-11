"""
AutoInfra: Indicative ISO 10816-3 Zone Estimation from Acceleration
====================================================================

Why this module exists
----------------------
ISO 10816-3 classifies machines by broadband RMS *velocity* (mm/s, 10-1000 Hz)
measured on non-rotating parts. The IMS Dataset 2 rig only records *acceleration*
(accelerometers sampled at 20 kHz; features are RMS in g). The previous implementation
multiplied an autoencoder reconstruction error by 8.5 and called the result mm/s,
which has no physical meaning.

Method (stated assumptions)
---------------------------
For a sinusoid at frequency f, velocity and acceleration amplitudes are related by
    v = a / (2*pi*f)            (a in m/s^2, v in m/s; RMS values scale identically)
Steps:
  1. a_rms [m/s^2] = a_rms [g] * 9.80665
  2. choose a reference frequency f_ref (configurable):
       * "bpfo"  (default) - outer-race ball-pass frequency of the Rexnord ZA-2115 at
                  2000 RPM, computed from the bearing geometry in the IMS dataset
                  documentation (16 rollers/row, pitch dia 2.815 in, roller dia 0.331 in,
                  contact angle 15.17 deg) -> ~236.4 Hz. Dataset 2 ended with an
                  outer-race failure on bearing 1, so BPFO is the physically dominant
                  fault frequency for the degradation of interest.
       * "shaft" - 1x shaft frequency, 2000 RPM / 60 = 33.33 Hz. Attributing ALL
                  acceleration energy to the lowest frequency gives the most
                  conservative (largest) velocity -> reported as an upper bound.
  3. v_rms [mm/s] = a_rms / (2*pi*f_ref) * 1000
  4. classify with the ISO 10816-3 Group 2 / rigid-support boundaries
     (1.4 / 2.8 / 4.5 mm/s) or Group 1 (2.3 / 4.5 / 7.1 mm/s).

Limitations (always surfaced to the user)
-----------------------------------------
* Single-frequency conversion of a broadband signal: energy above f_ref is
  over-weighted, energy below it is under-weighted. True ISO assessment needs the
  10-1000 Hz band-limited velocity spectrum (requires raw waveforms + integration).
* The IMS rig's AC motor power is not documented as >= 15 kW, so it may sit outside
  ISO 10816-3's formal scope; the zone is an *indication* for triage only.
* DAQ clipping (+-5 V) truncates peaks: the estimate is a lower bound and the zone
  is conservatively escalated to D (ISO manual Sec. 3.2 in data/manuals).
* Near-zero signal (rig stopped / sensor dropout) cannot be classified.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from integration.contracts.interfaces import IsoZoneEstimate

G_TO_MS2 = 9.80665

# IMS Dataset 2 operating condition and bearing geometry (dataset documentation).
SHAFT_SPEED_RPM = 2000.0
ZA2115_GEOMETRY = {
    "rollers_per_row": 16,
    "pitch_diameter_in": 2.815,
    "roller_diameter_in": 0.331,
    "contact_angle_deg": 15.17,
}

# Snapshots whose RMS is below this are treated as "no signal" (rig stopped / dropout).
# Healthy IMS baselines are 0.055-0.11 g; the final two snapshots of the run are ~0.001-0.004 g.
SIGNAL_LOSS_RMS_G = 0.01
CLIP_VOLTAGE = 4.99

ISO_BOUNDARIES_MMS = {
    # machine_group: (A/B, B/C, C/D)  -- rigid support
    2: (1.4, 2.8, 4.5),
    1: (2.3, 4.5, 7.1),
}


def shaft_frequency_hz(rpm: float = SHAFT_SPEED_RPM) -> float:
    return rpm / 60.0


def bearing_defect_frequencies(rpm: float = SHAFT_SPEED_RPM, geometry: Optional[Dict[str, float]] = None) -> Dict[str, float]:
    """Classical kinematic defect frequencies (Hz) for a rolling-element bearing."""
    g = geometry or ZA2115_GEOMETRY
    fr = shaft_frequency_hz(rpm)
    n = g["rollers_per_row"]
    ratio = (g["roller_diameter_in"] / g["pitch_diameter_in"]) * math.cos(math.radians(g["contact_angle_deg"]))
    return {
        "shaft_1x": fr,
        "BPFO": (n / 2.0) * fr * (1.0 - ratio),
        "BPFI": (n / 2.0) * fr * (1.0 + ratio),
        "BSF": (g["pitch_diameter_in"] / (2.0 * g["roller_diameter_in"])) * fr * (1.0 - ratio ** 2),
        "FTF": 0.5 * fr * (1.0 - ratio),
    }


def reference_frequency(basis: str = "bpfo", rpm: float = SHAFT_SPEED_RPM) -> tuple[float, str]:
    basis = basis.lower()
    freqs = bearing_defect_frequencies(rpm)
    if basis == "shaft":
        return freqs["shaft_1x"], f"shaft 1x ({rpm:.0f} RPM)"
    if basis == "bpfo":
        return freqs["BPFO"], f"BPFO outer-race ball-pass ({rpm:.0f} RPM, ZA-2115 geometry)"
    raise ValueError(f"Unknown reference basis '{basis}' (use 'bpfo' or 'shaft')")


def accel_g_to_velocity_mms(accel_rms_g: float, frequency_hz: float) -> float:
    """v_rms [mm/s] = a_rms[g] * 9.80665 / (2*pi*f) * 1000."""
    if frequency_hz <= 0:
        raise ValueError("frequency_hz must be positive")
    return accel_rms_g * G_TO_MS2 / (2.0 * math.pi * frequency_hz) * 1000.0


def classify_velocity(velocity_mms: float, machine_group: int = 2) -> Dict[str, Any]:
    """ISO 10816-3 zone for a velocity (mm/s) using rigid-support boundaries."""
    ab, bc, cd = ISO_BOUNDARIES_MMS.get(machine_group, ISO_BOUNDARIES_MMS[2])
    if velocity_mms < ab:
        return {"zone": "Zone A", "rating": "Good", "color": "green", "allow_operation": True, "remedy_days": None}
    if velocity_mms <= bc:
        return {"zone": "Zone B", "rating": "Acceptable", "color": "blue", "allow_operation": True, "remedy_days": None}
    if velocity_mms <= cd:
        return {"zone": "Zone C", "rating": "Unsatisfactory", "color": "orange", "allow_operation": False, "remedy_days": 14}
    return {"zone": "Zone D", "rating": "Dangerous", "color": "red", "allow_operation": False, "remedy_days": 0}


def estimate_iso_zone(
    accel_rms_g: Optional[float],
    clipping_flag: bool = False,
    machine_group: int = 2,
    basis: str = "bpfo",
    rpm: float = SHAFT_SPEED_RPM,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
) -> IsoZoneEstimate:
    """Estimate an indicative ISO 10816-3 zone from acceleration RMS (g)."""
    f_ref, basis_desc = reference_frequency(basis, rpm)
    f_shaft = shaft_frequency_hz(rpm)
    notes: List[str] = [
        f"v_rms = a_rms / (2*pi*f) with f = {f_ref:.1f} Hz ({basis_desc}); 1 g = {G_TO_MS2} m/s^2.",
        f"Upper bound uses shaft 1x = {f_shaft:.2f} Hz (all energy assumed at the lowest frequency).",
        "Indicative only: ISO 10816-3 requires 10-1000 Hz broadband velocity measured on the housing.",
    ]

    if accel_rms_g is None:
        return IsoZoneEstimate(
            accel_rms_g=float("nan"), accel_rms_ms2=float("nan"), reference_frequency_hz=f_ref,
            reference_basis=basis_desc, velocity_rms_mms=float("nan"), velocity_upper_bound_mms=float("nan"),
            zone="Indeterminate", rating="No acceleration telemetry available", color="grey",
            allow_operation=False, remedy_days=None, machine_group=machine_group,
            data_quality="NO_TELEMETRY", notes=notes + ["No RMS acceleration found for this snapshot."],
        )

    a = float(accel_rms_g)
    a_ms2 = a * G_TO_MS2
    v = accel_g_to_velocity_mms(a, f_ref)
    v_ub = accel_g_to_velocity_mms(a, f_shaft)

    if clipping_flag is False and min_value is not None and max_value is not None:
        clipping_flag = bool(max_value >= CLIP_VOLTAGE or min_value <= -CLIP_VOLTAGE)

    if a < SIGNAL_LOSS_RMS_G:
        return IsoZoneEstimate(
            accel_rms_g=a, accel_rms_ms2=a_ms2, reference_frequency_hz=f_ref, reference_basis=basis_desc,
            velocity_rms_mms=v, velocity_upper_bound_mms=v_ub, zone="Indeterminate",
            rating="Signal loss (rig stopped or sensor dropout)", color="grey", allow_operation=False,
            remedy_days=None, machine_group=machine_group, data_quality="SIGNAL_LOSS",
            notes=notes + [f"RMS {a:.4f} g is below the {SIGNAL_LOSS_RMS_G} g signal floor; severity cannot be assessed."],
        )

    zone = classify_velocity(v, machine_group)
    data_quality = "OK"
    if clipping_flag:
        data_quality = "DAQ_CLIPPED"
        notes.append("DAQ clipping (+-5 V): acceleration is truncated, so the estimate is a lower bound; "
                     "zone conservatively escalated to D (ISO manual Sec. 3.2 DAQ integrity clause).")
        zone = {"zone": "Zone D", "rating": "Dangerous (DAQ saturation - escalated)", "color": "red",
                "allow_operation": False, "remedy_days": 0}

    return IsoZoneEstimate(
        accel_rms_g=a, accel_rms_ms2=a_ms2, reference_frequency_hz=f_ref, reference_basis=basis_desc,
        velocity_rms_mms=v, velocity_upper_bound_mms=v_ub, zone=zone["zone"], rating=zone["rating"],
        color=zone["color"], allow_operation=zone["allow_operation"], remedy_days=zone["remedy_days"],
        machine_group=machine_group, data_quality=data_quality, notes=notes,
    )


def estimate_for_snapshot(
    component_id: str,
    timestamp: str,
    telemetry: Optional[Dict[str, float]] = None,
    clipping_flag: bool = False,
    machine_group: int = 2,
    basis: str = "bpfo",
) -> IsoZoneEstimate:
    """Resolve real RMS acceleration (payload telemetry -> feature store -> DB) and estimate the zone."""
    tel = dict(telemetry or {})
    if "rms" not in tel:
        from services.feature_store import get_feature_row

        found = get_feature_row(component_id, timestamp) or {}
        tel.update({k: v for k, v in found.items() if k not in tel})
    return estimate_iso_zone(
        tel.get("rms"),
        clipping_flag=clipping_flag,
        machine_group=machine_group,
        basis=basis,
        min_value=tel.get("min_value"),
        max_value=tel.get("max_value"),
    )
