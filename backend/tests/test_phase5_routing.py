import pytest

from backend.app.llm.factory import LLMFactory
from backend.app.config import settings
from backend.app.llm.providers.fallback import FallbackProvider
from backend.app.llm.providers.ollama import OllamaProvider
from backend.app.llm.routing import (
    AgentRequest,
    AgentResult,
    ModelRouter,
    RoutingDecision,
    TaskClassifier,
    TaskComplexity,
    TaskType,
    classify_request,
    route_request,
    select_best_model,
)


def test_task_classifier_generation_and_fix_complexity():
    classifier = TaskClassifier()
    task_type, complexity = classifier.classify(
        AgentRequest("Write a Python function to add two numbers")
    )
    assert task_type is TaskType.GENERATION
    assert complexity is TaskComplexity.LOW

    task_type, complexity = classifier.classify(
        AgentRequest("Fix the broken parser and debug the failing test")
    )
    assert task_type is TaskType.FIX
    assert complexity is TaskComplexity.MEDIUM


@pytest.mark.parametrize(
    ("prompt", "language", "expected_model"),
    [
        ("Write a python script to parse JSON", "python", "qwen2.5-coder:7b"),
        ("Train a random forest regression model using pandas", "python", "qwen2.5-coder:7b"),
        ("Create a responsive React component", "javascript", "qwen2.5-coder:7b"),
        ("Hello world", None, "qwen2.5-coder:7b"),
        ("complete this function", None, "qwen2.5-coder:1.5b"),
    ],
)
def test_model_policy_uses_the_configured_code_model(prompt, language, expected_model):
    decision = route_request(AgentRequest(prompt=prompt, language=language))
    assert decision.provider == "ollama"
    assert decision.model == expected_model


def test_model_policy_is_deterministic():
    request = AgentRequest("Create a Python parser", language="python")
    router = ModelRouter()
    assert router.route(request) == router.route(request)


def test_openai_routing_uses_configured_openai_model(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_MODEL", "configured-model")
    decision = ModelRouter().route(
        AgentRequest("Write Python code", provider_override="openai")
    )
    assert decision.provider == "openai"
    assert decision.model == "configured-model"


def test_openai_routing_preserves_explicit_model_override():
    decision = ModelRouter().route(
        AgentRequest(
            "Write Python code",
            model_override="custom-openai-model",
            provider_override="openai",
        )
    )
    assert decision.model == "custom-openai-model"


def test_routing_decision_is_structured_and_complete():
    decision = route_request(AgentRequest("Fix this Python bug", language="python"))
    assert isinstance(decision, RoutingDecision)
    assert decision.task_type is TaskType.FIX
    assert decision.complexity is TaskComplexity.MEDIUM
    assert decision.provider == "ollama"
    assert decision.model == "qwen2.5-coder:7b"
    assert decision.reason


def test_invalid_provider_is_rejected():
    with pytest.raises(ValueError, match="Unsupported provider"):
        ModelRouter().route(
            AgentRequest("generate code", provider_override="not-a-provider")
        )


def test_invalid_request_is_rejected():
    with pytest.raises(ValueError, match="prompt"):
        AgentRequest("")


def test_factory_uses_structured_decision():
    decision = route_request(AgentRequest("Write Python code", language="python"))
    provider, model = LLMFactory.create(decision)
    assert isinstance(provider, OllamaProvider)
    assert model == "qwen2.5-coder:7b"


def test_factory_fallback_provider_remains_available():
    provider = LLMFactory.create_provider("fallback")
    assert isinstance(provider, FallbackProvider)
    assert provider.is_ready() is False


def test_legacy_model_selection_facade_delegates_to_router():
    result = select_best_model("Write a python function", "python")
    assert result == {
        "model": "qwen2.5-coder:7b",
        "reason": "Python detected",
    }


def test_classifier_convenience_entry_point():
    task_type, complexity = classify_request("audit the architecture")
    assert task_type is TaskType.AUDIT
    assert complexity is TaskComplexity.HIGH

    task_type, complexity = classify_request("complete this function")
    assert task_type is TaskType.COMPLETION
    assert complexity is TaskComplexity.LOW


def test_agent_result_is_structured():
    decision = route_request(AgentRequest("Hello"))
    result = AgentResult(response="mock response", decision=decision)
    assert result.response == "mock response"
    assert result.decision is decision
