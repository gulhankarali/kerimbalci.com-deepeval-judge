"""Tests for the config module."""

from kerimbalci_com.config import Settings, _env_bool, get_settings


def test_default_settings(monkeypatch):
    """Sensible defaults are returned when no environment variable is set."""
    for key in ("APP_NAME", "ENVIRONMENT", "DEBUG", "LOG_LEVEL"):
        monkeypatch.delenv(key, raising=False)
    settings = get_settings()
    assert settings.app_name == "kerimbalci-com"
    assert settings.environment == "development"
    assert settings.debug is False
    assert settings.log_level == "INFO"
    assert settings.is_production is False


def test_settings_from_env(monkeypatch):
    """Settings are read dynamically from environment variables."""
    monkeypatch.setenv("APP_NAME", "test-app")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("LOG_LEVEL", "warning")
    settings = get_settings()
    assert settings.app_name == "test-app"
    assert settings.environment == "production"
    assert settings.debug is True
    assert settings.log_level == "WARNING"
    assert settings.is_production is True


def test_env_bool_variants(monkeypatch):
    """The bool converter understands different spellings."""
    truthy = ["1", "true", "True", "YES", "on"]
    falsy = ["0", "false", "no", "off", ""]
    for value in truthy:
        monkeypatch.setenv("FLAG", value)
        assert _env_bool("FLAG") is True, value
    for value in falsy:
        monkeypatch.setenv("FLAG", value)
        assert _env_bool("FLAG") is False, value


def test_env_bool_default(monkeypatch):
    """The given default is returned when the variable is not set."""
    monkeypatch.delenv("MISSING_FLAG", raising=False)
    assert _env_bool("MISSING_FLAG") is False
    assert _env_bool("MISSING_FLAG", default=True) is True


def test_settings_frozen():
    """The Settings object must be immutable."""
    settings = Settings()
    try:
        settings.debug = True  # type: ignore[misc]
        raised = False
    except AttributeError:
        raised = True
    assert raised


def test_factuality_settings(monkeypatch):
    """Judge level defaults to 3; threshold is None when unset/empty (the YAML value is used)."""
    monkeypatch.delenv("FACTUALITY_JUDGE_LEVEL", raising=False)
    monkeypatch.delenv("EVAL_FACTUALITY_THRESHOLD", raising=False)
    settings = get_settings()
    assert settings.factuality_judge_level == 3
    assert settings.factuality_threshold is None

    monkeypatch.setenv("FACTUALITY_JUDGE_LEVEL", "1")
    monkeypatch.setenv("EVAL_FACTUALITY_THRESHOLD", "")
    settings = get_settings()
    assert settings.factuality_judge_level == 1
    assert settings.factuality_threshold is None

    monkeypatch.setenv("EVAL_FACTUALITY_THRESHOLD", "0.8")
    assert get_settings().factuality_threshold == 0.8


def test_hallucination_settings(monkeypatch):
    """Judge level defaults to 3; threshold is None when empty (the YAML value is used)."""
    monkeypatch.delenv("HALLUCINATION_JUDGE_LEVEL", raising=False)
    monkeypatch.setenv("EVAL_HALLUCINATION_THRESHOLD", "")
    settings = get_settings()
    assert settings.hallucination_judge_level == 3
    assert settings.hallucination_threshold is None

    monkeypatch.setenv("HALLUCINATION_JUDGE_LEVEL", "1")
    monkeypatch.setenv("EVAL_HALLUCINATION_THRESHOLD", "0.7")
    settings = get_settings()
    assert settings.hallucination_judge_level == 1
    assert settings.hallucination_threshold == 0.7


def test_eval_runner_settings(monkeypatch):
    """Concurrency, tag list and report folder are read from the environment."""
    for key in ("EVAL_CONCURRENCY", "EVAL_TAGS", "EVAL_REPORT_DIR"):
        monkeypatch.delenv(key, raising=False)
    settings = get_settings()
    assert settings.eval_concurrency == 4
    assert settings.eval_tags == ()
    assert settings.eval_report_dir.name == "reports"

    monkeypatch.setenv("EVAL_CONCURRENCY", "8")
    monkeypatch.setenv("EVAL_TAGS", " false_premise , ,unanswerable")
    monkeypatch.setenv("EVAL_REPORT_DIR", "out/reports")
    settings = get_settings()
    assert settings.eval_concurrency == 8
    assert settings.eval_tags == ("false_premise", "unanswerable")
    assert settings.eval_report_dir.parts[-2:] == ("out", "reports")


def test_http_and_site_settings(monkeypatch):
    """Timeout, site URL and work folder are read from the environment."""
    for key in ("HTTP_TIMEOUT", "SITE_URL", "SITE_WORKDIR"):
        monkeypatch.delenv(key, raising=False)
    settings = get_settings()
    assert settings.http_timeout == 30
    assert settings.site_url == "https://kerimbalci.com"
    assert settings.site_workdir.parts[-2:] == (".cache", "site")

    monkeypatch.setenv("HTTP_TIMEOUT", "5")
    monkeypatch.setenv("SITE_URL", "https://example.com")
    monkeypatch.setenv("SITE_WORKDIR", "tmp/x")
    settings = get_settings()
    assert (settings.http_timeout, settings.site_url) == (5, "https://example.com")
    assert settings.site_workdir.parts[-2:] == ("tmp", "x")


def test_chatbot_and_quality_gate_settings(monkeypatch):
    """Chatbot timeout/retry and the quality gate threshold are read from the environment."""
    for key in ("CHATBOT_TIMEOUT", "CHATBOT_MAX_RETRIES", "CHATBOT_RETRY_BACKOFF", "EVAL_MIN_PASS_RATE"):
        monkeypatch.delenv(key, raising=False)
    s = get_settings()
    assert (s.chatbot_timeout, s.chatbot_max_retries, s.chatbot_retry_backoff) == (60.0, 2, 2.0)
    assert s.eval_min_pass_rate == 0.85

    monkeypatch.setenv("CHATBOT_TIMEOUT", "10")
    monkeypatch.setenv("CHATBOT_MAX_RETRIES", "0")
    monkeypatch.setenv("CHATBOT_RETRY_BACKOFF", "0.5")
    monkeypatch.setenv("EVAL_MIN_PASS_RATE", "0.9")
    s = get_settings()
    assert (s.chatbot_timeout, s.chatbot_max_retries, s.chatbot_retry_backoff) == (10.0, 0, 0.5)
    assert s.eval_min_pass_rate == 0.9


def test_compare_threshold(monkeypatch):
    monkeypatch.delenv("EVAL_COMPARE_MIN_DELTA", raising=False)
    assert get_settings().eval_compare_min_delta == 0.2
    monkeypatch.setenv("EVAL_COMPARE_MIN_DELTA", "0.1")
    assert get_settings().eval_compare_min_delta == 0.1


def test_expected_behavior_setting(monkeypatch):
    monkeypatch.delenv("EVAL_EXPECTED_BEHAVIOR", raising=False)
    assert get_settings().eval_expected_behavior is True
    monkeypatch.setenv("EVAL_EXPECTED_BEHAVIOR", "false")
    assert get_settings().eval_expected_behavior is False


def test_judge_source_and_builtin_thresholds(monkeypatch):
    for key in ("EVAL_JUDGE_SOURCE", "BUILTIN_CORRECTNESS_THRESHOLD",
                "BUILTIN_FAITHFULNESS_THRESHOLD", "BUILTIN_HALLUCINATION_THRESHOLD"):
        monkeypatch.delenv(key, raising=False)
    s = get_settings()
    assert s.eval_judge_source == "yaml"
    assert (s.builtin_correctness_threshold, s.builtin_faithfulness_threshold,
            s.builtin_hallucination_threshold) == (0.7, 0.7, 0.5)

    monkeypatch.setenv("EVAL_JUDGE_SOURCE", " Builtin ")
    monkeypatch.setenv("BUILTIN_CORRECTNESS_THRESHOLD", "0.8")
    monkeypatch.setenv("BUILTIN_FAITHFULNESS_THRESHOLD", "0.6")
    monkeypatch.setenv("BUILTIN_HALLUCINATION_THRESHOLD", "0.3")
    s = get_settings()
    assert s.eval_judge_source == "builtin"
    assert (s.builtin_correctness_threshold, s.builtin_faithfulness_threshold,
            s.builtin_hallucination_threshold) == (0.8, 0.6, 0.3)


def test_langfuse_settings(monkeypatch):
    for key in ("LANGFUSE_ENABLED", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
                "LANGFUSE_BASE_URL", "LANGFUSE_TRACE_JUDGE_CALLS"):
        monkeypatch.delenv(key, raising=False)
    s = get_settings()
    assert s.langfuse_enabled is False
    assert s.langfuse_public_key is None and s.langfuse_secret_key is None
    assert s.langfuse_base_url == "https://cloud.langfuse.com"
    assert s.langfuse_trace_judge_calls is True

    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://us.cloud.langfuse.com")
    monkeypatch.setenv("LANGFUSE_TRACE_JUDGE_CALLS", "false")
    s = get_settings()
    assert s.langfuse_enabled is True
    assert (s.langfuse_public_key, s.langfuse_secret_key) == ("pk-lf-test", "sk-lf-test")
    assert s.langfuse_base_url == "https://us.cloud.langfuse.com"
    assert s.langfuse_trace_judge_calls is False
