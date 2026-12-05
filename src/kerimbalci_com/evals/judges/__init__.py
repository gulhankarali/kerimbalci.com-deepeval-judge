"""Builtin judges: deepeval's built-in metrics, defined as functions (no YAML).

Selected with EVAL_JUDGE_SOURCE=builtin (or `--judges builtin` on the CLI).

    factuality    -> Correctness (GEval vs expected_output)
                     + FaithfulnessMetric (vs evidence; skipped when the record has none)
    hallucination -> HallucinationMetric (vs evidence)
                     + Correctness (catches invented details, which HallucinationMetric
                       does not flag unless they contradict the evidence)

A case passes only if all of its metrics pass.
"""

from deepeval.models import DeepEvalBaseLLM

from kerimbalci_com.config import Settings
from kerimbalci_com.evals.eval_suite import Case, MetricFactory
from kerimbalci_com.evals.judges.metrics import (
    correctness_metric,
    faithfulness_metric,
    hallucination_metric,
)

__all__ = [
    "correctness_metric",
    "factuality_metrics",
    "faithfulness_metric",
    "hallucination_metric",
    "hallucination_metrics",
]


def factuality_metrics(
    settings: Settings, model: DeepEvalBaseLLM, *, async_mode: bool
) -> MetricFactory:
    """Per-case metric factory of the builtin factuality judge."""

    def metrics_for(case: Case) -> list:
        metrics = [
            correctness_metric(
                model, threshold=settings.builtin_correctness_threshold, async_mode=async_mode
            )
        ]
        if case.get("evidence"):
            metrics.append(
                faithfulness_metric(
                    model, threshold=settings.builtin_faithfulness_threshold, async_mode=async_mode
                )
            )
        return metrics

    return metrics_for


def hallucination_metrics(
    settings: Settings, model: DeepEvalBaseLLM, *, async_mode: bool
) -> MetricFactory:
    """Per-case metric factory of the builtin hallucination judge (evidence is required)."""

    def metrics_for(case: Case) -> list:
        return [
            hallucination_metric(
                model, threshold=settings.builtin_hallucination_threshold, async_mode=async_mode
            ),
            correctness_metric(
                model, threshold=settings.builtin_correctness_threshold, async_mode=async_mode
            ),
        ]

    return metrics_for
