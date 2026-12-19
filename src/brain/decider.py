"""Decider module - executes individual plan steps using input injection.

The Decider takes a single plan step and executes it using the input
injection layer, returning the result for the planner to evaluate.
"""

from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum
import time
import asyncio


class ActionStatus(Enum):
    """Status of an executed action."""
    SUCCESS = "success"
    FAILED = "failed"
    PARTIAL = "partial"
    SKIPPED = "skipped"


@dataclass
class Action:
    """Represents an executable action with parameters."""
    action_type: str  # click, type, keypress, hotkey, move, wait, scroll
    params: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    step_id: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_type": self.action_type,
            "params": self.params,
            "description": self.description,
            "step_id": self.step_id,
        }


@dataclass
class ActionResult:
    """Result of executing an action."""
    action: Action
    status: ActionStatus
    result: Any = None
    error: Optional[str] = None
    duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "action": self.action.to_dict(),
            "status": self.status.value,
            "result": self.result,
            "error": self.error,
            "duration_ms": self.duration_ms,
            "timestamp": self.timestamp,
        }


@dataclass
class DeciderConfig:
    """Configuration for the Decider."""
    default_click_duration: float = 0.1
    default_move_duration: float = 0.2
    default_type_interval: float = 0.05
    max_retries: int = 3
    retry_delay_ms: float = 500
    verify_actions: bool = True
    coordinate_tolerance: int = 5  # pixels


class Decider:
    """Executes individual actions using the input injection layer."""

    def __init__(
        self,
        injector: Any,  # InputInjector instance
        config: Optional[DeciderConfig] = None
    ):
        self.injector = injector
        self.config = config or DeciderConfig()

    async def execute(self, action: Action) -> ActionResult:
        """Execute a single action and return the result."""
        start_time = time.time()

        try:
            if action.action_type == "click":
                result = await self._execute_click(action.params)
            elif action.action_type == "type":
                result = await self._execute_type(action.params)
            elif action.action_type == "keypress":
                result = await self._execute_keypress(action.params)
            elif action.action_type == "hotkey":
                result = await self._execute_hotkey(action.params)
            elif action.action_type == "move":
                result = await self._execute_move(action.params)
            elif action.action_type == "wait":
                result = await self._execute_wait(action.params)
            elif action.action_type == "scroll":
                result = await self._execute_scroll(action.params)
            else:
                return ActionResult(
                    action=action,
                    status=ActionStatus.FAILED,
                    error=f"Unknown action type: {action.action_type}",
                    duration_ms=(time.time() - start_time) * 1000,
                )

            duration_ms = (time.time() - start_time) * 1000

            if isinstance(result, dict) and result.get("success"):
                return ActionResult(
                    action=action,
                    status=ActionStatus.SUCCESS,
                    result=result,
                    duration_ms=duration_ms,
                )
            else:
                return ActionResult(
                    action=action,
                    status=ActionStatus.FAILED,
                    error=str(result),
                    duration_ms=duration_ms,
                )

        except Exception as e:
            return ActionResult(
                action=action,
                status=ActionStatus.FAILED,
                error=str(e),
                duration_ms=(time.time() - start_time) * 1000,
            )

    async def execute_with_retry(self, action: Action) -> ActionResult:
        """Execute an action with retry logic."""
        last_result = None

        for attempt in range(self.config.max_retries):
            result = await self.execute(action)
            last_result = result

            if result.status == ActionStatus.SUCCESS:
                return result

            if attempt < self.config.max_retries - 1:
                await asyncio.sleep(self.config.retry_delay_ms / 1000)

        # All retries failed
        return last_result or ActionResult(
            action=action,
            status=ActionStatus.FAILED,
            error="Max retries exceeded",
            duration_ms=0,
        )

    async def _execute_click(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a click action."""
        x = params.get("x")
        y = params.get("y")
        button = params.get("button", "left")
        clicks = params.get("clicks", 1)
        duration = params.get("duration", self.config.default_click_duration)

        if x is not None and y is not None:
            await self.injector.move_mouse(x, y, duration)

        return await self.injector.click(button=button, clicks=clicks)

    async def _execute_type(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a type text action."""
        text = params.get("text", "")
        interval = params.get("interval", self.config.default_type_interval)

        if not text:
            return {"success": False, "message": "No text provided"}

        return await self.injector.type_text(text, interval=interval)

    async def _execute_keypress(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a key press action."""
        key = params.get("key", "")

        if not key:
            return {"success": False, "message": "No key provided"}

        return await self.injector.key_press(key)

    async def _execute_hotkey(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a hotkey (key combination) action."""
        keys = params.get("keys", [])

        if not keys:
            return {"success": False, "message": "No keys provided"}

        return await self.injector.hotkey(*keys)

    async def _execute_move(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a mouse move action."""
        x = params.get("x")
        y = params.get("y")
        duration = params.get("duration", self.config.default_move_duration)

        if x is None or y is None:
            return {"success": False, "message": "Coordinates required"}

        result = await self.injector.move_mouse(x, y, duration)
        return {"success": bool(result), "message": f"Moved to ({x}, {y})"}

    async def _execute_wait(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a wait action."""
        duration_ms = params.get("duration_ms", 1000)
        await asyncio.sleep(duration_ms / 1000)
        return {"success": True, "message": f"Waited {duration_ms}ms"}

    async def _execute_scroll(self, params: dict[str, Any]) -> dict[str, Any]:
        """Execute a scroll action."""
        x = params.get("x")
        y = params.get("y")
        dx = params.get("dx", 0)
        dy = params.get("dy", -3)  # Negative = scroll down

        if x is not None and y is not None:
            await self.injector.move_mouse(x, y, 0.1)

        # PyAutoGUI scroll uses clicks (positive = up)
        clicks = int(-dy / 3)  # Approximate
        if hasattr(self.injector, 'scroll'):
            result = await self.injector.scroll(clicks, x=x, y=y)
        else:
            # Fallback using key presses
            for _ in range(abs(clicks)):
                if dy < 0:
                    await self.injector.key_press("down")
                else:
                    await self.injector.key_press("up")
            result = {"success": True, "message": f"Scrolled {clicks} clicks"}

        return result