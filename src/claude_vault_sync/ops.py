from pathlib import Path

from . import config
from .client import ClaudeClient
from .state import State
from .sync import run_sync


def do_sync(limit: int, dry_run: bool, vault: Path, state_file: Path, session_file: Path, client=None):
    """Conversas + memória/controles do claude.ai. Levanta AuthError/BlockedError; quem chama decide como avisar.
    Devolve (relatório das conversas, relatório da memória)."""
    from .web_memory import run_web_memory_sync
    client = client or ClaudeClient(config.load_session_key(session_file))
    r = run_sync(client, vault, State.load(state_file), limit=limit, dry_run=dry_run)
    m = run_web_memory_sync(client, client.get_org_id(), vault, dry_run=dry_run)
    return r, m


def status_text(vault: Path, state_file: Path, session_file: Path) -> str:
    n = len(list((Path(vault) / "conversations").glob("*/*/*.md")))
    st = State.load(state_file)
    try:
        config.load_session_key(session_file)
        sess = "presente (validade só é testada no sync)"
    except config.AuthError as e:
        sess = f"ausente ou inválida — {e}"
    return (
        f"{n} conversas no vault | {len(st.data['conversations'])} no estado\n"
        f"sessão: {sess}\n"
        f"último aviso de expiração: {st.data.get('last_expired_notice', 'nunca')}"
    )


def do_code_sync(dry_run: bool, vault: Path, state_file: Path, projects_dir: Path):
    """Sessões do Code + espelho da memória do Code. Devolve (relatório das sessões, relatório da memória)."""
    from .code_sessions import run_code_sync
    from .memory_sync import run_memory_sync
    sessions = run_code_sync(projects_dir, vault, State.load(state_file), dry_run=dry_run)
    memory = run_memory_sync(projects_dir, vault, dry_run=dry_run)
    return sessions, memory
