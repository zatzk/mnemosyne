"""
Database storage for the Mnemosyne ledger.

Optional: the engine keeps its ledger in plain files and loads this module only when a database
URL is configured. A ledger holds two kinds of things, both addressed by name:

  documents  one JSON object each        learner-model.json, topics/<slug>.json, ...
  logs       ordered lists of JSON rows  stash.jsonl, receipts/<slug>.jsonl

To support another database, subclass SqlLedger (see PostgresLedger) and add it to BACKENDS.
"""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Type
import urllib.parse

LOOPBACK_HOSTS = ("", "localhost", "127.0.0.1", "::1")


def redact_url(url: str) -> str:
    """The URL without its password or any other query value, safe to print."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        if parts.port:
            host = f"{host}:{parts.port}"
    except ValueError:
        return "(malformed URL)"
    user = f"{parts.username}@" if parts.username else ""
    return f"{parts.scheme}://{user}{host}{parts.path}"


class SqlLedger:
    """
    A ledger in SQL tables. The outermost lock() is one transaction: commit on success, roll back
    if anything inside raises. Several learners can share a database, each in their own workspace.
    """

    backend = "sql"
    documents = "mnemosyne_documents"
    entries = "mnemosyne_entries"
    mark = "?"
    driver_errors: Tuple[Type[BaseException], ...] = ()

    def __init__(
        self,
        url: str,
        workspace: str,
        *,
        error: Type[Exception],
        busy_error: Type[Exception],
        lock_timeout_s: float,
    ) -> None:
        self.url = url
        self.workspace = workspace
        self.error = error
        self.busy_error = busy_error
        self.lock_timeout_s = lock_timeout_s
        self._depth = 0
        self._broken = False
        self._conn: Any = None
        self._connect()

    # -- what a database must provide ------------------------------------------------------------

    def _open(self) -> Any:
        raise NotImplementedError

    def _create_tables(self) -> None:
        raise NotImplementedError

    def _begin(self) -> None:
        """Start a transaction that holds this workspace's exclusive lock."""
        raise NotImplementedError

    def _is_busy(self, exc: BaseException) -> bool:
        raise NotImplementedError

    def _is_lost(self) -> bool:
        return self._conn is None

    # -- plumbing --------------------------------------------------------------------------------

    def _fail(self, exc: BaseException) -> Exception:
        if self._is_busy(exc):
            return self.busy_error(f"Another process is using this ledger ({redact_url(self.url)}). Try again.")
        text = str(exc).strip() or type(exc).__name__
        secret = urllib.parse.urlsplit(self.url).password
        for form in {secret, urllib.parse.unquote(secret)} if secret else ():
            text = text.replace(form, "***")
        return self.error(f"Database error on {redact_url(self.url)}: {text}")

    def _connect(self) -> None:
        try:
            self._conn = self._open()
            self._create_tables()
        except self.driver_errors as exc:
            raise self._fail(exc) from None

    def _run(self, sql: str, params: Sequence[Any] = ()) -> List[Tuple[Any, ...]]:
        if self._depth == 0 and self._is_lost():
            self._connect()
        try:
            cur = self._conn.execute(sql.replace("?", self.mark), tuple(params))
            return list(cur.fetchall()) if cur.description else []
        except self.driver_errors as exc:
            self._broken = True  # the open transaction can no longer be committed as a whole
            raise self._fail(exc) from None

    # -- locking ---------------------------------------------------------------------------------

    def lock(self) -> "SqlLedger":
        return self

    def __enter__(self) -> "SqlLedger":
        if self._depth == 0:
            if self._is_lost():
                self._connect()
            try:
                self._begin()
            except self.driver_errors as exc:
                if self._is_busy(exc):
                    self._rollback()
                    raise self._fail(exc) from None
                # A long-running dock may find that the server dropped an idle connection
                self.close()
                self._connect()
                try:
                    self._begin()
                except self.driver_errors as again:
                    self._rollback()
                    raise self._fail(again) from None
            self._broken = False
        self._depth += 1
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self._depth -= 1
        if self._depth:
            return
        if exc_type is not None or self._broken:
            self._rollback()
            if exc_type is None:
                raise self.error("A database error interrupted this command, so nothing was saved.")
            return
        try:
            self._conn.execute("COMMIT")
        except self.driver_errors as exc:
            self._rollback()
            raise self._fail(exc) from None

    def _rollback(self) -> None:
        try:
            self._conn.execute("ROLLBACK")
        except self.driver_errors:
            pass

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except self.driver_errors:
                pass
            self._conn = None

    # -- the ledger ------------------------------------------------------------------------------

    def describe(self) -> Dict[str, Any]:
        return {"backend": self.backend, "location": redact_url(self.url), "workspace": self.workspace}

    def prepare(self) -> None:
        """Tables are created on connect, so there is nothing to lay out."""

    def names(self) -> List[str]:
        rows = self._run(f"SELECT name FROM {self.documents} WHERE workspace = ?", (self.workspace,))
        rows += self._run(f"SELECT DISTINCT name FROM {self.entries} WHERE workspace = ?", (self.workspace,))
        return sorted(r[0] for r in rows)

    def has(self, name: str) -> bool:
        table = self.entries if name.endswith(".jsonl") else self.documents
        return bool(self._run(f"SELECT 1 FROM {table} WHERE workspace = ? AND name = ? LIMIT 1", (self.workspace, name)))

    def read_doc(self, name: str, *, quarantine: bool = True) -> Any:
        rows = self._run(f"SELECT {self._body} FROM {self.documents} WHERE workspace = ? AND name = ?", (self.workspace, name))
        return json.loads(rows[0][0]) if rows else None

    def write_doc(self, name: str, obj: Any) -> None:
        self._run(
            f"INSERT INTO {self.documents} (workspace, name, body) VALUES (?, ?, ?) "
            f"ON CONFLICT (workspace, name) DO UPDATE SET body = excluded.body, updated_at = CURRENT_TIMESTAMP",
            (self.workspace, name, json.dumps(obj, ensure_ascii=False)),
        )

    def forget_doc(self, name: str) -> None:
        self._run(f"DELETE FROM {self.documents} WHERE workspace = ? AND name = ?", (self.workspace, name))

    def read_log(self, name: str, *, strict: bool = False) -> List[Dict[str, Any]]:
        rows = self._run(
            f"SELECT {self._body} FROM {self.entries} WHERE workspace = ? AND name = ? ORDER BY position",
            (self.workspace, name),
        )
        return [json.loads(r[0]) for r in rows]

    def write_log(self, name: str, rows: Iterable[Dict[str, Any]]) -> None:
        with self.lock():
            self._run(f"DELETE FROM {self.entries} WHERE workspace = ? AND name = ?", (self.workspace, name))
            for position, row in enumerate(rows, start=1):
                self._insert(name, position, row)

    def append_log(self, name: str, row: Dict[str, Any]) -> None:
        with self.lock():
            last = self._run(
                f"SELECT COALESCE(MAX(position), 0) FROM {self.entries} WHERE workspace = ? AND name = ?",
                (self.workspace, name),
            )
            self._insert(name, int(last[0][0]) + 1, row)

    def _insert(self, name: str, position: int, row: Dict[str, Any]) -> None:
        self._run(
            f"INSERT INTO {self.entries} (workspace, name, position, body) VALUES (?, ?, ?, ?)",
            (self.workspace, name, position, json.dumps(row, ensure_ascii=False)),
        )

    def erase_workspace(self) -> None:
        with self.lock():
            for table in (self.documents, self.entries):
                self._run(f"DELETE FROM {table} WHERE workspace = ?", (self.workspace,))

    _body = "body"


class SqliteLedger(SqlLedger):
    backend = "sqlite"
    driver_errors = (sqlite3.Error,)

    @staticmethod
    def file_path(url: str) -> Path:
        parts = urllib.parse.urlsplit(url)
        path = urllib.parse.unquote(parts.path)
        if parts.netloc or not path.strip("/"):
            raise ValueError("write a SQLite URL as sqlite:///absolute/path/to/file.db")
        return Path(path[1:]).expanduser() if path.startswith("/~") else Path("/" + path.lstrip("/"))

    def _open(self) -> Any:
        try:
            path = self.file_path(self.url)
            path.parent.mkdir(parents=True, exist_ok=True)
            # The file holds personal answers: create it readable by its owner only
            os.close(os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600))
        except (OSError, ValueError) as exc:
            raise self.error(f"Cannot open the SQLite database: {exc}") from None
        return sqlite3.connect(str(path), timeout=self.lock_timeout_s, isolation_level=None)

    def _create_tables(self) -> None:
        for sql in (
            f"CREATE TABLE IF NOT EXISTS {self.documents} (workspace TEXT NOT NULL, name TEXT NOT NULL, "
            "body TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (workspace, name))",
            f"CREATE TABLE IF NOT EXISTS {self.entries} (workspace TEXT NOT NULL, name TEXT NOT NULL, "
            "position INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (workspace, name, position))",
        ):
            self._conn.execute(sql)

    def _begin(self) -> None:
        self._conn.execute("BEGIN IMMEDIATE")

    def _is_busy(self, exc: BaseException) -> bool:
        return "locked" in str(exc) or "busy" in str(exc)


class PostgresLedger(SqlLedger):
    backend = "postgresql"
    # Its own schema: hosted services such as Supabase publish `public` over a web API
    documents = "mnemosyne.documents"
    entries = "mnemosyne.entries"
    mark = "%s"
    _body = "body::text"

    def _open(self) -> Any:
        try:
            import psycopg
        except ImportError:
            raise self.error(
                "PostgreSQL storage needs the psycopg 3 driver. Install it for the Python that runs the engine: "
                "pip install 'psycopg[binary]' (or your system's python-psycopg package)."
            ) from None
        self.driver_errors = (psycopg.Error,)
        options: Dict[str, Any] = {"connect_timeout": 8, "application_name": "mnemosyne"}
        try:
            parts = urllib.parse.urlsplit(self.url)
            query = urllib.parse.parse_qs(parts.query)
            host = query.get("host", [parts.hostname or ""])[0]
        except ValueError as exc:
            raise self.error(f"Malformed database URL: {exc}") from None
        # Never fall back to sending answers in clear text over a network
        if host not in LOOPBACK_HOSTS and not host.startswith("/") and "sslmode" not in query and "PGSSLMODE" not in os.environ:
            options["sslmode"] = "require"
        # prepare_threshold=None: transaction poolers do not support prepared statements
        return psycopg.connect(self.url, autocommit=True, prepare_threshold=None, **options)

    def _create_tables(self) -> None:
        # Look first: a restricted role may use the tables without the right to create a schema
        if self._conn.execute("SELECT to_regclass('mnemosyne.entries')").fetchone()[0] is not None:
            return
        with self._conn.transaction():
            self._conn.execute("SELECT pg_advisory_xact_lock(%s)", (self._lock_key("schema"),))
            self._conn.execute("CREATE SCHEMA IF NOT EXISTS mnemosyne")
            self._conn.execute(
                f"CREATE TABLE IF NOT EXISTS {self.documents} (workspace text NOT NULL, name text NOT NULL, "
                "body json NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (workspace, name))"
            )
            self._conn.execute(
                f"CREATE TABLE IF NOT EXISTS {self.entries} (workspace text NOT NULL, name text NOT NULL, "
                "position integer NOT NULL, body json NOT NULL, PRIMARY KEY (workspace, name, position))"
            )

    @staticmethod
    def _lock_key(text: str) -> int:
        digest = hashlib.sha256(f"mnemosyne:{text}".encode("utf-8")).digest()
        return int.from_bytes(digest[:8], "big", signed=True)

    def _begin(self) -> None:
        self._conn.execute("BEGIN")
        self._conn.execute(f"SET LOCAL lock_timeout = {max(1, int(self.lock_timeout_s * 1000))}")
        self._conn.execute("SELECT pg_advisory_xact_lock(%s)", (self._lock_key(f"workspace:{self.workspace}"),))

    def _is_busy(self, exc: BaseException) -> bool:
        return getattr(exc, "sqlstate", None) == "55P03"  # lock_not_available

    def _is_lost(self) -> bool:
        return self._conn is None or self._conn.closed


BACKENDS: Dict[str, Type[SqlLedger]] = {
    "sqlite": SqliteLedger,
    "postgresql": PostgresLedger,
    "postgres": PostgresLedger,
}


def open_ledger(
    url: str,
    workspace: str,
    *,
    error: Type[Exception],
    busy_error: Type[Exception],
    lock_timeout_s: float,
) -> SqlLedger:
    scheme = url.split(":", 1)[0].lower()
    cls: Optional[Type[SqlLedger]] = BACKENDS.get(scheme)
    if cls is None:
        raise error(f"Unsupported database {scheme!r}. Use one of: {', '.join(sorted(BACKENDS))}.")
    return cls(url, workspace, error=error, busy_error=busy_error, lock_timeout_s=lock_timeout_s)
