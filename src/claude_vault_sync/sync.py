import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .config import AuthError
from .client import BlockedError
from .render import EMPTY_TITLE, attachment_name, filename, to_markdown
from .state import State

INDEX_NAME = "Conversations Index.md"
INDEX_HEAD = (
    "# Conversas\n\n"
    "Uma por arquivo, em `AAAA/MM/`. Do mais recente para o mais antigo. "
    "O número é a quantidade de mensagens (0 = vazia no export).\n\n"
)
_UUID = re.compile(r"^- \*\*UUID:\*\* (\S+)", re.M)
_UPD = re.compile(r"^- \*\*Atualizada:\*\* (\S+)", re.M)
_CRE = re.compile(r"^- \*\*Criada:\*\* (\S+)", re.M)
_TITLE = re.compile(r"^# (.*)$", re.M)


@dataclass
class SyncReport:
    new: int = 0
    updated: int = 0
    skipped: int = 0
    failed: list = field(default_factory=list)


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s)


def is_empty(conv: dict) -> bool:
    """Sem nada que valha uma nota: nenhuma mensagem com texto, bloco, anexo ou arquivo nomeado."""
    for m in conv.get("chat_messages") or []:
        for b in m.get("content") or []:
            if b.get("type") != "text" or (b.get("text") or "").strip():
                return False
        if (m.get("text") or "").strip() or m.get("attachments"):
            return False
        if any(f.get("file_name") for f in m.get("files") or []):
            return False
    return True


def _atomic_write(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def _notes(vault: Path):
    return sorted((vault / "conversations").glob("*/*/*.md"))


def _scan(vault: Path) -> dict:
    found = {}
    for p in _notes(vault):
        head = p.read_text()[:1500]
        u, upd = _UUID.search(head), _UPD.search(head)
        if u and upd:
            found[u.group(1)] = (str(p.relative_to(vault)), upd.group(1))
    return found


def _keep_tema(old: str, new: str) -> str:
    m = re.search(r"^tema: (.+)$", old, re.M)
    if not m:
        return new
    t = m.group(1).strip()
    return new.replace("---\ntags:\n", f"---\ntema: {t}\ntags:\n  - tema/{t}\n", 1)


def _write_attachments(vault: Path, conv: dict, stem: str) -> None:
    c = conv["created_at"]
    seen: dict[str, int] = {}
    for m in conv.get("chat_messages") or []:
        for a in m.get("attachments") or []:
            text = a.get("extracted_content")
            if not text:
                continue
            name = attachment_name(a).replace("/", "_")
            seen[name] = seen.get(name, 0) + 1
            fn = name if seen[name] == 1 else f"{name} ({seen[name]})"
            title = conv.get("name") or EMPTY_TITLE
            body = (
                f"---\ntags:\n  - tipo/anexo\n  - data/{c[:4]}/{c[5:7]}\ndata: {c[:10]}\n---\n"
                f"# {name}\n\nAnexo da conversa [[conversations/{c[:4]}/{c[5:7]}/{stem}|{title}]]"
                f" · {len(text.splitlines())} linhas · {len(text)} caracteres\n\n```\n{text}\n```\n"
            )
            _atomic_write(vault / "attachments" / stem / f"{fn}.md", body)


def run_sync(client, vault: Path, state: State, limit: int = 50, dry_run: bool = False) -> SyncReport:
    vault = Path(vault)
    rep = SyncReport()
    for uuid, (rel, upd) in _scan(vault).items():
        if state.get(uuid) is None:
            state.set(uuid, upd, rel)
    org = client.get_org_id()
    convs = sorted(client.list_conversations(org), key=lambda c: _ts(c["updated_at"]), reverse=True)
    fetched = 0
    touched = []
    for meta in convs:
        uuid, known = meta["uuid"], state.get(meta["uuid"])
        if known and _ts(known) >= _ts(meta["updated_at"]):
            rep.skipped += 1
            continue
        if fetched >= limit:
            continue
        fetched += 1
        if dry_run:
            rep.updated += bool(known)
            rep.new += not known
            continue
        try:
            conv = client.get_conversation(org, uuid)
            if is_empty(conv):
                state.set(uuid, meta["updated_at"], "")
                state.save()
                rep.skipped += 1
                continue
            rel = state.path_of(uuid) or f"conversations/{conv['created_at'][:4]}/{conv['created_at'][5:7]}/{filename(conv)}"
            path = vault / rel
            text = to_markdown(conv)
            if path.exists():
                old = path.read_text()
                if uuid not in old:
                    raise FileExistsError(f"{rel} pertence a outra conversa")
                text = _keep_tema(old, text)
            _atomic_write(path, text)
            _write_attachments(vault, conv, path.stem)
        except (AuthError, BlockedError):
            raise
        except Exception:
            rep.failed.append(uuid)
            continue
        state.set(uuid, meta["updated_at"], rel)
        state.save()
        touched.append((conv, rel))
        rep.updated += bool(known)
        rep.new += not known
    if not dry_run:
        state.save()
        if touched:
            update_index(vault, touched)
    return rep


def _entry(conv: dict, rel: str) -> str:
    p = Path(rel)
    n = len(conv.get("chat_messages") or [])
    title = conv.get("name") or EMPTY_TITLE
    return f"- {p.name[:10]} — [{title}]({p.parent.parent.name}/{p.parent.name}/{p.name}) · {n}"


def update_index(vault: Path, entries: list) -> None:
    """Insere/substitui só as linhas de `entries` [(conv, relpath)]; preserva o resto."""
    path = Path(vault) / "conversations" / INDEX_NAME
    text = path.read_text() if path.is_file() else INDEX_HEAD
    head, _, rest = text.partition("\n## ")
    months: dict[str, list[str]] = {}
    for block in (("## " + rest).split("\n## ") if rest else []):
        block = block.removeprefix("## ")
        title, _, body = block.partition("\n")
        months[title.strip()] = [l for l in body.splitlines() if l.startswith("- ")]
    for conv, rel in entries:
        p = Path(rel)
        month, name = f"{p.parent.parent.name}-{p.parent.name}", p.name
        lines = [l for l in months.get(month, []) if f"/{name})" not in l]
        months[month] = [_entry(conv, rel)] + lines
    out = [head if head.endswith("\n") else head + "\n"]
    for month in sorted(months, reverse=True):
        lines = sorted(months[month], key=lambda l: l[2:12], reverse=True)  # estável
        out.append(f"\n## {month}\n\n" + "".join(l + "\n" for l in lines))
    _atomic_write(path, "".join(out))
