import pytest

from claude_vault_sync import config


@pytest.fixture(autouse=True)
def _fixed_timezone(monkeypatch):
    """O fuso das notas vem da config; fixa um fuso sem horário de verão para o resultado ser determinístico."""
    monkeypatch.setattr(config, "TIMEZONE", "America/Sao_Paulo")  # UTC-3
