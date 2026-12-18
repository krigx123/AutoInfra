"""Role -> permission matrix. The API checks permissions, never role names, so this table is the policy.

Technicians are additionally scoped to the bearings assigned to them (auth/deps.py: AssetScope).
"""
from __future__ import annotations

from enum import Enum
from typing import Dict, FrozenSet


class Role(str, Enum):
    ADMIN = "ADMIN"
    ENGINEER = "ENGINEER"
    TECHNICIAN = "TECHNICIAN"


class P(str, Enum):
    """Permissions. Values are stable strings so they can appear in API errors and the UI."""
    FLEET_READ = "fleet:read"                    # fleet overview, asset register, machine
    TELEMETRY_READ = "telemetry:read"            # series, snapshots, ISO timeline
    ANOMALIES_READ = "anomalies:read"            # anomaly events, asset history
    RISK_READ = "risk:read"                      # risk assessment, trend, forecast
    RECOMMENDATIONS_READ = "recommendations:read"  # incident report for a bearing (not stored)
    REPORTS_READ = "reports:read"                # stored incident reports
    REPORTS_GENERATE = "reports:generate"        # generate and store a report
    RAG_SEARCH = "rag:search"                    # manual search, /ask, /evidence
    ISO_USE = "iso:use"                          # ISO estimate and check
    COMPLIANCE_RUN = "compliance:run"            # compliance agent on its own
    MODEL_SCORE = "model:score"                  # score feature rows with the model
    MAINTENANCE_WRITE = "maintenance:write"      # technician sign-off -> maintenance_records
    NOTIFICATIONS_READ = "notifications:read"
    NOTIFICATIONS_ACK = "notifications:acknowledge"
    NOTIFICATIONS_MANAGE = "notifications:manage"  # snooze, resolve, reopen, rebuild
    INGEST_WRITE = "ingest:write"                # upload readings
    EVALUATION_READ = "evaluation:read"          # evaluation results, dataset generalization results
    USERS_MANAGE = "users:manage"
    SETTINGS_MANAGE = "settings:manage"


ALL: FrozenSet[P] = frozenset(P)

ROLE_PERMISSIONS: Dict[Role, FrozenSet[P]] = {
    Role.ADMIN: ALL,
    Role.ENGINEER: frozenset({
        P.FLEET_READ, P.TELEMETRY_READ, P.ANOMALIES_READ, P.RISK_READ, P.RECOMMENDATIONS_READ,
        P.REPORTS_READ, P.REPORTS_GENERATE, P.RAG_SEARCH, P.ISO_USE, P.COMPLIANCE_RUN, P.MODEL_SCORE,
        P.MAINTENANCE_WRITE, P.NOTIFICATIONS_READ, P.NOTIFICATIONS_ACK, P.NOTIFICATIONS_MANAGE,
        P.INGEST_WRITE, P.EVALUATION_READ,
    }),
    Role.TECHNICIAN: frozenset({
        P.FLEET_READ, P.TELEMETRY_READ, P.ANOMALIES_READ, P.RISK_READ, P.RECOMMENDATIONS_READ,
        P.REPORTS_READ, P.MAINTENANCE_WRITE, P.NOTIFICATIONS_READ, P.NOTIFICATIONS_ACK,
    }),
}

# Roles whose data access is limited to their assigned bearings.
SCOPED_ROLES = frozenset({Role.TECHNICIAN})


def permissions_for(role: str) -> FrozenSet[P]:
    try:
        return ROLE_PERMISSIONS[Role(role)]
    except ValueError:
        return frozenset()


def matrix() -> Dict[str, list]:
    """The matrix as plain data (for /auth/permissions and the docs)."""
    return {r.value: sorted(p.value for p in perms) for r, perms in ROLE_PERMISSIONS.items()}
