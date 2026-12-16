"""Facts shared by the three references, each with the source it comes from.

Only values that can be traced to a public source live here. Derived values are computed,
not typed in, so the documents cannot drift from the formulas they quote.
"""
from __future__ import annotations

import math

# IMS run-to-failure rig, as described in the dataset documentation (Lee, Qiu, Yu, Lin, 2007) and
# in Qiu et al. (2006). These are the values AutoInfra's ISO estimator also uses.
IMS_SOURCE = "IMS bearing data set documentation (Lee, Qiu, Yu, Lin; University of Cincinnati / NASA PCoE)"
SHAFT_RPM = 2000
RADIAL_LOAD_LBF = 6000
ROLLERS_PER_ROW = 16
PITCH_DIAMETER_IN = 2.815
ROLLER_DIAMETER_IN = 0.331
CONTACT_ANGLE_DEG = 15.17
SAMPLE_RATE_HZ = 20000
SAMPLES_PER_SNAPSHOT = 20480
SNAPSHOT_INTERVAL_MIN = 10


def defect_frequencies(rpm: float = SHAFT_RPM, n: int = ROLLERS_PER_ROW, d: float = ROLLER_DIAMETER_IN,
                       D: float = PITCH_DIAMETER_IN, angle_deg: float = CONTACT_ANGLE_DEG) -> dict:
    """Kinematic bearing defect frequencies in Hz (Randall and Antoni, 2011)."""
    fr = rpm / 60.0
    r = d / D * math.cos(math.radians(angle_deg))
    return {
        "shaft": fr,
        "BPFO": n / 2 * fr * (1 - r),
        "BPFI": n / 2 * fr * (1 + r),
        "FTF": fr / 2 * (1 - r),
        "BSF": D / (2 * d) * fr * (1 - r * r),
    }


DF = defect_frequencies()


def hz(name: str) -> str:
    return f"{DF[name]:.1f} Hz"


def accel_g_to_velocity_mms(a_g: float, f_hz: float) -> float:
    """v = a / (2 pi f) for a single sinusoid; a in g, v in mm/s."""
    return a_g * 9.80665 / (2 * math.pi * f_hz) * 1000.0


FFT_RESOLUTION_HZ = SAMPLE_RATE_HZ / SAMPLES_PER_SNAPSHOT

# ISO 10816-3 zone boundaries (A/B, B/C, C/D) in mm/s RMS, as reproduced by public secondary
# sources (see the ISO reference). Group 2 rigid is what AutoInfra uses for the IMS rig.
ISO_BOUNDARIES = {
    ("Group 1", "rigid"): (2.3, 4.5, 7.1),
    ("Group 1", "flexible"): (3.5, 7.1, 11.0),
    ("Group 2", "rigid"): (1.4, 2.8, 4.5),
    ("Group 2", "flexible"): (2.3, 4.5, 7.1),
}

REF_IMS = ("J. Lee, H. Qiu, G. Yu, J. Lin, and Rexnord Technical Services, \"Bearing Data Set,\" IMS, "
           "University of Cincinnati, NASA Prognostics Data Repository, NASA Ames Research Center, 2007.")
REF_QIU = ("H. Qiu, J. Lee, J. Lin, G. Yu, \"Wavelet filter-based weak signature detection method and its "
           "application on rolling element bearing prognostics,\" Journal of Sound and Vibration, vol. 289, "
           "pp. 1066-1090, 2006.")
REF_RANDALL = ("R. B. Randall, J. Antoni, \"Rolling element bearing diagnostics - A tutorial,\" Mechanical "
               "Systems and Signal Processing, vol. 25, no. 2, pp. 485-520, 2011.")
REF_HARRIS = "T. A. Harris, M. N. Kotzalas, Rolling Bearing Analysis, 5th ed. Boca Raton, FL: CRC Press, 2006."
REF_ISO15243 = "ISO 15243:2017, Rolling bearings - Damage and failures - Terms, characteristics and causes."
REF_ISO5753 = ("ISO 5753-1:2009, Rolling bearings - Internal clearance - Part 1: Radial internal clearance "
               "for radial bearings.")
REF_ISO281 = "ISO 281:2007, Rolling bearings - Dynamic load ratings and rating life."
REF_ISO10816_3 = ("ISO 10816-3:2009, Mechanical vibration - Evaluation of machine vibration by measurements on "
                  "non-rotating parts - Part 3: Industrial machines with nominal power above 15 kW and nominal "
                  "speeds between 120 r/min and 15 000 r/min (withdrawn; replaced by ISO 20816-3:2022).")
REF_ISO20816_3 = ("ISO 20816-3:2022, Mechanical vibration - Measurement and evaluation of machine vibration - "
                  "Part 3: Industrial machinery with a power rating above 15 kW and operating speeds between "
                  "120 r/min and 30 000 r/min.")
REF_OSHA = "U.S. OSHA, 29 CFR 1910.147, The control of hazardous energy (lockout/tagout)."
REF_AUTOINFRA = ("AutoInfra project source code: services/iso_estimator.py, agents/diagnostic_agent.py, "
                 "agents/compliance_agent.py (rules that this reference describes).")

STATUS_TABLE = (
    ("Published", "Stated in a public source named in the same row or section (for the IMS rig: the dataset "
                  "documentation)."),
    ("ISO (secondary source)", "An ISO value as reproduced by several public secondary sources. The standard "
                               "itself is not reproduced here; check the current edition before use."),
    ("Textbook formula", "A standard engineering relation from the references, evaluated with published inputs."),
    ("AutoInfra rule", "A rule implemented in AutoInfra's own code. It is a design choice, not a manufacturer "
                       "or ISO criterion."),
    ("Illustrative", "An example or a suggested site practice written for this project. Not a requirement and "
                     "not an observation."),
    ("Unverified", "Not confirmed against the manufacturer. Do not use as a specification."),
)
