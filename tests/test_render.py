import json

import pytest
import re
from pathlib import Path

from claude_vault_sync import config
from claude_vault_sync.render import filename, slugify, to_markdown

FIX = Path(__file__).parent / "fixtures"
# Fixtures reais ficam fora do git (dados pessoais); esses testes só rodam onde elas existem.
private = pytest.mark.skipif(not (FIX / "conversation_raw.json").exists(), reason="fixtures privadas ausentes")


def _conv():
    return json.loads((FIX / "conversation_raw.json").read_text())


def test_slugify_strips_accents_slashes_and_truncates():
    s = slugify("Análise: leis/PEC? 😀 " + "x" * 100)
    assert s.startswith("analise-leis-pec")
    assert len(s) <= 60
    assert "/" not in s and "😀" not in s


def test_empty_title_becomes_sem_titulo():
    assert slugify("") == "sem-titulo"


def test_empty_conversation_renders_header_only():
    conv = {
        "uuid": "76169565-aaaa-bbbb-cccc-dddddddddddd",
        "name": "",
        "created_at": "2026-11-30T05:00:00.000000Z",
        "updated_at": "2026-11-30T05:00:00.000000Z",
        "summary": "",
        "chat_messages": [],
    }
    md = to_markdown(conv)
    assert "# Sem título" in md
    assert "## 👤" not in md and "## 🤖" not in md
    assert filename(conv) == "2026-11-30_sem-titulo_76169565.md"


@private
def test_unknown_block_type_keeps_text_and_does_not_break():
    conv = _conv()
    conv["chat_messages"][1]["content"].append(
        {"type": "web_search_xyz", "text": "texto preservado", "input": {"q": "a"}}
    )
    md = to_markdown(conv)
    assert md.startswith("---\n")
    assert "texto preservado" in md


@private
def test_web_note_gets_origem_web_tag_and_code_does_not():
    web = to_markdown(_conv())
    assert "  - origem/web\n" in web and "origem/code" not in web
    code = dict(_conv(), projeto="meu-app")
    md = to_markdown(code)
    assert "  - origem/code\n" in md and "origem/web" not in md


SYNTH = {
    "uuid": "bbbbbbbb-0000-4000-8000-000000000001",
    "name": "Conversa de exemplo",
    "created_at": "2026-01-02T03:04:05.000000Z",
    "updated_at": "2026-01-02T03:10:00.000000Z",
    "summary": "Resumo de exemplo.",
    "chat_messages": [
        {"sender": "human", "created_at": "2026-01-02T03:04:06.000000Z",
         "content": [{"type": "text", "text": "Olá, faça X."}], "attachments": [],
         "files": [{"file_name": "nota.txt", "file_uuid": "cccccccc-0000-4000-8000-000000000002"}]},
        {"sender": "assistant", "created_at": "2026-01-02T03:04:10.000000Z", "attachments": [], "files": [],
         "content": [
             {"type": "thinking", "thinking": "Pensando.\n"},
             {"type": "text", "text": "Vou verificar."},
             {"type": "tool_use", "name": "view", "input": {"path": "/x"}, "message": "Ver arquivo"},
             {"type": "tool_result", "name": "view", "content": [{"type": "text", "text": "ok"}]},
             {"type": "text", "text": "Pronto."},
         ]},
    ],
}

SYNTH_MD = "\n".join([
    "---", "tags:", "  - tipo/conversa", "  - data/2026/01", "  - origem/web", "data: 2026-01-02", "origem: web",
    "criada: 2026-01-02T00:04:05", "atualizada: 2026-01-02T00:10:00",
    "uuid: bbbbbbbb-0000-4000-8000-000000000001", "---",
    "# Conversa de exemplo", "",
    "<details><summary>Resumo</summary>", "", "Resumo de exemplo.", "", "</details>", "", "---", "",
    "## 👤 Humano  ", "<sub>2026-01-02T00:04:06</sub>", "", "Olá, faça X.", "",
    "🖼️ Arquivo: nota.txt (cccccccc-0000-4000-8000-000000000002)", "",
    "## 🤖 Claude  ", "<sub>2026-01-02T00:04:10</sub>", "",
    "<details><summary>Raciocínio</summary>", "", "Pensando.", "", "</details>", "",
    "Vou verificar.", "",
    "> 🔧 **view** — Ver arquivo", '> `{"path": "/x"}`', "",
    "> ↳ resultado de **view** (1 item(ns))", "",
    "Pronto.", "",
])


def test_synthetic_conversation_renders_exact_format():
    assert to_markdown(SYNTH) == SYNTH_MD


def test_synthetic_filename_and_code_origin():
    assert filename(SYNTH) == "2026-01-02_conversa-de-exemplo_bbbbbbbb.md"
    md = to_markdown(dict(SYNTH, projeto="meu-app"))
    assert "  - origem/code\n" in md and "projeto: meu-app" in md and "origem/web" not in md
    assert "origem: code\n" in md and "origem: web" not in md


def test_metadata_goes_to_properties_in_local_time_with_seconds():
    conv = dict(SYNTH, created_at="2026-01-02T01:00:00.123456Z", updated_at="2026-03-04T15:30:59Z")
    md = to_markdown(conv)
    assert "criada: 2026-01-01T22:00:00\n" in md        # UTC-3: virou o dia anterior
    assert "atualizada: 2026-03-04T12:30:59\n" in md
    assert "uuid: bbbbbbbb-0000-4000-8000-000000000001\n" in md
    assert "**Criada" not in md and "**Atualizada" not in md and "**UUID" not in md
    assert md.split("\n---\n", 1)[1].startswith("# Conversa de exemplo\n\n<details>")  # corpo começa no título


def test_synthetic_unknown_block_keeps_text():
    conv = json.loads(json.dumps(SYNTH))
    conv["chat_messages"][1]["content"].append({"type": "tipo_novo", "text": "texto preservado"})
    assert "texto preservado" in to_markdown(conv)


LATE = dict(SYNTH, created_at="2026-03-01T01:30:00.000000Z", updated_at="2026-03-01T02:00:00Z",
            chat_messages=[{"sender": "human", "created_at": "2026-03-01T01:30:00.000000Z", "content": [{"type": "text", "text": "oi"}],
                            "attachments": [], "files": []}])


def test_everything_follows_local_date_not_utc():
    """01:30Z de 1º de março é 22:30 de 28/fev em UTC-3: dia, mês, pasta, nome, tag e <sub> acompanham."""
    from claude_vault_sync.render import rel_path
    md = to_markdown(LATE)
    assert "  - data/2026/02\n" in md and "data: 2026-02-28\n" in md and "criada: 2026-02-28T22:30:00\n" in md
    assert "<sub>2026-02-28T22:30:00</sub>" in md and "Z</sub>" not in md
    assert filename(LATE).startswith("2026-02-28_")
    assert rel_path(LATE) == "conversations/2026/02/" + filename(LATE)


def test_timezone_is_configurable(monkeypatch):
    monkeypatch.setattr(config, "TIMEZONE", "UTC")
    md = to_markdown(LATE)
    assert "criada: 2026-03-01T01:30:00\n" in md and "data: 2026-03-01\n" in md and filename(LATE).startswith("2026-03-01_")


def test_reasoning_uses_summaries_when_text_is_hidden_and_omits_empty_blocks():
    from claude_vault_sync.render import _block
    s = {"type": "thinking", "thinking": "", "summaries": [{"summary": "Primeiro."}, {"summary": "Depois."}]}
    assert _block(s, {}) == "<details><summary>Raciocínio</summary>\n\n- Primeiro.\n- Depois.\n\n</details>"
    assert "texto inteiro" in _block(dict(s, thinking="texto inteiro"), {})
    assert _block({"type": "thinking", "thinking": "", "summaries": []}, {}) is None
