"""Safety Gate module - validates actions before execution.

The SafetyGate implements the safety gate pattern from Freefall, checking
each action against safety policies before allowing execution.
"""

from dataclasses import dataclass, field
from typing import Any, Optional, List
from enum import Enum
import re
import time


class SafetyLevel(Enum):
    """Safety enforcement level."""
    PERMISSIVE = "permissive"    # Log only, allow all actions
    BALANCED = "balanced"        # Block dangerous actions, warn on risky
    STRICT = "strict"            # Block risky and dangerous, require confirmation


class ViolationType(Enum):
    """Types of safety violations."""
    DANGEROUS_KEY_COMBO = "dangerous_key_combo"       # Cmd+Q, Alt+F4, etc.
    SENSITIVE_AREA_CLICK = "sensitive_area_click"     # Clicking on system UI
    MASS_INPUT = "mass_input"                         # Typing large amounts
    RAPID_ACTIONS = "rapid_actions"                   # Too many actions too fast
    SUSPICIOUS_PATTERN = "suspicious_pattern"         # Known attack patterns
    UNAUTHORIZED_APP = "unauthorized_app"             # Acting on unauthorized app
    COORDINATE_OUT_OF_BOUNDS = "coordinate_out_of_bounds"
    CUSTOM_RULE = "custom_rule"


@dataclass
class SafetyViolation:
    """A detected safety violation."""
    violation_type: ViolationType
    severity: str  # "low", "medium", "high", "critical"
    message: str
    action: Optional[dict[str, Any]] = None
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "violation_type": self.violation_type.value,
            "severity": self.severity,
            "message": self.message,
            "action": self.action,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        }


@dataclass
class SafetyConfig:
    """Configuration for the Safety Gate."""
    level: SafetyLevel = SafetyLevel.BALANCED
    max_actions_per_minute: int = 60
    max_typed_chars_per_action: int = 5000
    blocked_key_combos: list[list[str]] = field(default_factory=lambda: [
        ["cmd", "q"],           # Quit app (macOS)
        ["ctrl", "q"],          # Quit app (Linux/Windows)
        ["alt", "f4"],          # Close window (Windows/Linux)
        ["cmd", "w"],           # Close tab/window (macOS)
        ["ctrl", "w"],          # Close tab (Windows/Linux)
        ["cmd", "shift", "q"],  # Force quit (macOS)
        ["ctrl", "alt", "del"], # System interrupt (Windows)
        ["cmd", "option", "esc"], # Force quit dialog (macOS)
    ])
    blocked_coordinates: list[dict[str, Any]] = field(default_factory=list)  # Screen regions to avoid
    allowed_apps: Optional[List[str]] = None  # None = all apps allowed
    blocked_apps: list[str] = field(default_factory=list)
    require_confirmation_for: list[str] = field(default_factory=lambda: [
        "hotkey",  # Require confirmation for key combinations
    ])
    custom_rules: list[dict[str, Any]] = field(default_factory=list)


class SafetyGate:
    """Validates actions against safety policies before execution."""

    def __init__(self, config: Optional[SafetyConfig] = None):
        self.config = config or SafetyConfig()
        self._action_history: list[dict[str, Any]] = []
        self._violation_history: list[SafetyViolation] = []

    def check_action(self, action: dict[str, Any]) -> tuple[bool, list[SafetyViolation]]:
        """Check an action against safety policies.

        Args:
            action: Action dictionary with action_type and params

        Returns:
            Tuple of (is_allowed, list_of_violations)
        """
        violations = []

        # Run all safety checks
        violations.extend(self._check_key_combinations(action))
        violations.extend(self._check_coordinates(action))
        violations.extend(self._check_rate_limiting(action))
        violations.extend(self._check_mass_input(action))
        violations.extend(self._check_app_authorization(action))
        violations.extend(self._check_custom_rules(action))

        # Determine if action is allowed based on safety level
        is_allowed = self._evaluate_violations(violations)

        # Record action for rate limiting
        self._record_action(action, violations)

        return is_allowed, violations

    def _check_key_combinations(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check for dangerous key combinations."""
        violations = []

        if action.get("action_type") != "hotkey":
            return violations

        keys = [k.lower() for k in action.get("params", {}).get("keys", [])]
        if not keys:
            return violations

        # Sort keys for consistent comparison
        keys_sorted = sorted(keys)

        for blocked in self.config.blocked_key_combos:
            blocked_sorted = sorted([k.lower() for k in blocked])
            if keys_sorted == blocked_sorted:
                violations.append(SafetyViolation(
                    violation_type=ViolationType.DANGEROUS_KEY_COMBO,
                    severity="critical",
                    message=f"Blocked dangerous key combination: {'+'.join(keys)}",
                    action=action,
                    metadata={"blocked_combo": blocked},
                ))

        # Check for partial matches (e.g., cmd+shift+q contains cmd+q)
        for blocked in self.config.blocked_key_combos:
            blocked_set = set(k.lower() for k in blocked)
            keys_set = set(keys)
            if blocked_set.issubset(keys_set) and len(keys_set) > len(blocked_set):
                violations.append(SafetyViolation(
                    violation_type=ViolationType.DANGEROUS_KEY_COMBO,
                    severity="high",
                    message=f"Key combination contains blocked sequence: {'+'.join(blocked)}",
                    action=action,
                    metadata={"blocked_combo": blocked, "full_combo": keys},
                ))

        return violations

    def _check_coordinates(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check if coordinates are in blocked regions or out of bounds."""
        violations = []

        action_type = action.get("action_type")
        params = action.get("params", {})

        # Actions with coordinates
        if action_type in ("click", "move", "scroll"):
            x = params.get("x")
            y = params.get("y")

            if x is not None and y is not None:
                # Check blocked regions
                for region in self.config.blocked_coordinates:
                    rx = region.get("x", 0)
                    ry = region.get("y", 0)
                    rw = region.get("width", 0)
                    rh = region.get("height", 0)

                    if rx <= x <= rx + rw and ry <= y <= ry + rh:
                        violations.append(SafetyViolation(
                            violation_type=ViolationType.SENSITIVE_AREA_CLICK,
                            severity="high",
                            message=f"Action targets blocked screen region at ({x}, {y})",
                            action=action,
                            metadata={"region": region, "coordinate": (x, y)},
                        ))

        return violations

    def _check_rate_limiting(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check for rapid action sequences."""
        violations = []

        now = time.time()
        # Clean old history (older than 1 minute)
        self._action_history = [
            a for a in self._action_history
            if now - a["timestamp"] < 60
        ]

        if len(self._action_history) >= self.config.max_actions_per_minute:
            violations.append(SafetyViolation(
                violation_type=ViolationType.RAPID_ACTIONS,
                severity="medium",
                message=f"Rate limit exceeded: {len(self._action_history)} actions in last minute",
                action=action,
                metadata={"actions_per_minute": len(self._action_history)},
            ))

        return violations

    def _check_mass_input(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check for large text input that could be malicious."""
        violations = []

        if action.get("action_type") == "type":
            text = action.get("params", {}).get("text", "")
            if len(text) > self.config.max_typed_chars_per_action:
                violations.append(SafetyViolation(
                    violation_type=ViolationType.MASS_INPUT,
                    severity="medium",
                    message=f"Large text input detected: {len(text)} characters (max: {self.config.max_typed_chars_per_action})",
                    action=action,
                    metadata={"char_count": len(text)},
                ))

        return violations

    def _check_app_authorization(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check if action targets an authorized application."""
        violations = []

        # This would need integration with window management to get current app
        # For now, we'll check if there's app context in the action
        app_name = action.get("params", {}).get("target_app") or action.get("context", {}).get("current_app")

        if app_name:
            if self.config.allowed_apps is not None and app_name not in self.config.allowed_apps:
                violations.append(SafetyViolation(
                    violation_type=ViolationType.UNAUTHORIZED_APP,
                    severity="high",
                    message=f"Action targets unauthorized application: {app_name}",
                    action=action,
                    metadata={"app": app_name, "allowed_apps": self.config.allowed_apps},
                ))

            if app_name in self.config.blocked_apps:
                violations.append(SafetyViolation(
                    violation_type=ViolationType.UNAUTHORIZED_APP,
                    severity="critical",
                    message=f"Action targets blocked application: {app_name}",
                    action=action,
                    metadata={"app": app_name},
                ))

        return violations

    def _check_custom_rules(self, action: dict[str, Any]) -> list[SafetyViolation]:
        """Check custom safety rules."""
        violations = []

        for rule in self.config.custom_rules:
            rule_type = rule.get("type")
            pattern = rule.get("pattern")
            severity = rule.get("severity", "medium")
            message = rule.get("message", "Custom rule violation")

            if rule_type == "regex" and pattern:
                # Check action description or params against regex
                action_str = str(action)
                if re.search(pattern, action_str):
                    violations.append(SafetyViolation(
                        violation_type=ViolationType.CUSTOM_RULE,
                        severity=severity,
                        message=message,
                        action=action,
                        metadata={"rule": rule},
                    ))

        return violations

    def _evaluate_violations(self, violations: list[SafetyViolation]) -> bool:
        """Determine if action is allowed based on violations and safety level."""
        if not violations:
            return True

        # Check for critical violations (always blocked)
        critical_violations = [v for v in violations if v.severity == "critical"]
        if critical_violations:
            return False

        if self.config.level == SafetyLevel.PERMISSIVE:
            return True  # Log only

        if self.config.level == SafetyLevel.BALANCED:
            # Block high severity, allow medium/low with warning
            high_violations = [v for v in violations if v.severity == "high"]
            return len(high_violations) == 0

        if self.config.level == SafetyLevel.STRICT:
            # Block medium and above
            significant_violations = [v for v in violations if v.severity in ("high", "medium")]
            return len(significant_violations) == 0

        return False

    def _record_action(self, action: dict[str, Any], violations: list[SafetyViolation]) -> None:
        """Record action for rate limiting and audit."""
        self._action_history.append({
            "action": action,
            "timestamp": time.time(),
            "violations": [v.to_dict() for v in violations],
            "allowed": self._evaluate_violations(violations),
        })

        self._violation_history.extend(violations)

        # Keep violation history bounded
        if len(self._violation_history) > 1000:
            self._violation_history = self._violation_history[-500:]

    def get_violation_history(self, limit: int = 100) -> list[SafetyViolation]:
        """Get recent safety violations."""
        return self._violation_history[-limit:]

    def get_action_history(self, limit: int = 100) -> list[dict[str, Any]]:
        """Get recent action history."""
        return self._action_history[-limit:]

    def clear_history(self) -> None:
        """Clear action and violation history."""
        self._action_history.clear()
        self._violation_history.clear()

    def add_blocked_region(self, x: int, y: int, width: int, height: int) -> None:
        """Add a blocked screen region."""
        self.config.blocked_coordinates.append({
            "x": x, "y": y, "width": width, "height": height
        })

    def set_allowed_apps(self, apps: list[str]) -> None:
        """Set the list of allowed applications."""
        self.config.allowed_apps = apps

    def set_blocked_apps(self, apps: list[str]) -> None:
        """Set the list of blocked applications."""
        self.config.blocked_apps = apps

    def set_safety_level(self, level: SafetyLevel) -> None:
        """Change the safety enforcement level."""
        self.config.level = level