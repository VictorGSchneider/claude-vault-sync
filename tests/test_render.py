import json

import pytest
import re
from pathlib import Path

from claude_vault_sync.render import filename, slugify, to_markdown

FIX = Path(__file__).parent / "fixtures"
# Fixtures reais ficam fora do git (dados pessoais); esses testes só rodam onde elas existem.
private = pytest.mark.skipif(not (FIX / "conversation_raw.json").exists(), reason="fixtures privadas ausentes")


def _strip_tema(md: str) -> str:
    md = re.sub(r"^tema: .*\n", "", md, count=1, flags=re.M)
    return re.sub(r"^  - tema/.*\n", "", md, count=1, flags=re.M)


def _conv():
    return json.loads((FIX / "conversation_raw.json").read_text())


@private
def test_to_markdown_matches_existing_export():
    expected = _strip_tema((FIX / "expected.md").read_text())
    got = to_markdown(_conv()).replace("  - origem/web\n", "", 1)  # export antigo não tinha origem
    assert got == expected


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
    "---", "tags:", "  - tipo/conversa", "  - data/2026/01", "  - origem/web", "data: 2026-01-02", "---",
    "# Conversa de exemplo", "",
    "- **Criada:** 2026-01-02T03:04:05.000000Z",
    "- **Atualizada:** 2026-01-02T03:10:00.000000Z",
    "- **UUID:** bbbbbbbb-0000-4000-8000-000000000001", "",
    "<details><summary>Resumo</summary>", "", "Resumo de exemplo.", "", "</details>", "", "---", "",
    "## 👤 Humano  ", "<sub>2026-01-02T03:04:06.000000Z</sub>", "", "Olá, faça X.", "",
    "🖼️ Arquivo: nota.txt (cccccccc-0000-4000-8000-000000000002)", "",
    "## 🤖 Claude  ", "<sub>2026-01-02T03:04:10.000000Z</sub>", "",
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


def test_synthetic_unknown_block_keeps_text():
    conv = json.loads(json.dumps(SYNTH))
    conv["chat_messages"][1]["content"].append({"type": "tipo_novo", "text": "texto preservado"})
    assert "texto preservado" in to_markdown(conv)
