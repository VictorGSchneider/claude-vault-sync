"""`claude-vault-session`: grava o cookie sessionKey do claude.ai num arquivo 600, sem ecoar o valor."""
import getpass
import os
import re
import sys
import tempfile
from pathlib import Path

from . import config


def main(argv=None, dest: Path | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dest = Path(dest or config.SESSION_FILE)
    if argv and argv[0] == "-":
        raw = sys.stdin.read()
    elif argv:
        raw = argv[0]
    else:
        raw = getpass.getpass("Cole o sessionKey (não aparece na tela): ")
    val = raw.strip().strip('"').strip("'")
    val = re.sub(r"^(?:Cookie:\s*)?sessionKey=", "", val).split(";")[0].strip()
    if not val.startswith("sk-ant-sid") or len(val) < 40 or re.search(r"\s", val):
        sys.exit("Isso não parece um sessionKey (deve começar com 'sk-ant-sid'). Nada foi gravado.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(dest.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=dest.parent)
    with os.fdopen(fd, "w") as f:
        f.write(val + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)
    print(f"OK: gravado em {dest} (600, {len(val)} caracteres).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
