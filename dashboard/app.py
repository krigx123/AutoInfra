"""
AutoInfra: AI-Driven Predictive Maintenance and Compliance Assistant
Streamlit Multi-Page Web Application Entry Point.
"""

import sys
from pathlib import Path

# Ensure repository root is on sys.path for absolute package imports
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import streamlit as st

st.set_page_config(
    page_title="AutoInfra: Predictive Maintenance & Compliance",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Sidebar Branding
st.sidebar.title("🏭 AutoInfra")
st.sidebar.caption("AI-Driven Predictive Maintenance & Compliance")
st.sidebar.markdown(
    """
    **Environment:** Industrial Rotary Assets  
    **Telemetry:** 20 kHz Accelerometer Stream  
    **Models:** PyTorch Unsupervised Autoencoder (77p)  
    **RAG:** FAISS Dense Retrieval (384d)  
    **Standards:** ISO 10816-3 Severity Zones
    """
)
st.sidebar.divider()

# Multi-Page Navigation using paths relative to this file
DASHBOARD_DIR = Path(__file__).resolve().parent
pages = [
    st.Page(str(DASHBOARD_DIR / "pages" / "1_system_overview.py"), title="1. System Overview", icon="📊", default=True),
    st.Page(str(DASHBOARD_DIR / "pages" / "2_machine_monitoring.py"), title="2. Machine Monitoring", icon="⚙️"),
    st.Page(str(DASHBOARD_DIR / "pages" / "3_predictive_maintenance.py"), title="3. Predictive Telemetry", icon="📈"),
    st.Page(str(DASHBOARD_DIR / "pages" / "4_anomaly_details.py"), title="4. Anomaly Diagnostics", icon="🔍"),
    st.Page(str(DASHBOARD_DIR / "pages" / "5_maintenance_assistance.py"), title="5. Maintenance RAG", icon="📚"),
    st.Page(str(DASHBOARD_DIR / "pages" / "6_compliance_assistance.py"), title="6. ISO Compliance", icon="⚖️"),
    st.Page(str(DASHBOARD_DIR / "pages" / "7_report_generation.py"), title="7. Incident Reporting", icon="📋"),
]

pg = st.navigation(pages)
pg.run()
