"""Pytest fixtures and parametrization around the course CLI contract."""

import sys

import pytest

from study_journal.cli import main


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("MODEL_API_BASE", "http://model.test/v1")
    monkeypatch.setenv("MODEL_ID", "test-model")
    monkeypatch.setattr(sys, "argv", ["study-journal", "check"])


def test_cli_check(configured, capsys):
    main()
    assert "Configuration valid" in capsys.readouterr().out


@pytest.mark.parametrize("missing", ["TELEGRAM_BOT_TOKEN", "MODEL_API_BASE", "MODEL_ID"])
def test_cli_rejects_missing_setting(configured, monkeypatch, missing, capsys):
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert missing in capsys.readouterr().err
