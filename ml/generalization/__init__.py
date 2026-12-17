"""
Multi-dataset generalisation study for the AutoInfra bearing anomaly detector.

The production pipeline (spark/, ml/prepare_data.py, ml/train_autoencoder.py) is trained on NASA
IMS Test 2 and is left untouched. This package adds:
  * adapters/  - independent readers for IMS (tests 1, 2, 3), CWRU and FEMTO/PRONOSTIA that yield a
                 standard SignalRecord (records.py); missing metadata is None, never invented,
  * extract.py - per-snapshot RMS / excess kurtosis / peak-to-peak with the production formulas,
  * protocol.py- leakage-safe splits and the label definitions of every dataset,
  * run.py     - within-dataset and cross-dataset (zero-shot, preprocessing, threshold calibration,
                 retraining) experiments, written to versioned folders under outputs/generalization/.
"""
