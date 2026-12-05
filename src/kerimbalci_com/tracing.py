"""Langfuse tracing of eval runs.

Turned on with LANGFUSE_ENABLED=true (keys and server from .env:
LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_BASE_URL). Each case of a
runner run becomes one Langfuse trace:

    trace  "<suite>/<case id>"      session = run id, tags = suite + case tags
    └─ eval-case    (chain)         input = question, output = chatbot answer
       ├─ chatbot   (tool)          the HF Space call (black box)
       └─ <metric>  (evaluator)     one per judge metric: score, success, reason
          └─ anthropic.chat (generation, LANGFUSE_TRACE_JUDGE_CALLS=true)

Every metric score is also attached to the trace as a Langfuse score (plus a
boolean "passed" score), so runs can be filtered and compared in the UI.

When tracing is off the runner uses NullTracer, which does nothing. Tracing
never changes the eval result: Langfuse sends data in the background and does
not raise into the caller.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Protocol

from kerimbalci_com.config import Settings

if TYPE_CHECKING:
    from deepeval.metrics import BaseMetric
    from deepeval.test_case import LLMTestCase
    from langfuse import Langfuse

    from kerimbalci_com.evals.suite_runner import CaseResult

logger = logging.getLogger(__name__)

PASSED_SCORE_NAME = "passed"


def metric_name(metric: Any) -> str:
    """GEval name 'Factuality L3 Advanced (direct_fact) [GEval]' -> 'Factuality L3 Advanced'."""
    name = getattr(metric, "name", None) or type(metric).__name__
    return name.split(" (")[0]


# ---------------------------------------------------------------- interface


class Step(Protocol):
    def update(self, **kwargs: Any) -> Any: ...


class CaseTrace(Protocol):
    def chatbot(self, question: str) -> Any: ...  # context manager yielding a Step
    def judge(self, metric: BaseMetric, test_case: LLMTestCase) -> Any: ...  # context manager
    def finish(self, result: CaseResult) -> None: ...


class Tracer(Protocol):
    def case(self, suite_name: str, case_id: str, tags: Sequence[str], question: str) -> Any: ...
    def flush(self) -> None: ...


# ---------------------------------------------------------------- no-op


class _NullStep:
    def update(self, **kwargs: Any) -> None:
        return None


class _NullCaseTrace:
    @contextmanager
    def chatbot(self, question: str) -> Iterator[_NullStep]:
        yield _NullStep()

    @contextmanager
    def judge(self, metric: BaseMetric, test_case: LLMTestCase) -> Iterator[None]:
        yield

    def finish(self, result: CaseResult) -> None:
        return None


class NullTracer:
    """Used when tracing is off: every call is a no-op."""

    @contextmanager
    def case(self, suite_name: str, case_id: str, tags: Sequence[str], question: str
             ) -> Iterator[_NullCaseTrace]:
        yield _NullCaseTrace()

    def flush(self) -> None:
        return None


# ---------------------------------------------------------------- Langfuse


class _LangfuseCaseTrace:
    def __init__(self, client: Langfuse, root: Any):
        self._client = client
        self._root = root

    @contextmanager
    def chatbot(self, question: str) -> Iterator[Any]:
        with self._client.start_as_current_observation(
            name="chatbot", as_type="tool", input=question
        ) as span:
            yield span

    @contextmanager
    def judge(self, metric: BaseMetric, test_case: LLMTestCase) -> Iterator[None]:
        judge_input = {
            "input": test_case.input,
            "actual_output": test_case.actual_output,
            "expected_output": test_case.expected_output,
        }
        if test_case.context:
            judge_input["context"] = test_case.context
        if test_case.retrieval_context:
            judge_input["retrieval_context"] = test_case.retrieval_context
        with self._client.start_as_current_observation(
            name=metric_name(metric),
            as_type="evaluator",
            input=judge_input,
            metadata={"threshold": getattr(metric, "threshold", None)},
        ) as span:
            yield
            span.update(
                output={
                    "score": metric.score,
                    "success": metric.success,
                    "reason": metric.reason,
                },
                **({"level": "ERROR", "status_message": str(metric.error)} if metric.error else {}),
            )

    def finish(self, result: CaseResult) -> None:
        answer = result.test_case.actual_output if result.test_case else None
        if result.error:
            self._root.update(output=answer, level="ERROR", status_message=result.error)
        else:
            self._root.update(output=answer)
        for metric in result.metrics:
            if metric.score is None:
                continue
            self._root.score_trace(
                name=metric_name(metric),
                value=float(metric.score),
                data_type="NUMERIC",
                comment=metric.reason,
            )
        self._root.score_trace(
            name=PASSED_SCORE_NAME,
            value=1.0 if result.passed else 0.0,
            data_type="BOOLEAN",
            comment=result.error,
        )


class LangfuseTracer:
    """Sends each case of one run to Langfuse; all cases share session_id."""

    def __init__(
        self,
        client: Langfuse,
        session_id: str,
        tags: Sequence[str] = (),
        metadata: dict[str, str] | None = None,
    ):
        self._client = client
        self.session_id = session_id
        self._tags = list(tags)
        self._metadata = dict(metadata or {})

    @contextmanager
    def case(self, suite_name: str, case_id: str, tags: Sequence[str], question: str
             ) -> Iterator[_LangfuseCaseTrace]:
        from langfuse import propagate_attributes

        with self._client.start_as_current_observation(
            name="eval-case", as_type="chain", input=question
        ) as root:
            with propagate_attributes(
                session_id=self.session_id,
                trace_name=f"{suite_name}/{case_id}",
                tags=[suite_name, *self._tags, *tags],
                metadata={**self._metadata, "suite": suite_name, "case_id": case_id},
            ):
                yield _LangfuseCaseTrace(self._client, root)

    def flush(self) -> None:
        """Sends all buffered spans and scores; call before the process exits."""
        self._client.flush()


# ---------------------------------------------------------------- setup


def create_langfuse_client(settings: Settings) -> Langfuse | None:
    """Builds the Langfuse client from Settings; None if LANGFUSE_ENABLED is false.

    With LANGFUSE_TRACE_JUDGE_CALLS=true the Anthropic SDK is instrumented, so the
    judge requests made by deepeval appear as generations under their evaluator.
    Raises ValueError if tracing is on but a key is missing.
    """
    if not settings.langfuse_enabled:
        return None
    missing = [key for key, value in (("LANGFUSE_PUBLIC_KEY", settings.langfuse_public_key),
                                      ("LANGFUSE_SECRET_KEY", settings.langfuse_secret_key))
               if not value]
    if missing:
        raise ValueError(f"LANGFUSE_ENABLED=true but {', '.join(missing)} is not set (add it to .env)")

    from langfuse import Langfuse

    client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
        environment=settings.environment.lower(),
        tracing_enabled=True,
    )
    if settings.langfuse_trace_judge_calls:
        _instrument_anthropic()
    logger.info("Langfuse tracing on (%s)", settings.langfuse_base_url)
    return client


def _instrument_anthropic() -> None:
    from opentelemetry.instrumentation.anthropic import AnthropicInstrumentor

    instrumentor = AnthropicInstrumentor()
    if not instrumentor.is_instrumented_by_opentelemetry:
        instrumentor.instrument()
