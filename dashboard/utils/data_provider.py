"""
AutoInfra: Dashboard Data Provider
Routes dashboard queries to the authoritative PostgreSQL service (`services.db_service`),
surfaces clear connection/empty-state diagnostics, and supports an explicit opt-in
DEMO DATA fallback only when toggled by the user.
"""

from datetime import datetime
import logging
from typing import Any, Dict, List, Optional

import pandas as pd
import streamlit as st

from services import db_service

logger = logging.getLogger("AutoInfra.DashboardData")


def get_data_backend() -> tuple[Any, bool, Optional[str]]:
    """
    Determine active backend module: PostgreSQL (`services.db_service`) by default,
    or `mock_db_service` ONLY when explicitly opted in via sidebar toggle.
    Returns (backend_module, is_demo_mode, error_message).
    """
    health = db_service.check_database_health()

    if health["ok"]:
        st.sidebar.markdown(
            "<div style='color:#8995A1;font-size:0.85rem;margin-top:0.6rem'>"
            "<span style='color:#7FA89B'>●</span> PostgreSQL connected</div>",
            unsafe_allow_html=True,
        )
        return db_service, False, None

    st.sidebar.error("PostgreSQL unavailable", icon=":material/database:")
    use_demo = st.sidebar.checkbox(
        "Enable DEMO DATA fallback (CSV)",
        value=False,
        key="autoinfra_demo_mode_opt_in",
        help="Opt-in offline fallback using outputs/predictions/anomaly_predictions_shared.csv.",
    )
    if use_demo:
        from dashboard.utils import mock_db_service

        st.sidebar.warning("Demo data (CSV fallback) is active", icon=":material/warning:")
        return mock_db_service, True, health["error"]

    return None, False, health["error"]


def require_backend() -> tuple[Any, bool]:
    """
    Return (backend_module, is_demo_mode) or render an understandable error and stop page.
    """
    backend, is_demo, err = get_data_backend()
    if backend is None:
        st.error(
            f"**PostgreSQL database is unavailable:** `{err}`\n\n"
            "Verify PostgreSQL is running and `.env` is configured, then run "
            "`alembic upgrade head` and `python -m services.db_ingest`. "
            "Alternatively, enable **DEMO DATA fallback (CSV)** in the sidebar.",
            icon=":material/power_off:",
        )
        st.stop()
    if is_demo:
        st.warning(
            "**DEMO DATA MODE:** Displaying offline CSV fallback data (`anomaly_predictions_shared.csv`), "
            "not live PostgreSQL records.",
            icon=":material/warning:",
        )
    return backend, is_demo


def load_bearing_ids(backend: Any) -> List[str]:
    try:
        return backend.get_bearing_ids()
    except Exception as exc:
        logger.error("Failed to load bearing IDs: %s", exc)
        st.error(f"Failed to query components from database: {exc}")
        return []


def load_fleet_summary(backend: Any) -> Optional[Dict[str, Any]]:
    try:
        return backend.get_fleet_summary()
    except Exception as exc:
        logger.error("Failed to load fleet summary: %s", exc)
        st.error(f"Failed to query fleet summary: {exc}")
        return None


def load_recent_alerts(backend: Any, limit: int = 15) -> pd.DataFrame:
    try:
        return backend.get_recent_alerts(limit=limit)
    except Exception as exc:
        logger.error("Failed to load recent alerts: %s", exc)
        st.error(f"Failed to query recent alerts: {exc}")
        return pd.DataFrame()


def load_machine_hierarchy(backend: Any) -> Optional[Dict[str, Any]]:
    try:
        return backend.get_machine_hierarchy()
    except Exception as exc:
        logger.error("Failed to load machine hierarchy: %s", exc)
        st.error(f"Failed to query machine hierarchy: {exc}")
        return None


def load_telemetry_series(backend: Any, bearing_id: str) -> pd.DataFrame:
    try:
        return backend.get_telemetry_series(bearing_id=bearing_id)
    except Exception as exc:
        logger.error("Failed to load telemetry series: %s", exc)
        st.error(f"Failed to query telemetry series: {exc}")
        return pd.DataFrame()


def load_anomaly_events(
    backend: Any,
    bearing_id: Optional[str] = None,
    status: Optional[str] = None,
    start_time: Optional[datetime] = None,
    end_time: Optional[datetime] = None,
) -> pd.DataFrame:
    try:
        if backend is db_service:
            return backend.get_anomaly_events(
                bearing_id=bearing_id,
                status=status,
                start_time=start_time,
                end_time=end_time,
            )
        return backend.get_anomaly_events(bearing_id=bearing_id, status=status)
    except Exception as exc:
        logger.error("Failed to load anomaly events: %s", exc)
        st.error(f"Failed to query anomaly events: {exc}")
        return pd.DataFrame()
