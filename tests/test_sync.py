import json
from pathlib import Path

import pytest

from claude_vault_sync import sync as sync_mod
from claude_vault_sync.render import filename
from claude_vault_sync.state import State
from claude_vault_sync.sync import run_sync, update_index


def mk(uuid, name, updated="2026-12-01T10:00:00.000000Z", created="2026-12-01T09:00:00.000000Z", msgs=None, attachments=None):
    return {
        "uuid": uuid, "name": name, "created_at": created, "updated_at": updated, "summary": "",
        "chat_messages": msgs if msgs is not None else [
            {"sender": "human", "created_at": created, "content": [{"type": "text", "text": "oi"}],
             "attachments": attachments or [], "files": []},
            {"sender": "assistant", "created_at": updated, "content": [{"type": "text", "text": "olá"}],
             "attachments": [], "files": []},
        ],
    }


class Fake:
    def __init__(self, convs):
        self.convs = {c["uuid"]: c for c in convs}
        self.fetched = []

    def get_org_id(self):
        return "org"

    def list_conversations(self, org):
        return [{k: c[k] for k in ("uuid", "name", "created_at", "updated_at")} for c in self.convs.values()]

    def get_conversation(self, org, uuid):
        self.fetched.append(uuid)
        return self.convs[uuid]


@pytest.fixture
def env(tmp_path):
    vault = tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    return vault, State.load(tmp_path / "state.json")


A = "aaaaaaaa-0000-0000-0000-000000000001"
B = "bbbbbbbb-0000-0000-0000-000000000002"


def test_new_conversation_written_and_state_updated(env):
    vault, st = env
    c = mk(A, "Primeira")
    r = run_sync(Fake([c]), vault, st)
    f = vault / "conversations/2026/12" / filename(c)
    assert f.read_text().startswith("---\n") and f.exists()
    assert r.new == 1 and st.get(A) == c["updated_at"]
    assert "Primeira" in (vault / "conversations/Conversations Index.md").read_text()


def test_second_run_is_noop(env):
    vault, st = env
    fake = Fake([mk(A, "Primeira")])
    run_sync(fake, vault, st)
    fake.fetched.clear()
    r = run_sync(fake, vault, State.load(st.path))
    assert fake.fetched == [] and r.skipped == 1 and r.new == 0 and r.updated == 0


def test_updated_at_newer_rewrites_same_file_and_keeps_tema(env):
    vault, st = env
    c = mk(A, "Primeira")
    run_sync(Fake([c]), vault, st)
    f = vault / "conversations/2026/12" / filename(c)
    f.write_text(f.read_text().replace("tags:\n", "tema: linux\ntags:\n  - tema/linux\n", 1))
    c2 = mk(A, "Primeira", updated="2026-12-02T10:00:00.000000Z")
    c2["chat_messages"][1]["content"][0]["text"] = "novo texto"
    r = run_sync(Fake([c2]), vault, st)
    txt = f.read_text()
    assert r.updated == 1 and "novo texto" in txt
    assert "tema: linux" in txt and "  - tema/linux" in txt
    assert len(list((vault / "conversations/2026/12").glob("*.md"))) == 1


def test_crash_mid_write_does_not_advance_state(env, monkeypatch):
    vault, st = env
    real = sync_mod._atomic_write

    def boom(path, text):
        if "Index" in str(path):
            return real(path, text)
        Path(str(path) + ".tmp").write_text(text)
        raise OSError("disco cheio")
    monkeypatch.setattr(sync_mod, "_atomic_write", boom)
    r = run_sync(Fake([mk(A, "Primeira")]), vault, st)
    assert st.get(A) is None and r.failed == [A] and r.new == 0


def test_dry_run_writes_nothing(env):
    vault, st = env
    fake = Fake([mk(A, "Primeira")])
    r = run_sync(fake, vault, st, dry_run=True)
    assert r.new == 1 and fake.fetched == []
    assert not (vault / "conversations/2026").exists() and st.get(A) is None


def test_does_not_overwrite_note_with_other_uuid(env):
    vault, st = env
    c = mk(A, "Primeira")
    d = vault / "conversations/2026/12"
    d.mkdir(parents=True)
    other = d / filename(c)
    other.write_text("---\n---\n# outra\n- **UUID:** zzzzzzzz-9999\n")
    r = run_sync(Fake([c]), vault, st)
    assert r.failed == [A] and "outra" in other.read_text()


def test_limit_respected(env):
    vault, st = env
    convs = [mk(f"{i:08d}-0000-0000-0000-000000000000", f"C{i}") for i in range(5)]
    r = run_sync(Fake(convs), vault, st, limit=2)
    assert r.new == 2


def test_existing_vault_notes_are_seeded_into_state(env):
    vault, st = env
    c = mk(A, "Antiga")
    d = vault / "conversations/2026/12"
    d.mkdir(parents=True)
    from claude_vault_sync.render import to_markdown
    (d / filename(c)).write_text(to_markdown(c))
    fake = Fake([c])
    r = run_sync(fake, vault, st)
    assert fake.fetched == [] and r.skipped == 1


def test_seeding_accepts_legacy_body_metadata_and_local_time(env):
    """Nota antiga (UUID/Atualizada no corpo, UTC) e nota nova (propriedades, horário local) valem o mesmo."""
    vault, st = env
    c = mk(A, "Legada", updated="2026-12-01T10:00:00.500000Z")  # 07:00:00 local; o estado tem ms, a nota não
    d = vault / "conversations/2026/12"
    d.mkdir(parents=True)
    (d / filename(c)).write_text(
        "---\ntags:\n  - tipo/conversa\n---\n# Legada\n\n- **Criada:** 2026-12-01T09:00:00.000000Z\n"
        "- **Atualizada:** 2026-12-01T10:00:00.500000Z\n" + f"- **UUID:** {A}\n\ncorpo\n")
    fake = Fake([c])
    assert run_sync(fake, vault, st).skipped == 1 and fake.fetched == []
    st2 = State.load(vault / "outro-estado.json")
    from claude_vault_sync.render import to_markdown
    (d / filename(c)).write_text(to_markdown(c))
    fake2 = Fake([c])
    assert run_sync(fake2, vault, st2).skipped == 1 and fake2.fetched == []  # 07:00:00 local == 10:00:00.5Z


def test_changed_conversation_is_refetched_even_after_seeding_from_local_time(env):
    vault, st = env
    c = mk(A, "Velha", updated="2026-12-01T10:00:00.000000Z")
    d = vault / "conversations/2026/12"
    d.mkdir(parents=True)
    from claude_vault_sync.render import to_markdown
    (d / filename(c)).write_text(to_markdown(c))
    newer = mk(A, "Velha", updated="2026-12-01T10:05:00.000000Z")
    fake = Fake([newer])
    r = run_sync(fake, vault, st)
    assert fake.fetched == [A] and r.updated == 1


def test_text_attachment_written_to_attachments_dir(env):
    vault, st = env
    att = [{"file_name": "script.sh", "extracted_content": "echo 1\necho 2\n"}]
    c = mk(A, "Com anexo", attachments=att)
    run_sync(Fake([c]), vault, st)
    stem = filename(c)[:-3]
    note = vault / "attachments" / stem / "script.sh.md"
    assert note.exists() and "echo 2" in note.read_text() and "tipo/anexo" in note.read_text()


def test_index_lists_newest_first_with_message_count(env):
    vault, st = env
    run_sync(Fake([mk(A, "Velha", updated="2026-11-01T10:00:00.000000Z", created="2026-11-01T09:00:00.000000Z"),
                   mk(B, "Nova")]), vault, st)
    idx = (vault / "conversations/Conversations Index.md").read_text()
    assert idx.index("Nova") < idx.index("Velha")
    assert "## 2026-12" in idx and "## 2026-11" in idx
    assert "[Velha](2026/11/" in idx and "· 2" in idx


def test_index_update_preserves_existing_lines(env):
    vault, st = env
    idx = vault / "conversations/Conversations Index.md"
    idx.write_text(
        "# Conversas\n\ncabeçalho\n\n\n## 2026-11\n\n"
        "- 2026-11-30 — [Antiga](2026/11/2026-11-30_antiga_11111111.md) · 30\n\n"
        "## 2026-10\n\n- 2026-10-01 — [Mais velha](2026/10/2026-10-01_mais-velha_22222222.md) · 4\n"
    )
    run_sync(Fake([mk(A, "Nova")]), vault, st)
    txt = idx.read_text()
    assert "[Antiga](2026/11/2026-11-30_antiga_11111111.md) · 30" in txt
    assert "[Mais velha](2026/10/2026-10-01_mais-velha_22222222.md) · 4" in txt
    assert txt.index("## 2026-12") < txt.index("## 2026-11") < txt.index("## 2026-10")


def test_index_roundtrip_is_identity_on_real_format(env):
    vault, _ = env
    idx = vault / "conversations/Conversations Index.md"
    original = (
        "# Conversas\n\ncabeçalho\n\n\n## 2026-11\n\n"
        "- 2026-11-30 — [A](2026/11/a.md) · 2\n- 2026-11-29 — [B](2026/11/b.md) · 0\n\n"
        "## 2026-10\n\n- 2026-10-01 — [C](2026/10/c.md) · 4\n"
    )
    idx.write_text(original)
    update_index(vault, [])
    assert idx.read_text() == original


def test_empty_conversation_is_not_written_and_not_refetched(env):
    vault, st = env
    empty = mk(A, "", msgs=[
        {"sender": "human", "created_at": "2026-12-01T09:00:00.000000Z", "content": [],
         "attachments": [], "files": [{"file_name": None, "file_uuid": "x"}]},
    ])
    fake = Fake([empty])
    r = run_sync(fake, vault, st)
    assert r.new == 0 and r.skipped == 1 and not list((vault / "conversations").glob("*/*/*.md"))
    fake.fetched.clear()
    run_sync(fake, vault, State.load(st.path))
    assert fake.fetched == []


def test_conversation_with_only_text_reply_is_not_empty(env):
    vault, st = env
    r = run_sync(Fake([mk(A, "Normal")]), vault, st)
    assert r.new == 1


def test_note_folder_name_and_attachments_follow_local_date(env):
    """01:30Z de 1º/mar é 22:30 de 28/fev em UTC-3: pasta, nome, anexo e índice usam o dia local."""
    vault, st = env
    att = [{"file_name": "a.sh", "extracted_content": "echo 1\n"}]
    c = mk(A, "Tarde", created="2026-03-01T01:30:00.000000Z", updated="2026-03-01T02:00:00.000000Z", attachments=att)
    run_sync(Fake([c]), vault, st)
    note = next((vault / "conversations").rglob("*_tarde_*.md"))
    assert note.parent.as_posix().endswith("conversations/2026/02") and note.name.startswith("2026-02-28_")
    a = next((vault / "attachments").rglob("a.sh.md"))
    assert a.parent.name == note.stem and "data: 2026-02-28\n" in a.read_text() and "data/2026/02" in a.read_text()
    assert "conversations/2026/02/" + note.stem in a.read_text()
    assert st.path_of(A) == f"conversations/2026/02/{note.name}"
