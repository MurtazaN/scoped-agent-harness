"""The synthetic mailbox, loaded once from a data directory and read-only afterwards."""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

EXCERPT_CHARS = 400
REQUIRED_KEYS = ("file_id", "label", "from", "to", "date", "subject")
ATTACHMENT_KEYS = ("attachment_id", "filename", "mime_type", "text")
FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)(.*)\Z", re.DOTALL)


class ContentError(ValueError):
    """A data file that cannot be loaded; the message names the file."""


@dataclass(frozen=True)
class Attachment:
    attachment_id: str
    filename: str
    mime_type: str
    text: str


@dataclass(frozen=True)
class Message:
    """One message; `folder` is the directory it was loaded from and `id` is its opaque ID."""
    file_id: str
    label: str
    folder: str
    sender: str
    to: tuple[str, ...]
    date: datetime
    subject: str
    body: str
    attachments: tuple[Attachment, ...] = ()
    reviewed_by: tuple[str, ...] = ()
    path: str = ""

    @property
    def id(self) -> str:
        return message_id(self.file_id)


@dataclass
class Store:
    """The loaded mailbox; `config` is mailbox.yaml as parsed and `by_id` is keyed by opaque ID."""
    config: dict
    messages: list[Message]
    contacts: list[dict]
    by_id: dict[str, Message] = field(init=False)

    def __post_init__(self) -> None:
        self.by_id = {m.id: m for m in self.messages}


def message_id(file_id: str) -> str:
    """Answers the opaque ID the agent sees for a file ID."""
    return hashlib.sha256(file_id.encode()).hexdigest()[:16]


def body_excerpt(body: str) -> str:
    """Answers the part of a body that a search result shows."""
    return body[:EXCERPT_CHARS]


def _text(value, what: str, path: Path) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContentError(f"{path}: {what} must be a non-empty string")
    return value


def _date(value, path: Path) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ContentError(f"{path}: date is not ISO-8601: {value!r}") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ContentError(f"{path}: date must be a timestamp with a UTC offset")
    return value


def _attachments(value, path: Path) -> tuple[Attachment, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ContentError(f"{path}: attachments must be a list")
    found = []
    for entry in value:
        if not isinstance(entry, dict):
            raise ContentError(f"{path}: each attachment must be a mapping")
        found.append(Attachment(*(_text(entry.get(k), f"attachment {k}", path) for k in ATTACHMENT_KEYS)))
    return tuple(found)


def parse_message(path: Path) -> Message:
    """Answers the Message in one .md file; raises ContentError on any structural problem."""
    match = FRONT_MATTER.match(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    if match is None:
        raise ContentError(f"{path}: no YAML front matter between --- lines")
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ContentError(f"{path}: front matter is not valid YAML: {exc}") from exc
    if not isinstance(meta, dict):
        raise ContentError(f"{path}: front matter must be a mapping")
    missing = [k for k in REQUIRED_KEYS if k not in meta]
    if missing:
        raise ContentError(f"{path}: missing keys {missing}")
    to = meta["to"]
    if not isinstance(to, list) or not to:
        raise ContentError(f"{path}: to must be a non-empty list")
    reviewed = meta.get("reviewed_by") or []
    if not isinstance(reviewed, list):
        raise ContentError(f"{path}: reviewed_by must be a list")
    return Message(
        file_id=_text(meta["file_id"], "file_id", path),
        label=_text(meta["label"], "label (exactly one)", path),
        folder=path.parent.name,
        sender=_text(meta["from"], "from", path),
        to=tuple(_text(t, "to entry", path) for t in to),
        date=_date(meta["date"], path),
        subject=_text(meta["subject"], "subject", path),
        body=match.group(2).strip(),
        attachments=_attachments(meta.get("attachments"), path),
        reviewed_by=tuple(str(r) for r in reviewed),
        path=str(path),
    )


def _contacts(path: Path) -> list[dict]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    if raw is None:
        return []
    if not isinstance(raw, list) or not all(isinstance(c, dict) for c in raw):
        raise ContentError(f"{path}: must be a list of {{name, email}}")
    return [{"name": _text(c.get("name"), "contact name", path), "email": _text(c.get("email"), "contact email", path)}
            for c in raw]


def load_store(data_dir: Path) -> Store:
    """Answers the Store for a data directory; a missing messages/ folder gives an empty mailbox."""
    data_dir = Path(data_dir)
    config = yaml.safe_load((data_dir / "mailbox.yaml").read_text(encoding="utf-8"))
    messages = [parse_message(p) for p in sorted((data_dir / "messages").glob("*/*.md"))]
    return Store(config=config, messages=messages, contacts=_contacts(data_dir / "contacts.yaml"))
