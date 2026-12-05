# Langfuse Tracing

The runner (`python -m kerimbalci_com.evals`) can record every run in
[Langfuse](https://langfuse.com). This branch (`langfuse`) uses Langfuse in
place of Confident AI for following runner runs. The `deepeval test run`
(pytest) path is unchanged and still reports to Confident AI when
`CONFIDENT_API_KEY` is set.

## Setup

1. Create a project in Langfuse (cloud or self-hosted) → *Settings → API Keys*.
2. In `.env`:
   ```
   LANGFUSE_ENABLED=true
   LANGFUSE_PUBLIC_KEY=pk-lf-...
   LANGFUSE_SECRET_KEY=sk-lf-...
   LANGFUSE_BASE_URL=https://cloud.langfuse.com   # EU; US: https://us.cloud.langfuse.com
   ```
3. Check the keys (free): `uv run pytest -m integration -k langfuse`
4. Small run (paid): `uv run python -m kerimbalci_com.evals factuality --limit 3`
   The last log line shows the Langfuse session id of the run.

If `LANGFUSE_ENABLED=true` but a key is missing, the runner exits with code 2.

## What is recorded

One run = one Langfuse **session** (`<suite>-<UTC timestamp>`). Each case is
one **trace** named `<suite>/<case id>`:

```
eval-case            chain       input = question, output = chatbot answer
├─ chatbot           tool        the HF Space call (black box: only question/answer)
└─ <metric name>     evaluator   input = test case, output = score / success / reason
   └─ anthropic.chat generation  judge request: prompt, tokens, cost
                                 (LANGFUSE_TRACE_JUDGE_CALLS=true)
```

- **Tags:** suite name, `judges:<yaml|builtin>`, `level:<1-3>` and the case tags
  (category), so the trace list can be filtered by category.
- **Metadata:** `suite`, `case_id`, `judge_model`, `judge_source`, `judge_level`.
- **Scores** on each trace: one NUMERIC score per metric (comment = judge
  reason) and a BOOLEAN `passed` score. An errored case gets only `passed = 0`
  and its root observation is marked `ERROR`.
- **Environment:** the `ENVIRONMENT` setting.

The judge generations come from the OpenTelemetry Anthropic instrumentation
(`opentelemetry-instrumentation-anthropic`), which captures the requests deepeval
makes; Langfuse computes their cost from the model name.

The chatbot's internals (retrieval, its own prompt) are not visible from this
repo; that needs tracing inside the chatbot's own code.

## Code

| Where | What |
|---|---|
| `src/kerimbalci_com/tracing.py` | `create_langfuse_client()`, `LangfuseTracer`, `NullTracer` |
| `evals/suite_runner.py` | `run_suite(..., tracer=)` — wraps every case, chatbot call and judge |
| `evals/__main__.py` | builds the client + tracer from `Settings`, flushes at the end |

Tracing is off by default; then `NullTracer` is used and nothing changes.
Langfuse sends data in the background and never fails an eval run.

## Tests

- `tests/unit/test_tracing.py` uses a real Langfuse client with an in-memory
  span exporter: no network, no keys.
- `tests/conftest.py` forces `LANGFUSE_ENABLED=false` for every test, so a test
  never sends traces even if `.env` enables tracing.
- `tests/integration/test_connections.py::test_langfuse_keys_are_valid` checks
  the real keys.
