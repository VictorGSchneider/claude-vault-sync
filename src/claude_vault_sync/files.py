"""Baixa os arquivos de uma conversa (imagens, PDFs, uploads e o que o Claude gerou) para `attachments/<nota>/`."""
import os
import re
from pathlib import Path
from urllib.parse import quote

from . import config
from .client import BlockedError, FileTooBig, FileUnavailable
from .config import AuthError
from .state import State

_UNSAFE = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+')
# marcas das notas antigas: arquivos não baixados e raciocínio gravado em branco
_OLD = re.compile(r"^(?:🖼️ Arquivo: |> ↳ resultado de \*\*present_files\*\*|"
                  r"<details><summary>Raciocínio</summary>\n{4}</details>)", re.M)
_UUID = re.compile(r"^uuid: (\S+)", re.M)
EPOCH = "1970-01-01T00:00:00+00:00"  # estado "desatualizado": a conversa é buscada de novo


def _clean(name: str) -> str:
    return _UNSAFE.sub("", (name or "").replace("\\", "/").split("/")[-1]).strip().lstrip(".")[:120] or "sem-nome"


def _wiggle(org: str, conv_uuid: str, path: str) -> str:
    return (f"/api/organizations/{org}/conversations/{conv_uuid}"
            f"/wiggle/download-file?path={quote(path, safe='')}")


def _sources(org: str, conv: dict):
    """(chave, nome exibido, nome em disco, url|None, tamanho declarado, imutável) na ordem da conversa."""
    for m in conv.get("chat_messages") or []:
        for f in m.get("files") or []:
            shown = f.get("file_name") or ""
            if f.get("path"):
                yield f["file_uuid"], shown, _clean(shown or f["path"]), _wiggle(org, conv["uuid"], f["path"]), \
                    f.get("size_bytes"), False
                continue
            asset = f.get("original_asset") or f.get("document_asset") or {}
            url = asset.get("url") or f.get("preview_url")
            if not url and f.get("download_source") == "files-api":  # arquivos que o Claude enviou
                url = f"/api/organizations/{org}/files/{f['file_uuid']}/contents"
            if not url and not shown:
                continue
            stem, ext = os.path.splitext(_clean(shown))
            ext = ext or {"image": ".png", "document": ".pdf"}.get(f.get("file_kind"), "")
            # nomes se repetem muito ("image.png"): o uuid evita colisão
            yield f["file_uuid"], shown, f"{stem}_{f['file_uuid'][:8]}{ext}", url, f.get("size_bytes"), True
        for b in m.get("content") or []:
            if b.get("type") == "tool_result" and b.get("name") == "present_files":
                for x in b.get("content") or []:
                    path = x.get("file_path") if x.get("type") == "local_resource" else None
                    if path:
                        yield path, _clean(path), _clean(path), _wiggle(org, conv["uuid"], path), None, False


def fetch_files(client, org: str, vault: Path, conv: dict, stem: str) -> tuple[dict[str, str], bool]:
    """Devolve ({chave: markdown do link ou do aviso}, houve falha temporária)."""
    folder = Path(vault) / "attachments" / stem
    limit = config.MAX_FILE_BYTES
    links: dict[str, str] = {}
    used: set[str] = set()
    transient = False
    for key, shown, name, url, size, immutable in _sources(org, conv):
        if key in links:
            continue
        base, ext = os.path.splitext(name)
        n = 2
        while name.lower() in used:
            name, n = f"{base} ({n}){ext}", n + 1
        used.add(name.lower())
        path = folder / name
        label = shown or name
        try:
            if not url:
                raise FileUnavailable("sem origem")
            if not (immutable and path.is_file()):
                try:
                    if size and size > limit:
                        raise FileTooBig(name)
                    data = client.download(url, limit)
                except FileTooBig:
                    if not path.is_file():  # já baixado antes com um limite maior: mantém o link
                        raise
                else:
                    folder.mkdir(parents=True, exist_ok=True)
                    tmp = folder / f"{name}.tmp"
                    tmp.write_bytes(data)
                    os.replace(tmp, path)
        except (AuthError, BlockedError):
            raise
        except FileTooBig:
            links[key] = f"📎 {label} — não baixado (maior que {limit // 1_000_000} MB)"
            continue
        except FileUnavailable:
            if not path.is_file():  # o sandbox some com o tempo: o que já foi baixado continua ligado
                links[key] = f"📎 {label} — não baixado (indisponível)"
                continue
        except Exception:
            links[key] = f"📎 {label} — não baixado (falhou; nova tentativa no próximo sync)"
            transient = True
            continue
        target = f"attachments/{stem}/{name}"
        is_image = ext.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
        links[key] = f"![[{target}]]" if is_image else f"[[{target}|{label}]]"
    return links, transient


def mark_for_backfill(vault: Path, state: State, dry_run: bool = False) -> int:
    """Marca as conversas do claude.ai com arquivos ainda não baixados para o próximo `run` buscá-las de novo."""
    n = 0
    for p in (Path(vault) / "conversations").glob("*/*/*.md"):
        text = p.read_text()
        u = _UUID.search(text[:1500])
        if not u or "\norigem: code\n" in text[:1500] or not _OLD.search(text):
            continue
        n += 1
        if not dry_run:
            state.set(u[1], EPOCH, str(p.relative_to(vault)))
    if n and not dry_run:
        state.save()
    return n
