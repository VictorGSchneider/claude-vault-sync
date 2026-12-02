from pathlib import Path

from .render import slugify
from .sync import SyncReport, _atomic_write

BASE = Path("memory/web")


def _note(title: str, body: str, tags: list[str], extra: list[str]) -> str:
    fm = ["---", "tags:", "  - tipo/memoria", "  - origem/web", *[f"  - {t}" for t in tags], *extra, "---"]
    return "\n".join(fm) + f"\n# {title}\n\n{body.strip()}\n"


def _controls_body(controls: list[str]) -> str:
    return "\n\n".join(f"## Controle {i}\n\n{c.strip()}" for i, c in enumerate(controls, 1))


def _notes_for(mem: dict, scope_tag: str, label: str, fonte: str, extra: list[str]) -> list[tuple[str, str]]:
    out = []
    src = [f"fonte: {fonte}"]
    if (mem.get("memory") or "").strip():
        upd = [f"atualizada: {mem['updated_at']}"] if mem.get("updated_at") else []
        out.append(("Memória.md", _note(f"Memória — {label}", mem["memory"], [scope_tag, "memoria/conteudo"],
                                         extra + upd + src)))
    if mem.get("controls"):
        ver = [f"versao: {mem['controls_version']}"] if mem.get("controls_version") else []
        out.append(("Controles.md", _note(f"Controles de memória — {label}", _controls_body(mem["controls"]),
                                           [scope_tag, "memoria/controles"], extra + ver + src)))
    return out


def run_web_memory_sync(client, org: str, vault: Path, dry_run: bool = False) -> SyncReport:
    """Memória e controles do claude.ai (conta + projetos) -> vault/memory/web/. Um sentido; nunca apaga."""
    rep = SyncReport()
    jobs: list[tuple[Path, str]] = []
    acc = client.get_memory(org)
    for fn, text in _notes_for(acc, "memoria/conta", "conta", "claude.ai /memory (conta)", []):
        jobs.append((BASE / "conta" / fn, text))
    for p in client.list_projects(org):
        mem = client.get_memory(org, p["uuid"])
        slug = slugify(p["name"])
        extra = [f"projeto: {p['name']}", f"projeto_uuid: {p['uuid']}"]
        for fn, text in _notes_for(mem, "memoria/projeto", p["name"], "claude.ai /memory?project_uuid", extra):
            text = text.replace("  - memoria/projeto\n", f"  - memoria/projeto\n  - projeto/{slug}\n", 1)
            jobs.append((BASE / "projetos" / slug / fn, text))
    for rel, text in jobs:
        out = Path(vault) / rel
        if out.exists():
            if out.read_text() == text:
                rep.skipped += 1
                continue
            rep.updated += 1
        else:
            rep.new += 1
        if not dry_run:
            _atomic_write(out, text)
    return rep
