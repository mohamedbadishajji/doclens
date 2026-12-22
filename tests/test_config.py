from doclens.config import Settings


def test_default_limits_and_no_keys(monkeypatch):
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert (settings.flash_daily, settings.lite_daily, settings.groq_daily) == (20, 500, 100)
    assert settings.gemini_api_key.get_secret_value() == ""


def test_keys_are_read_but_never_shown(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=example-value\n")
    settings = Settings(_env_file=env)
    assert settings.gemini_api_key.get_secret_value() == "example-value"
    assert "example-value" not in repr(settings)


def test_default_model_names():
    settings = Settings(_env_file=None)
    assert settings.flash_model == "gemini-3.8-flash"
    assert settings.lite_model == "gemini-3.5-flash-lite"
    assert settings.groq_model == "openai/gpt-oss-120b"
