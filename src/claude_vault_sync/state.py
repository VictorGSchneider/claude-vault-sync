import json
import os
import tempfile
from pathlib import Path


class State:
    """Estado do sync: uuid -> {updated_at, path} + metadados soltos."""

    def __init__(self, path: Path, data: dict):
        self.path = Path(path)
        self.data = data
        self.data.setdefault("conversations", {})

    @classmethod
    def load(cls, path: Path) -> "State":
        path = Path(path)
        data = json.loads(path.read_text()) if path.is_file() else {}
        return cls(path, data)

    def get(self, uuid: str) -> str | None:
        e = self.data["conversations"].get(uuid)
        return e["updated_at"] if e else None

    def path_of(self, uuid: str) -> str | None:
        e = self.data["conversations"].get(uuid)
        return e["path"] if e else None

    def set(self, uuid: str, updated_at: str, relpath: str) -> None:
        self.data["conversations"][uuid] = {"updated_at": updated_at, "path": relpath}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
