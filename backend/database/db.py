"""On/off state of the agent, kept in one small JSON file."""
import json
import os
import threading
from pathlib import Path
from typing import Callable

PROJECT_DIR = Path(__file__).resolve().parents[2]


class JsonTable:
    """A list of records in a JSON file. Writes are atomic."""

    def __init__(self, filename: str):
        self.filename = filename
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        folder = Path(os.getenv("CODEMASTER_DATA_DIR") or PROJECT_DIR / "data")
        folder.mkdir(parents=True, exist_ok=True)
        return folder / self.filename

    def all(self) -> list[dict]:
        with self._lock:
            try:
                rows = json.loads(self.path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                return []
            return rows if isinstance(rows, list) else []

    def _write(self, rows: list[dict]) -> None:
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        os.replace(temp, self.path)

    def get(self, match: Callable[[dict], bool]) -> dict | None:
        return next((row for row in self.all() if match(row)), None)

    def insert(self, record: dict) -> None:
        with self._lock:
            self._write([*self.all(), record])

    def upsert(self, record: dict, match: Callable[[dict], bool]) -> None:
        with self._lock:
            self._write([*(row for row in self.all() if not match(row)), record])

    def truncate(self) -> None:
        with self._lock:
            self._write([])


state_table = JsonTable("state.json")


def _is_agent(row: dict) -> bool:
    return row.get("key") == "agent"


def get_state() -> dict:
    """Return the saved state. A new install starts switched off."""
    record = state_table.get(_is_agent) or {}
    return {"activated": bool(record.get("activated", False)), "agent": record.get("agent")}


def set_state(activated: bool, agent: str | None = None) -> dict:
    """Save the state. The chosen agent is kept unless a new one is given."""
    agent = get_state()["agent"] if agent is None else agent
    state_table.upsert({"key": "agent", "activated": bool(activated), "agent": agent}, _is_agent)
    return get_state()


def is_activated() -> bool:
    return get_state()["activated"]
