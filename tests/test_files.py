import http.server
import threading

import pytest

from claude_vault_sync import config
from claude_vault_sync.client import ClaudeClient, FileTooBig, FileUnavailable
from claude_vault_sync.files import mark_for_backfill
from claude_vault_sync.state import State
from claude_vault_sync.sync import run_sync
from test_sync import A, Fake, mk

CREATED = "2026-12-01T09:00:00.000000Z"
IMG = {"file_uuid": "11111111-aaaa", "file_name": "foto.png", "file_kind": "image",
       "original_asset": {"url": "/api/org/files/1/original"}, "preview_url": "/api/org/files/1/preview"}
PDF = {"file_uuid": "22222222-bbbb", "file_name": "edital.pdf", "file_kind": "document",
       "document_asset": {"url": "/api/org/files/2/document"}}
UPLOAD = {"file_uuid": "33333333-cccc", "file_name": "../../x[1].zip", "file_kind": "blob",
          "path": "/mnt/user-data/uploads/x 1.zip", "size_bytes": 3}
GONE = {"file_uuid": "44444444-dddd", "file_name": "velho.bin", "file_kind": "blob"}


def conv(files=(), content=()):
    return mk(A, "Arq", msgs=[{"sender": "human", "created_at": CREATED, "attachments": [], "files": list(files),
                               "content": [{"type": "text", "text": "oi"}, *content]}])


PRESENT = {"type": "tool_result", "name": "present_files", "content": [
    {"type": "local_resource", "file_path": "/mnt/user-data/outputs/rel.docx", "name": "rel"}]}


class Files(Fake):
    def __init__(self, convs, error=None):
        super().__init__(convs)
        self.error, self.urls = error, []

    def download(self, url, max_bytes):
        self.urls.append(url)
        if self.error:
            raise self.error
        return b"abc"


@pytest.fixture
def env(tmp_path):
    vault = tmp_path / "vault"
    (vault / "conversations").mkdir(parents=True)
    return vault, State.load(tmp_path / "state.json")


def note(vault):
    return next((vault / "conversations").glob("*/*/*.md"))


def test_images_documents_uploads_and_outputs_are_downloaded_and_linked(env):
    vault, st = env
    fake = Files([conv([IMG, PDF, UPLOAD], [PRESENT])])
    run_sync(fake, vault, st)
    d = vault / "attachments" / note(vault).stem
    assert sorted(p.name for p in d.iterdir()) == ["edital_22222222.pdf", "foto_11111111.png", "rel.docx", "x1.zip"]
    assert (d / "rel.docx").read_bytes() == b"abc"
    t = note(vault).read_text()
    assert f"![[attachments/{d.name}/foto_11111111.png]]" in t
    assert f"[[attachments/{d.name}/edital_22222222.pdf|edital.pdf]]" in t
    assert f"**Gerado:** [[attachments/{d.name}/rel.docx|rel.docx]]" in t
    assert "/api/org/files/1/original" in fake.urls
    assert any("/conversations/" + A + "/wiggle/download-file?path=%2Fmnt%2Fuser-data%2Foutputs%2Frel.docx" in u
               for u in fake.urls)


@pytest.mark.parametrize("error,reason", [(FileUnavailable("404"), "indisponível"), (FileTooBig("x"), "maior que")])
def test_permanent_download_failure_is_noted_and_not_retried(env, error, reason):
    vault, st = env
    fake = Files([conv([IMG])], error=error)
    r = run_sync(fake, vault, st)
    assert not r.failed and reason in note(vault).read_text()
    assert st.get(A) == fake.convs[A]["updated_at"]


def test_files_sent_by_claude_use_the_files_api(env):
    vault, st = env
    sent = {"file_uuid": "55555555-eeee", "file_name": "PLANO.md", "file_kind": "blob", "download_source": "files-api"}
    fake = Files([conv([sent])])
    run_sync(fake, vault, st)
    assert fake.urls == ["/api/organizations/org/files/55555555-eeee/contents"]
    assert "PLANO_55555555.md|PLANO.md]]" in note(vault).read_text()


def test_file_without_any_source_is_noted(env):
    vault, st = env
    run_sync(Files([conv([GONE])]), vault, st)
    assert "📎 velho.bin — não baixado (indisponível)" in note(vault).read_text()


def test_declared_size_over_limit_is_not_requested(env, monkeypatch):
    vault, st = env
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 2)
    fake = Files([conv([UPLOAD])])
    run_sync(fake, vault, st)
    assert fake.urls == [] and "maior que" in note(vault).read_text()


def test_large_file_already_on_disk_stays_linked_under_the_default_limit(env, monkeypatch):
    vault, st = env
    fake = Files([conv([UPLOAD], [PRESENT])])
    run_sync(fake, vault, st)
    fake.convs[A]["updated_at"] = "2026-12-05T00:00:00.000000Z"
    fake.error, fake.urls = FileTooBig("x"), []
    monkeypatch.setattr(config, "MAX_FILE_BYTES", 2)
    run_sync(fake, vault, st)
    t = note(vault).read_text()
    assert "não baixado" not in t and "|rel.docx]]" in t and "x1.zip|" in t


def test_transient_failure_writes_note_and_retries_next_run(env):
    vault, st = env
    fake = Files([conv([IMG])], error=TimeoutError())
    r = run_sync(fake, vault, st)
    assert r.failed == [A] and note(vault).exists()
    fake.error = None
    r = run_sync(fake, vault, State.load(st.path))
    assert not r.failed and "![[" in note(vault).read_text()


def test_backfill_marks_only_old_format_web_notes(env):
    vault, st = env
    run_sync(Files([conv()]), vault, st)
    n = note(vault)
    assert mark_for_backfill(vault, st) == 0
    n.write_text(n.read_text() + "\n🖼️ Arquivo: foto.png (11111111-aaaa)\n")
    assert mark_for_backfill(vault, st) == 1
    fake = Files([conv([IMG])])
    run_sync(fake, vault, State.load(st.path))
    assert fake.fetched == [A] and "🖼️ Arquivo" not in n.read_text()


def _serve(status, body=b"0123456789"):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_port}"


def test_client_download():
    c = ClaudeClient("k", base_url=_serve(200) + "/api", pause=0)
    assert c.download("/api/f", 100) == b"0123456789"
    with pytest.raises(FileTooBig):
        c.download("/api/f", 5)
    with pytest.raises(FileUnavailable):
        ClaudeClient("k", base_url=_serve(404) + "/api", pause=0).download("/api/f", 100)


def test_client_download_never_sends_cookie_to_another_host():
    c = ClaudeClient("k", base_url=_serve(200) + "/api", pause=0)
    for url in ("https://evil.example/x", "//evil.example/x", "@evil.example/x"):
        with pytest.raises(FileUnavailable):
            c.download(url, 100)


def test_unavailable_file_already_on_disk_stays_linked(env):
    vault, st = env
    fake = Files([conv([], [PRESENT])])
    run_sync(fake, vault, st)
    fake.convs[A]["updated_at"] = "2026-12-05T00:00:00.000000Z"
    fake.error = FileUnavailable("sandbox apagado")
    run_sync(fake, vault, st)
    assert "|rel.docx]]" in note(vault).read_text() and "não baixado" not in note(vault).read_text()


def test_backfill_marks_notes_with_empty_reasoning(env):
    vault, st = env
    run_sync(Files([conv()]), vault, st)
    n = note(vault)
    n.write_text(n.read_text() + "\n<details><summary>Raciocínio</summary>\n\n\n\n</details>\n")
    assert mark_for_backfill(vault, st) == 1
