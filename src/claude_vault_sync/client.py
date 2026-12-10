import time
from urllib.parse import urlsplit

from curl_cffi import requests

from .config import RENEW_HINT, AuthError

BASE = "https://claude.ai/api"


class BlockedError(Exception):
    """Cloudflare/WAF barrou a requisição (não é problema de sessão)."""


class FileUnavailable(Exception):
    """O arquivo não existe mais ou não pode ser baixado (não adianta tentar de novo)."""


class FileTooBig(Exception):
    """Passa do tamanho máximo configurado."""


class ClaudeClient:
    """Cliente somente-leitura (GET) da API interna do claude.ai."""

    def __init__(self, session_key: str, base_url: str = BASE, pause: float = 1.0):
        self._base = base_url.rstrip("/")
        self._pause = pause
        self._http = requests.Session(impersonate="chrome")
        self._http.headers.update(
            {"Cookie": f"sessionKey={session_key}", "Accept": "application/json"}
        )
        self._last = 0.0

    def _get(self, path: str):
        wait = self._pause - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        r = self._http.get(f"{self._base}/{path.lstrip('/')}", timeout=30)
        self._last = time.monotonic()
        if r.status_code == 401 or (r.status_code == 403 and "cf-mitigated" not in r.headers):
            raise AuthError(f"Sessão recusada (HTTP {r.status_code}). {RENEW_HINT}")
        if r.status_code == 403:
            raise BlockedError("Cloudflare barrou a requisição (challenge).")
        r.raise_for_status()
        return r.json()

    def download(self, url: str, max_bytes: int) -> bytes:
        """Baixa um arquivo da conversa. Só aceita caminhos do próprio host: o cookie não sai dele."""
        if not url.startswith("/") or url.startswith("//"):
            raise FileUnavailable(f"endereço fora do claude.ai: {url}")
        origin = "{0.scheme}://{0.netloc}".format(urlsplit(self._base))
        time.sleep(max(0.0, self._pause - (time.monotonic() - self._last)))
        r = self._http.get(origin + url, timeout=900, stream=True)  # arquivos grandes
        try:
            if r.status_code == 401:
                raise AuthError(f"Sessão recusada (HTTP 401). {RENEW_HINT}")
            if r.status_code == 403 and "cf-mitigated" in r.headers:
                raise BlockedError("Cloudflare barrou a requisição (challenge).")
            if 400 <= r.status_code < 500 and r.status_code != 429:
                raise FileUnavailable(f"HTTP {r.status_code}")
            r.raise_for_status()
            data = bytearray()
            for chunk in r.iter_content():
                data += chunk
                if len(data) > max_bytes:
                    raise FileTooBig(url)
            return bytes(data)
        finally:
            self._last = time.monotonic()
            r.close()

    def get_org_id(self) -> str:
        orgs = self._get("organizations")
        return orgs[0]["uuid"]

    def list_conversations(self, org_id: str) -> list[dict]:
        return self._get(f"organizations/{org_id}/chat_conversations")

    def get_conversation(self, org_id: str, uuid: str) -> dict:
        return self._get(
            f"organizations/{org_id}/chat_conversations/{uuid}"
            "?tree=True&rendering_mode=messages&render_all_tools=true"
        )

    def list_projects(self, org_id: str) -> list[dict]:
        return self._get(f"organizations/{org_id}/projects")

    def get_project(self, org_id: str, project_uuid: str) -> dict:
        return self._get(f"organizations/{org_id}/projects/{project_uuid}")

    def list_project_docs(self, org_id: str, project_uuid: str) -> list[dict]:
        return self._get(f"organizations/{org_id}/projects/{project_uuid}/docs")

    def get_memory(self, org_id: str, project_uuid: str | None = None) -> dict:
        q = f"?project_uuid={project_uuid}" if project_uuid else ""
        return self._get(f"organizations/{org_id}/memory{q}")
