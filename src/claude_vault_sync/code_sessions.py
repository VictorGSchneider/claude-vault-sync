import hashlib
import json
from pathlib import Path

from .notes_meta import _FM, keep_meta, set_props
from .render import local_iso, rel_path, to_markdown
from .state import State
from .sync import SyncReport, _atomic_write, update_index

TITLE_MAX = 60


def _lines(path: Path):
    for raw in path.read_text().splitlines():
        try:
            yield json.loads(raw)
        except ValueError:
            continue


def _human_text(content) -> str | None:
    if isinstance(content, str):
        return content
    texts = [b.get("text", "") for b in content if b.get("type") == "text"]
    return "\n\n".join(t for t in texts if t) or None


def session_to_conv(path: Path) -> dict | None:
    """Converte um .jsonl de sessão do Claude Code no dict que render.to_markdown entende."""
    msgs: list[dict] = []
    names: dict[str, str] = {}
    title = first_prompt = cwd = sid = None
    first_ts = last_ts = None
    for o in _lines(Path(path)):
        t = o.get("type")
        if t == "ai-title":
            title = o.get("aiTitle") or title
            continue
        if t not in ("user", "assistant") or o.get("isSidechain"):
            continue
        ts, m = o.get("timestamp"), o.get("message") or {}
        sid = sid or o.get("sessionId")
        content = m.get("content")
        if t == "user":
            if o.get("isMeta"):
                continue
            if isinstance(content, list) and any(b.get("type") == "tool_result" for b in content):
                tgt = msgs[-1]["content"] if msgs and msgs[-1]["sender"] == "assistant" else None
                for b in content:
                    if b.get("type") != "tool_result" or tgt is None:
                        continue
                    c = b.get("content")
                    c = c if isinstance(c, list) else ([c] if c else [])
                    tgt.append({"type": "tool_result", "name": names.get(b.get("tool_use_id"), "?"), "content": c})
                continue
            text = _human_text(content or "")
            if not text or text.startswith("<local-command-caveat>"):
                continue
            cwd = cwd or o.get("cwd")
            if not text.lstrip().startswith("<"):
                first_prompt = first_prompt or text
            msgs.append({"sender": "human", "created_at": ts,
                         "content": [{"type": "text", "text": text}], "attachments": [], "files": []})
        else:
            blocks = []
            for b in content if isinstance(content, list) else []:
                bt = b.get("type")
                if bt == "thinking":
                    if (b.get("thinking") or "").strip():
                        blocks.append({"type": "thinking", "thinking": b["thinking"]})
                elif bt == "text":
                    if (b.get("text") or "").strip():
                        blocks.append({"type": "text", "text": b["text"]})
                elif bt == "tool_use":
                    names[b.get("id")] = b.get("name", "?")
                    blocks.append({"type": "tool_use", "name": b.get("name", "?"), "input": b.get("input", {}),
                                   "message": (b.get("input") or {}).get("description", "")})
                elif bt == "image":
                    blocks.append({"type": "text", "text": "🖼️ [imagem]"})
            if not blocks:
                continue
            if msgs and msgs[-1]["sender"] == "assistant":
                msgs[-1]["content"].extend(blocks)
            else:
                msgs.append({"sender": "assistant", "created_at": ts, "content": blocks,
                             "attachments": [], "files": []})
        first_ts = first_ts or ts
        last_ts = ts or last_ts
    if not any(m["sender"] == "human" for m in msgs) or not any(m["sender"] == "assistant" for m in msgs) or not sid:
        return None
    name = title or " ".join((first_prompt or "").split())[:TITLE_MAX] or ""
    return {
        "uuid": sid, "name": name, "created_at": first_ts, "updated_at": last_ts,
        "summary": "", "chat_messages": msgs, "projeto": (Path(cwd).name if cwd else "") or "code",
    }


def _split(md: str) -> tuple[str, str]:
    m = _FM.match(md)
    return (md[:m.end()], md[m.end():]) if m else ("", md)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _write_session_note(path: Path, conv: dict, rec: dict | None) -> dict:
    """Grava a nota de uma sessão e devolve o registro {n, sha} do corpo gerado.

    Se o corpo já gravado (registrado pelo tamanho e hash) é um prefixo do novo, só a continuação é inserida no ponto
    em que o texto gerado terminava: anotações do usuário e blocos do vault-link ficam onde estão. Se o histórico
    mudou (título novo, sessão reescrita) ou não há registro, a nota é regerada (preservando tema, palavras e links).
    """
    text = to_markdown(conv)
    new_body = _split(text)[1].rstrip("\n")
    if path.exists() and rec and len(new_body) >= rec["n"] and _sha(new_body[:rec["n"]]) == rec["sha"]:
        head, cur = _split(path.read_text())
        if _sha(cur[:rec["n"]]) == rec["sha"]:  # o usuário não mexeu no que foi gerado: insere no ponto exato
            out = head + cur[:rec["n"]] + new_body[rec["n"]:] + cur[rec["n"]:]
        else:                                   # mexeu: a continuação vai para o fim, nada é perdido
            out = path.read_text().rstrip("\n") + new_body[rec["n"]:] + "\n"
        out = set_props(out, {"atualizada": local_iso(conv["updated_at"])})
    else:
        out = keep_meta(path.read_text(), text) if path.exists() else text
    _atomic_write(path, out)
    return {"n": len(new_body), "sha": _sha(new_body)}


def run_code_sync(projects_dir: Path, vault: Path, state: State, dry_run: bool = False) -> SyncReport:
    rep, touched = SyncReport(), []
    mt = state.data.setdefault("code_mtimes", {})
    for f in sorted(Path(projects_dir).glob("*/*.jsonl")):
        mtime = f.stat().st_mtime
        if mt.get(str(f)) == mtime:
            rep.skipped += 1
            continue
        try:
            conv = session_to_conv(f)
        except Exception:
            rep.failed.append(f.stem)
            continue
        if conv is None:
            mt[str(f)] = mtime
            rep.skipped += 1
            continue
        known = state.get(conv["uuid"])
        rel = state.path_of(conv["uuid"]) or rel_path(conv)
        if dry_run:
            rep.new += not known
            rep.updated += bool(known)
            continue
        try:
            bodies = state.data.setdefault("code_bodies", {})
            bodies[conv["uuid"]] = _write_session_note(Path(vault) / rel, conv, bodies.get(conv["uuid"]))
        except Exception:
            rep.failed.append(conv["uuid"])
            continue
        state.set(conv["uuid"], conv["updated_at"], rel)
        mt[str(f)] = mtime
        state.save()
        touched.append((conv, rel))
        rep.new += not known
        rep.updated += bool(known)
    if not dry_run:
        state.save()
        if touched:
            update_index(vault, touched)
    return rep
