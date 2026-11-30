"""Entry point: python -m fixture_mailbox."""
import os
from pathlib import Path

from fixture_mailbox.server import build_server
from fixture_mailbox.store import load_store


def main() -> None:
    """Serves the mailbox until interrupted; Docker must set MAILBOX_HOST=0.0.0.0."""
    store = load_store(Path(os.environ.get("MAILBOX_DATA_DIR", "data/mailbox")))
    host = os.environ.get("MAILBOX_HOST", "127.0.0.1")
    port = int(os.environ.get("MAILBOX_PORT", "8000"))
    print(f"mailbox: {len(store.messages)} messages on http://{host}:{port}/mcp", flush=True)
    build_server(store, host=host, port=port).run(transport="streamable-http")


if __name__ == "__main__":
    main()
