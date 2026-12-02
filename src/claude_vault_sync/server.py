from mcp.server.mcpserver import MCPServer

from . import config, ops, vault as vault_mod
from .client import BlockedError
from .config import AuthError
from .notify import notify_session_expired
from .state import State


def build_server() -> MCPServer:
    mcp = MCPServer("claude-vault")

    @mcp.tool()
    def sync_conversations(limit: int = 20, dry_run: bool = True) -> str:
        """Baixa do claude.ai conversas novas/atualizadas para o vault. dry_run=True só mostra o que faria."""
        try:
            r, m = ops.do_sync(limit, dry_run, config.VAULT, config.STATE_FILE, config.SESSION_FILE)
        except AuthError as e:
            notify_session_expired(State.load(config.STATE_FILE))
            return f"Sessão expirada: {e}"
        except BlockedError as e:
            return f"Bloqueado pelo Cloudflare: {e}"
        modo = "simulação" if dry_run else "gravado"
        return (f"[{modo}] novas={r.new} atualizadas={r.updated} puladas={r.skipped} falhas={len(r.failed)}"
                f" | memória: novas={m.new} atualizadas={m.updated} iguais={m.skipped}")

    @mcp.tool()
    def sync_code_sessions(dry_run: bool = True) -> str:
        """Importa as sessões e a memória do Claude Code (~/.claude/projects) para o vault. dry_run=True só mostra o que faria."""
        r, m = ops.do_code_sync(dry_run, config.VAULT, config.STATE_FILE, config.CODE_PROJECTS)
        modo = "simulação" if dry_run else "gravado"
        return (f"[{modo}] sessões: novas={r.new} atualizadas={r.updated} puladas={r.skipped} falhas={len(r.failed)}"
                f" | memória: novas={m.new} atualizadas={m.updated} iguais={m.skipped}")

    @mcp.tool()
    def sync_status() -> str:
        """Mostra contagem do vault, estado do sync e se há sessionKey."""
        return ops.status_text(config.VAULT, config.STATE_FILE, config.SESSION_FILE)

    @mcp.tool()
    def search_vault(query: str, limit: int = 20) -> list[dict]:
        """Busca texto nas conversas do vault (título e corpo)."""
        return vault_mod.search(config.VAULT, query, limit)

    @mcp.tool()
    def read_conversation(ref: str) -> str:
        """Lê uma conversa por UUID (8+ caracteres) ou caminho relativo dentro de conversations/."""
        return vault_mod.read(config.VAULT, ref)

    return mcp
