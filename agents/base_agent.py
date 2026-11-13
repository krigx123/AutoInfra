"""
AutoInfra: Base Agent Abstract Class
Defines the execution interface and logging contracts for all deterministic diagnostic agents.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any


class BaseAgent(ABC):
    """Abstract base class for all AutoInfra diagnostic and compliance agents."""

    def __init__(self, name: str, role: str):
        self.name = name
        self.role = role

    @abstractmethod
    def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Executes the agent's deterministic reasoning step on the shared state context.
        Returns a dictionary of new or updated state fields.
        """
        pass

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(name='{self.name}', role='{self.role}')>"
