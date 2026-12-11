"""
Tests for the indicative ISO 10816-3 estimation from acceleration (services/iso_estimator.py)
and its use in the Compliance agent.
"""

import math

import pytest

from agents.compliance_agent import ComplianceDocumentationAgent
from integration.contracts.interfaces import IsoZoneEstimate
from services.iso_estimator import (
    accel_g_to_velocity_mms,
    bearing_defect_frequencies,
    classify_velocity,
    estimate_for_snapshot,
    estimate_iso_zone,
)


def test_unit_conversion_matches_hand_calculation():
    # 1 g at 100 Hz: 9.80665 / (2*pi*100) m/s = 15.608 mm/s
    assert accel_g_to_velocity_mms(1.0, 100.0) == pytest.approx(9.80665 / (2 * math.pi * 100) * 1000, rel=1e-9)
    assert accel_g_to_velocity_mms(1.0, 100.0) == pytest.approx(15.608, abs=1e-3)
    # linear in acceleration, inverse in frequency
    assert accel_g_to_velocity_mms(0.5, 50.0) == pytest.approx(accel_g_to_velocity_mms(1.0, 100.0))
    with pytest.raises(ValueError):
        accel_g_to_velocity_mms(1.0, 0.0)


def test_ims_bearing_defect_frequencies_from_geometry():
    f = bearing_defect_frequencies(2000)
    assert f["shaft_1x"] == pytest.approx(33.333, abs=1e-3)
    # Published values for the IMS rig (Rexnord ZA-2115 @ 2000 RPM): BPFO 236.4, BPFI 296.9, BSF 139.9, FTF 14.8 Hz
    assert f["BPFO"] == pytest.approx(236.4, abs=0.1)
    assert f["BPFI"] == pytest.approx(296.9, abs=0.1)
    assert f["BSF"] == pytest.approx(139.9, abs=0.1)
    assert f["FTF"] == pytest.approx(14.8, abs=0.1)


def test_zone_boundaries_group2_and_group1():
    assert classify_velocity(1.0, 2)["zone"] == "Zone A"
    assert classify_velocity(2.0, 2)["zone"] == "Zone B"
    assert classify_velocity(3.5, 2)["zone"] == "Zone C"
    assert classify_velocity(6.0, 2)["zone"] == "Zone D"
    assert classify_velocity(2.0, 1)["zone"] == "Zone A"
    assert classify_velocity(8.0, 1)["zone"] == "Zone D"


def test_estimate_is_labelled_and_shows_units():
    est = estimate_iso_zone(0.077)
    assert isinstance(est, IsoZoneEstimate)
    assert est.label == "Indicative ISO zone (estimated from acceleration)"
    assert est.accel_rms_ms2 == pytest.approx(0.077 * 9.80665)
    assert est.reference_frequency_hz == pytest.approx(236.4, abs=0.1)
    # healthy IMS baseline (~0.077 g) -> ~0.51 mm/s -> Zone A
    assert est.velocity_rms_mms == pytest.approx(0.51, abs=0.01)
    assert est.zone == "Zone A"
    # the conservative shaft-1x bound is always larger than the BPFO estimate
    assert est.velocity_upper_bound_mms > est.velocity_rms_mms
    assert any("2*pi*f" in n for n in est.notes)


def test_velocity_is_monotonic_in_acceleration():
    vals = [estimate_iso_zone(a).velocity_rms_mms for a in (0.05, 0.1, 0.2, 0.4, 0.8)]
    assert vals == sorted(vals)


def test_signal_loss_and_clipping_and_missing():
    assert estimate_iso_zone(0.0015).zone == "Indeterminate"
    assert estimate_iso_zone(0.0015).data_quality == "SIGNAL_LOSS"
    clipped = estimate_iso_zone(0.3, clipping_flag=True)
    assert clipped.zone == "Zone D" and clipped.data_quality == "DAQ_CLIPPED"
    # clipping derived from min/max voltage when the flag is not provided
    assert estimate_iso_zone(0.3, min_value=-5.0, max_value=4.998).data_quality == "DAQ_CLIPPED"
    assert estimate_iso_zone(None).data_quality == "NO_TELEMETRY"


def test_snapshot_lookup_uses_real_feature_data_not_reconstruction_error():
    # BRG-01 2004-02-19 05:02:39 is the documented clipped snapshot (rms 0.672 g)
    est = estimate_for_snapshot("BRG-01", "2004-02-19T05:02:39+00:00")
    assert est.accel_rms_g == pytest.approx(0.6721, abs=1e-3)
    assert est.data_quality == "DAQ_CLIPPED"
    healthy = estimate_for_snapshot("BRG-04", "2004-02-12 10:32:39")
    assert healthy.accel_rms_g == pytest.approx(0.0541, abs=1e-3)
    assert healthy.zone == "Zone A"


def test_compliance_agent_ignores_reconstruction_error_magnitude():
    agent = ComplianceDocumentationAgent()
    base = {"component_id": "BRG-04", "timestamp": "2004-02-12T10:32:39+00:00", "clipping_flag": False}
    small = agent.execute({**base, "reconstruction_error": 0.01, "feature_errors": {"rms": 0.001}})
    huge = agent.execute({**base, "reconstruction_error": 5000.0, "feature_errors": {"rms": 900.0}})
    assert small["estimated_rms_velocity_mms"] == pytest.approx(huge["estimated_rms_velocity_mms"])
    assert small["iso_zone"] == "Zone A"
    assert "estimated from acceleration" in small["compliance_checklist"][0]["item"]
    assert "mm/s" in small["compliance_checklist"][0]["status"]
