"""Non-sensitive local send-attempt journal and UI event list."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path


class DuplicateSendError(RuntimeError):
    pass


class SendHistory:
    def __init__(self, directory: Path = Path(".orange_history")):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, message_id: str, sender: str, recipient: str, digest: str) -> Path:
        key = "\x00".join((message_id, sender.casefold(), recipient.casefold(), digest))
        return self.directory / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def begin(self, message_id: str, sender: str, recipient: str, digest: str) -> Path:
        path = self._path(message_id, sender, recipient, digest)
        record = {"source_message_id": message_id, "sender": sender, "recipient": recipient,
                  "started_at": datetime.now(timezone.utc).isoformat(), "status": "SEND_UNCERTAIN"}
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise DuplicateSendError("A send attempt for these rows already exists. Review local execution history before another send.") from None
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream)
        return path

    def finish(self, path: Path, status: str) -> None:
        if status not in ("SEND_ACCEPTED", "FAILED", "SEND_UNCERTAIN"):
            raise ValueError("Invalid send status")
        record = json.loads(path.read_text(encoding="utf-8"))
        record["status"] = status
        record["finished_at"] = datetime.now(timezone.utc).isoformat()
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record), encoding="utf-8")
        os.chmod(temporary, 0o600)
        temporary.replace(path)

    def exists(self, message_id: str, sender: str, recipient: str, digest: str) -> bool:
        return self._path(message_id, sender, recipient, digest).exists()


def row_digest(headers, rows) -> str:
    return hashlib.sha256(json.dumps([headers, rows], ensure_ascii=False).encode()).hexdigest()
