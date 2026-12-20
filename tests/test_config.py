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
