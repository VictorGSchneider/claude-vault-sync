import http.server
import threading

import pytest

from claude_vault_sync.client import ClaudeClient
from claude_vault_sync.config import AuthError, load_session_key


def test_load_session_key_rejects_loose_permissions(tmp_path):
    f = tmp_path / "session"
    f.write_text("sk-ant-sid01-abc\n")
    f.chmod(0o644)
    with pytest.raises(AuthError):
        load_session_key(f)


def test_load_session_key_missing_file(tmp_path):
    with pytest.raises(AuthError):
        load_session_key(tmp_path / "nope")


def test_load_session_key_ok(tmp_path):
    f = tmp_path / "session"
    f.write_text("sk-ant-sid01-abc\n")
    f.chmod(0o600)
    assert load_session_key(f) == "sk-ant-sid01-abc"


def _serve(status):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.mark.parametrize("status", [401, 403])
def test_client_maps_401_403_to_autherror(status):
    srv = _serve(status)
    try:
        c = ClaudeClient("sk-ant-sid01-abc", base_url=f"http://127.0.0.1:{srv.server_port}/api", pause=0)
        with pytest.raises(AuthError):
            c.get_org_id()
    finally:
        srv.shutdown()


def test_env_var_overrides_file(tmp_path, monkeypatch):
    f = tmp_path / "session"
    f.write_text("sk-ant-sid01-doarquivo\n")
    f.chmod(0o600)
    monkeypatch.setenv("CLAUDE_VAULT_SESSION_KEY", "sk-ant-sid01-doambiente")
    assert load_session_key(f) == "sk-ant-sid01-doambiente"


def test_env_var_works_without_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_VAULT_SESSION_KEY", "sk-ant-sid01-doambiente")
    assert load_session_key(tmp_path / "nao-existe") == "sk-ant-sid01-doambiente"


def test_blank_env_var_falls_back_to_file(tmp_path, monkeypatch):
    f = tmp_path / "session"
    f.write_text("sk-ant-sid01-doarquivo\n")
    f.chmod(0o600)
    monkeypatch.setenv("CLAUDE_VAULT_SESSION_KEY", "   ")
    assert load_session_key(f) == "sk-ant-sid01-doarquivo"
