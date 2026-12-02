import subprocess
import time

from .state import State

TITLE = "Sessão do claude.ai expirou"
BODY = "O sync do claude-vault parou. Rode: claude-vault-session"
EVERY = 24 * 3600


def notify_session_expired(state: State) -> bool:
    last = state.data.get("last_expired_notice", 0)
    if time.time() - last < EVERY:
        return False
    try:
        subprocess.run(
            ["notify-send", "-u", "critical", "-a", "claude-vault-sync", TITLE, BODY],
            check=False, timeout=10,
        )
    except (FileNotFoundError, subprocess.SubprocessError):
        return False
    state.data["last_expired_notice"] = time.time()
    state.save()
    return True
