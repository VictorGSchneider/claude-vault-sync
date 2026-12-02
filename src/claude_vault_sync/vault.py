import re
from pathlib import Path

_TITLE = re.compile(r"^# (.*)$", re.M)


def _notes(vault: Path):
    return sorted((Path(vault) / "conversations").glob("*/*/*.md"), reverse=True)


def search(vault: Path, query: str, limit: int = 20) -> list[dict]:
    q = query.strip().lower()
    if not q:
        return []
    out = []
    for p in _notes(vault):
        text = p.read_text()
        i = text.lower().find(q)
        if i < 0:
            continue
        m = _TITLE.search(text)
        a, b = max(0, i - 80), min(len(text), i + len(q) + 80)
        out.append({
            "path": str(p.relative_to(vault)),
            "title": m.group(1) if m else p.stem,
            "date": p.name[:10],
            "snippet": " ".join(text[a:b].split()),
        })
        if len(out) >= limit:
            break
    return out


def read(vault: Path, ref: str) -> str:
    vault = Path(vault).resolve()
    root = (vault / "conversations").resolve()
    ref = ref.strip()
    cand = (vault / ref).resolve()
    if "/" in ref or ref.endswith(".md"):
        if not cand.is_relative_to(root) or not cand.is_file():
            raise ValueError(f"Caminho fora de conversations/ ou inexistente: {ref}")
        return cand.read_text()
    prefix = ref.lower()[:8]
    if len(prefix) < 8:
        raise ValueError("Informe ao menos 8 caracteres do UUID.")
    hits = [p for p in root.glob("*/*/*.md") if p.stem.rsplit("_", 1)[-1] == prefix]
    if not hits:
        raise ValueError(f"Conversa não encontrada: {ref}")
    return hits[0].read_text()
