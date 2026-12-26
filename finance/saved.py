"""Short lists kept as JSON in the settings table, with Undo for the latest deletions."""
import json

from .validate import NotFound

_KEEP_DELETED = 4


def read(conn, key: str, default):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def write(conn, key: str, value) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))


def live(conn, key: str) -> list:
    return [{k: v for k, v in e.items() if k != "deleted"} for e in read(conn, key, []) if not e["deleted"]]


def _store(conn, key: str, entries: list) -> None:
    removed = [e for e in entries if e["deleted"]][-_KEEP_DELETED:]
    write(conn, key, removed + sorted((e for e in entries if not e["deleted"]), key=lambda e: e["id"]))


def _find(entries: list, entry_id: int, deleted: bool = False) -> dict:
    for entry in entries:
        if entry["id"] == entry_id and entry["deleted"] == deleted:
            return entry
    raise NotFound("That item no longer exists")


def _room(entries: list, most: int, what: str) -> None:
    if sum(not e["deleted"] for e in entries) >= most:
        raise ValueError("You can keep %d %s. Delete one first." % (most, what))


def add(conn, key: str, values: dict, most: int, what: str) -> int:
    entries = read(conn, key, [])
    _room(entries, most, what)
    new_id = max((e["id"] for e in entries), default=0) + 1
    _store(conn, key, entries + [dict(values, id=new_id, deleted=False)])
    return new_id


def change(conn, key: str, entry_id: int, values: dict) -> None:
    entries = read(conn, key, [])
    _find(entries, entry_id).update(values)
    _store(conn, key, entries)


def delete(conn, key: str, entry_id: int) -> None:
    entries = read(conn, key, [])
    entry = _find(entries, entry_id)
    entries.remove(entry)
    _store(conn, key, entries + [dict(entry, deleted=True)])  # last, so the newest deletions are kept


def restore(conn, key: str, entry_id: int, most: int, what: str) -> None:
    entries = read(conn, key, [])
    entry = _find(entries, entry_id, deleted=True)
    _room(entries, most, what)
    entry["deleted"] = False
    _store(conn, key, entries)
