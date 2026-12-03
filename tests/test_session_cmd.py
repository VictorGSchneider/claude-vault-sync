import importlib
import stat

import pytest

from claude_vault_sync import config
from claude_vault_sync.session_cmd import main

KEY = "sk-ant-sid01-" + "a" * 60


def test_saves_key_with_600_and_strips_cookie_prefix(tmp_path, capsys):
    dest = tmp_path / "cfg/session"
    assert main([f"Cookie: sessionKey={KEY}; other=1"], dest=dest) == 0
    assert dest.read_text() == KEY + "\n" and stat.S_IMODE(dest.stat().st_mode) == 0o600
    assert stat.S_IMODE(dest.parent.stat().st_mode) == 0o700
    assert KEY not in capsys.readouterr().out  # nunca ecoa a chave


@pytest.mark.parametrize("bad", ["abc", "sk-ant-sid01-curto", "sk-ant-sid01-" + "a b" * 30, ""])
def test_rejects_things_that_are_not_a_session_key(tmp_path, bad):
    dest = tmp_path / "session"
    with pytest.raises(SystemExit):
        main([bad], dest=dest)
    assert not dest.exists()


def test_reads_stdin_with_dash(tmp_path, monkeypatch):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO(KEY + "\n"))
    dest = tmp_path / "session"
    assert main(["-"], dest=dest) == 0 and dest.read_text() == KEY + "\n"


def test_vault_dir_can_be_set_by_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_VAULT_DIR", str(tmp_path / "meu-vault"))
    importlib.reload(config)
    try:
        assert config.VAULT == tmp_path / "meu-vault"
    finally:
        monkeypatch.delenv("CLAUDE_VAULT_DIR")
        importlib.reload(config)
    assert config.VAULT.name == "claude-vault"
