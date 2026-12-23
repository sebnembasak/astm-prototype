from backend.config import DEFAULT_ALLOWED_ORIGINS, PROJECT_ROOT, Settings, get_settings


def test_defaults_do_not_depend_on_working_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("ASTM_DATA_DIR")
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.db_path == PROJECT_ROOT / "data" / "astm.db"
    assert settings.ssa_model_path == PROJECT_ROOT / "data" / "ssa_model.joblib"
    assert (settings.dashboard_dir / "index.html").is_file()
    assert settings.cors_origins == list(DEFAULT_ALLOWED_ORIGINS)
    assert settings.api_key is None


def test_environment_overrides_env_file(tmp_path, monkeypatch, set_env):
    env_file = tmp_path / ".env"
    env_file.write_text("ASTM_API_KEY=from-file\nASTM_ALLOWED_ORIGINS=https://file.example\n")
    monkeypatch.setitem(Settings.model_config, "env_file", env_file)
    set_env("ASTM_API_KEY", "from-env")

    settings = get_settings()

    assert settings.api_key.get_secret_value() == "from-env"
    assert settings.cors_origins == ["https://file.example"]


def test_api_key_is_not_exposed_in_repr(set_env):
    set_env("ASTM_API_KEY", "top-secret")

    assert "top-secret" not in repr(get_settings())
