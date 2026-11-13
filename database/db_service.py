
from sqlalchemy import select, desc, func

from database.connection import SessionLocal
from database.models.models import (
    Factory,
    Machine,
    Component,
    AnomalyEvent,
    MaintenanceRecord,
)


# -------------------------
# FACTORY QUERIES
# -------------------------

def get_all_factories():
    """Return all factories."""
    with SessionLocal() as session:
        statement = select(Factory).order_by(Factory.factory_name)
        return session.scalars(statement).all()


# -------------------------
# MACHINE QUERIES
# -------------------------

def get_all_machines(factory_id=None):
    """Return all machines, optionally filtered by factory."""
    with SessionLocal() as session:
        statement = select(Machine)

        if factory_id:
            statement = statement.where(Machine.factory_id == factory_id)

        statement = statement.order_by(Machine.machine_name)
        return session.scalars(statement).all()


def get_machine_by_id(machine_id: str):
    """Return a machine by its ID."""
    with SessionLocal() as session:
        return session.get(Machine, machine_id)


# -------------------------
# COMPONENT QUERIES
# -------------------------

def get_components_by_machine(machine_id: str):
    """Return all components belonging to a machine."""
    with SessionLocal() as session:
        statement = (
            select(Component)
            .where(Component.machine_id == machine_id)
            .order_by(Component.component_name)
        )
        return session.scalars(statement).all()


# -------------------------
# ANOMALY QUERIES
# -------------------------

def get_recent_anomalies(limit: int = 100):
    """Return the latest anomaly events."""
    with SessionLocal() as session:
        statement = (
            select(AnomalyEvent)
            .order_by(desc(AnomalyEvent.event_timestamp))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_anomalies_by_machine(machine_id: str, limit: int = 100):
    """Return anomaly events for a particular machine."""
    with SessionLocal() as session:
        statement = (
            select(AnomalyEvent)
            .where(AnomalyEvent.machine_id == machine_id)
            .order_by(desc(AnomalyEvent.event_timestamp))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_anomaly_counts():
    """Return counts grouped by anomaly status."""
    with SessionLocal() as session:
        statement = (
            select(AnomalyEvent.anomaly_status, func.count())
            .group_by(AnomalyEvent.anomaly_status)
        )
        return dict(session.execute(statement).all())


# -------------------------
# MAINTENANCE QUERIES
# -------------------------

def get_maintenance_history(machine_id: str, limit: int = 100):
    """Return maintenance history for a particular machine."""
    with SessionLocal() as session:
        statement = (
            select(MaintenanceRecord)
            .where(MaintenanceRecord.machine_id == machine_id)
            .order_by(desc(MaintenanceRecord.performed_at))
            .limit(limit)
        )
        return session.scalars(statement).all()


def get_recent_maintenance(limit: int = 100):
    """Return the latest maintenance records."""
    with SessionLocal() as session:
        statement = (
            select(MaintenanceRecord)
            .order_by(desc(MaintenanceRecord.performed_at))
            .limit(limit)
        )
        return session.scalars(statement).all()


# -------------------------
# DASHBOARD SUMMARY
# -------------------------

def get_dashboard_summary():
    """Return key statistics for the dashboard."""
    with SessionLocal() as session:
        total_factories = session.scalar(
            select(func.count()).select_from(Factory)
        )

        total_machines = session.scalar(
            select(func.count()).select_from(Machine)
        )

        total_components = session.scalar(
            select(func.count()).select_from(Component)
        )

        total_anomalies = session.scalar(
            select(func.count()).select_from(AnomalyEvent)
        )

        potential_anomalies = session.scalar(
            select(func.count())
            .select_from(AnomalyEvent)
            .where(
                AnomalyEvent.anomaly_status == "POTENTIAL_ANOMALY"
            )
        )

        return {
            "total_factories": total_factories,
            "total_machines": total_machines,
            "total_components": total_components,
            "total_anomalies": total_anomalies,
            "potential_anomalies": potential_anomalies,
        }
