"""Tests for the Planner module."""

import os
import sys
import asyncio

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest  # noqa: E402

from brain import Planner, PlannerConfig  # noqa: E402
from brain.planner import ExecutionPlan, PlanStep, PlanStatus  # noqa: E402


class TestPlannerConfig:
    """Tests for PlannerConfig dataclass."""

    def test_default_config(self):
        config = PlannerConfig()
        assert config.provider == "anthropic"
        assert config.model == "claude-3-5-sonnet-20241022"
        assert config.max_steps == 20
        assert config.temperature == 0.1
        assert config.max_tokens == 2000

    def test_custom_config(self):
        config = PlannerConfig(
            provider="openai",
            model="gpt-4o",
            max_steps=10,
            temperature=0.5,
            max_tokens=1000,
        )
        assert config.provider == "openai"
        assert config.model == "gpt-4o"
        assert config.max_steps == 10
        assert config.temperature == 0.5
        assert config.max_tokens == 1000


class TestPlanner:
    """Tests for the Planner class."""

    def test_planner_initialization_anthropic(self):
        config = PlannerConfig(provider="anthropic")
        planner = Planner(config=config)
        assert planner.config.provider == "anthropic"
        assert planner._client is None

    def test_planner_initialization_openai(self):
        config = PlannerConfig(provider="openai", model="gpt-4o")
        planner = Planner(config=config)
        assert planner.config.provider == "openai"
        assert planner.config.model == "gpt-4o"

    def test_planner_default_initialization(self):
        planner = Planner()
        assert planner.config.provider == "anthropic"

    @pytest.mark.asyncio
    async def test_create_plan_no_api_key_returns_fallback(self):
        """When no API key is set, create_plan should return a fallback plan."""
        # Ensure no API keys are set
        old_anthropic = os.environ.pop("ANTHROPIC_API_KEY", None)
        old_openai = os.environ.pop("OPENAI_API_KEY", None)
        try:
            config = PlannerConfig(provider="anthropic")
            planner = Planner(config=config)
            plan = await planner.create_plan(goal="open calculator")
            assert isinstance(plan, ExecutionPlan)
            assert plan.status == PlanStatus.PENDING
            assert len(plan.steps) == 1
            assert "Planning failed" in plan.steps[0].description or "wait" in plan.steps[0].action_type
        finally:
            if old_anthropic:
                os.environ["ANTHROPIC_API_KEY"] = old_anthropic
            if old_openai:
                os.environ["OPENAI_API_KEY"] = old_openai

    @pytest.mark.asyncio
    async def test_fallback_plan_structure(self):
        planner = Planner()
        plan = planner._create_fallback_plan("test goal", "API key missing")
        assert plan.goal == "test goal"
        assert plan.status == PlanStatus.PENDING
        assert plan.metadata["fallback"] is True
        assert len(plan.steps) == 1
        assert plan.steps[0].action_type == "wait"

    def test_plan_step_creation(self):
        step = PlanStep(
            step_id=1,
            description="Click on button",
            action_type="click",
            params={"x": 100, "y": 200},
            expected_outcome="Button is clicked",
        )
        assert step.step_id == 1
        assert step.description == "Click on button"
        assert step.action_type == "click"
        assert step.params == {"x": 100, "y": 200}
        assert step.expected_outcome == "Button is clicked"
        assert step.status == PlanStatus.PENDING

    def test_execution_plan_get_current_step(self):
        plan = ExecutionPlan(
            plan_id="test-123",
            goal="test goal",
            steps=[
                PlanStep(step_id=1, description="Step 1", action_type="click", params={}),
                PlanStep(step_id=2, description="Step 2", action_type="type", params={}),
            ],
        )
        assert plan.get_current_step().step_id == 1
        plan.advance_step()
        assert plan.get_current_step().step_id == 2
        plan.advance_step()
        assert plan.get_current_step() is None

    def test_plan_status_enum(self):
        assert PlanStatus.PENDING.value == "pending"
        assert PlanStatus.IN_PROGRESS.value == "in_progress"
        assert PlanStatus.COMPLETED.value == "completed"
        assert PlanStatus.FAILED.value == "failed"
        assert PlanStatus.CANCELLED.value == "cancelled"

    @pytest.mark.asyncio
    async def test_refine_plan_no_failed_step(self):
        """refine_plan with no failed step should return the same plan."""
        planner = Planner()
        plan = ExecutionPlan(
            plan_id="test-123",
            goal="test goal",
            steps=[
                PlanStep(step_id=1, description="Step 1", action_type="click", params={}, status=PlanStatus.COMPLETED),
            ],
        )
        refined = await planner.refine_plan(
            plan=plan,
            screen_description="Screen unchanged",
        )
        assert refined.plan_id == "test-123"
        assert refined.goal == "test goal"
