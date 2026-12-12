"""The Phase 6 grounding checker must pass real workflow reports and catch fabricated ones."""

from dataclasses import replace

import pytest

from evaluation.common import event_from_row, load_predictions
from evaluation.grounding import check_report, unit_numbers


@pytest.fixture(scope="module")
def late_brg01_report():
    from agents.graph import IncidentWorkflow
    df = load_predictions("shared")
    row = df[(df.bearing_id == "BRG-01") & (df.timestamp == "2004-02-19 06:02:39")].iloc[0]

    return IncidentWorkflow(provider_name="deterministic").run(event_from_row(row))


def test_unit_number_extraction():
    found = unit_numbers("Zone C is 2.8 mm/s to 4.5 mm/s; replace within 48 operating hours at 95 deg C and 2,000 RPM")
    assert any("2.8" in f for f in found) and any("48" in f for f in found)
    assert any("2,000" in f for f in found) and any("95" in f for f in found)


def test_real_report_is_grounded(late_brg01_report):
    g = check_report(late_brg01_report, use_db=False)
    assert g["groundedness_items"] == 1.0
    assert g["citation_page_match"] == 1.0
    assert g["n_ungrounded"] == 0, g["ungrounded_unit_numbers"]


def test_fabricated_limit_and_fake_chunk_are_caught(late_brg01_report):
    rep = late_brg01_report
    bad_directive = {"action": "Invented", "instruction": "Shut down if velocity exceeds 11.7 mm/s for 37 hours.",
                     "citation": "nowhere", "chunk_id": "00000000-0000-0000-0000-000000000000"}
    forged = replace(rep, maintenance_directives=list(rep.maintenance_directives) + [bad_directive])
    g = check_report(forged, use_db=False)
    assert g["groundedness_items"] < 1.0
    assert any("Invented" in m for m in g["missing_or_invalid"])
    assert any("11.7" in u for u in g["ungrounded_unit_numbers"])
    assert any("37" in u for u in g["ungrounded_unit_numbers"])
