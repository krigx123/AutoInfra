"""
AutoInfra: AI-Driven Predictive Maintenance and Compliance Assistant
Streamlit multi-page console entry point.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

st.set_page_config(
    page_title="AutoInfra condition monitoring",
    page_icon=":material/vibration:",
    layout="wide",
    initial_sidebar_state="expanded",
)

from dashboard.utils.ui import html, inject_theme  # noqa: E402

inject_theme()
with st.sidebar:
    html(
        "<div style='padding:0.2rem 0 0.8rem'>"
        "<div style=\"font-family:'Barlow Semi Condensed',sans-serif;font-size:1.6rem;font-weight:700;color:#DCE2E8\">AutoInfra</div>"
        "<div style='color:#8995A1;font-size:0.9rem;line-height:1.35'>Bearing condition monitoring for the IMS test rig. "
        "Four accelerometers, 10-minute snapshots, February 2004.</div></div>"
    )

PAGES = Path(__file__).resolve().parent / "pages"
nav = {
    "Monitor": [
        st.Page(str(PAGES / "1_system_overview.py"), title="Fleet overview", icon=":material/dashboard:", default=True),
        st.Page(str(PAGES / "2_machine_monitoring.py"), title="Asset register", icon=":material/account_tree:"),
        st.Page(str(PAGES / "3_predictive_maintenance.py"), title="Telemetry trends", icon=":material/show_chart:"),
    ],
    "Diagnose": [
        st.Page(str(PAGES / "4_anomaly_details.py"), title="Anomaly inspector", icon=":material/troubleshoot:"),
        st.Page(str(PAGES / "8_risk_assessment.py"), title="Risk assessment", icon=":material/speed:"),
        st.Page(str(PAGES / "5_maintenance_assistance.py"), title="Manual search", icon=":material/menu_book:"),
        st.Page(str(PAGES / "6_compliance_assistance.py"), title="ISO 10816-3 check", icon=":material/rule:"),
    ],
    "Act": [
        st.Page(str(PAGES / "7_report_generation.py"), title="Incident report", icon=":material/assignment:"),
    ],
}
st.navigation(nav).run()
