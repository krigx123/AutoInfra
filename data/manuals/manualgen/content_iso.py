"""Industrial vibration and ISO reference (content only)."""
from __future__ import annotations

from . import common as c
from .model import Bullets, Callout, Document, Figure, Formula, P, S, Table

DISCLAIMER = (
    "Compiled by the AutoInfra project. It is <b>not an ISO standard</b> and does not reproduce ISO text. ISO "
    "zone boundaries are given as reproduced by several public secondary sources and are labelled "
    "ISO (secondary source); zone meanings are paraphrased. ISO 10816-3 has been withdrawn and replaced by "
    "ISO 20816-3:2022: obtain the current standard before any compliance decision. Site practices are labelled "
    "Illustrative and are not ISO requirements."
)

G2R = c.ISO_BOUNDARIES[("Group 2", "rigid")]
EX_ACCEL_G = 0.484
EX_V = c.accel_g_to_velocity_mms(EX_ACCEL_G, c.DF["BPFO"])
EX_V_1X = c.accel_g_to_velocity_mms(EX_ACCEL_G, c.DF["shaft"])


def _zone(v: float, bounds) -> str:
    ab, bc, cd = bounds
    return "A" if v < ab else "B" if v < bc else "C" if v < cd else "D"


def build() -> Document:
    rows = []
    for (group, support), (ab, bc, cd) in c.ISO_BOUNDARIES.items():
        rows.append((f"{group}, {support} support", f"< {ab} mm/s", f"{ab} mm/s to {bc} mm/s",
                     f"{bc} mm/s to {cd} mm/s", f"> {cd} mm/s"))
    chart_rows = [(f"{g}, {s}", *b) for (g, s), b in c.ISO_BOUNDARIES.items()]

    sections = [
        S("1", "About this reference",
          P("This reference explains how machine vibration is measured and judged against ISO severity zones, how "
            "the acquisition chain can corrupt a measurement, and how AutoInfra turns its accelerometer data into "
            "an indicative zone. It is the document AutoInfra's compliance agent cites."),
          Callout("caution", "Source authority", DISCLAIMER),
          sub=[S("1.1", "How values are labelled", Table(("Status", "Meaning"), c.STATUS_TABLE, (0.24, 0.76)))]),

        S("2", "Mechanical vibration fundamentals",
          P("Vibration is oscillating motion described by displacement (µm), velocity (mm/s) or acceleration "
            "(m/s² or g, with 1 g = 9.80665 m/s²). The three are linked by frequency: velocity emphasises the "
            "middle of the spectrum and correlates with overall machine severity, displacement emphasises low "
            "frequencies, and acceleration emphasises high frequencies, where bearing impacts appear."),
          Formula(["v = a / (2πf)        d = v / (2πf)        peak = √2 × RMS   (single sinusoid)"],
                  "a: acceleration, v: velocity, d: displacement, f: frequency in Hz. The relations hold exactly "
                  "only for one sinusoid; a broadband signal must be integrated in the frequency domain.")),

        S("3", "Applicable ISO standards and their scope",
          Table(("Standard", "Scope (summary)", "Status"), [
              ("ISO 10816-3:2009 (withdrawn)", "Industrial machines above 15 kW, 120 r/min to 15 000 r/min; "
               "evaluation by broadband vibration on non-rotating parts", "Replaced by ISO 20816-3:2022"),
              ("ISO 20816-3:2022", "Successor to ISO 10816-3; industrial machinery above 15 kW, 120 r/min to "
               "30 000 r/min", "Current [2]"),
              ("ISO 10816-1 / ISO 20816-1", "General guidelines for measuring and evaluating machine vibration",
               "General part"),
              ("ISO 13373-1, -2", "Condition monitoring and diagnostics: vibration monitoring procedures and "
               "signal processing", "Diagnostics"),
              ("ISO 17359", "Condition monitoring and diagnostics of machines: general guidelines", "Programme"),
              ("ISO 15243", "Rolling bearing damage and failures: terms, characteristics and causes", "Bearings"),
              ("ISO 2954", "Requirements for instruments measuring vibration severity", "Instruments"),
          ], (0.3, 0.5, 0.2), "Scope wording is summarised, not quoted."),
          Callout("note", "ISO requirements and engineering advice", "Only the zone boundaries and the general "
                  "evaluation method in sections 4 to 9 come from ISO 10816-3 (via secondary sources). Sensor "
                  "practice, acquisition advice and the actions in section 10.2 are engineering recommendations.")),

        S("4", "Machine classifications",
          Table(("Group", "Machines (summary)", "Status"), [
              ("Group 1", "Large machines, rated power above 300 kW; electrical machines with shaft height of "
                          "315 mm or more", "ISO (secondary source)"),
              ("Group 2", "Medium machines, rated power above 15 kW up to 300 kW; electrical machines with shaft "
                          "height from 160 mm to less than 315 mm", "ISO (secondary source)"),
          ], (0.15, 0.6, 0.25)),
          P("AutoInfra treats the IMS rig as Group 2 on a rigid support. That classification is an AutoInfra "
            "assumption (AutoInfra rule): the rig's rated power is not stated in the dataset documentation.")),

        S("5", "Rigid and flexible supports",
          P("The standard distinguishes rigid and flexible supports because the same machine vibrates more on a "
            "flexible foundation. Public summaries describe a support as rigid when the lowest natural frequency of "
            "the machine and support system in the measurement direction lies well above the main excitation "
            "frequency (a margin of about 25 % is commonly quoted), and as flexible otherwise. The same machine can "
            "be rigid in one direction and flexible in another."),
          Callout("unverified", "Support criterion", "The 25 % margin is quoted from secondary sources; confirm it "
                  "in the current standard.")),

        S("6", "Measurement locations",
          P("Measure on the bearing housings or pedestals, the non-rotating parts closest to the shaft, where the "
            "transmission path from the bearing is short and stiff. Avoid thin covers, guards and panels, which "
            "resonate. Mark every point so later surveys measure exactly the same place.")),

        S("7", "Measurement directions",
          Figure("measurement_directions", "Figure 7.1 Measurement directions on a bearing housing (schematic)."),
          P("Measure in two orthogonal radial directions, usually horizontal and vertical; add axial on thrust "
            "bearings and when misalignment is suspected. The evaluated value is the highest of the radial "
            "directions. The IMS rig had accelerometers mounted on the bearing housings; in test 2 there was one "
            "accelerometer per bearing [1].")),

        S("8", "Measured quantities",
          sub=[
              S("8.1", "RMS velocity",
                P("Severity zones in ISO 10816-3 are defined on broadband RMS velocity in mm/s, measured on "
                  "non-rotating parts. Public summaries give the measurement band as 10 Hz to 1000 Hz for machines "
                  "above 600 r/min and 2 Hz to 1000 Hz for slower machines (Unverified: confirm in the standard). "
                  "RMS velocity relates to vibration energy and hence to stress in machine components.")),
              S("8.2", "Acceleration and displacement",
                P("Acceleration responds to high-frequency events and is preferred for bearing defect detection; "
                  "displacement suits low-speed machines and shaft-relative measurements. To compare an "
                  "accelerometer reading with velocity zones, integrate it."),
                P("AutoInfra has only acceleration for the IMS rig. It estimates velocity from RMS acceleration "
                  "with v = a / (2πf) at a stated reference frequency: BPFO ({}) by default, the shaft frequency "
                  "({}) as a conservative upper bound. The result is an <b>indicative zone, estimated from "
                  "acceleration</b>, not a measured broadband velocity and not an ISO assessment (AutoInfra rule)."
                  .format(c.hz("BPFO"), c.hz("shaft")))),
          ]),

        S("9", "Vibration severity zones",
          P("Each zone is a band of RMS velocity with a meaning for the machine's condition (meanings paraphrased):"),
          Table(("Zone", "Meaning", "Status"), [
              ("Zone A", "Typical of newly commissioned machines", "ISO (secondary source)"),
              ("Zone B", "Normally acceptable for unrestricted long-term operation", "ISO (secondary source)"),
              ("Zone C", "Normally unsatisfactory for long-term continuous operation; the machine may run for a "
                         "limited period until a suitable opportunity for remedial action", "ISO (secondary source)"),
              ("Zone D", "Normally severe enough to cause damage to the machine", "ISO (secondary source)"),
          ], (0.14, 0.62, 0.24)),
          sub=[S("9.1", "Zone boundaries",
                 Table(("Machine and support", "Zone A", "Zone B", "Zone C", "Zone D"), rows,
                       (0.28, 0.14, 0.2, 0.2, 0.18),
                       "Broadband RMS velocity. Status: ISO (secondary source), as reproduced in public secondary "
                       "sources; values are commonly reported as unchanged in ISO 20816-3, but check the current "
                       "edition. AutoInfra uses Group 2, rigid support for the IMS rig."),
                 Figure("iso_zone_chart", "Figure 9.1 Zone boundaries by machine group and support (mm/s RMS).",
                        {"rows": chart_rows}))]),

        S("10", "Alarm and shutdown criteria",
          sub=[
              S("10.1", "ALARM and TRIP guidance",
                P("The standard leaves operational limits to the user but gives guidance, as summarised by public "
                  "secondary sources: set ALARM at the machine's own steady baseline plus a margin of about 25 % of "
                  "the Zone B upper limit, and normally not above 1.25 times the Zone B upper limit; set TRIP within "
                  "Zone C or D, normally not above 1.25 times the Zone C upper limit. For Group 2 on a rigid "
                  "support that gives ceilings of about {:.1f} mm/s (ALARM) and {:.1f} mm/s (TRIP)."
                  .format(1.25 * G2R[1], 1.25 * G2R[2])),
                Callout("unverified", "Alarm and trip factors", "The 25 % and 1.25 factors come from secondary "
                        "sources; confirm them in the current standard before configuring a protection system.")),
              S("10.2", "Site practice used by AutoInfra",
                Table(("Indicative zone", "AutoInfra action", "Status"), [
                    ("Zone A or B", "Routine monitoring; no corrective work", "Illustrative"),
                    ("Zone C", "Notify the plant maintenance supervisor; physical verification within 14 days "
                               "(acoustic check, lubricant sample for wear metals, alignment check)", "Illustrative"),
                    ("Zone D", "Plan shutdown; lockout/tagout (LOTO) and physical inspection before restart",
                     "Illustrative"),
                ], (0.2, 0.6, 0.2)),
                Callout("illustrative", "Not an ISO requirement", "The 14-day window and the LOTO step are AutoInfra's "
                        "example site practice. ISO 10816-3 describes zones; it does not prescribe these actions. A "
                        "plant must set its own response times.")),
          ]),

        S("11", "Sensor installation",
          Bullets([
              "Stud mounting on a flat, clean spot-faced surface gives the widest usable frequency range; adhesive "
              "mounting is next; magnetic bases are convenient for surveys but reduce the usable high-frequency "
              "range and repeatability.",
              "Choose the accelerometer's sensitivity and range so the largest expected signal stays well inside the "
              "acquisition range (see section 13).",
              "Mount in the load zone direction where possible; keep the cable strain-relieved and away from power "
              "cables.",
              "Record sensor model, serial number, sensitivity and location in the asset register.",
          ]),
          P("In the IMS rig, high-sensitivity quartz ICP accelerometers (PCB 353B33) were installed on the bearing "
            "housings [1].")),

        S("12", "Data acquisition",
          P("Sample at least twice the highest frequency of interest and use an anti-aliasing filter; for bearing "
            "envelope analysis this usually means sampling in the tens of kHz. Keep the record long enough for the "
            "lowest frequency of interest and the required resolution."),
          Table(("IMS acquisition parameter", "Value", "Status"), [
              ("Sampling rate", f"{c.SAMPLE_RATE_HZ:,} Hz", "Published [1]"),
              ("Samples per snapshot", f"{c.SAMPLES_PER_SNAPSHOT:,} (about 1 s)", "Published [1]"),
              ("Snapshot interval", f"{c.SNAPSHOT_INTERVAL_MIN} minutes", "Published [1]"),
              ("Acquisition card", "National Instruments DAQCard-6062E", "Published [1]"),
              ("FFT resolution of one snapshot", f"{c.FFT_RESOLUTION_HZ:.2f} Hz", "Textbook formula"),
          ], (0.42, 0.33, 0.25))),

        S("13", "Signal clipping and saturation",
          P("Sensor or DAQ saturation means the signal reached the limit of the measurement chain (the "
            "accelerometer's range, the amplifier, or the acquisition card's input range) and the recorded samples "
            "stop at that limit instead of following the real motion. Clipped samples appear as flat tops at the "
            "same value. Peak, peak-to-peak, RMS and kurtosis computed from a clipped record are all wrong, usually "
            "too low, so severity cannot be bounded from it."),
          Table(("Item", "Rule", "Status"), [
              ("Detection", "Samples at or within a small tolerance of the input range limit", "General practice"),
              ("IMS data", "Extreme values of +4.998 and -5.000 appear in the raw IMS files, the ±5.0 V input "
                           "range; AutoInfra flags such snapshots as clipped", "AutoInfra rule"),
              ("DAQ integrity rule", "A clipped snapshot is declared corrupted telemetry: severity is not assessed "
                                     "from it and physical inspection is required", "AutoInfra rule"),
          ], (0.2, 0.6, 0.2)),
          Callout("caution", "Do not average clipped data", "Clipping hides the most severe part of the signal. Fix "
                  "the range (sensor sensitivity or DAQ gain) and measure again rather than correcting the numbers.")),

        S("14", "Vibration measurement procedures",
          Bullets([
              "Confirm the machine is at its normal operating condition (speed, load, temperature) and record them.",
              "Check the sensor mounting, cable and the instrument's calibration date.",
              "Measure at each marked point and direction; check the waveform for clipping, spikes or dropouts.",
              "Record broadband RMS velocity for severity, and acceleration features and spectra for diagnosis.",
              "Compare with the machine's baseline and with the zone boundaries for its group and support.",
              "Repeat a measurement that looks wrong before acting on it.",
          ], ordered=True)),

        S("15", "Compliance reporting",
          P("A vibration compliance record should state:"),
          Bullets([
              "Machine identity, group and support classification, and the basis for the classification.",
              "Operating condition during the measurement.",
              "Instrument, sensor, mounting, location and direction; calibration status.",
              "Measured values with units and quantity (RMS velocity, band), the zone, and the standard and edition "
              "used.",
              "Whether any value is estimated (as AutoInfra's indicative zone is) rather than measured.",
              "Data quality findings (clipping, signal loss) and the actions taken.",
          ])),

        S("16", "Practical diagnostic examples",
          P("The examples below are AutoInfra-generated illustrations built from the IMS test 2 data and AutoInfra's "
            "rules. They are not ISO assessments."),
          sub=[
              S("16.1", "Late-stage outer race damage",
                P("Bearing 1 near the end of the run: RMS acceleration {:.3f} g. At BPFO ({}), v = a / (2πf) gives "
                  "about {:.2f} mm/s, an indicative Zone {} for Group 2 on a rigid support; at the shaft frequency "
                  "the conservative bound is {:.1f} mm/s. Kurtosis and RMS were both far above the healthy "
                  "baseline, consistent with advanced spalling; the run ended with an outer race failure [1]. "
                  "Status: Illustrative.".format(EX_ACCEL_G, c.hz("BPFO"), EX_V, _zone(EX_V, G2R), EX_V_1X))),
              S("16.2", "Signal loss",
                P("The last IMS snapshots show RMS near 0.001 g to 0.004 g on every channel, far below the healthy "
                  "baseline of about 0.06 g to 0.11 g. That is not a quiet bearing: the rig had stopped or the "
                  "acquisition failed. AutoInfra reports the zone as indeterminate and asks for the last valid "
                  "snapshot. Status: AutoInfra rule.")),
              S("16.3", "Clipped snapshot",
                P("A snapshot with samples at the ±5.0 V limit is flagged by the DAQ integrity rule (section 13): its "
                  "zone is a lower bound at best, and inspection is required. Status: AutoInfra rule.")),
          ]),
    ]
    glossary = [
        ("Broadband RMS velocity", "RMS of vibration velocity over a stated frequency band; the ISO severity "
                                   "quantity."),
        ("Group 1 / Group 2", "ISO 10816-3 machine size classes (see section 4)."),
        ("Rigid / flexible support", "Support classes by natural frequency relative to excitation (section 5)."),
        ("ALARM / TRIP", "Operational limits that warn or stop the machine (section 10)."),
        ("DAQ", "Data acquisition card or system."),
        ("Saturation (clipping)", "Signal limited by the range of the measurement chain."),
        ("Indicative zone", "AutoInfra's zone estimated from acceleration; not a measured ISO assessment."),
        ("LOTO", "Lockout/tagout: isolating and locking energy sources before work."),
    ]
    refs = [c.REF_IMS, c.REF_ISO20816_3, c.REF_ISO10816_3,
            "Beckhoff Automation, TwinCAT 3 Condition Monitoring documentation, \"Vibration assessment\" (secondary "
            "source for ISO 10816-3 zone boundaries), infosys.beckhoff.com.",
            "Fabrico, \"ISO 10816-3 vibration severity\" and \"ISO 20816 vibration severity zones\" (secondary "
            "sources for zone boundaries and alarm guidance), fabrico.io.",
            "Tractian, \"Vibration alarm thresholds\" (secondary source for ALARM/TRIP guidance), tractian.com.",
            c.REF_RANDALL, c.REF_OSHA, c.REF_AUTOINFRA]
    return Document(
        filename="iso_10816_3_vibration_severity.pdf",
        code="REF-VIB-ISO10816-R2",
        title="Industrial Vibration and ISO Reference",
        subtitle="Measurement, ISO 10816-3 / ISO 20816-3 severity zones, acquisition quality and compliance "
                 "reporting. Compiled reference, not an ISO standard.",
        revision="2",
        document_type="standards reference",
        equipment_type="industrial rotating machinery",
        issued="December 2026",
        disclaimer=DISCLAIMER,
        footer_note="AutoInfra compiled reference. Not an ISO standard.",
        sections=sections,
        glossary=glossary,
        references=refs,
        keywords="ISO 10816-3, ISO 20816-3, vibration severity, zones, RMS velocity, clipping, saturation, DAQ",
    )
