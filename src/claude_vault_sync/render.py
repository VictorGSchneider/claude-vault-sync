import json
import re
import unicodedata
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import config

TOOL_JSON_MAX = 300
SLUG_MAX = 60
EMPTY_TITLE = "Sem título"


def slugify(title: str) -> str:
    s = unicodedata.normalize("NFKD", title or "")
    s = s.encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:SLUG_MAX].strip("-")
    return s or "sem-titulo"


def local_dt(utc: str) -> datetime:
    """'2026-12-02T16:35:47.026Z' (UTC, como a API devolve) -> datetime no fuso configurado."""
    d = datetime.fromisoformat(utc.replace("Z", "+00:00"))
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(ZoneInfo(config.TIMEZONE))


def local_iso(utc: str) -> str:
    return local_dt(utc).strftime("%Y-%m-%dT%H:%M:%S")


def local_date(utc: str) -> str:
    return local_dt(utc).strftime("%Y-%m-%d")


def rel_path(conv: dict) -> str:
    d = local_date(conv["created_at"])
    return f"conversations/{d[:4]}/{d[5:7]}/{filename(conv)}"


def filename(conv: dict) -> str:
    return f"{local_date(conv['created_at'])}_{slugify(conv.get('name', ''))}_{conv['uuid'][:8]}.md"


def _tool_use(b: dict) -> str:
    head = f"> 🔧 **{b.get('name', '?')}**"
    if b.get("message"):
        head += f" — {b['message']}"
    raw = json.dumps(b.get("input", {}), ensure_ascii=False)
    if len(raw) > TOOL_JSON_MAX:
        raw = raw[:TOOL_JSON_MAX] + "…"
    return f"{head}\n> `{raw}`"


def _block(b: dict, links: dict) -> str | None:
    t = b.get("type")
    if t == "tool_result" and b.get("name") == "present_files":
        made = [links[x["file_path"]] for x in b.get("content") or [] if x.get("file_path") in links]
        if made:
            return "\n\n".join(f"**Gerado:** {x}" for x in made)
    if t == "text":
        return (b.get("text") or "").strip("\n") or None
    if t == "thinking":
        # nas conversas novas o texto vem oculto: a API só entrega os resumos
        body = (b.get("thinking") or "").strip() or "\n".join(
            f"- {s['summary'].strip()}" for s in b.get("summaries") or [] if (s.get("summary") or "").strip())
        if not body:
            return None
        return f"<details><summary>Raciocínio</summary>\n\n{body}\n\n</details>"
    if t == "tool_use":
        return _tool_use(b)
    if t == "tool_result":
        n = len(b.get("content") or [])
        return f"> ↳ resultado de **{b.get('name', '?')}** ({n} item(ns))"
    return (b.get("text") or "").strip("\n") or None  # tipo desconhecido: preserva o texto


def attachment_name(a: dict) -> str:
    return a.get("file_name") or "sem-nome"


def _message(m: dict, stem: str, links: dict) -> str:
    who = "## 👤 Humano" if m["sender"] == "human" else "## 🤖 Claude"
    blocks = [_block(b, links) for b in m.get("content") or []]
    for a in m.get("attachments") or []:
        n = attachment_name(a)
        lines = len((a.get("extracted_content") or "").splitlines())
        blocks.append(f"**Anexo:** [[attachments/{stem}/{n}|{n}]] · {lines} linhas")
    for f in m.get("files") or []:
        link = links.get(f.get("file_uuid"))
        blocks.append(link or f"🖼️ Arquivo: {f.get('file_name', '')} ({f.get('file_uuid', '')})")
    body = "\n\n".join(x for x in blocks if x)
    if not body and m.get("text"):
        body = m["text"].strip("\n")
    return f"{who}  \n<sub>{local_iso(m['created_at'])}</sub>\n\n{body}".rstrip("\n")


def to_markdown(conv: dict, links: dict | None = None) -> str:
    created = local_date(conv["created_at"])
    title = conv.get("name") or EMPTY_TITLE
    projeto = conv.get("projeto")
    origem = "code" if projeto else "web"
    out = [
        "---",
        "tags:",
        "  - tipo/conversa",
        f"  - data/{created[:4]}/{created[5:7]}",
        f"  - origem/{origem}",
        f"data: {created}",
        f"origem: {origem}",
        *([f"projeto: {projeto}"] if projeto else []),
        f"criada: {local_iso(conv['created_at'])}",
        f"atualizada: {local_iso(conv['updated_at'])}",
        f"uuid: {conv['uuid']}",
        "---",
        f"# {title}",
        "",
    ]
    head = "\n".join(out) + "\n"
    summary = (conv.get("summary") or "").strip()
    if summary:
        head += f"<details><summary>Resumo</summary>\n\n{summary}\n\n</details>\n\n"
    head += "---\n\n"
    stem = filename(conv)[:-3]
    msgs = "\n\n".join(_message(m, stem, links or {}) for m in conv.get("chat_messages") or [])
    return head + (msgs + "\n" if msgs else "")
