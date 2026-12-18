from evaluation.calibrate_similarity import calibrate


def test_calibration_reports_scores_and_a_cutoff():
    r = calibrate()
    assert r["relevant"]["n"] > 0 and r["off_topic"]["n"] > 0
    assert isinstance(r["suggested_cutoff"], float)
    # On the indexed manuals, relevant passages should score above off-topic text in the median.
    assert r["relevant"]["median"] > r["off_topic"]["median"]
