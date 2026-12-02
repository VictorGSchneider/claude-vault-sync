import re
from pathlib import Path

from .sync import SyncReport, _atomic_write

_FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def project_name(dirname: str, home: Path | None = None) -> str:
    """Nome legível da pasta de projeto do Claude Code (que é o caminho com '/' trocado por '-')."""
    prefix = str(home or Path.home()).replace("/", "-")
    return dirname.removeprefix(prefix).lstrip("-") or "home"


def _mirror_text(src: str, fonte: str) -> str:
    extra = ["tags:", "  - tipo/memoria", "  - origem/code", f"fonte: {fonte}"]
    m = _FM.match(src)
    if not m:
        return "---\n" + "\n".join(extra) + "\n---\n" + src
    fm = m.group(1)
    if "\ntags:" in "\n" + fm:  # já tem tags: só acrescenta a origem
        extra = [f"fonte: {fonte}"]
        if "origem/code" not in fm:
            fm += "\n  - origem/code"
    return "---\n" + fm + "\n" + "\n".join(extra) + "\n---\n" + src[m.end():]


def run_memory_sync(projects_dir: Path, vault: Path, dry_run: bool = False, home: Path | None = None) -> SyncReport:
    """Espelha ~/.claude/projects/*/memory/*.md em vault/memory/code/<projeto>/ (um sentido; nunca apaga)."""
    rep = SyncReport()
    for f in sorted(Path(projects_dir).glob("*/memory/*.md")):
        d = f.parent.parent.name
        fonte = f"~/.claude/projects/{d}/memory/{f.name}"
        out = Path(vault) / "memory" / "code" / project_name(d, home) / f.name
        text = _mirror_text(f.read_text(), fonte)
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
