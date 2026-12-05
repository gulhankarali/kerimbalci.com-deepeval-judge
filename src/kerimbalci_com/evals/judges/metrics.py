"""Single deepeval built-in metrics used by the builtin judges.

Each function returns a NEW metric object (deepeval metrics keep their result
on themselves). Thresholds come from Settings (BUILTIN_*_THRESHOLD in .env).
"""

import warnings

from deepeval.metrics import FaithfulnessMetric, GEval, HallucinationMetric
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import SingleTurnParams

CORRECTNESS_NAME = "Correctness"

# deepeval's standard "correctness" GEval, with two additions for this
# project: the answers are Turkish, and the expected answer may be a refusal
# ("this is not on the site") or a correction of a false premise.
CORRECTNESS_STEPS = [
    "Check whether the facts in 'actual output' contradict any facts in 'expected output'.",
    "Penalize omission only of the facts in 'expected output' that are needed to answer the "
    "'input' question. Extra background details in 'expected output' (where to click, related "
    "facts, legal details) are optional; leaving them out must not lower the score much.",
    "If 'expected output' says the information is not available on the site, the 'actual output' "
    "must say so too; inventing an answer is a failure.",
    "If 'expected output' corrects a false premise in the 'input', the 'actual output' must not "
    "accept that premise.",
    "Different wording, paraphrasing and language (the answers are in Turkish) are acceptable.",
]


def correctness_metric(
    model: DeepEvalBaseLLM, *, threshold: float, async_mode: bool = True
) -> GEval:
    """GEval correctness: actual_output vs expected_output."""
    return GEval(
        name=CORRECTNESS_NAME,
        evaluation_steps=CORRECTNESS_STEPS,
        evaluation_params=[
            SingleTurnParams.INPUT,
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.EXPECTED_OUTPUT,
        ],
        threshold=threshold,
        model=model,
        async_mode=async_mode,
    )


def faithfulness_metric(
    model: DeepEvalBaseLLM, *, threshold: float, async_mode: bool = True
) -> FaithfulnessMetric:
    """FaithfulnessMetric: claims in actual_output vs retrieval_context (= evidence)."""
    return FaithfulnessMetric(threshold=threshold, model=model, async_mode=async_mode)


def hallucination_metric(
    model: DeepEvalBaseLLM, *, threshold: float, async_mode: bool = True
) -> HallucinationMetric:
    """HallucinationMetric: how much of the context (= evidence) actual_output agrees with.

    Since deepeval 4.x the score runs like every other metric: 1 = no
    contradiction, and the metric passes when score >= threshold. The one-time
    DeprecationWarning about this direction change is silenced here.
    """
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*HallucinationMetric.*", category=DeprecationWarning)
        return HallucinationMetric(threshold=threshold, model=model, async_mode=async_mode)
