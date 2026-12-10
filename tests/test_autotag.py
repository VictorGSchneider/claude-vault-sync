import json

import pytest

from claude_vault_sync import autotag, cli
from claude_vault_sync.linker import Config, main as link_main


def note(vault, name, body):
    p = vault / "conversations" / f"{name}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"# {name}\n\n{body}\n")


@pytest.fixture
def vault(tmp_path):
    v = tmp_path / "v"
    note(v, "arch", "instalar pacote no arch linux")
    note(v, "lei", "emenda à lei orgânica")
    return v


def fake_runner(calls, tema="linux"):
    def run(prompt, schema, model):
        calls.append((prompt, schema, model))
        notes = json.loads(prompt.split("\nNotas:\n", 1)[1])
        return {"notas": [{"id": n["id"], "tema": tema, "palavras": ["Arch", "pacote"], "titulo": "T"} for n in notes]
                + [{"id": 999, "tema": "x", "palavras": []}]}  # id inventado é ignorado
    return run


def test_pending_notes_are_themed_tagged_and_backed_up(vault, tmp_path):
    calls = []
    cfg = Config(backup_dir=str(tmp_path / "bk"))
    r = autotag.auto_tag(vault, cfg, runner=fake_runner(calls))
    assert r["aplicadas"] == 2 and r["pendentes"] == 2 and len(calls) == 1
    t = (vault / "conversations/arch.md").read_text()
    assert "tema: linux" in t and "kw/arch" in t
    assert (vault / "Temas/Tema — linux.md").exists() and list((tmp_path / "bk").iterdir())
    assert autotag.auto_tag(vault, cfg, runner=fake_runner(calls))["pendentes"] == 0 and len(calls) == 1


def test_fixed_theme_list_is_sent_as_enum_and_unknown_theme_is_rejected(vault, tmp_path):
    calls = []
    cfg = Config(temas=["leis"], temas_livres=False, backup_dir=str(tmp_path / "bk"))
    r = autotag.auto_tag(vault, cfg, runner=fake_runner(calls, tema="inventado"))
    assert r["aplicadas"] == 0 and r["rejeitadas"] == 2
    assert "leis" in json.dumps(calls[0][1]) and "enum" in json.dumps(calls[0][1])


def test_batches_limit_dry_run_and_failure_keeps_earlier_batches(vault, tmp_path, monkeypatch):
    monkeypatch.setattr(autotag, "BATCH", 1)
    cfg = Config(backup_dir=str(tmp_path / "bk"))
    before = (vault / "conversations/arch.md").read_text()
    assert autotag.auto_tag(vault, cfg, limit=1, dry_run=True, runner=fake_runner([]))["aplicadas"] == 1
    assert (vault / "conversations/arch.md").read_text() == before
    ok, seen = fake_runner([]), []

    def flaky(prompt, schema, model):
        seen.append(1)
        if len(seen) > 1:
            raise RuntimeError("limite de uso")
        return ok(prompt, schema, model)

    r = autotag.auto_tag(vault, cfg, runner=flaky)
    assert r["aplicadas"] == 1 and "limite de uso" in r["erro"]


def test_claude_is_called_without_tools_hooks_or_saved_session(monkeypatch):
    seen = {}

    class P:
        returncode, stderr = 0, ""
        stdout = json.dumps({"is_error": False, "structured_output": {"notas": []}})

    def run(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return P

    monkeypatch.setattr(autotag.subprocess, "run", run)
    assert autotag.run_claude("p", {}, "haiku") == {"notas": []}
    cmd = seen["cmd"]
    for flag in ("-p", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
        assert flag in cmd
    assert cmd[cmd.index("--tools") + 1] == "" and seen["kw"]["input"] == "p"


def test_sync_run_tags_only_when_enabled_in_vault_config(vault, tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(autotag, "auto_tag", lambda v, cfg, **kw: called.append(v) or
                        {"pendentes": 1, "aplicadas": 1, "rejeitadas": 0, "erro": None})
    args = dict(vault=vault, state_file=tmp_path / "s.json", projects_dir=tmp_path / "p")
    cli.main(["run", "--code"], **args)
    assert called == []
    (vault / ".vault-link.json").write_text('{"auto": true}')
    cli.main(["run", "--code"], **args)
    assert called == [vault]


def test_auto_subcommand(vault, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(autotag, "run_claude", fake_runner([]))
    (vault / ".vault-link.json").write_text(json.dumps({"backup_dir": str(tmp_path / "bk")}))
    assert link_main(["--vault", str(vault), "auto"]) == 0
    assert "2 classificadas" in capsys.readouterr().out
