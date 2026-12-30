"""Phase 1 tests: configuration and runtime environment."""

from __future__ import annotations

from app.config import Settings


def test_default_settings_safe_without_api_keys(monkeypatch) -> None:
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    settings = Settings(_env_file=None)
    assert settings.app_name == "Decision Memory"
    assert settings.llm_provider == "rule_based"
    assert settings.resolve_llm_api_key() == ""
    assert settings.is_sqlite is True


def test_provider_specific_key_resolution() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-gemini-placeholder",
    )
    assert settings.resolve_llm_api_key() == "test-gemini-placeholder"


def test_explicit_llm_api_key_takes_precedence() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="openai",
        llm_api_key="explicit-key",
        openai_api_key="fallback-key",
    )
    assert settings.resolve_llm_api_key() == "explicit-key"


def test_cors_origins_parsing() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins="http://localhost:8501, http://127.0.0.1:8501 ",
    )
    assert settings.cors_origin_list == [
        "http://localhost:8501",
        "http://127.0.0.1:8501",
    ]
