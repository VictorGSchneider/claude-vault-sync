from claude_vault_sync.cli import main


def test_cli_status_prints_counts_without_cookie(tmp_path, capsys):
    (tmp_path / "vault/conversations/2026/11").mkdir(parents=True)
    (tmp_path / "vault/conversations/2026/11/2026-11-30_a_11111111.md").write_text("# A\n")
    rc = main(["status"], vault=tmp_path / "vault", state_file=tmp_path / "st.json",
              session_file=tmp_path / "nao-existe")
    out = capsys.readouterr().out
    assert rc == 0 and "1 conversas no vault" in out and "sessão: ausente" in out


def test_cli_run_without_cookie_exits_2_and_hints(tmp_path, capsys, monkeypatch):
    from claude_vault_sync import cli
    sent = []
    monkeypatch.setattr(cli, "notify_session_expired", lambda st: sent.append(1) or True)
    rc = main(["run", "--dry-run"], vault=tmp_path, state_file=tmp_path / "st.json",
              session_file=tmp_path / "nao-existe")
    err = capsys.readouterr().err
    assert rc == 2 and "claude-vault-session" in err and sent == [1]


def test_cli_run_code_dry_run_needs_no_cookie(tmp_path, capsys):
    import json
    d = tmp_path / "proj/-x"
    d.mkdir(parents=True)
    (d / "11112222-3333-4444-5555-666677778888.jsonl").write_text(
        json.dumps({"type": "user", "sessionId": "11112222-3333-4444-5555-666677778888",
                    "timestamp": "2026-12-01T10:00:00.000Z", "cwd": "/home/user/x",
                    "message": {"role": "user", "content": "oi"}}) + "\n"
        + json.dumps({"type": "assistant", "sessionId": "11112222-3333-4444-5555-666677778888",
                      "timestamp": "2026-12-01T10:00:05.000Z",
                      "message": {"role": "assistant", "content": [{"type": "text", "text": "olá"}]}}) + "\n")
    (tmp_path / "vault/conversations").mkdir(parents=True)
    rc = main(["run", "--code", "--dry-run"], vault=tmp_path / "vault", state_file=tmp_path / "st.json",
              session_file=tmp_path / "nao-existe", projects_dir=tmp_path / "proj")
    assert rc == 0 and "novas=1" in capsys.readouterr().out


def test_cli_run_code_also_mirrors_memory(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOME", "/home/user")
    mem = tmp_path / "proj/-home-user-Repos-x/memory"
    mem.mkdir(parents=True)
    (mem / "feedback_a.md").write_text("---\nname: a\n---\ncorpo\n")
    (tmp_path / "vault/conversations").mkdir(parents=True)
    rc = main(["run", "--code"], vault=tmp_path / "vault", state_file=tmp_path / "st.json",
              session_file=tmp_path / "nao-existe", projects_dir=tmp_path / "proj")
    out = capsys.readouterr().out
    assert rc == 0 and "memória: novas=1" in out
    assert (tmp_path / "vault/memory/code/Repos-x/feedback_a.md").exists()
