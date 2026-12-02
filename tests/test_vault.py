import asyncio

import pytest

from claude_vault_sync import notify as notify_mod
from claude_vault_sync.notify import notify_session_expired
from claude_vault_sync.state import State
from claude_vault_sync.vault import read, search

UUID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


@pytest.fixture
def vault(tmp_path):
    d = tmp_path / "conversations/2026/11"
    d.mkdir(parents=True)
    (d / f"2026-11-30_exemplo-de-conversa_{UUID[:8]}.md").write_text(
        f"---\n---\n# Exemplo de conversa\n\n- **UUID:** {UUID}\n\nZebra listrada no campo\n"
    )
    (d / "2026-11-29_outra_99999999.md").write_text("# Outra\n\n- **UUID:** 99999999-x\n\nnada\n")
    (tmp_path / "segredo.txt").write_text("fora do vault")
    return tmp_path


def test_search_finds_title_and_body(vault):
    r = search(vault, "zebra")
    assert len(r) == 1 and r[0]["title"] == "Exemplo de conversa" and "listrada no campo" in r[0]["snippet"]
    assert search(vault, "exemplo de")[0]["date"] == "2026-11-30"


def test_search_empty_query_returns_nothing(vault):
    assert search(vault, "  ") == []


def test_read_by_uuid_prefix_and_full_uuid(vault):
    assert "Zebra" in read(vault, UUID[:8])
    assert "Zebra" in read(vault, UUID)


def test_read_rejects_path_traversal(vault):
    with pytest.raises(ValueError):
        read(vault, "../../segredo.txt")
    with pytest.raises(ValueError):
        read(vault, "conversations/../segredo.txt")


def test_read_unknown_ref(vault):
    with pytest.raises(ValueError):
        read(vault, "00000000")


def test_notify_once_per_24h(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(notify_mod.subprocess, "run", lambda *a, **k: calls.append(a[0]))
    st = State.load(tmp_path / "s.json")
    assert notify_session_expired(st) is True
    assert notify_session_expired(st) is False
    assert len(calls) == 1 and calls[0][0] == "notify-send" and "claude-vault-session" in " ".join(calls[0])


def test_notify_missing_binary_is_silent(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("notify-send")
    monkeypatch.setattr(notify_mod.subprocess, "run", boom)
    assert notify_session_expired(State.load(tmp_path / "s.json")) is False


def test_server_exposes_five_tools():
    from claude_vault_sync.server import build_server
    names = {t.name for t in asyncio.run(build_server().list_tools())}
    assert names == {"sync_conversations", "sync_code_sessions", "sync_status", "search_vault", "read_conversation"}
