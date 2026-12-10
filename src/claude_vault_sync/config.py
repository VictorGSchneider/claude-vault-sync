import os
import stat
from pathlib import Path

SESSION_FILE = Path.home() / ".config/claude-vault-sync/session"
VAULT = Path(os.environ.get("CLAUDE_VAULT_DIR") or Path.home() / "Documents/claude-vault").expanduser()
CODE_PROJECTS = Path.home() / ".claude/projects"
STATE_FILE = Path.home() / ".local/state/claude-vault-sync/state.json"
TIMEZONE = os.environ.get("CLAUDE_VAULT_TZ", "").strip() or "America/Sao_Paulo"  # fuso das datas/horas das notas
MAX_FILE_BYTES = int(os.environ.get("CLAUDE_VAULT_MAX_FILE_MB") or 25) * 1_000_000  # por arquivo baixado
ENV_VAR = "CLAUDE_VAULT_SESSION_KEY"
RENEW_HINT = "Rode `claude-vault-session` e cole o novo sessionKey do claude.ai."


class AuthError(Exception):
    """Sessão ausente, com permissões frouxas ou expirada."""


def load_session_key(path: Path = SESSION_FILE) -> str:
    """CLAUDE_VAULT_SESSION_KEY (se definida e não vazia) tem prioridade; senão o arquivo 600."""
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        return env
    path = Path(path)
    if not path.is_file():
        raise AuthError(f"Sem sessionKey em {path}. {RENEW_HINT}")
    if stat.S_IMODE(os.stat(path).st_mode) != 0o600:
        raise AuthError(f"{path} deve ter permissão 600 (chmod 600).")
    key = path.read_text().strip()
    if not key:
        raise AuthError(f"{path} está vazio. {RENEW_HINT}")
    return key
