"""LLM Orchestration Brain module for cross-platform remote control.

This module implements the planner/decider/safety gate pattern from Freefall,
providing an LLM-driven decision making system for screen automation.
"""

from .planner import Planner, PlannerConfig
from .decider import Decider, DeciderConfig, Action
from .safety import SafetyGate, SafetyConfig, SafetyLevel, SafetyViolation
from .orchestrator import BrainOrchestrator, OrchestratorConfig, OrchestratorState

__all__ = [
    "Planner",
    "PlannerConfig",
    "Decider",
    "DeciderConfig",
    "Action",
    "SafetyGate",
    "SafetyConfig",
    "SafetyLevel",
    "SafetyViolation",
    "BrainOrchestrator",
    "OrchestratorConfig",
    "OrchestratorState",
]