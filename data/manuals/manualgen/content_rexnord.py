"""Rexnord ZA-2115 spherical roller bearing: technical reference (content only)."""
from __future__ import annotations

from . import common as c
from .model import Bullets, Callout, Document, Figure, Formula, P, S, Table

DISCLAIMER = (
    "Compiled by the AutoInfra project for teaching and for retrieval by its maintenance assistant. "
    "It is <b>not a Rexnord publication</b> and is not endorsed by Rexnord. Bearing geometry and operating "
    "conditions are those published in the IMS bearing data set documentation; every other value is marked "
    "Illustrative or Unverified. For installation, clearances, fits, load ratings and lubrication quantities, "
    "use the manufacturer's current documentation for the exact part number."
)

F = c.DF


def build() -> Document:
    sections = [
        S("1", "About this reference",
          P("This reference collects what is known, from public sources, about the bearings used in the IMS "
            "run-to-failure rig (Rexnord ZA-2115 double-row bearings, four on one shaft) together with general "
            "spherical roller bearing practice. It supports the AutoInfra maintenance assistant, which cites it by "
            "document code and page."),
          Callout("caution", "Source authority", DISCLAIMER),
          sub=[S("1.1", "How values are labelled",
                 P("Every number in a table carries a status. The statuses mean:"),
                 Table(("Status", "Meaning"), c.STATUS_TABLE, (0.24, 0.76)))]),

        S("2", "Bearing overview and construction",
          sub=[
              S("2.1", "Overview",
                P("A double-row spherical roller bearing has two rows of barrel-shaped rollers running on a common "
                  "spherical outer raceway. The spherical outer raceway lets the inner ring, rollers and cage swivel "
                  "relative to the outer ring, so the bearing tolerates shaft deflection and mounting misalignment. "
                  "It carries heavy radial loads and moderate axial loads in both directions [4]."),
                P("In the IMS rig four ZA-2115 bearings were installed on one shaft driven at a constant 2000 r/min "
                  "by an AC motor through rub belts, with a 6000 lbf radial load applied to the shaft and bearings by "
                  "a spring mechanism. All bearings were force-lubricated [1][2].")),
              S("2.2", "Bearing component identification",
                Figure("bearing_cross_section", "Figure 2.1 Components of a double-row spherical roller bearing "
                       "(schematic, not to scale; one row of 16 rollers drawn).", {"rollers": c.ROLLERS_PER_ROW}),
                Table(("Component", "Function", "What damage looks like"), [
                    ("Outer ring", "Carries the spherical raceway; normally stationary in the housing, so its load "
                                   "zone is fixed.", "Spalls in the load zone; fretting on the outside diameter."),
                    ("Inner ring", "Two raceways; rotates with the shaft on a fit or adapter sleeve.",
                     "Spalls that move with the shaft; axial cracks from excessive interference."),
                    ("Rollers", "Transmit load between the rings; two rows.",
                     "Spalls, smearing from skidding, dents from debris."),
                    ("Cage", "Spaces and guides the rollers.", "Wear of pockets, cracked bridges, broken rivets."),
                    ("Seals or shields (if fitted)", "Retain lubricant and exclude contaminants.",
                     "Hardened or torn lips, lubricant leakage."),
                ], (0.2, 0.42, 0.38))),
          ]),

        S("3", "Technical data",
          sub=[
              S("3.1", "Technical specifications",
                P("The values below are the ones published for the IMS rig. They are enough to compute defect "
                  "frequencies, which is what condition monitoring needs."),
                Table(("Parameter", "Value", "Status"), [
                    ("Bearing designation", "Rexnord ZA-2115, double row", "Published [1][2]"),
                    ("Rollers per row", str(c.ROLLERS_PER_ROW), "Published [1][2]"),
                    ("Pitch diameter", f"{c.PITCH_DIAMETER_IN} in", "Published [1][2]"),
                    ("Roller diameter", f"{c.ROLLER_DIAMETER_IN} in", "Published [1][2]"),
                    ("Tapered contact angle", f"{c.CONTACT_ANGLE_DEG}°", "Published [1][2]"),
                    ("Shaft speed in the IMS rig", f"{c.SHAFT_RPM} r/min ({F['shaft']:.1f} Hz)", "Published [1]"),
                    ("Radial load in the IMS rig", f"{c.RADIAL_LOAD_LBF} lbf", "Published [1]"),
                    ("Dynamic and static load ratings (C, C0)", "Not reproduced", "Unverified: take from the "
                                                                                    "manufacturer's catalogue"),
                    ("Speed limits", "Not reproduced", "Unverified: take from the manufacturer's catalogue"),
                ], (0.38, 0.3, 0.32)),
                Callout("unverified", "Earlier draft values withdrawn",
                        "An earlier AutoInfra draft of this document listed a shaft diameter, load ratings, speed "
                        "limits and temperature limits for the ZA-2115. None of them could be traced to a Rexnord "
                        "source, so they have been removed. Do not use values from that draft.")),
              S("3.2", "Dimensional information",
                P("Bore, outside diameter, width and housing dimensions are not published in the IMS documentation "
                  "and are not given here. Obtain them from the manufacturer's dimension tables for the exact part "
                  "number, or measure them with calibrated instruments during an overhaul. Pitch and roller diameter "
                  "(section 3.1) are the only internal dimensions this reference relies on.")),
              S("3.3", "Defect frequencies at 2000 r/min",
                P("With the published geometry, the kinematic defect frequencies are (formulas in the NSK-bearing "
                  "inspection reference REF-NSK-INSPECT-R5, section 6.2):"),
                Table(("Frequency", "Value", "Status"), [
                    ("Shaft rotation (1x)", c.hz("shaft"), "Published speed"),
                    ("BPFO, outer race defect", c.hz("BPFO"), "Textbook formula [3]"),
                    ("BPFI, inner race defect", c.hz("BPFI"), "Textbook formula [3]"),
                    ("BSF, roller defect", c.hz("BSF"), "Textbook formula [3]"),
                    ("FTF, cage", c.hz("FTF"), "Textbook formula [3]"),
                ], (0.4, 0.25, 0.35),
                    "Calculated values assume no slip; measured bearing frequencies typically deviate by 1-2 % [3]."),
              ),
          ]),

        S("4", "Clearance and fits",
          sub=[
              S("4.1", "Radial internal clearance",
                P("Radial internal clearance (RIC) is the total radial movement of one ring relative to the other "
                  "with no load. Clearance groups (C2, CN, C3, C4, C5) are defined in ISO 5753-1 [6]; the group is "
                  "part of the bearing designation. Mounting with an interference fit or on a tapered adapter "
                  "reduces the clearance, so the mounted clearance is smaller than the unmounted value."),
                P("For spherical roller bearings the clearance is measured with feeler gauges between the unloaded "
                  "rollers and the outer raceway, across both rows. Too little operating clearance raises "
                  "temperature and can cause seizure; too much enlarges the load zone stresses and invites roller "
                  "skidding."),
                Callout("unverified", "Clearance values", "Use the manufacturer's unmounted clearance and "
                        "clearance-reduction tables for the exact part number. No ZA-2115 clearance values are given "
                        "here.")),
              S("4.2", "Shaft and housing fit considerations",
                Bullets([
                    "Rotating inner ring under a stationary load direction: an interference fit on the shaft (or a "
                    "correctly driven adapter sleeve) stops the ring creeping and fretting.",
                    "Stationary outer ring: a transition or loose fit in the housing. On a shaft with two or more "
                    "bearings, only one bearing should locate axially; the others must float to take thermal growth.",
                    "Check shaft and housing seats for roundness, size and surface damage before mounting. Out-of-round "
                    "housings distort the outer raceway and concentrate load.",
                    "Fit tolerances (shaft and housing tolerance classes) come from the manufacturer's tables for the "
                    "load and speed; none are given here.",
                ]),
                P("Sources: general rolling-bearing practice [4][5].")),
          ]),

        S("5", "Mounting and installation",
          P("A typical sequence for a spherical roller bearing on an adapter sleeve is below. It is general practice "
            "[4][5]; follow the manufacturer's installation instructions where they differ."),
          Bullets([
              "Isolate the machine (lockout/tagout, section 13) and confirm zero energy.",
              "Clean the shaft, sleeve and housing seat; check dimensions and remove burrs.",
              "Measure and record the unmounted radial internal clearance (section 4.1).",
              "Drive the bearing up the taper until the manufacturer's clearance reduction or axial drive-up is "
              "reached; measure the clearance again.",
              "Lock the nut with its washer tab; do not back the nut off to align a tab.",
              "Fit the housing cap without twisting the outer ring; check that the non-locating bearing can float.",
              "Lubricate (section 6), turn the shaft by hand, then run up and record a baseline: vibration "
              "(RMS, kurtosis, spectrum) and housing temperature.",
          ], ordered=True),
          Callout("caution", "Heating and impact", "Heat bearings only with an induction heater or oil bath under "
                  "controlled temperature, never with an open flame. Never hammer on the rings or the cage; drive "
                  "only through a mounting sleeve against the ring that takes the fit.")),

        S("6", "Lubrication",
          sub=[
              S("6.1", "Lubrication requirements",
                P("The lubricant must separate the rolling contacts under the actual speed, load and temperature. "
                  "Oil viscosity at operating temperature is the key property; grease is chosen by base-oil "
                  "viscosity, thickener and consistency (NLGI grade). In the IMS rig the bearings were "
                  "force-lubricated with circulating oil, and a magnetic plug in the oil return line collected "
                  "debris as evidence of degradation [1]."),
                Table(("Item", "Guidance", "Status"), [
                    ("Lubricant type and viscosity", "Select from the manufacturer's tables for speed and temperature",
                     "Unverified: no ZA-2115 value given"),
                    ("Grease fill", "Fill the bearing; fill the housing cavity only partly to avoid churning",
                     "General practice [4]"),
                    ("Compatibility", "Do not mix greases with incompatible thickeners; purge fully when changing "
                                      "grease type", "General practice [4]"),
                ], (0.27, 0.48, 0.25))),
              S("6.2", "Lubrication intervals",
                P("Relubrication intervals depend on the speed factor (speed times mean diameter), bearing type, "
                  "load, temperature and contamination. Manufacturer charts give a base interval for clean, moderate "
                  "conditions, which is then shortened for adverse conditions. A widely published rule of thumb in "
                  "bearing-manufacturer literature is to halve the interval for every 15 °C of operating temperature "
                  "above 70 °C."),
                Callout("unverified", "No ZA-2115 interval", "This reference gives no fixed interval in hours. An "
                        "earlier draft did; it was not traceable to a source and has been withdrawn.")),
              S("6.3", "Over-greasing and under-greasing",
                P("Over-greasing causes churning, a temperature rise and pushed-out seals; the temperature normally "
                  "settles after excess grease is expelled. Under-greasing leads to metal-to-metal contact, a rising "
                  "noise floor and smearing. Both show first as a change in temperature and high-frequency vibration, "
                  "not in overall RMS.")),
          ]),

        S("7", "Condition monitoring",
          sub=[
              S("7.1", "Temperature monitoring",
                P("Measure housing temperature at the same point under comparable load and ambient conditions, and "
                  "judge it against the bearing's own baseline and against identical bearings on the same machine. "
                  "A steady rise points to lubrication or clearance problems; a sudden rise in a machine at steady "
                  "state points to lubricant starvation or cage damage. Temperature usually rises late in fatigue "
                  "damage, after vibration has changed."),
                Table(("Observation", "Suggested response", "Status"), [
                    ("Rise above own baseline by a site-defined margin (example: 15 °C)", "Check lubricant level and "
                     "condition; compare with sister bearings", "Illustrative"),
                    ("Rapid rise at constant load and speed", "Reduce load or stop; inspect lubrication and cage",
                     "Illustrative"),
                    ("Absolute temperature limit", "Use the lubricant's and the manufacturer's limits",
                     "Unverified: none given"),
                ], (0.42, 0.38, 0.2))),
              S("7.2", "Vibration monitoring",
                P("Vibration is the main early indicator of rolling-contact fatigue. Track overall RMS acceleration "
                  "(energy), kurtosis and crest factor (impulsiveness), and the envelope spectrum at the defect "
                  f"frequencies of section 3.3: {c.hz('BPFO')} (outer race), {c.hz('BPFI')} (inner race), "
                  f"{c.hz('BSF')} (rollers) and {c.hz('FTF')} (cage) at 2000 r/min. Severity against ISO zones is "
                  "covered in REF-VIB-ISO10816-R2."),
                P("In the IMS test 2 data, bearing 1 ended the run with an outer race failure [1]; AutoInfra's anomaly "
                  "model and its kurtosis and RMS features track that degradation.")),
          ]),

        S("8", "Bearing failure modes",
          P("Damage terms follow ISO 15243 [7]. Each mode below lists symptoms, root causes and corrective actions "
            "together, so one page answers one question."),
          sub=[
              S("8.1", "Outer race spalling",
                P("<b>What it is.</b> Rolling-contact fatigue: material flakes out of the outer raceway in the load "
                  "zone (spalling, also called flaking)."),
                P(f"<b>Symptoms.</b> Periodic impacts as each roller strikes the defect: kurtosis and crest factor "
                  f"rise first, then the envelope spectrum shows BPFO ({c.hz('BPFO')} in the IMS rig) and harmonics, "
                  "and later overall RMS rises as the spall spreads."),
                P("<b>Root Cause:</b> Sub-surface fatigue from load cycles at the end of life; overload; inadequate "
                  "lubrication film; contamination dents that start cracks; a distorted housing concentrating load."),
                P("<b>Corrective Action:</b> Plan replacement; the damage only grows. Inspect the housing bore for "
                  "fretting and out-of-roundness, check lubricant and filtration, and review load before fitting the "
                  "new bearing.")),
              S("8.2", "Inner race damage",
                P("<b>Symptoms.</b> BPFI ({}) with sidebands spaced at shaft speed, because the defect rotates in and "
                  "out of the load zone; impacts vary in amplitude once per revolution.".format(c.hz("BPFI"))),
                P("<b>Root Cause:</b> Fatigue spalling; axial cracks from excessive interference fit or over-driven "
                  "adapter sleeves; creep and fretting from a loose fit."),
                P("<b>Corrective Action:</b> Replace the bearing; measure the shaft seat and check the drive-up "
                  "procedure and fit before remounting.")),
              S("8.3", "Roller skidding",
                P("<b>Symptoms.</b> Smearing (adhesive wear) on rollers and raceways, a raised high-frequency noise "
                  "floor and heat, often at light load or during rapid speed changes."),
                P("<b>Root Cause:</b> Load below the minimum needed to drive the rollers; excessive clearance; lubricant "
                  "too viscous for the speed; rapid acceleration."),
                P("<b>Corrective Action:</b> Check that the bearing meets the manufacturer's minimum load; reduce "
                  "clearance or change lubricant viscosity; avoid abrupt speed transitions. The minimum load value "
                  "is Unverified here: take it from the manufacturer.")),
              S("8.4", "Cage damage",
                P("<b>Symptoms.</b> Energy at FTF ({}) or modulation of the roller frequency by FTF, irregular "
                  "rattle, sudden temperature rise; in late stages, broken cage pieces.".format(c.hz("FTF"))),
                P("<b>Root Cause:</b> Lubricant starvation; vibration or shock loads; misalignment beyond the "
                  "bearing's capability; excessive speed for the cage design."),
                P("<b>Corrective Action:</b> Stop and inspect: a failing cage can release the rollers and seize the "
                  "bearing quickly. Correct lubrication and alignment before restarting with a new bearing.")),
              S("8.5", "Lubrication failure",
                P("<b>Symptoms.</b> Rising temperature, broadband high-frequency noise (\"hiss\"), discoloured or "
                  "glazed raceways, darkened lubricant."),
                P("<b>Root Cause:</b> Wrong viscosity for speed and temperature, interval too long, blocked or "
                  "failed oil supply, grease leakage, mixing of incompatible greases."),
                P("<b>Corrective Action:</b> Restore lubrication of the correct type and quantity; check the supply "
                  "path (for a force-lubricated rig: pump, filter, flow); inspect for smearing; replace the bearing "
                  "if the raceways are discoloured or damaged.")),
              S("8.6", "Contamination-related damage",
                P("<b>Symptoms.</b> Dents and indentations on raceways and rollers, abrasive wear that dulls the "
                  "raceways, rising noise floor; particles in purged grease or on a magnetic plug."),
                P("<b>Root Cause:</b> Failed seals, dirty lubricant or tools, water ingress, debris from other "
                  "machine components."),
                P("<b>Corrective Action:</b> Find and close the ingress path; flush and filter the lubricant; analyse "
                  "the debris (ferrous wear metal points to bearing material, sand or scale to ingress); replace the "
                  "bearing if indentations are present, because each dent starts fatigue cracks.")),
          ]),

        S("9", "Root cause analysis",
          P("A bearing failure is a symptom; find why it failed before fitting a new one, or the replacement will "
            "fail the same way. The steps below follow the ISO 15243 approach [7]."),
          Figure("workflow", "Figure 9.1 Root cause analysis sequence.",
                 {"steps": ("Record operating history and monitoring data", "Remove the bearing without new damage",
                            "Examine the damage pattern and load zone", "Classify the mode (ISO 15243)",
                            "Confirm the cause and correct it")}),
          P("Read the load-zone pattern: a path on the outer ring centred at the bottom of a horizontal shaft is "
            "normal for a stationary radial load; a path around the full circumference suggests excessive preload or "
            "an out-of-round housing; a skewed path suggests misalignment. Keep the failed bearing and the "
            "lubricant sample with the record.")),

        S("10", "Diagnostic symptoms",
          Table(("Symptom", "Most likely condition", "Check next"), [
              ("Kurtosis and crest factor rise, RMS near baseline", "Early localised raceway defect",
               "Envelope spectrum at BPFO and BPFI"),
              ("Kurtosis high and RMS rising", "Spall growing (advanced spalling)", "Trend rate; plan replacement"),
              ("RMS high, kurtosis near 3", "Unbalance, misalignment, looseness or distributed wear",
               "Spectrum at 1x, 2x shaft speed; alignment"),
              ("Broadband noise floor rising, temperature rising", "Lubrication failure or contamination",
               "Lubricant condition, supply, debris"),
              ("BPFI with shaft-speed sidebands", "Inner race defect", "Fit and drive-up history"),
              ("FTF energy, irregular rattle", "Cage damage", "Stop and inspect"),
              ("Signal near zero or flat", "Sensor or acquisition fault, or machine stopped",
               "Sensor wiring, DAQ, machine state"),
          ], (0.36, 0.33, 0.31))),

        S("11", "Maintenance",
          sub=[
              S("11.1", "Corrective maintenance",
                P("Corrective work follows a confirmed diagnosis: replace the damaged bearing, correct the root cause "
                  "(section 9), record the as-found condition, the clearance and the parts used, and run up with a new "
                  "baseline. Replace both bearings of a pair when the other has run the same hours under the same "
                  "fault conditions and inspection shows any damage.")),
              S("11.2", "Preventive maintenance",
                Table(("Task", "Purpose", "Interval"), [
                    ("Vibration survey (RMS, kurtosis, envelope spectrum)", "Detect fatigue early", "Site-defined"),
                    ("Housing temperature reading", "Detect lubrication problems", "Site-defined"),
                    ("Lubricant check or relubrication", "Maintain the film", "Section 6.2"),
                    ("Seal and housing inspection", "Prevent contamination", "Site-defined"),
                    ("Magnetic plug or filter check (oil-lubricated)", "Catch wear debris", "Site-defined"),
                ], (0.42, 0.33, 0.25), "Intervals are site decisions; none are prescribed here (Illustrative).")),
              S("11.3", "Inspection procedures",
                Bullets([
                    "Isolate and lock out the machine (section 13).",
                    "Clean the outside of the housing before opening it; protect the open bearing from dirt.",
                    "Take a lubricant sample before cleaning anything.",
                    "Inspect visible raceway, roller and cage surfaces with a light and magnifier; record and "
                    "photograph damage.",
                    "Turn the bearing slowly by hand: roughness, catching or noise indicates damage.",
                    "Measure the radial internal clearance and compare with the recorded mounted value.",
                ], ordered=True)),
          ]),

        S("12", "Troubleshooting table",
          Table(("Problem", "Possible causes", "Corrective action"), [
              ("Bearing runs hot", "Over-greasing; wrong lubricant; too little clearance; misalignment",
               "Correct the fill; check lubricant and clearance; realign"),
              ("Noise rising over weeks, kurtosis rising", "Raceway fatigue (spalling)",
               "Plan replacement; investigate root cause"),
              ("Noise with high-frequency hiss", "Lubricant starvation or contamination",
               "Restore lubrication; check seals and filtration"),
              ("Vibration at 1x shaft speed", "Unbalance or looseness", "Balance; check fits and fasteners"),
              ("Vibration at 2x and axial", "Misalignment", "Align the shaft"),
              ("Smearing found on inspection", "Skidding at light load or wrong viscosity",
               "Check minimum load and lubricant"),
              ("Fretting on outer diameter", "Loose housing fit or vibration", "Check housing bore and fit"),
          ], (0.27, 0.38, 0.35))),

        S("13", "Safety precautions",
          Callout("warning", "Hazardous energy", "Before any inspection or replacement, isolate the drive and lock "
                  "out and tag out all energy sources (electrical, stored spring or belt tension, gravity), then "
                  "verify zero energy [8]. The IMS rig applies a 6000 lbf radial load through springs; release spring "
                  "load before opening a housing."),
          Bullets([
              "Wear gloves and eye protection; heated bearings and solvents burn.",
              "Never spin a dismounted bearing with compressed air: it can disintegrate.",
              "Treat a bearing with suspected cage damage as an imminent seizure; do not restart to \"see if it "
              "clears\".",
              "Dispose of used lubricant and solvents according to site rules.",
          ])),
    ]
    glossary = [
        ("BPFO / BPFI", "Ball (roller) pass frequency, outer / inner race: impact rate of rollers over a defect."),
        ("BSF", "Ball (roller) spin frequency: rotation rate of a roller about its own axis."),
        ("FTF", "Fundamental train frequency: rotation rate of the cage."),
        ("Clearance (RIC)", "Radial internal clearance: free radial play between the rings with no load."),
        ("Load zone", "Part of the stationary ring that carries the load at any moment."),
        ("Spalling (flaking)", "Material breaking out of a raceway or roller surface by fatigue."),
        ("Smearing", "Adhesive wear where surfaces slide under load, typical of skidding."),
        ("LOTO", "Lockout/tagout: isolating and locking energy sources before work."),
    ]
    refs = [c.REF_IMS, c.REF_QIU, c.REF_RANDALL, c.REF_HARRIS, "Manufacturer's current catalogue and installation "
            "instructions for the exact bearing and housing part number (not reproduced here).", c.REF_ISO5753,
            c.REF_ISO15243, c.REF_OSHA]
    return Document(
        filename="rexnord_za2115_bearing_manual.pdf",
        code="REF-REX-ZA2115-R3",
        title="Rexnord ZA-2115 Spherical Roller Bearing Technical Reference",
        subtitle="Construction, monitoring, failure modes and maintenance for the bearings of the IMS run-to-failure "
                 "rig. Compiled reference, not a manufacturer publication.",
        revision="3",
        document_type="engineering reference",
        equipment_type="double-row spherical roller bearing",
        issued="December 2026",
        disclaimer=DISCLAIMER,
        footer_note="AutoInfra compiled reference. Not a Rexnord publication.",
        sections=sections,
        glossary=glossary,
        references=refs,
        keywords="Rexnord ZA-2115, spherical roller bearing, IMS, spalling, lubrication, maintenance",
    )
