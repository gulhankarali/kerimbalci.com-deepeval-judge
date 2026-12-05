"""Offline tests for Langfuse tracing (kerimbalci_com.tracing).

A real Langfuse client is used, but spans go to an in-memory exporter and
create_score is replaced, so nothing is sent over the network.
"""

import json
import uuid

import anthropic
import httpx2
import pytest
from langfuse import Langfuse
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from kerimbalci_com.config import get_settings
from kerimbalci_com.evals.eval_suite import EvalSuite
from kerimbalci_com.evals.suite_runner import run_suite
from kerimbalci_com.tracing import (
    LangfuseTracer,
    NullTracer,
    _instrument_anthropic,
    create_langfuse_client,
    metric_name,
)
from deepeval.metrics import BaseMetric

CASES = (
    {"id": "a", "input": "q1", "expected_output": "Ankara", "tags": ["x"]},
    {"id": "b", "input": "q2", "expected_output": "Izmir", "tags": ["x", "y"]},
)
ANSWERS = {"q1": "Answer: Ankara", "q2": "Answer: Adana"}


class FakeMetric(BaseMetric):
    """Scores 1.0 if the answer contains the expected answer, otherwise 0.0."""

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case, *args, **kwargs):
        self.score = 1.0 if test_case.expected_output in test_case.actual_output else 0.0
        self.success = self.score >= self.threshold
        self.reason = "ok" if self.success else "wrong"
        return self.score

    async def a_measure(self, test_case, *args, **kwargs):
        return self.measure(test_case)

    def is_successful(self):
        return bool(self.success)


class FakeChatbot:
    def __init__(self, answers: dict[str, str]):
        self.answers = answers

    def ask(self, message: str) -> str:
        answer = self.answers[message]
        if answer == "CRASH":
            raise RuntimeError("connection lost")
        return answer


@pytest.fixture
def langfuse_capture():
    """Langfuse client with an in-memory exporter; returns (client, exporter, scores)."""
    exporter = InMemorySpanExporter()
    # A unique public key per test: Langfuse keeps one client per key.
    client = Langfuse(
        public_key=f"pk-lf-test-{uuid.uuid4().hex}",
        secret_key="sk-lf-test",
        base_url="http://127.0.0.1:9",
        span_exporter=exporter,
        environment="test",
    )
    scores: list[dict] = []
    client.create_score = lambda **kwargs: scores.append(kwargs)
    yield client, exporter, scores
    exporter.clear()


def _suite(cases=CASES) -> EvalSuite:
    return EvalSuite(
        name="demo",
        description="test",
        cases=tuple(cases),
        metrics_for=lambda case: [FakeMetric()],
    )


def _by_trace(spans) -> dict[str, list]:
    traces: dict[str, list] = {}
    for span in spans:
        traces.setdefault(span.attributes["langfuse.trace.name"], []).append(span)
    return traces


def test_metric_name_strips_tag_suffix():
    class Named:
        name = "Factuality L3 Advanced (direct_fact) [GEval]"

    assert metric_name(Named()) == "Factuality L3 Advanced"
    assert metric_name(FakeMetric()) == "FakeMetric"


def test_null_tracer_is_a_no_op():
    tracer = NullTracer()
    with tracer.case("demo", "x", [], "q") as trace:
        with trace.chatbot("q") as step:
            step.update(output="a")
        with trace.judge(FakeMetric(), None):
            pass
        trace.finish(None)
    tracer.flush()


def test_client_is_none_when_disabled(monkeypatch):
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    assert create_langfuse_client(get_settings()) is None


def test_client_requires_keys_when_enabled(monkeypatch):
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "")
    with pytest.raises(ValueError, match="LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY"):
        create_langfuse_client(get_settings())


def test_run_suite_records_one_trace_per_case(langfuse_capture):
    client, exporter, scores = langfuse_capture
    tracer = LangfuseTracer(client, session_id="demo-run-1", tags=["judges:yaml"],
                            metadata={"judge_model": "fake"})

    result = run_suite(_suite(), lambda: FakeChatbot(ANSWERS), concurrency=2, tracer=tracer)
    tracer.flush()

    traces = _by_trace(exporter.get_finished_spans())
    assert set(traces) == {f"demo/{c['id']}" for c in CASES}
    for case in CASES:
        spans = {s.name: s for s in traces[f"demo/{case['id']}"]}
        assert set(spans) == {"eval-case", "chatbot", "FakeMetric"}
        root = spans["eval-case"]
        assert root.attributes["langfuse.observation.type"] == "chain"
        assert root.attributes["session.id"] == "demo-run-1"
        assert {"demo", "judges:yaml", *case["tags"]} <= set(root.attributes["langfuse.trace.tags"])
        assert root.attributes["langfuse.trace.metadata.case_id"] == json.dumps(case["id"])
        assert spans["chatbot"].attributes["langfuse.observation.type"] == "tool"
        assert spans["FakeMetric"].attributes["langfuse.observation.type"] == "evaluator"
        for child in ("chatbot", "FakeMetric"):
            assert spans[child].parent.span_id == root.context.span_id

    # Each case: one metric score + one "passed" score, on its own trace.
    assert len(scores) == 2 * len(CASES)
    passed_scores = [s for s in scores if s["name"] == "passed"]
    assert sum(s["value"] for s in passed_scores) == result.passed
    assert {s["data_type"] for s in passed_scores} == {"BOOLEAN"}


def test_errored_case_is_marked_in_trace(langfuse_capture):
    client, exporter, scores = langfuse_capture
    tracer = LangfuseTracer(client, session_id="demo-run-2")
    case = {"id": "boom", "input": "q-crash", "expected_output": "x", "tags": []}

    result = run_suite(_suite([case]), lambda: FakeChatbot({"q-crash": "CRASH"}), tracer=tracer)
    tracer.flush()

    assert result.errored == 1
    root = next(s for s in exporter.get_finished_spans() if s.name == "eval-case")
    assert root.attributes["langfuse.observation.level"] == "ERROR"
    assert "connection lost" in root.attributes["langfuse.observation.status_message"]
    assert scores == [
        {**scores[0], "name": "passed", "value": 0.0, "data_type": "BOOLEAN"}
    ]


def test_judge_anthropic_calls_nest_under_evaluator(langfuse_capture):
    """With instrumentation, an Anthropic request inside judge() becomes a child generation."""
    client, exporter, _ = langfuse_capture

    def fake_api(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-test",
            "content": [{"type": "text", "text": '{"score": 9, "reason": "ok"}'}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 12, "output_tokens": 5},
        })

    llm = anthropic.Anthropic(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(fake_api)))
    _instrument_anthropic()
    try:
        tracer = LangfuseTracer(client, session_id="demo-run-3")
        with tracer.case("demo", "judge", [], "q") as trace:
            with trace.judge(FakeMetric(), _FakeTestCase()):
                llm.messages.create(model="claude-test", max_tokens=10,
                                    messages=[{"role": "user", "content": "score it"}])
        tracer.flush()
    finally:
        from opentelemetry.instrumentation.anthropic import AnthropicInstrumentor
        AnthropicInstrumentor().uninstrument()

    spans = {s.name: s for s in exporter.get_finished_spans()}
    generation = next(s for s in spans.values()
                      if s.instrumentation_scope.name.startswith("opentelemetry.instrumentation.anthropic"))
    assert generation.parent.span_id == spans["FakeMetric"].context.span_id


class _FakeTestCase:
    input, actual_output, expected_output = "q", "a", "a"
    context = retrieval_context = None


# --- CLI ----------------------------------------------------------------------

def _cli_env(monkeypatch, tmp_path):
    from kerimbalci_com.evals import __main__ as cli

    monkeypatch.setenv("HF_CHATBOT_URL", "https://example.hf.space")
    monkeypatch.setenv("JUDGE_MODEL", "fake-model")
    monkeypatch.setenv("EVAL_REPORT_DIR", str(tmp_path))
    monkeypatch.setenv("EVAL_JUDGE_SOURCE", "yaml")
    monkeypatch.setattr(cli, "AnthropicModel", lambda model: object())
    monkeypatch.setattr(cli, "ChatbotClient", lambda settings: FakeChatbot(ANSWERS))
    monkeypatch.setitem(cli.SUITES, "fake", lambda settings, judge_model: _suite())
    return cli


def test_cli_traces_run_when_enabled(monkeypatch, tmp_path, langfuse_capture):
    client, exporter, scores = langfuse_capture
    cli = _cli_env(monkeypatch, tmp_path)
    monkeypatch.setattr(cli, "create_langfuse_client", lambda settings: client)

    cli.main(["fake", "--min-pass-rate", "0"])

    roots = [s for s in exporter.get_finished_spans() if s.name == "eval-case"]
    assert len(roots) == len(CASES)
    assert len({r.attributes["session.id"] for r in roots}) == 1
    assert roots[0].attributes["session.id"].startswith("fake-")
    assert "judges:yaml" in roots[0].attributes["langfuse.trace.tags"]


def test_cli_returns_2_when_langfuse_keys_missing(monkeypatch, tmp_path):
    cli = _cli_env(monkeypatch, tmp_path)
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "")
    assert cli.main(["fake"]) == 2
