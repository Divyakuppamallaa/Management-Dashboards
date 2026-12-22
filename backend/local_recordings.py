import os
from pathlib import Path
from shutil import disk_usage
from tempfile import NamedTemporaryFile

from fastapi import HTTPException


class LocalRecordingStore:
    """Keep recording chunks outside the served frontend."""

    def __init__(self, root: Path, max_bytes: int):
        self.root = root
        self.max_bytes = max_bytes

    def put_object(self, *, Key, Body, **_):
        target = self.root / Key
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        usage = sum(path.stat().st_size for path in self.root.rglob("*.webm") if path.is_file())
        replaced = target.stat().st_size if target.exists() else 0
        if usage - replaced + len(Body) > self.max_bytes or disk_usage(self.root).free - len(Body) < 1024**3:
            raise HTTPException(507, "The private recording store has reached its storage limit")
        with NamedTemporaryFile(dir=target.parent, suffix=".webm", delete=False) as temporary:
            pending = Path(temporary.name)
            try:
                temporary.write(Body)
                temporary.close()
                os.replace(pending, target)
            finally:
                temporary.close()
                pending.unlink(missing_ok=True)

    def get_object(self, *, Key, **_):
        return {"Body": (self.root / Key).open("rb")}

    def delete_object(self, *, Key, **_):
        (self.root / Key).unlink(missing_ok=True)
