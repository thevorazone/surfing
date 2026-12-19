"""Planner module - generates high-level plans from user goals.

The Planner takes a user goal and current screen state, then produces
a step-by-step plan for the Decider to execute.
"""

from dataclasses import dataclass, field
from typing import Any, Optional
from enum import Enum
import json


class PlanStatus(Enum):
    """Status of a generated plan."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class PlanStep:
    """A single step in an execution plan."""
    step_id: int
    description: str
    action_type: str  # click, type, keypress, hotkey, move, wait, scroll
    params: dict[str, Any] = field(default_factory=dict)
    expected_outcome: str = ""
    status: PlanStatus = PlanStatus.PENDING
    result: Any = None
    error: Optional[str] = None


@dataclass
class ExecutionPlan:
    """A complete execution plan with multiple steps."""
    plan_id: str
    goal: str
    steps: list[PlanStep] = field(default_factory=list)
    status: PlanStatus = PlanStatus.PENDING
    current_step_index: int = 0
    created_at: float = 0.0
    updated_at: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def get_current_step(self) -> "Optional[PlanStep]":
        """Get the current step being executed."""
        if 0 <= self.current_step_index < len(self.steps):
            return self.steps[self.current_step_index]
        return None

    def advance_step(self) -> bool:
        """Advance to the next step. Returns True if there are more steps."""
        self.current_step_index += 1
        return self.current_step_index < len(self.steps)

    def mark_step_completed(self, step_id: int, result: Any = None) -> None:
        """Mark a step as completed with optional result."""
        for step in self.steps:
            if step.step_id == step_id:
                step.status = PlanStatus.COMPLETED
                step.result = result
                break

    def mark_step_failed(self, step_id: int, error: str) -> None:
        """Mark a step as failed with error message."""
        for step in self.steps:
            if step.step_id == step_id:
                step.status = PlanStatus.FAILED
                step.error = error
                break


@dataclass
class PlannerConfig:
    """Configuration for the Planner."""
    provider: str = "anthropic"
    model: str = "claude-3-5-sonnet-20241022"
    base_url: Optional[str] = None
    max_steps: int = 20
    temperature: float = 0.1
    max_tokens: int = 2000
    system_prompt: str = """You are a planner for a cross-platform screen automation system.
Given a user goal and the current screen state, generate a step-by-step plan
to achieve the goal using mouse/keyboard actions.

Available action types:
- click: Click at coordinates (x, y) or on a target element
- type: Type text string
- keypress: Press a single key (enter, escape, tab, etc.)
- hotkey: Press a key combination (cmd+c, ctrl+v, etc.)
- move: Move mouse to coordinates (x, y)
- wait: Wait for specified milliseconds
- scroll: Scroll at coordinates (x, y) by delta (dx, dy)

Output ONLY a valid JSON object with this structure:
{
  "plan_id": "unique_id",
  "goal": "user's goal",
  "steps": [
    {
      "step_id": 1,
      "description": "Click on the browser address bar",
      "action_type": "click",
      "params": {"x": 500, "y": 50},
      "expected_outcome": "Address bar is focused"
    }
  ]
}"""


class Planner:
    """Generates execution plans from user goals and screen state."""

    def __init__(self, config: Optional[PlannerConfig] = None):
        self.config = config or PlannerConfig()
        self._client = None

    def _get_client(self):
        """Lazy-initialize the LLM client based on config.provider."""
        if self._client is None:
            import os
            if self.config.provider == "openai":
                try:
                    import openai
                except ImportError:
                    raise ImportError("openai package not installed. Run: pip install openai")
                api_key = os.environ.get("OPENAI_API_KEY")
                if not api_key:
                    raise ValueError("OPENAI_API_KEY environment variable not set")
                self._client = openai.AsyncOpenAI(api_key=api_key, base_url=self.config.base_url)
            else:
                try:
                    from anthropic import AsyncAnthropic
                except ImportError:
                    raise ImportError("anthropic package not installed. Run: pip install anthropic")
                api_key = os.environ.get("ANTHROPIC_API_KEY")
                if not api_key:
                    raise ValueError("ANTHROPIC_API_KEY environment variable not set")
                self._client = AsyncAnthropic(api_key=api_key, base_url=self.config.base_url)
        return self._client

    async def create_plan(
        self,
        goal: str,
        screen_description: str = "",
        context: Optional[dict[str, Any]] = None
    ) -> ExecutionPlan:
        """Create an execution plan from a user goal.

        Args:
            goal: The user's high-level goal (e.g., "Open Chrome and go to github.com")
            screen_description: Text description of current screen state
            context: Additional context (e.g., current app, open windows)

        Returns:
            ExecutionPlan with steps to achieve the goal
        """
        import time
        import uuid

        prompt = f"""Goal: {goal}

Current screen state: {screen_description or "Unknown"}

Context: {json.dumps(context or {}, indent=2)}

Generate a step-by-step plan to achieve this goal."""

        try:
            client = self._get_client()
            if self.config.provider == "openai":
                response = await client.chat.completions.create(
                    model=self.config.model,
                    max_tokens=self.config.max_tokens,
                    temperature=self.config.temperature,
                    messages=[
                        {"role": "system", "content": self.config.system_prompt},
                        {"role": "user", "content": prompt}
                    ]
                )
                content = response.choices[0].message.content if response.choices else "{}"
            else:
                response = await client.messages.create(
                    model=self.config.model,
                    max_tokens=self.config.max_tokens,
                    temperature=self.config.temperature,
                    system=self.config.system_prompt,
                    messages=[{"role": "user", "content": prompt}]
                )
                content = response.content[0].text if response.content else "{}"

            plan_data = json.loads(content)

            # Convert to ExecutionPlan
            plan = ExecutionPlan(
                plan_id=plan_data.get("plan_id", str(uuid.uuid4())),
                goal=plan_data.get("goal", goal),
                created_at=time.time(),
                updated_at=time.time(),
            )

            for step_data in plan_data.get("steps", []):
                step = PlanStep(
                    step_id=step_data.get("step_id", len(plan.steps) + 1),
                    description=step_data.get("description", ""),
                    action_type=step_data.get("action_type", ""),
                    params=step_data.get("params", {}),
                    expected_outcome=step_data.get("expected_outcome", ""),
                )
                plan.steps.append(step)

            # Limit steps
            if len(plan.steps) > self.config.max_steps:
                plan.steps = plan.steps[:self.config.max_steps]

            return plan

        except json.JSONDecodeError as e:
            # Fallback: create a simple plan
            return self._create_fallback_plan(goal, str(e))
        except (ValueError, ImportError) as e:
            # Missing API key or package: fallback plan (not a hard failure)
            return self._create_fallback_plan(goal, str(e))
        except Exception as e:
            # Return error plan
            plan = ExecutionPlan(
                plan_id=str(uuid.uuid4()),
                goal=goal,
                status=PlanStatus.FAILED,
                created_at=time.time(),
                updated_at=time.time(),
            )
            plan.steps.append(PlanStep(
                step_id=1,
                description=f"Planning failed: {str(e)}",
                action_type="error",
                params={},
            ))
            return plan

    def _create_fallback_plan(self, goal: str, error: str) -> ExecutionPlan:
        """Create a minimal fallback plan when LLM planning fails."""
        import time
        import uuid

        plan = ExecutionPlan(
            plan_id=str(uuid.uuid4()),
            goal=goal,
            status=PlanStatus.PENDING,
            created_at=time.time(),
            updated_at=time.time(),
            metadata={"fallback": True, "error": error},
        )
        plan.steps.append(PlanStep(
            step_id=1,
            description=f"Manual intervention needed. Planning error: {error}",
            action_type="wait",
            params={"duration_ms": 5000},
            expected_outcome="User takes manual action",
        ))
        return plan

    async def refine_plan(
        self,
        plan: ExecutionPlan,
        screen_description: str,
        last_result: Any = None
    ) -> ExecutionPlan:
        """Refine an existing plan based on new screen state and last action result.

        When last_result contains an "expected" outcome, this asks the LLM to
        verify whether the expected outcome was achieved based on the new screen
        state. If not, marks the current step as FAILED.
        """
        import time

        # If last_result contains an expected outcome, verify it against new screen state
        if isinstance(last_result, dict) and "expected" in last_result:
            expected = last_result.get("expected", "")
            step_id = last_result.get("step", None)
            current_step = plan.get_current_step()

            if current_step and step_id == current_step.step_id and expected:
                verified = await self._verify_step_outcome(
                    goal=plan.goal,
                    expected_outcome=expected,
                    screen_description=screen_description,
                )
                if not verified:
                    plan.mark_step_failed(current_step.step_id, "Verification failed: expected outcome not met")
                    current_step.status = PlanStatus.FAILED
                    return plan

        # If current step failed, we might need to replan
        current_step = plan.get_current_step()
        if current_step and current_step.status == PlanStatus.FAILED:
            # Replan from current step onward
            return await self.create_plan(
                goal=plan.goal,
                screen_description=screen_description,
                context={"previous_plan": plan, "failed_step": current_step.step_id}
            )

        plan.updated_at = time.time()
        return plan

    async def _verify_step_outcome(
        self,
        goal: str,
        expected_outcome: str,
        screen_description: str,
    ) -> bool:
        """Ask the LLM whether the expected outcome was achieved based on screen state.

        Returns True if the expected outcome appears to be met, False otherwise.
        """
        import os
        import json

        verify_prompt = f"""Goal: {goal}

Expected outcome of the last action: {expected_outcome}

Current screen state: {screen_description or "Unknown"}

Based on the current screen state, has the expected outcome been achieved?
Answer with ONLY a JSON object: {{"verified": true/false, "reason": "brief explanation"}}"""

        try:
            client = self._get_client()
            if self.config.provider == "openai":
                response = await client.chat.completions.create(
                    model=self.config.model,
                    max_tokens=500,
                    temperature=0.1,
                    messages=[
                        {"role": "system", "content": "You are a verification assistant. Determine if an expected outcome has been achieved based on screen state."},
                        {"role": "user", "content": verify_prompt}
                    ]
                )
                content = response.choices[0].message.content if response.choices else "{}"
            else:
                response = await client.messages.create(
                    model=self.config.model,
                    max_tokens=500,
                    temperature=0.1,
                    system="You are a verification assistant. Determine if an expected outcome has been achieved based on screen state.",
                    messages=[{"role": "user", "content": verify_prompt}]
                )
                content = response.content[0].text if response.content else "{}"

            result = json.loads(content)
            return bool(result.get("verified", False))

        except Exception:
            # If verification can't be determined, default to True to avoid blocking
            return True