import json

from claude_vault_sync.cli import main
from claude_vault_sync.migrate import migrate_text, migrate_vault
from claude_vault_sync.notes_meta import END, START, read_meta, read_related, set_meta

OLD = ("---\ntags:\n  - tipo/conversa\n  - data/2026/01\n  - origem/web\ndata: 2026-01-02\n---\n# Título\n\n"
       "- **Criada:** 2026-01-02T03:04:05.000000Z\n- **Atualizada:** 2026-01-02T03:10:00.000000Z\n"
       "- **UUID:** bbbbbbbb-0000\n\n<details><summary>Resumo</summary>\n\nr\n\n</details>\n\n---\n\n## 👤 Humano  \n\noi\n")
NEW = ("---\ntags:\n  - tipo/conversa\n  - data/2026/01\n  - origem/web\ndata: 2026-01-02\norigem: web\n"
       "criada: 2026-01-02T00:04:05\natualizada: 2026-01-02T00:10:00\nuuid: bbbbbbbb-0000\n---\n# Título\n\n"
       "<details><summary>Resumo</summary>\n\nr\n\n</details>\n\n---\n\n## 👤 Humano  \n\noi\n")


def test_metadata_lines_move_to_properties_in_local_time():
    assert migrate_text(OLD) == NEW


def test_migration_is_idempotent_and_ignores_other_notes():
    assert migrate_text(NEW) == NEW
    other = "---\ntags:\n  - a\n---\n# Outra\n\ncorpo\n"
    assert migrate_text(other) == other and migrate_text("# sem fm\n") == "# sem fm\n"


def test_keeps_tema_keywords_and_code_origin():
    t = set_meta(OLD.replace("origem/web", "origem/code").replace("data: 2026-01-02\n", "data: 2026-01-02\nprojeto: x\n"), "t", ["k"])
    out = migrate_text(t)
    assert read_meta(out) == ("t", ["k"]) and "origem: code\n" in out and "projeto: x\n" in out and "uuid: bbbbbbbb-0000\n" in out
    assert "**UUID" not in out


def test_body_block_becomes_related_property():
    block = f"{START}\n## Relacionadas\n\n- [[a/b|B]]\n- [[c|C \"x\"]]\n{END}"
    text = OLD + "\n" + block + "\n"
    out = migrate_text(text)
    assert read_related(out) == ["[[a/b|B]]", "[[c|C 'x']]"] and START not in out and out.endswith("oi\n")
    assert migrate_text(out) == out
    kept = migrate_text(text, related_as_property=False)
    assert START in kept and read_related(kept) == []


def test_migrate_vault_dry_run_then_write_only_touches_conversations(tmp_path):
    d = tmp_path / "conversations/2026/01"
    d.mkdir(parents=True)
    (d / "a.md").write_text(OLD)
    (d / "b.md").write_text(NEW)
    (tmp_path / "conversations/Conversations Index.md").write_text("# Conversas\n")
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory/m.md").write_text(OLD)
    assert migrate_vault(tmp_path, dry_run=True) == {"alteradas": 1, "total": 2, "renomeadas": 0}
    assert (d / "a.md").read_text() == OLD
    assert migrate_vault(tmp_path, dry_run=False) == {"alteradas": 1, "total": 2, "renomeadas": 0}
    assert (d / "a.md").read_text() == NEW and (tmp_path / "memory/m.md").read_text() == OLD
    assert migrate_vault(tmp_path, dry_run=False)["alteradas"] == 0


def test_cli_migrate_defaults_to_dry_run_and_backs_up_on_write(tmp_path, capsys):
    d = tmp_path / "vault/conversations/2026/01"
    d.mkdir(parents=True)
    (d / "a.md").write_text(OLD)
    bk = tmp_path / "bk"
    assert main(["migrate", "--backup-dir", str(bk)], vault=tmp_path / "vault") == 0
    assert "simulação" in capsys.readouterr().out and (d / "a.md").read_text() == OLD and not bk.exists()
    assert main(["migrate", "--write", "--backup-dir", str(bk)], vault=tmp_path / "vault") == 0
    out = capsys.readouterr().out
    assert "1 de 1" in out and (d / "a.md").read_text() == NEW and len(list(bk.glob("*.tar.gz"))) == 1


LATE = ("---\ntags:\n  - tipo/conversa\n  - data/2026/03\n  - origem/web\ndata: 2026-03-01\norigem: web\n"
        "criada: 2026-02-28T22:30:00\natualizada: 2026-02-28T23:00:00\nuuid: aaaaaaaa-0000\n---\n# Tarde\n\n"
        "## 👤 Humano  \n<sub>2026-03-01T01:30:00.000000Z</sub>\n\noi\n\n## 🤖 Claude  \n<sub>2026-03-01T01:31:02Z</sub>\n\nolá\n")
OLDREL, NEWREL = "conversations/2026/03/2026-03-01_tarde_aaaaaaaa", "conversations/2026/02/2026-02-28_tarde_aaaaaaaa"


def test_date_properties_tag_and_sub_follow_local_time():
    out = migrate_text(LATE)
    assert "data: 2026-02-28\n" in out and "  - data/2026/02\n" in out and "data/2026/03" not in out and "2026-03-01" not in out
    assert "<sub>2026-02-28T22:30:00</sub>" in out and "<sub>2026-02-28T22:31:02</sub>" in out and "Z</sub>" not in out
    assert migrate_text(out) == out


def _vault(tmp_path):
    v = tmp_path / "v"
    (v / "conversations/2026/03").mkdir(parents=True)
    (v / OLDREL).with_suffix(".md").write_text(LATE)
    other = LATE.replace("aaaaaaaa", "bbbbbbbb").replace("# Tarde", "# Outra").replace("2026-03-01", "2026-03-05")
    other = other.replace("criada: 2026-02-28T22:30:00", "criada: 2026-03-05T10:00:00").replace("2026-02-28T23:00", "2026-03-05T11:00")
    other = other.replace("---\n# Outra", f'relacionadas:\n  - "[[{OLDREL}|Tarde]]"\n---\n# Outra', 1)
    (v / "conversations/2026/03/2026-03-05_outra_bbbbbbbb.md").write_text(other)
    (v / "conversations/Conversations Index.md").write_text(
        "# Conversas\n\n## 2026-03\n\n- 2026-03-05 — [Outra](2026/03/2026-03-05_outra_bbbbbbbb.md) · 2\n"
        "- 2026-03-01 — [Tarde](2026/03/2026-03-01_tarde_aaaaaaaa.md) · 1\n")
    (v / "Theme Notes").mkdir()
    (v / "Theme Notes/Theme — x.md").write_text(f"# x\n\n- [[{OLDREL}|Tarde]]\n")
    att = v / "attachments/2026-03-01_tarde_aaaaaaaa"
    att.mkdir(parents=True)
    (att / "a.sh.md").write_text(f"---\ntags:\n  - tipo/anexo\n  - data/2026/03\ndata: 2026-03-01\n---\n# a.sh\n\nAnexo da conversa [[{OLDREL}|Tarde]]\n")
    st = tmp_path / "state.json"
    st.write_text(json.dumps({"conversations": {"aaaaaaaa-0000": {"updated_at": "u", "path": OLDREL + ".md"}}}))
    return v, st


def test_vault_migration_renames_files_and_fixes_every_reference(tmp_path):
    v, st = _vault(tmp_path)
    r = migrate_vault(v, dry_run=True, state_file=st)
    assert r["renomeadas"] == 1 and (v / (OLDREL + ".md")).exists()                    # simulação não grava
    r = migrate_vault(v, dry_run=False, state_file=st)
    assert r["renomeadas"] == 1
    assert not (v / (OLDREL + ".md")).exists() and "data: 2026-02-28" in (v / (NEWREL + ".md")).read_text()
    other = (v / "conversations/2026/03/2026-03-05_outra_bbbbbbbb.md").read_text()
    assert f"[[{NEWREL}|Tarde]]" in other and OLDREL not in other
    assert f"[[{NEWREL}|Tarde]]" in (v / "Theme Notes/Theme — x.md").read_text()
    att = v / "attachments/2026-02-28_tarde_aaaaaaaa/a.sh.md"
    assert att.exists() and not (v / "attachments/2026-03-01_tarde_aaaaaaaa").exists()
    t = att.read_text()
    assert f"[[{NEWREL}|Tarde]]" in t and "data: 2026-02-28" in t and "data/2026/02" in t and "data/2026/03" not in t
    idx = (v / "conversations/Conversations Index.md").read_text()
    assert "## 2026-02\n\n- 2026-02-28 — [Tarde](2026/02/2026-02-28_tarde_aaaaaaaa.md)" in idx and "## 2026-03\n\n- 2026-03-05" in idx
    assert idx.index("## 2026-03") < idx.index("## 2026-02") and "2026-03-01" not in idx
    assert json.loads(st.read_text())["conversations"]["aaaaaaaa-0000"]["path"] == NEWREL + ".md"
    again = migrate_vault(v, dry_run=False, state_file=st)
    assert again["alteradas"] == 0 and again["renomeadas"] == 0


def test_rename_collision_is_skipped_not_overwritten(tmp_path):
    v, st = _vault(tmp_path)
    (v / "conversations/2026/02").mkdir()
    (v / (NEWREL + ".md")).write_text("outra coisa")
    r = migrate_vault(v, dry_run=False, state_file=st)
    assert r["renomeadas"] == 0 and (v / (OLDREL + ".md")).exists() and (v / (NEWREL + ".md")).read_text() == "outra coisa"


def test_migration_ignores_symlinks_in_the_vault(tmp_path):
    """themes/ guarda symlinks para as notas; renomear a nota deixa o link quebrado e isso não pode derrubar a migração."""
    v, st = _vault(tmp_path)
    (v / "themes/x").mkdir(parents=True)
    (v / "themes/x/2026-03-01_tarde_aaaaaaaa.md").symlink_to(v / (OLDREL + ".md"))
    r = migrate_vault(v, dry_run=False, state_file=st)
    assert r["renomeadas"] == 1 and (v / (NEWREL + ".md")).exists()
    assert (v / "themes/x/2026-03-01_tarde_aaaaaaaa.md").is_symlink()  # intocado (vault-link reconstrói)
