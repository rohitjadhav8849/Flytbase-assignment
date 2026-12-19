import pytest

import backend.config as backend_config
from backend.config import get_settings
import dashboard.config as dashboard_config
from dashboard.config import get_dashboard_settings


def test_settings_are_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("DRONEGUARD_API_KEY", "development-test-key")

    settings = get_settings()

    assert settings.database_url == "sqlite:///:memory:"
    assert settings.log_level == "DEBUG"
    assert settings.gemini_api_key == "test-key"
    assert settings.droneguard_api_key == "development-test-key"
    assert settings.environment == "development"
    assert "test-key" not in repr(settings)
    assert "sqlite:///:memory:" not in repr(settings)


def test_gemini_api_key_is_optional(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    assert get_settings().gemini_api_key is None


def test_production_backend_requires_strong_key_and_absolute_sqlite_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("DRONEGUARD_ENV", "production")
    monkeypatch.setenv("DRONEGUARD_API_KEY", "p" * 32)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/droneguard.db")

    with pytest.raises(ValueError, match="absolute persistent path"):
        get_settings()

    monkeypatch.setenv("DATABASE_URL", "sqlite:////srv/droneguard/droneguard.db")
    settings = get_settings()

    assert settings.environment == "production"
    assert settings.database_url == "sqlite:////srv/droneguard/droneguard.db"


def test_production_backend_requires_api_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("DRONEGUARD_ENV", "production")
    monkeypatch.delenv("DRONEGUARD_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "sqlite:////srv/droneguard/droneguard.db")

    with pytest.raises(ValueError, match="DRONEGUARD_API_KEY"):
        get_settings()


def test_backend_dotenv_is_loaded_from_project_root_not_current_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    project_root = tmp_path / "project"
    working_directory = tmp_path / "another-directory"
    project_root.mkdir()
    working_directory.mkdir()
    (project_root / ".env").write_text(
        "DATABASE_URL=sqlite:///project.db\nLOG_LEVEL=WARNING\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(backend_config, "PROJECT_ROOT", project_root)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.chdir(working_directory)

    settings = get_settings()

    assert settings.database_url == "sqlite:///project.db"
    assert settings.log_level == "WARNING"


def test_production_dashboard_requires_nonlocal_https_url(
    monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(dashboard_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("DRONEGUARD_ENV", "production")
    monkeypatch.setenv("DRONEGUARD_API_KEY", "p" * 32)
    for api_url in (
        "http://127.0.0.1:8000",
        "https://127.0.0.2",
        "https://user:embedded-value@api.example.test",
    ):
        monkeypatch.setenv("DRONEGUARD_API_URL", api_url)
        with pytest.raises(ValueError, match="non-local HTTPS URL"):
            get_dashboard_settings()

    monkeypatch.setenv("DRONEGUARD_API_URL", "https://api.example.test")
    settings = get_dashboard_settings()

    assert settings.backend_url == "https://api.example.test"
    assert settings.api_key == "p" * 32
    assert settings.environment == "production"
    assert "p" * 32 not in repr(settings)
    assert "api.example.test" not in repr(settings)
