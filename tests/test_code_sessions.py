import json
from pathlib import Path

import pytest

from claude_vault_sync.code_sessions import run_code_sync, session_to_conv
from claude_vault_sync.render import to_markdown
from claude_vault_sync.state import State

S = "11112222-3333-4444-5555-666677778888"


def line(type_, **kw):
    return json.dumps({"type": type_, "sessionId": S, **kw})


def user(text, ts, **kw):
    return line("user", timestamp=ts, cwd="/home/user/dev/meu-app",
                message={"role": "user", "content": text}, **kw)


def asst(blocks, ts):
    return line("assistant", timestamp=ts, message={"role": "assistant", "content": blocks})


def reply(ts="2026-12-01T10:30:00.000Z"):
    return asst([{"type": "text", "text": "ok"}], ts)


def write_session(d: Path, lines, name=S):
    p = d / "-home-user-dev-meu-app"
    p.mkdir(parents=True, exist_ok=True)
    f = p / f"{name}.jsonl"
    f.write_text("\n".join(lines) + "\n")
    return f


@pytest.fixture
def sess(tmp_path):
    return write_session(tmp_path / "proj", [
        line("ai-title", aiTitle="Corrigir bug do login"),
        user("<local-command-caveat>ignore</local-command-caveat>", "2026-12-01T10:00:00.000Z", isMeta=True),
        user("conserta o login", "2026-12-01T10:00:01.000Z"),
        asst([{"type": "thinking", "thinking": "", "signature": "xx"}], "2026-12-01T10:00:02.000Z"),
        asst([{"type": "text", "text": "Vou olhar."}], "2026-12-01T10:00:03.000Z"),
        asst([{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}], "2026-12-01T10:00:04.000Z"),
        line("user", timestamp="2026-12-01T10:00:05.000Z", message={"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": "SEGREDO123 arquivo.txt", "is_error": False}]}),
        asst([{"type": "text", "text": "Pronto."}], "2026-12-01T10:00:06.000Z"),
        user("sidechain", "2026-12-01T10:00:07.000Z", isSidechain=True),
    ])


def test_title_from_ai_title_then_first_prompt(sess, tmp_path):
    assert session_to_conv(sess)["name"] == "Corrigir bug do login"
    f = write_session(tmp_path / "p2", [user("x" * 100, "2026-12-01T10:00:01.000Z"), reply()], name="aaaaaaaa-0000-0000-0000-000000000000")
    assert session_to_conv(f)["name"] == "x" * 60


def test_ismeta_and_sidechain_skipped_and_messages_merged(sess):
    c = session_to_conv(sess)
    assert [m["sender"] for m in c["chat_messages"]] == ["human", "assistant"]
    md = to_markdown(c)
    assert "ignore" not in md and "sidechain" not in md


def test_tool_result_string_counts_one_item_and_gets_name(sess):
    md = to_markdown(session_to_conv(sess))
    assert "> ↳ resultado de **Bash** (1 item(ns))" in md


def test_tool_output_not_copied(sess):
    assert "SEGREDO123" not in to_markdown(session_to_conv(sess))


def test_empty_thinking_omitted(sess):
    assert "Raciocínio" not in to_markdown(session_to_conv(sess))


def test_front_matter_has_origem_code_and_projeto(sess):
    md = to_markdown(session_to_conv(sess))
    assert "  - origem/code" in md and "projeto: meu-app" in md
    assert md.startswith("---\ntags:\n")


def test_session_without_human_message_is_none(tmp_path):
    f = write_session(tmp_path / "p3", [line("ai-title", aiTitle="x")], name="bbbbbbbb-0000-0000-0000-000000000000")
    assert session_to_conv(f) is None


def test_second_run_noop_and_subagent_ignored(sess, tmp_path):
    projects = tmp_path / "proj"
    sub = projects / "-home-user-dev-meu-app" / S / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text(user("sub", "2026-12-01T11:00:00.000Z") + "\n")
    vault = tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    st = State.load(tmp_path / "st.json")
    r1 = run_code_sync(projects, vault, st)
    assert r1.new == 1
    assert len(list((vault / "conversations").glob("*/*/*.md"))) == 1
    idx = (vault / "conversations/Conversations Index.md").read_text()
    assert "Corrigir bug do login" in idx
    r2 = run_code_sync(projects, vault, State.load(st.path))
    assert r2.new == 0 and r2.updated == 0 and r2.skipped == 1


def test_dry_run_writes_nothing(sess, tmp_path):
    vault = tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    r = run_code_sync(tmp_path / "proj", vault, State.load(tmp_path / "st.json"), dry_run=True)
    assert r.new == 1 and not list((vault / "conversations").glob("*/*/*.md"))


def test_title_skips_command_messages(tmp_path):
    f = write_session(tmp_path / "p4", [
        user("<command-name>/resume</command-name> <command-message>resume</command-message>", "2026-12-01T10:00:01.000Z"),
        user("organiza meus arquivos", "2026-12-01T10:00:02.000Z"),
        reply(),
    ], name="cccccccc-0000-0000-0000-000000000000")
    assert session_to_conv(f)["name"] == "organiza meus arquivos"


def test_root_cwd_still_tagged_origem_code(tmp_path):
    f = write_session(tmp_path / "p5", [
        line("user", timestamp="2026-12-01T10:00:01.000Z", cwd="/", message={"role": "user", "content": "oi"}),
        reply(),
    ], name="dddddddd-0000-0000-0000-000000000000")
    md = to_markdown(session_to_conv(f))
    assert "  - origem/code" in md and "projeto: " in md


def test_session_without_assistant_reply_is_none(tmp_path):
    f = write_session(tmp_path / "p6", [
        user("<command-name>/resume</command-name>", "2026-12-01T10:00:01.000Z"),
    ], name="eeeeeeee-0000-0000-0000-000000000000")
    assert session_to_conv(f) is None


def test_resync_keeps_tema_keywords_and_related_block(sess, tmp_path):
    """Sessão ativa é reescrita a cada sync; tema, palavras-chave e links não podem se perder."""
    from claude_vault_sync.notes_meta import END, START, read_meta, set_meta
    projects = tmp_path / "proj"
    vault = tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    st = State.load(tmp_path / "st.json")
    run_code_sync(projects, vault, st)
    note = next((vault / "conversations").glob("*/*/*.md"))
    note.write_text(set_meta(note.read_text(), "programacao-e-dev", ["login", "bug"])
                    + f"\n{START}\n## Relacionadas\n\n- [[outra|Outra]]\n{END}\n")
    with sess.open("a") as f:  # a sessão continua: mais uma mensagem
        f.write(user("e agora?", "2026-12-01T10:05:00.000Z") + "\n" + asst([{"type": "text", "text": "Feito."}], "2026-12-01T10:05:01.000Z") + "\n")
    r = run_code_sync(projects, vault, State.load(st.path))
    assert r.updated == 1
    text = note.read_text()
    assert "Feito." in text and read_meta(text) == ("programacao-e-dev", ["login", "bug"])
    assert "[[outra|Outra]]" in text and text.count(START) == 1


def _env(sess, tmp_path):
    projects, vault = tmp_path / "proj", tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    return projects, vault, State.load(tmp_path / "st.json")


def _grow(sess, *lines):
    with sess.open("a") as f:
        f.write("\n".join(lines) + "\n")


def _body(md):
    from claude_vault_sync.notes_meta import _FM
    return md[_FM.match(md).end():]


def test_resync_inserts_continuation_before_the_users_footer(sess, tmp_path):
    projects, vault, st = _env(sess, tmp_path)
    run_code_sync(projects, vault, st)
    note = next((vault / "conversations").glob("*/*/*.md"))
    note.write_text(note.read_text() + "\nRODAPÉ MEU\n")                 # texto depois do gerado (ou bloco do vault-link)
    _grow(sess, user("e agora?", "2026-12-01T10:05:00.000Z"), asst([{"type": "text", "text": "Feito."}], "2026-12-01T10:05:01.000Z"))
    run_code_sync(projects, vault, State.load(st.path))
    out = note.read_text()
    assert out.count("RODAPÉ MEU") == 1 and "Feito." in out and out.index("Feito.") < out.index("RODAPÉ MEU")
    assert out.count("conserta o login") == 1                             # nada duplicado
    assert "atualizada: 2026-12-01T07:05:01" in out                       # propriedade atualizada (UTC-3)


def test_resync_keeps_manual_edit_inside_generated_text_and_appends_at_end(sess, tmp_path):
    projects, vault, st = _env(sess, tmp_path)
    run_code_sync(projects, vault, st)
    note = next((vault / "conversations").glob("*/*/*.md"))
    note.write_text(note.read_text().replace("# Corrigir bug do login\n", "# Corrigir bug do login\n\nMINHA ANOTAÇÃO\n", 1))
    _grow(sess, user("e agora?", "2026-12-01T10:05:00.000Z"), asst([{"type": "text", "text": "Feito."}], "2026-12-01T10:05:01.000Z"))
    run_code_sync(projects, vault, State.load(st.path))
    out = note.read_text()
    assert out.count("MINHA ANOTAÇÃO") == 1 and out.count("conserta o login") == 1 and out.rstrip().endswith("Feito.")


def test_appended_note_equals_a_fresh_render_when_untouched(sess, tmp_path):
    """Também cobre a última mensagem do assistente crescendo por dentro (resultado de ferramenta + texto novo)."""
    projects, vault, st = _env(sess, tmp_path)
    run_code_sync(projects, vault, st)
    _grow(sess, asst([{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls", "description": "lista"}}], "2026-12-01T10:06:00.000Z"),
          line("user", timestamp="2026-12-01T10:06:01.000Z", message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "a\nb"}]}),
          asst([{"type": "text", "text": "Listei."}], "2026-12-01T10:06:02.000Z"))
    run_code_sync(projects, vault, State.load(st.path))
    note = next((vault / "conversations").glob("*/*/*.md"))
    assert _body(note.read_text()).rstrip("\n") == _body(to_markdown(session_to_conv(sess))).rstrip("\n")


def test_title_change_falls_back_to_full_rewrite_keeping_meta(sess, tmp_path):
    from claude_vault_sync.notes_meta import read_meta, set_meta
    projects, vault, st = _env(sess, tmp_path)
    run_code_sync(projects, vault, st)
    note = next((vault / "conversations").glob("*/*/*.md"))
    note.write_text(set_meta(note.read_text(), "dev", ["login"]))
    _grow(sess, line("ai-title", aiTitle="Outro título"), user("mais", "2026-12-01T10:07:00.000Z"), reply("2026-12-01T10:07:01.000Z"))
    run_code_sync(projects, vault, State.load(st.path))
    out = note.read_text()
    assert "# Outro título" in out and "# Corrigir bug do login" not in out and read_meta(out) == ("dev", ["login"])
    assert _body(out).rstrip("\n") == _body(to_markdown(session_to_conv(sess))).rstrip("\n")
    _grow(sess, user("e mais", "2026-12-01T10:08:00.000Z"), reply("2026-12-01T10:08:01.000Z"))      # e volta a anexar
    run_code_sync(projects, vault, State.load(st.path))
    assert note.read_text().count("# Outro título") == 1 and "e mais" in note.read_text()


def test_note_without_record_is_rewritten_once_then_appended(sess, tmp_path):
    projects, vault, st = _env(sess, tmp_path)
    run_code_sync(projects, vault, st)
    st2 = State.load(st.path)
    st2.data.pop("code_bodies", None)                                    # notas antigas não têm registro
    st2.save()
    _grow(sess, user("a", "2026-12-01T10:09:00.000Z"), reply("2026-12-01T10:09:01.000Z"))
    run_code_sync(projects, vault, State.load(st.path))
    assert State.load(st.path).data["code_bodies"][S]["n"] > 0
    note = next((vault / "conversations").glob("*/*/*.md"))
    assert _body(note.read_text()).rstrip("\n") == _body(to_markdown(session_to_conv(sess))).rstrip("\n")
