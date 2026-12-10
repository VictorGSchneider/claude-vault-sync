import argparse
import sys
from pathlib import Path

from . import config, ops
from .client import BlockedError
from .config import AuthError
from .notify import notify_session_expired
from .state import State


def _auto_tag(vault: Path) -> None:
    """Se o vault pede (`"auto": true` no .vault-link.json), classifica o que ficou pendente. Nunca derruba o sync."""
    from . import autotag
    from .linker import Config
    try:
        cfg = Config.carregar(vault)
        if cfg.auto:
            rep = autotag.auto_tag(vault, cfg)
            if rep["pendentes"]:
                print(autotag.summary(rep))
    except Exception as e:
        print(f"auto: falhou — {e}", file=sys.stderr)


def main(argv=None, *, vault=None, state_file=None, session_file=None, projects_dir=None) -> int:
    vault = Path(vault or config.VAULT)
    state_file = Path(state_file or config.STATE_FILE)
    session_file = Path(session_file or config.SESSION_FILE)
    projects_dir = Path(projects_dir or config.CODE_PROJECTS)
    ap = argparse.ArgumentParser(prog="claude-vault-sync")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="baixa conversas novas/atualizadas")
    run.add_argument("--limit", type=int, default=50)
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--code", action="store_true", help="sincroniza as sessões do Claude Code (não precisa de cookie)")
    mig = sub.add_parser("migrate", help="move Criada/Atualizada/UUID e Relacionadas das notas antigas para propriedades")
    mig.add_argument("--write", action="store_true", help="grava (padrão: só simula)")
    mig.add_argument("--backup-dir", type=Path, default=Path.home() / ".local/state/claude-vault-sync/backups")
    back = sub.add_parser("backfill", help="marca conversas antigas sem arquivos ou raciocínios para o próximo run")
    back.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    sub.add_parser("serve", help="servidor MCP (stdio)")
    a = ap.parse_args(argv)

    if a.cmd == "status":
        print(ops.status_text(vault, state_file, session_file))
        return 0
    if a.cmd == "backfill":
        from .files import mark_for_backfill
        n = mark_for_backfill(vault, State.load(state_file), dry_run=a.dry_run)
        print(f"{n} conversas a rebaixar" + (" (simulação)" if a.dry_run else
              f"; rode: claude-vault-sync run --limit {n}" if n else ""))
        return 0
    if a.cmd == "migrate":
        from .migrate import backup_conversations, migrate_vault
        if a.write:
            print(f"backup: {backup_conversations(vault, a.backup_dir)}")
        r = migrate_vault(vault, dry_run=not a.write, state_file=state_file)
        print(f"migração: {r['alteradas']} de {r['total']} notas alteradas, {r['renomeadas']} renomeadas")
        if not a.write:
            print("simulação: nada foi gravado (use --write)")
        return 0
    if a.cmd == "serve":
        from .server import build_server
        build_server().run()
        return 0
    if a.code:
        r, m = ops.do_code_sync(a.dry_run, vault, state_file, projects_dir)
        print(f"novas={r.new} atualizadas={r.updated} puladas={r.skipped} falhas={len(r.failed)}"
              f" | memória: novas={m.new} atualizadas={m.updated} iguais={m.skipped}")
        if not a.dry_run:
            _auto_tag(vault)
        return 1 if r.failed else 0
    try:
        r, m = ops.do_sync(a.limit, a.dry_run, vault, state_file, session_file)
    except AuthError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        print("Renove com: claude-vault-session", file=sys.stderr)
        notify_session_expired(State.load(state_file))
        return 2
    except BlockedError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 3
    print(f"novas={r.new} atualizadas={r.updated} puladas={r.skipped} falhas={len(r.failed)}"
          f" | memória: novas={m.new} atualizadas={m.updated} iguais={m.skipped}")
    if not a.dry_run:
        _auto_tag(vault)
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())
