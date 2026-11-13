"""
AutoInfra: Synthetic Industrial PDF Manuals Generator
Generates OEM Technical Manuals and Compliance Standards for RAG Ingestion.
- Rexnord ZA-2115 Spherical Roller Bearing Manual
- NSK Industrial Bearing Inspection & Maintenance Guide
- ISO 10816-3 Mechanical Vibration Severity Standards
"""

import os
from pathlib import Path


def create_pdf(filepath: str, pages: list[str]) -> None:
    """Generate a clean, standard-compliant PDF from a list of page strings."""
    num_pages = len(pages)
    kids = [f"{4 + 2 * i} 0 R" for i in range(num_pages)]

    body_parts = []
    # 1: Catalog
    body_parts.append("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    # 2: Pages
    body_parts.append(f"2 0 obj\n<< /Type /Pages /Kids [{' '.join(kids)}] /Count {num_pages} >>\nendobj\n")
    # 3: Font
    body_parts.append("3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")

    for i, page_text in enumerate(pages):
        page_obj_id = 4 + 2 * i
        content_obj_id = 5 + 2 * i

        stream_lines = ["BT", "/F1 10 Tf", "50 740 Td", "14 TL"]
        for line in page_text.strip().split("\n"):
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream_lines.append(f"({esc}) '")
        stream_lines.append("ET")
        stream_data = "\n".join(stream_lines).encode("latin1")

        body_parts.append(
            f"{page_obj_id} 0 obj\n"
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_obj_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>\n"
            f"endobj\n"
        )
        body_parts.append(
            f"{content_obj_id} 0 obj\n"
            f"<< /Length {len(stream_data)} >>\nstream\n"
            + stream_data.decode("latin1")
            + "\nendstream\nendobj\n"
        )

    header = "%PDF-1.4\n"
    offsets = [0]
    curr_offset = len(header.encode("latin1"))
    for part in body_parts:
        offsets.append(curr_offset)
        curr_offset += len(part.encode("latin1"))

    total_objs = len(body_parts)
    xref = f"xref\n0 {total_objs + 1}\n0000000000 65535 f \n"
    for off in offsets[1:]:
        xref += f"{off:010d} 00000 n \n"

    startxref = curr_offset
    trailer = f"trailer\n<< /Size {total_objs + 1} /Root 1 0 R >>\nstartxref\n{startxref}\n%%EOF\n"

    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "wb") as f:
        f.write((header + "".join(body_parts) + xref + trailer).encode("latin1"))


def generate_rexnord_manual(dest_dir: Path):
    pages = [
        # Page 1
        """REXNORD ZA-2115 SPHERICAL ROLLER BEARING TECHNICAL MANUAL
DOCUMENT CODE: OEM-REX-ZA2115-REV2
SECTION 1: GENERAL SPECIFICATIONS AND MOUNTING
The Rexnord ZA-2115 is a double-row self-aligning spherical roller bearing engineered
for heavy rotary equipment, industrial gearboxes, and shaker screens.
1.1 Physical Dimensions and Dynamic Ratings:
- Shaft Diameter: 3.500 in (88.90 mm)
- Dynamic Load Rating C: 64,500 lbf (286.9 kN)
- Static Load Rating C0: 89,200 lbf (396.8 kN)
- Maximum Permissible Operating Speed: 2,000 RPM (continuous oil lubrication)
- Limiting Speed under NLGI Grade 2 Grease: 1,400 RPM
1.2 Radial Internal Clearance (RIC):
Standard factory clearance corresponds to ISO C3 normal fit: 0.0028 in to 0.0042 in (0.071 - 0.107 mm).
Failure to verify shaft journal runout (must not exceed 0.0005 in TIR) will induce premature race distortion.""",
        # Page 2
        """REXNORD ZA-2115 TECHNICAL MANUAL (PAGE 2)
SECTION 2: LUBRICATION SPECIFICATIONS AND INTERVALS
Correct lubrication is critical to prevent boundary friction and micro-welding in roller contact zones.
2.1 Recommended Lubricants:
- Synthetic Polyalphaolefin (PAO) ISO VG 220 or mineral EP oil with sulfur-phosphorus additives.
- Premium lithium-complex NLGI Grade 2 grease containing EP rust/oxidation inhibitors.
2.2 Relubrication Frequency:
- Continuous 24/7 industrial duty at 1,000-1,500 RPM requires replenishment every 500 operating hours.
- Grease replenishment quantity per pillow block housing: 45 grams (1.6 oz).
- Over-greasing must be prevented: excessive cavity fill exceeding 40% causes churning, hydrodynamic drag,
and rapid temperature rise above the safe 95 deg C threshold.
2.3 Lubricant Condition Monitoring:
Inspect purge grease for black discoloration, metallic sparkle, or particulate grit during monthly PM.""",
        # Page 3
        """REXNORD ZA-2115 TECHNICAL MANUAL (PAGE 3)
SECTION 3: FAILURE MODES AND ROOT CAUSE TROUBLESHOOTING
3.1 Outer Ring Fatigue Flaking (Spalling):
Outer ring fatigue flaking produces repetitive impact shocks when rolling elements pass the defect zone.
This drives excess vibration kurtosis above 3.0 prior to gross mechanical failure.
Root Cause: Sub-surface cyclic shear stress from prolonged load, contaminated lubricant, or inadequate RIC.
Corrective Action: Replace bearing assembly immediately; inspect housing bore for fretting corrosion.
3.2 Inner Ring Cracking and Roller Skidding:
High acceleration under inadequate preload induces roller skidding, causing metal smearing and micro-spalling.
Root Cause: Inadequate radial load, excessive clearance, or abrupt speed transitions.
Corrective Action: Verify minimum load requirements (P >= 0.02 C); adjust pillow block adapter torque.""",
        # Page 4
        """REXNORD ZA-2115 TECHNICAL MANUAL (PAGE 4)
SECTION 4: DIAGNOSTIC CLEARANCE TOLERANCES AND RETIREMENT LIMITS
4.1 Permissible Vibration and Temperature Boundaries:
- Maximum Continuous Housing Temperature: 82 deg C (180 deg F).
- Alarm Threshold: 95 deg C (203 deg F) requires immediate load reduction and lubricant audit.
- Trip / Emergency Shutdown: 105 deg C (221 deg F).
4.2 Peak-to-Peak Vibration Limits:
- Normal baseline: Peak-to-Peak vibration under 1.5 g.
- Alert threshold: Peak-to-Peak >= 3.0 g indicates incipient subsurface race defects.
- Danger / Shutdown threshold: Peak-to-Peak >= 5.0 g with DAQ voltage clipping indicates severe degradation.
4.3 Human Sign-off Protocol:
Field technician must verify lubrication level, measure unmounted radial clearance, and inspect magnetic drain plugs.""",
    ]
    filepath = dest_dir / "rexnord_za2115_bearing_manual.pdf"
    create_pdf(str(filepath), pages)
    print(f"Generated: {filepath} ({len(pages)} pages)")


def generate_nsk_guide(dest_dir: Path):
    pages = [
        # Page 1
        """NSK INDUSTRIAL BEARING MAINTENANCE & INSPECTION GUIDE
DOCUMENT CODE: OEM-NSK-GUIDE-REV4
SECTION 1: VIBRATION MONITORING AND SIGNAL INTERPRETATION
Vibration analysis is the primary non-destructive condition monitoring technique for rolling element bearings.
1.1 Vibration Metrics for Failure Detection:
- Root Mean Square (RMS): Quantifies overall energy level; sensitive to late-stage unbalance and looseness.
- Kurtosis: Fourth statistical moment; highly sensitive to impulsive shock transients from early-stage spalling.
Baseline kurtosis for a pristine bearing is approximately 3.0 (Gaussian).
Kurtosis exceeding 3.5 indicates localized outer or inner raceway flaking.
1.2 Characteristic Defect Frequencies:
- BPFO (Ball Pass Frequency Outer Race): Repetitive shocks as balls traverse outer ring defect.
- BPFI (Ball Pass Frequency Inner Race): Modulated peaks as inner race defects rotate through load zone.
- BSF (Ball Spin Frequency) and FTF (Fundamental Train Frequency / Cage).""",
        # Page 2
        """NSK INDUSTRIAL BEARING GUIDE (PAGE 2)
SECTION 2: TEMPERATURE MONITORING AND LUBRICANT SELECTION
2.1 Temperature Progression:
Incipient bearing defects typically exhibit acoustic and vibration anomalies weeks before thermal spikes occur.
A sudden temperature rise in a steady-state machine signifies catastrophic lubrication starvation or cage breakdown.
2.2 Grease Selection Criteria:
- Operating temperature below 80 deg C: Lithium-soap mineral grease (NLGI 2).
- Operating temperature 80 to 120 deg C: Polyurea synthetic or lithium-complex grease (NLGI 2).
- Heavy shock loads: Additives containing MoS2 or extreme pressure (EP) zinc dialkyldithiophosphate (ZDDP).
2.3 Re-Greasing Safety Guidelines:
Always clean grease nipples prior to application. Add fresh grease slowly while bearing is rotating at low speed.""",
        # Page 3
        """NSK INDUSTRIAL BEARING GUIDE (PAGE 3)
SECTION 3: STEP-BY-STEP TROUBLESHOOTING AND REPLACEMENT CRITERIA
3.1 Rapid Troubleshooting Matrix:
- Symptom: High Kurtosis (> 4.0), Normal RMS -> Diagnostic: Early micro-spalling on race; Action: Lubricate & monitor.
- Symptom: High Kurtosis (> 5.0), Elevated RMS (> 2x baseline) -> Diagnostic: Advanced spalling; Action: Plan replacement.
- Symptom: High RMS, Normal Kurtosis -> Diagnostic: Unbalance, misalignment, or shaft looseness.
- Symptom: Continuous broadband acoustic hiss -> Diagnostic: Lubrication starvation or contaminated grease.
3.2 Bearing Replacement Protocol:
When vibration amplitude exceeds ISO Class III boundaries or visible metallic debris is observed in purge grease,
the bearing must be locked out, tagged out (LOTO), and replaced within 48 operating hours.""",
    ]
    filepath = dest_dir / "nsk_bearing_maintenance_guide.pdf"
    create_pdf(str(filepath), pages)
    print(f"Generated: {filepath} ({len(pages)} pages)")


def generate_iso_standard(dest_dir: Path):
    pages = [
        # Page 1
        """ISO 10816-3: MECHANICAL VIBRATION COMPLIANCE STANDARD
DOCUMENT CODE: STD-ISO-10816-3-2009
SECTION 1: SCOPE AND MACHINE CLASSIFICATION
ISO 10816-3 specifies evaluation criteria for vibration severity measured on non-rotating parts
of industrial machines with power ratings above 15 kW and operating speeds between 120 RPM and 15,000 RPM.
1.1 Machine Group Classifications:
- Group 1: Large machines with rated power above 300 kW (e.g. large electrical machines, blowers, heavy pumps).
- Group 2: Medium-sized machines with rated power between 15 kW and 300 kW, or electrical machines with shaft height 160-315 mm.
1.2 Support Flexibility Categories:
- Rigid Support: Foundation natural frequency exceeds principal excitation frequency by at least 25%.
- Flexible Support: Foundation natural frequency is lower than principal excitation frequency.""",
        # Page 2
        """ISO 10816-3 COMPLIANCE STANDARD (PAGE 2)
SECTION 2: VIBRATION SEVERITY ZONES AND VELOCITY THRESHOLDS
Vibration severity is measured in broad-band RMS velocity (mm/s) in frequency range 10 Hz to 1,000 Hz.
2.1 Severity Zone Definitions for Group 2 Machines on Rigid Supports:
- Zone A (Good): RMS velocity < 1.4 mm/s. Newly commissioned machine; pristine vibration condition.
- Zone B (Acceptable): RMS velocity 1.4 mm/s to 2.8 mm/s. Machine is suitable for unrestricted long-term operation.
- Zone C (Unsatisfactory): RMS velocity 2.8 mm/s to 4.5 mm/s. Continuous operation is not recommended.
  Machine may operate for limited duration until corrective maintenance can be performed.
- Zone D (Dangerous): RMS velocity > 4.5 mm/s. Vibration severity is sufficient to cause damage.
  Immediate shutdown and physical inspection required.
2.2 Severity Zone Definitions for Group 1 Machines or Flexible Foundations:
- Zone A: < 2.3 mm/s | Zone B: 2.3 - 4.5 mm/s | Zone C: 4.5 - 7.1 mm/s | Zone D: > 7.1 mm/s.""",
        # Page 3
        """ISO 10816-3 COMPLIANCE STANDARD (PAGE 3)
SECTION 3: MANDATORY SAFETY ACTIONS AND AUDIT COMPLIANCE
3.1 Mandatory Regulatory Directives:
- Zone A / B: Routine quarterly vibration logging. No corrective intervention required.
- Zone C: Mandatory notification of plant maintenance supervisor. Perform acoustic stethoscopy,
  inspect lubricant samples for particulate wear metals, verify shaft alignment, and schedule remedial action within 14 days.
- Zone D: MANDATORY SAFETY LOCKOUT. Immediate electrical isolation (LOTO). Physical inspection before restarting.
3.2 Sensor Saturation and DAQ Integrity Clause:
If accelerometer signals demonstrate voltage clipping (+-5.0 V DAQ saturation), vibration severity cannot be
accurately bounded by linear RMS integration. The DAQ signal is declared corrupted and mandatory physical
inspection is enforced regardless of computed RMS figures.""",
    ]
    filepath = dest_dir / "iso_10816_3_vibration_severity.pdf"
    create_pdf(str(filepath), pages)
    print(f"Generated: {filepath} ({len(pages)} pages)")


if __name__ == "__main__":
    manuals_dir = Path("data/manuals")
    manuals_dir.mkdir(parents=True, exist_ok=True)
    generate_rexnord_manual(manuals_dir)
    generate_nsk_guide(manuals_dir)
    generate_iso_standard(manuals_dir)
    print("All synthetic industrial manuals successfully generated!")
