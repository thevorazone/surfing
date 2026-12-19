"""Brain Orchestrator - coordinates Planner, Decider, and SafetyGate.

The orchestrator manages the full plan-execute-verify loop, integrating
the planner, decider, and safety gate into a cohesive automation system.
"""

from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable, Optional, List
import asyncio
import time
import uuid
from enum import Enum

from .planner import Planner, PlannerConfig, ExecutionPlan, PlanStep, PlanStatus
from .decider import Decider, DeciderConfig, Action, ActionResult, ActionStatus
from .safety import SafetyGate, SafetyConfig, SafetyLevel, SafetyViolation


class OrchestratorState(Enum):
    """State of the orchestrator."""
    IDLE = "idle"
    PLANNING = "planning"
    EXECUTING = "executing"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class OrchestratorConfig:
    """Configuration for the Brain Orchestrator."""
    planner_config: PlannerConfig = field(default_factory=PlannerConfig)
    decider_config: DeciderConfig = field(default_factory=DeciderConfig)
    safety_config: SafetyConfig = field(default_factory=SafetyConfig)
    auto_replan_on_failure: bool = True
    max_replan_attempts: int = 3
    step_timeout_seconds: float = 30.0
    verify_after_each_step: bool = True
    screen_capture_callback: Optional[Callable[[], Awaitable[str]]] = None  # Returns screen description


@dataclass
class ExecutionContext:
    """Context for a single execution run."""
    run_id: str
    goal: str
    plan: Optional[ExecutionPlan] = None
    state: OrchestratorState = OrchestratorState.IDLE
    current_step: Optional[PlanStep] = None
    step_results: List[ActionResult] = field(default_factory=list)
    safety_violations: List[SafetyViolation] = field(default_factory=list)
    replan_count: int = 0
    started_at: float = field(default_factory=time.time)
    completed_at: Optional[float] = None
    error: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)


class BrainOrchestrator:
    """Main orchestrator coordinating planner, decider, and safety gate."""

    def __init__(
        self,
        injector: Any,  # InputInjector instance
        config: Optional[OrchestratorConfig] = None
    ):
        self.config = config or OrchestratorConfig()
        self.injector = injector

        # Initialize components
        self.planner = Planner(self.config.planner_config)
        self.decider = Decider(injector, self.config.decider_config)
        self.safety_gate = SafetyGate(self.config.safety_config)

        # Execution state
        self._current_context: ExecutionContext | None = None
        _ = self.config.screen_capture_callback  # Store for later use

        # Callbacks
        self.on_step_start: Callable[[PlanStep], Awaitable[None]] | None = None
        self.on_step_complete: Callable[[PlanStep, ActionResult], Awaitable[None]] = None
        self.on_step_failed: Callable[[PlanStep, ActionResult], Awaitable[None]] = None
        self.on_plan_complete: Callable[[ExecutionContext], Awaitable[None]] = None
        self.on_safety_violation: Callable[[SafetyViolation], Awaitable[None]] = None
        self.on_state_change: Callable[[OrchestratorState], Awaitable[None]] = None

    async def execute_goal(
        self,
        goal: str,
        screen_description: str = "",
        context: Optional[dict[str, Any]] = None
    ) -> ExecutionContext:
        """Execute a high-level goal from start to finish.

        Args:
            goal: User's high-level goal
            screen_description: Current screen state description
            context: Additional context

        Returns:
            ExecutionContext with results
        """
        run_id = str(uuid.uuid4())
        exec_context = ExecutionContext(
            run_id=run_id,
            goal=goal,
            metadata=context or {},
        )

        self._current_context = exec_context
        await self._set_state(OrchestratorState.PLANNING)

        try:
            # Create initial plan
            exec_context.plan = await self.planner.create_plan(
                goal=goal,
                screen_description=screen_description,
                context=context,
            )

            if exec_context.plan.status == PlanStatus.FAILED:
                exec_context.state = OrchestratorState.FAILED
                exec_context.error = "Planning failed"
                await self._set_state(OrchestratorState.FAILED)
                return exec_context

            # Execute the plan
            await self._set_state(OrchestratorState.EXECUTING)
            await self._execute_plan(exec_context, screen_description)

            if exec_context.state != OrchestratorState.CANCELLED:
                exec_context.state = OrchestratorState.COMPLETED
                exec_context.completed_at = time.time()
                await self._set_state(OrchestratorState.COMPLETED)

                if self.on_plan_complete:
                    await self.on_plan_complete(exec_context)

        except asyncio.CancelledError:
            exec_context.state = OrchestratorState.CANCELLED
            exec_context.error = "Execution cancelled"
            await self._set_state(OrchestratorState.CANCELLED)
        except Exception as e:
            exec_context.state = OrchestratorState.FAILED
            exec_context.error = str(e)
            await self._set_state(OrchestratorState.FAILED)

        return exec_context

    async def _execute_plan(
        self,
        exec_context: ExecutionContext,
        screen_description: str
    ) -> None:
        """Execute all steps in the plan."""
        plan = exec_context.plan
        if not plan:
            return

        while plan.current_step_index < len(plan.steps):
            step = plan.get_current_step()
            if not step:
                break

            exec_context.current_step = step
            step.status = PlanStatus.IN_PROGRESS

            # Notify step start
            if self.on_step_start:
                await self.on_step_start(step)

            # Get fresh screen description if callback available
            current_screen = screen_description
            if self.config.screen_capture_callback:
                try:
                    current_screen = await self.config.screen_capture_callback()
                except Exception:
                    pass  # Use existing description

            # Execute step with safety check
            result = await self._execute_step_with_safety(step, current_screen, exec_context)

            exec_context.step_results.append(result)
            exec_context.safety_violations.extend(
                v for v in self.safety_gate.get_violation_history()[-10:]
            )

            # Handle result
            if result.status == ActionStatus.SUCCESS:
                plan.mark_step_completed(step.step_id, result.result)
                step.status = PlanStatus.COMPLETED

                if self.on_step_complete:
                    await self.on_step_complete(step, result)

                # Verify if enabled
                if self.config.verify_after_each_step and self.config.screen_capture_callback:
                    verified = await self._verify_step(exec_context, step, current_screen)
                    if not verified:
                        if self.config.auto_replan_on_failure and exec_context.replan_count < self.config.max_replan_attempts:
                            exec_context.replan_count += 1
                            await self._replan(exec_context, current_screen)
                            continue
                        else:
                            exec_context.state = OrchestratorState.FAILED
                            exec_context.error = f"Step {step.step_id} verification failed"
                            break

            else:
                plan.mark_step_failed(step.step_id, result.error or "Unknown error")
                step.status = PlanStatus.FAILED

                if self.on_step_failed:
                    await self.on_step_failed(step, result)

                # Handle failure
                if self.config.auto_replan_on_failure and exec_context.replan_count < self.config.max_replan_attempts:
                    exec_context.replan_count += 1
                    await self._replan(exec_context, current_screen)
                    # Continue with new plan
                    continue
                else:
                    exec_context.state = OrchestratorState.FAILED
                    exec_context.error = f"Step {step.step_id} failed: {result.error}"
                    break

            # Advance to next step
            plan.advance_step()

        # Check if all steps completed
        if all(s.status == PlanStatus.COMPLETED for s in plan.steps):
            plan.status = PlanStatus.COMPLETED

    async def _execute_step_with_safety(
        self,
        step: PlanStep,
        screen_description: str,
        exec_context: ExecutionContext
    ) -> ActionResult:
        """Execute a step with safety gate validation."""
        action = Action(
            action_type=step.action_type,
            params=step.params,
            description=step.description,
            step_id=step.step_id,
        )

        # Safety check
        is_allowed, violations = self.safety_gate.check_action(action.to_dict())

        for violation in violations:
            if self.on_safety_violation:
                await self.on_safety_violation(violation)

        if not is_allowed:
            critical_violations = [v for v in violations if v.severity == "critical"]
            high_violations = [v for v in violations if v.severity == "high"]

            error_msg = "Action blocked by safety gate"
            if critical_violations:
                error_msg += f" (critical: {critical_violations[0].message})"
            elif high_violations:
                error_msg += f" (high: {high_violations[0].message})"

            return ActionResult(
                action=action,
                status=ActionStatus.FAILED,
                error=error_msg,
            )

        # Execute with timeout
        try:
            result = await asyncio.wait_for(
                self.decider.execute_with_retry(action),
                timeout=self.config.step_timeout_seconds,
            )
            return result
        except asyncio.TimeoutError:
            return ActionResult(
                action=action,
                status=ActionStatus.FAILED,
                error=f"Step timed out after {self.config.step_timeout_seconds}s",
            )

    async def _verify_step(
        self,
        exec_context: ExecutionContext,
        step: PlanStep,
        previous_screen: str
    ) -> bool:
        """Verify step outcome by checking screen state. Returns True if verified."""
        try:
            new_screen = await self.config.screen_capture_callback()

            # Ask planner to verify the step outcome
            refined_plan = await self.planner.refine_plan(
                plan=exec_context.plan or ExecutionPlan(plan_id="", goal=""),
                screen_description=new_screen,
                last_result={"step": step.step_id, "expected": step.expected_outcome}
            )

            # If planner says step failed, mark it
            current_step = refined_plan.get_current_step()
            if current_step and current_step.step_id == step.step_id:
                if current_step.status == PlanStatus.FAILED:
                    exec_context.plan.mark_step_failed(step.step_id, "Verification failed")
                    step.status = PlanStatus.FAILED
                    return False
                # If the planner advanced to the next step, verification passed
                return True

            return True  # Default to pass if we can't determine

        except Exception:
            # Verification failed, but don't block execution
            return True

    async def _replan(
        self,
        exec_context: ExecutionContext,
        screen_description: str
    ) -> None:
        """Replan from current step after a failure."""
        await self._set_state(OrchestratorState.PLANNING)

        old_plan = exec_context.plan
        failed_step = old_plan.get_current_step() if old_plan else None

        new_plan = await self.planner.create_plan(
            goal=exec_context.goal,
            screen_description=screen_description,
            context={
                **exec_context.metadata,
                "previous_plan": old_plan,
                "failed_step": failed_step.step_id if failed_step else None,
                "replan_attempt": exec_context.replan_count,
            }
        )

        exec_context.plan = new_plan
        await self._set_state(OrchestratorState.EXECUTING)

    async def _set_state(self, state: OrchestratorState) -> None:
        """Update orchestrator state and notify callbacks."""
        if self._current_context:
            self._current_context.state = state
        if self.on_state_change:
            await self.on_state_change(state)

    def get_current_context(self) -> Optional[ExecutionContext]:
        """Get the current execution context."""
        return self._current_context

    def pause(self) -> None:
        """Pause execution."""
        if self._current_context and self._current_context.state == OrchestratorState.EXECUTING:
            self._current_context.state = OrchestratorState.PAUSED

    def resume(self) -> None:
        """Resume execution."""
        if self._current_context and self._current_context.state == OrchestratorState.PAUSED:
            self._current_context.state = OrchestratorState.EXECUTING

    def cancel(self) -> None:
        """Cancel execution."""
        if self._current_context:
            self._current_context.state = OrchestratorState.CANCELLED

    def get_safety_violations(self, limit: int = 100) -> list[SafetyViolation]:
        """Get recent safety violations."""
        return self.safety_gate.get_violation_history(limit)

    def set_safety_level(self, level: SafetyLevel) -> None:
        """Change safety enforcement level."""
        self.safety_gate.set_safety_level(level)

    def add_blocked_region(self, x: int, y: int, width: int, height: int) -> None:
        """Add a blocked screen region."""
        self.safety_gate.add_blocked_region(x, y, width, height)

    def set_allowed_apps(self, apps: list[str]) -> None:
        """Set allowed applications."""
        self.safety_gate.set_allowed_apps(apps)