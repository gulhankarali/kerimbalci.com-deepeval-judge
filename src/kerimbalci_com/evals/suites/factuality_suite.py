"""Factuality suite: dataset/factuality + judges/factuality_judge (+ expected_behavior_judge).

Case tag = dataset category (direct_fact, false_premise, unanswerable,
time_sensitive). The record's `evidence` quote becomes LLMTestCase.context;
the judge level is selected with FACTUALITY_JUDGE_LEVEL.

Each case is measured with two metrics (see suites/common.py):
  1. Factuality        — are the facts right? (judges/factuality_judge/level<N>)
  2. Expected Behavior — language, concision, tone, framing (judges/expected_behavior_judge/)
     Disabled with EVAL_EXPECTED_BEHAVIOR=false.

With EVAL_JUDGE_SOURCE=builtin, deepeval's built-in metrics are used instead
(Correctness + Faithfulness, see evals/judges/); no YAML is loaded.
"""

from deepeval.models import DeepEvalBaseLLM

from kerimbalci_com.config import Settings
from kerimbalci_com.datasets import load_factuality
from kerimbalci_com.evals.eval_suite import EvalSuite
from kerimbalci_com.evals.judge_config import (
    EXPECTED_BEHAVIOR_JUDGE_FILE, FACTUALITY_JUDGES, load_judge, load_judge_file,
)
from kerimbalci_com.evals.judges import factuality_metrics
from kerimbalci_com.evals.suites.common import build_test_case, check_judge_source, judged_metrics

NAME = "factuality"
PLACEHOLDER_FIELDS = ("false_claim", "valid_as_of")


def build_suite(settings: Settings, judge_model: DeepEvalBaseLLM, async_mode: bool = False) -> EvalSuite:
    """Builds the factuality suite. async_mode=False for the runner (thread pool).

    EVAL_JUDGE_SOURCE selects the judges: "yaml" (leveled GEval YAMLs) or
    "builtin" (deepeval built-in metrics from evals/judges/, no YAML).
    """
    if check_judge_source(settings.eval_judge_source) == "builtin":
        return EvalSuite(
            name=f"{NAME}-builtin",
            description=f"kerimbalci.com factuality — deepeval built-in metrics",
            cases=tuple(load_factuality()),
            metrics_for=factuality_metrics(settings, judge_model, async_mode=async_mode),
            build_test_case=build_test_case,
            tags_of=lambda case: [case["category"]],
        )

    config = load_judge(settings.factuality_judge_level, judges=FACTUALITY_JUDGES)
    behavior = load_judge_file(EXPECTED_BEHAVIOR_JUDGE_FILE) if settings.eval_expected_behavior else None

    return EvalSuite(
        name=f"{NAME}-L{config.level}",
        description=f"kerimbalci.com factuality — {config.name}"
        + (f" + {behavior.name}" if behavior else ""),
        cases=tuple(load_factuality()),
        metrics_for=judged_metrics(
            config,
            behavior,
            judge_model,
            threshold=settings.factuality_threshold,
            placeholder_fields=PLACEHOLDER_FIELDS,
            async_mode=async_mode,
        ),
        build_test_case=build_test_case,
        tags_of=lambda case: [case["category"]],
    )
