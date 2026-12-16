"""Bearing inspection and maintenance reference (NSK bearings in scope); content only."""
from __future__ import annotations

from . import common as c
from .model import Bullets, Callout, Document, Figure, Formula, P, S, Table

DISCLAIMER = (
    "Compiled by the AutoInfra project from published condition-monitoring literature. It is <b>not an NSK "
    "publication</b>, is not endorsed by NSK, and quotes no NSK catalogue values. The method applies to rolling "
    "bearings in general, including NSK bearings; use the manufacturer's documentation for part-specific data. "
    "Screening limits marked AutoInfra rule are AutoInfra's own design choices."
)


def build() -> Document:
    sections = [
        S("1", "About this reference",
          P("This reference explains how rolling bearings are inspected and monitored, how vibration features are "
            "interpreted, and what to do about each finding. Worked examples use the IMS run-to-failure rig "
            "(REF-REX-ZA2115-R3)."),
          Callout("caution", "Source authority", DISCLAIMER),
          sub=[S("1.1", "How values are labelled", Table(("Status", "Meaning"), c.STATUS_TABLE, (0.24, 0.76)))]),

        S("2", "Rolling element bearing fundamentals",
          P("A rolling bearing carries load through rolling elements (balls or rollers) between an inner and an outer "
            "ring, kept apart by a cage. Contact stresses are high and cyclic, so even a perfectly lubricated bearing "
            "eventually fails by rolling-contact fatigue. Rating life (L10) is the life that 90 % of a large group of "
            "identical bearings reach or exceed under the same conditions [4]."),
          P("Most bearings fail early for reasons other than fatigue: poor lubrication, contamination, incorrect "
            "mounting and misalignment. Monitoring aims to catch damage early and to identify which of these causes "
            "is at work.")),

        S("3", "Maintenance strategies",
          sub=[
              S("3.1", "Preventive maintenance",
                P("Preventive maintenance is done on a fixed schedule regardless of condition: relubrication, seal "
                  "inspection, cleaning, and replacement after a set running time. It is simple to plan but replaces "
                  "some healthy bearings and misses failures that start between scheduled tasks.")),
              S("3.2", "Predictive maintenance",
                P("Predictive (condition-based) maintenance measures the bearing's condition and acts when the "
                  "measurements show degradation. Vibration analysis is the primary technique for rolling bearings; "
                  "lubricant analysis, temperature and acoustic emission or ultrasound complement it [3]. The aim is "
                  "to schedule replacement before functional failure and to avoid replacing healthy bearings."),
                Figure("workflow", "Figure 3.1 Condition-based maintenance loop.",
                       {"steps": ("Measure on a schedule", "Compare with baseline and limits",
                                  "Diagnose the fault type", "Plan and do the work", "Record and re-baseline")})),
          ]),

        S("4", "Vibration monitoring",
          P("Measure with an accelerometer mounted rigidly on the bearing housing, close to the load zone, in the same "
            "place and direction every time (see REF-VIB-ISO10816-R2 for locations and mounting). Acceleration is "
            "the preferred quantity for bearing defects because the impacts excite high frequencies; velocity is "
            "used for overall machine severity."),
          sub=[
              S("4.1", "RMS and peak measurements",
                P("RMS (root mean square) measures the average energy of the signal. Peak is the largest absolute "
                  "value in the record. RMS rises late in bearing damage, when the defect has spread; peak rises "
                  "earlier because single impacts are short."),
                Formula(["RMS = √( sum of x<sub>i</sub><super>2</super> / N )", "Peak = max |x<sub>i</sub>|"],
                        "x: sampled signal (after removing the mean), N: number of samples."),
                Figure("signal_metrics", "Figure 4.1 RMS, peak and peak-to-peak on a synthetic impulsive signal "
                       "(illustrative, not measured data).")),
              S("4.2", "Peak-to-peak amplitude",
                P("Peak-to-peak is the difference between the highest and the lowest sample. It is sensitive to "
                  "single events, including electrical spikes, so confirm a high value with RMS, kurtosis and the "
                  "spectrum. If the acquisition saturates, peak and peak-to-peak are truncated and understate the "
                  "true amplitude (see the clipping section of REF-VIB-ISO10816-R2)."),
                Formula(["Peak-to-peak = max x<sub>i</sub> − min x<sub>i</sub>"])),
              S("4.3", "Kurtosis and crest factor",
                P("Kurtosis is the normalised fourth moment; it measures how impulsive the signal is. A Gaussian "
                  "signal has Pearson kurtosis 3 (excess kurtosis 0). Early localised raceway defects produce short "
                  "impacts that raise kurtosis while RMS is still near baseline [3]. As the damage spreads the "
                  "impacts merge into broadband noise and kurtosis can fall back towards 3 while RMS keeps rising, "
                  "so read the two together."),
                Formula(["Kurtosis = mean of (x<sub>i</sub> − m)<super>4</super> / s<super>4</super>   "
                         "(Pearson; excess kurtosis = Kurtosis − 3; m: mean, s: standard deviation)",
                         "Crest factor = Peak / RMS   (a pure sine has √2 ≈ 1.41)"]),
                Table(("Indicator", "Value or rule", "Status"), [
                    ("Kurtosis of Gaussian noise", "3 (Pearson), 0 (excess)", "Textbook formula [3]"),
                    ("Crest factor of a sine", "√2 ≈ 1.41", "Textbook formula"),
                    ("High kurtosis screening level used by AutoInfra", "Pearson kurtosis > 4.0 and at least 3 "
                     "standard deviations above the bearing's own healthy baseline", "AutoInfra rule"),
                ], (0.36, 0.42, 0.22))),
          ]),

        S("5", "FFT analysis",
          P("The fast Fourier transform (FFT) turns a time record into a spectrum. Frequency resolution is the "
            "sampling rate divided by the number of samples. For an IMS snapshot ({:,} samples at {:,} Hz) the "
            "resolution is {:.2f} Hz, enough to separate BPFO from its neighbours. Use a window (Hann) to reduce "
            "leakage and average several spectra when the signal is noisy."
            .format(c.SAMPLES_PER_SNAPSHOT, c.SAMPLE_RATE_HZ, c.FFT_RESOLUTION_HZ)),
          P("Bearing impacts modulate high-frequency structural resonances, so the defect frequencies often show "
            "more clearly in the <b>envelope spectrum</b>: band-pass filter around a resonance, take the envelope "
            "(magnitude of the analytic signal), then compute its spectrum. Envelope analysis is the benchmark "
            "method for bearing diagnostics [3].")),

        S("6", "Bearing defect frequencies",
          P("Each defect location produces impacts at its own rate, set by the geometry and the shaft speed."),
          sub=[
              S("6.1", "BPFO, BPFI, BSF and FTF",
                Table(("Frequency", "Meaning", "Typical spectral pattern"), [
                    ("BPFO", "Rate at which rollers pass a point on the outer race", "Harmonics of BPFO; for a "
                     "stationary outer ring, little modulation"),
                    ("BPFI", "Rate at which rollers pass a point on the inner race", "BPFI and harmonics with "
                     "sidebands at shaft speed (the defect moves through the load zone)"),
                    ("BSF", "Rotation of a roller about its own axis", "2 × BSF (a roller defect strikes both "
                     "races) with sidebands at FTF"),
                    ("FTF", "Rotation of the cage", "Low-frequency line, or sidebands around BSF"),
                ], (0.12, 0.4, 0.48)),
                P("<b>Difference between BPFO and BPFI.</b> BPFO concerns the outer race and BPFI the inner race. "
                  "Because the inner ring rotates, a point on it meets rollers more often, so BPFI is higher than "
                  "BPFO, and BPFO + BPFI = n × shaft frequency. An inner race defect also passes in and out of the "
                  "load zone once per revolution, which adds shaft-speed sidebands; an outer race defect in a "
                  "stationary ring stays in the load zone [3].")),
              S("6.2", "Bearing defect frequency calculations",
                Formula([
                    "BPFO = (n/2) · f<sub>r</sub> · (1 − (d/D) cos(alpha))",
                    "BPFI = (n/2) · f<sub>r</sub> · (1 + (d/D) cos(alpha))",
                    "FTF = (f<sub>r</sub>/2) · (1 − (d/D) cos(alpha))",
                    "BSF = (D/2d) · f<sub>r</sub> · (1 − ((d/D) cos(alpha))<super>2</super>)",
                ], "n: rolling elements per row, f<sub>r</sub>: shaft frequency (Hz), d: rolling element diameter, "
                   "D: pitch diameter, alpha: contact angle [3]."),
                P("<b>Worked example (IMS rig).</b> n = {}, d = {} in, D = {} in, alpha = {}°, shaft {} r/min "
                  "(f<sub>r</sub> = {:.2f} Hz). Then BPFO = {}, BPFI = {}, BSF = {}, FTF = {}. Inputs are published "
                  "in the IMS documentation [1]; results are formula values that assume no slip, and real lines "
                  "typically sit 1-2 % away [3].".format(
                      c.ROLLERS_PER_ROW, c.ROLLER_DIAMETER_IN, c.PITCH_DIAMETER_IN, c.CONTACT_ANGLE_DEG, c.SHAFT_RPM,
                      c.DF["shaft"], c.hz("BPFO"), c.hz("BPFI"), c.hz("BSF"), c.hz("FTF")))),
              S("6.3", "Frequency-domain interpretation",
                Bullets([
                    "Lines at a defect frequency and its harmonics, rising over successive surveys, indicate a "
                    "localised defect at that location.",
                    "Sidebands at shaft speed around BPFI, or at FTF around BSF, confirm modulation by rotation.",
                    "A raised broadband floor without clear lines indicates distributed damage, lubrication failure "
                    "or contamination.",
                    "1x shaft speed dominant: unbalance; 2x with high axial vibration: misalignment; many harmonics "
                    "of 1x: looseness. These are machine faults, not bearing defects.",
                    "Lines may wander by a few per cent because of slip; search a band, not a single bin [3].",
                ])),
          ]),

        S("7", "Bearing fault identification",
          P("Combine time-domain features and the spectrum. The table is the screening logic AutoInfra's diagnostic "
            "agent applies to each snapshot; it is a design choice of this project, not an NSK criterion."),
          Table(("Observation", "Interpretation", "Recommended action", "Status"), [
              ("RMS below 0.01 g", "Signal loss: machine stopped or sensor dropout, not a bearing condition",
               "Check sensor, wiring and machine state", "AutoInfra rule"),
              ("High kurtosis, RMS below 2 × baseline", "Early micro-spalling (incipient raceway defect)",
               "Increase monitoring frequency; check lubrication; confirm with envelope spectrum", "AutoInfra rule"),
              ("High kurtosis, RMS at least 2 × baseline", "Advanced spalling", "Plan replacement", "AutoInfra rule"),
              ("RMS at least 1.3 × baseline, kurtosis normal", "Distributed degradation, or a machine fault "
               "(unbalance, misalignment, looseness)", "Spectrum at 1x and 2x; check alignment and fits",
               "AutoInfra rule"),
              ("Anomaly model alarm without a physical signature", "Statistical drift; no physical evidence yet",
               "Keep monitoring", "AutoInfra rule"),
          ], (0.24, 0.3, 0.3, 0.16), "Baseline: the bearing's own healthy period. High kurtosis: section 4.3."),
          Callout("note", "Elevated kurtosis with normal RMS", "This pattern indicates impulsive impacts from a small, "
                  "localised defect (early micro-spalling) or, less often, intermittent rubbing or electrical spikes. "
                  "Confirm with the envelope spectrum at BPFO and BPFI before acting [3].")),

        S("8", "Lubrication monitoring",
          P("Lubricant condition shows wear and contamination before vibration does in some cases. For grease, "
            "inspect purged grease for colour, consistency, metallic particles and grit; for oil, sample regularly for "
            "viscosity, water content, particle count and wear metals."),
          sub=[
              S("8.1", "Symptoms of lubrication starvation",
                Bullets([
                    "Housing temperature rising steadily at constant load and speed.",
                    "Broadband high-frequency noise (a \"hiss\") and a rising acceleration noise floor before any "
                    "defect frequency appears.",
                    "Squealing at start-up; dry, dark or hardened grease at the seals.",
                    "On inspection: glazed or discoloured raceways, smearing, cage pocket wear.",
                ]),
                P("<b>Action.</b> Restore the lubricant supply, check the type and quantity against the "
                  "manufacturer's recommendation, and monitor temperature and vibration until they return to "
                  "baseline. Replace the bearing if inspection shows smearing or discolouration.")),
          ]),

        S("9", "Temperature monitoring",
          P("Temperature responds late to fatigue damage but early to lubrication and clearance problems. Trend each "
            "bearing against its own baseline and against identical bearings at the same load and ambient."),
          sub=[S("9.1", "Causes of bearing overheating",
                 Table(("Cause", "How to recognise it", "Action"), [
                     ("Over-greasing", "Temperature rises after relubrication, then falls", "Remove excess; correct the "
                                                                                           "fill"),
                     ("Lubricant starvation or wrong viscosity", "Steady rise, broadband noise", "Restore lubrication"),
                     ("Insufficient clearance or excessive fit", "Hot from start-up, after a replacement",
                      "Check clearance and fits"),
                     ("Misalignment", "High 2x and axial vibration", "Align"),
                     ("Excessive load or speed", "Rise follows duty changes", "Review the duty"),
                     ("Cage or advanced raceway damage", "Late, sudden rise with rattle", "Stop and inspect"),
                 ], (0.3, 0.38, 0.32)))]),

        S("10", "Acoustic inspection",
          P("Listening with a mechanic's stethoscope or an ultrasonic detector finds lubrication problems and "
            "advanced damage. A smooth, steady sound is normal; a rough or crackling sound indicates raceway damage; "
            "a high-pitched hiss that falls after relubrication indicates starvation. Ultrasound readings are "
            "compared with the same point's baseline, not with an absolute value.")),

        S("11", "Contamination detection",
          sub=[S("11.1", "How to investigate bearing contamination",
                 Bullets([
                     "Take a lubricant sample from the bearing before opening or flushing anything.",
                     "Analyse particles: count, size, and type (ferrous wear metal, non-ferrous, sand or dirt, "
                     "water). A magnetic plug or filter shows ferrous debris trends.",
                     "Inspect seals, breathers and housing joints for the ingress path.",
                     "On a dismounted bearing, look for dents (hard particles) and dull, abraded raceways "
                     "(fine abrasives).",
                     "Correct the source, flush and refill, and resample to confirm the system is clean.",
                 ], ordered=True))]),

        S("12", "Bearing inspection procedures",
          Bullets([
              "Lock out and tag out the machine (section 16).",
              "Record operating hours, recent monitoring data and the reason for inspection.",
              "Take a lubricant sample; then clean the housing exterior.",
              "Dismount without causing new damage; mark the bearing's orientation and load zone.",
              "Examine rings, rolling elements and cage; photograph and classify damage using ISO 15243 [5].",
              "Measure clearance and seat dimensions; compare with the as-installed record.",
          ], ordered=True)),

        S("13", "Troubleshooting matrix",
          Table(("Symptom", "Diagnosis", "Action"), [
              ("High kurtosis, normal RMS", "Early micro-spalling", "Lubricate and monitor closely; confirm with "
                                                                    "envelope spectrum"),
              ("High kurtosis, elevated RMS", "Advanced spalling", "Plan replacement"),
              ("High RMS, normal kurtosis", "Unbalance, misalignment or looseness", "Balance, align, tighten"),
              ("Continuous broadband hiss", "Lubrication starvation or contaminated lubricant",
               "Restore and clean lubrication"),
              ("BPFI with shaft-speed sidebands", "Inner race defect", "Plan replacement; check fit"),
              ("2 × BSF with FTF sidebands", "Rolling element defect", "Plan replacement"),
              ("Signal flat or saturated", "Acquisition problem", "Check sensor and range before diagnosing"),
          ], (0.3, 0.33, 0.37))),

        S("14", "Corrective actions",
          P("Act on the diagnosis, not on one feature: confirm a finding with a second indicator (spectrum, "
            "lubricant, temperature) before scheduling work. Correct the cause (lubrication, alignment, contamination, "
            "fit) when replacing a bearing, and re-baseline after the work so the next comparison is valid.")),

        S("15", "Replacement criteria",
          P("Replace a bearing when any of the following is found; no numerical NSK limit is quoted here."),
          Bullets([
              "Visible spalling, cracks or fractures on rings or rolling elements.",
              "Indentations, severe smearing or discolouration from overheating.",
              "Cage cracks, deformation or worn pockets.",
              "Clearance increased beyond the manufacturer's limit for the part.",
              "A monitoring trend that shows advanced, growing damage (for example high kurtosis with rising RMS "
              "and clear defect-frequency lines).",
          ])),

        S("16", "Safety and LOTO considerations",
          Callout("warning", "Lockout/tagout before any hands-on work", "Isolate the drive, lock and tag every energy "
                  "source (electrical, pneumatic, hydraulic, stored mechanical energy such as springs and belts) and "
                  "verify zero energy before touching a bearing [6]. Do not rely on a stop button."),
          Bullets([
              "Portable monitoring on running machines: keep clear of rotating parts, secure cables, use guards.",
              "Heated bearings, hot lubricant and solvents cause burns; wear gloves and eye protection.",
              "Never spin a bearing with compressed air.",
          ])),
    ]
    glossary = [
        ("Envelope spectrum", "Spectrum of the demodulated (envelope) signal; shows impact repetition rates."),
        ("Kurtosis", "Fourth standardised moment; 3 for Gaussian noise (Pearson)."),
        ("Crest factor", "Peak divided by RMS."),
        ("RMS", "Root mean square: average energy of a signal."),
        ("L10 life", "Life reached or exceeded by 90 % of identical bearings."),
        ("Predictive maintenance", "Maintenance triggered by measured condition."),
        ("Sideband", "Spectral line offset from a carrier by a modulation frequency."),
    ]
    refs = [c.REF_IMS, c.REF_QIU, c.REF_RANDALL, c.REF_HARRIS, c.REF_ISO15243, c.REF_OSHA, c.REF_AUTOINFRA]
    return Document(
        filename="nsk_bearing_maintenance_guide.pdf",
        code="REF-NSK-INSPECT-R5",
        title="NSK Bearing Inspection and Maintenance Reference",
        subtitle="Vibration, lubrication, temperature and acoustic monitoring of rolling bearings, with fault "
                 "identification and corrective actions. Compiled reference, not an NSK publication.",
        revision="5",
        document_type="engineering reference",
        equipment_type="rolling element bearings",
        issued="December 2026",
        disclaimer=DISCLAIMER,
        footer_note="AutoInfra compiled reference. Not an NSK publication.",
        sections=sections,
        glossary=glossary,
        references=refs,
        keywords="bearing inspection, vibration, kurtosis, BPFO, BPFI, envelope, lubrication, LOTO",
    )
