#!/usr/bin/env python3
"""
Search by meaning over the learner's notes and ideas. It is off until it is turned on.

Every passage of a note and every idea of a topic gets a vector from an embedding model, and texts
about the same thing get vectors that are close. With that the Study Dock can plan a topic around what
is already learned, write lessons with the learner's own notes in view, and point out ideas that are
easy to mix up.

The index is a copy that can be built again at any time. It is a file on this computer, or Qdrant, or
PostgreSQL with pgvector. Private folders are not read, and hidden folders and the data folder neither.

    meaning.py status                what is set, and how much is indexed
    meaning.py on [--kind openai] [--url URL] [--model NAME] [--store URL]
                                     the key is read from MNEMOSYNE_API_KEY, the key of the store from MNEMOSYNE_STORE_KEY
    meaning.py off                   turns it off and deletes the index
    meaning.py work                  brings the index up to date
    meaning.py find "text"           the closest passages and ideas

The dock also starts it with `on -`, `work` and `query`, and talks to it in JSON.
"""

from array import array
import argparse
import hashlib
import json
import math
import operator
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True
import mnemosyne as engine  # noqa: E402
import providers  # noqa: E402

KINDS = {
    "ollama": {"title": "A model on this computer (ollama)", "url": "http://127.0.0.1:11434", "model": "bge-m3"},
    "openai": {"title": "An API in the OpenAI format", "url": "https://api.openai.com/v1", "model": "text-embedding-3-small"},
}
STORE_KEY_VARIABLE = "MNEMOSYNE_STORE_KEY"
PASSAGE_CHARS = 1200
MOST_PASSAGES = 60          # of one note
LARGEST_NOTE = 300_000      # bytes
MOST_NOTES = 5000
BATCH = 16
TIMEOUT_S = 300


class Trouble(Exception):
    """The reason is shown to the learner."""


# ------------------------------------------------------------------------------
# Settings
# ------------------------------------------------------------------------------

def settings_file() -> Path:
    return engine.Places.file().parent / "meaning.json"


def index_folder() -> Path:
    if os.environ.get("MNEMOSYNE_CONFIG_DIR"):
        return engine.Places.file().parent
    return Path(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")) / "mnemosyne"


def _read(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".mnemosyne_tmp_")  # the owner's only
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(path))


def load() -> Dict[str, Any]:
    return _read(settings_file())


def is_on() -> bool:
    return load().get("on") is True


def goes_to(url: str) -> str:
    """Who receives the text that gets a vector."""
    host = urllib.parse.urlsplit(url).hostname
    return "nobody: it stays on this computer" if host in providers.LOOPBACK else f"the service at {providers.origin(url)}"


def describe() -> Dict[str, Any]:
    """What the page shows. Keys never leave this computer: only whether one is there."""
    now = load()
    kind = now.get("kind") if now.get("kind") in KINDS else "ollama"
    url = now.get("url") or KINDS[kind]["url"]
    store = now.get("store") or ""
    built = _read(index_folder() / "meaning-built.json")
    if store.startswith("postgres"):
        import mnemosyne_storage

        store = mnemosyne_storage.redact_url(store)
    return {
        "on": now.get("on") is True, "kind": kind, "url": url, "model": now.get("model") or KINDS[kind]["model"],
        "store": store, "goes_to": goes_to(url),
        "has_key": bool(now.get("key")), "has_store_key": bool(now.get("store_key")),
        "kinds": [{"id": k, **v} for k, v in KINDS.items()],
        "notes": built.get("notes", 0), "ideas": built.get("ideas", 0), "left_out": built.get("left_out", 0),
    }


# ------------------------------------------------------------------------------
# HTTP
# ------------------------------------------------------------------------------

def call(method: str, url: str, body: Any = None, headers: Optional[Dict[str, str]] = None) -> Any:
    why = providers.check_url(url)
    if why:
        raise Trouble(why)
    handlers: List[Any] = [providers.NoRedirect()]
    if urllib.parse.urlsplit(url).hostname in providers.LOOPBACK:
        handlers.append(urllib.request.ProxyHandler({}))
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data, {"Content-Type": "application/json", **(headers or {})}, method=method)
    where = providers.origin(url)
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=TIMEOUT_S) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise Trouble(f"The key was not accepted by {where}.") from None
        text = exc.read().decode("utf-8", errors="replace")[:300]
        if exc.code == 404 and "not found" in text and "model" in text:
            raise Trouble("The model is not there. For ollama, download it first with `ollama pull` and its name.") from None
        raise Trouble(f"{where} answered {exc.code}: {text}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise Trouble(f"{where} could not be reached: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise Trouble(f"{where} did not answer in the expected form.") from None


def local_models(url: str = "") -> Dict[str, Any]:
    """What ollama on this computer has, for the page: whether it runs, and which models can compare texts."""
    url = (url or KINDS["ollama"]["url"]).rstrip("/")
    out: Dict[str, Any] = {"installed": bool(shutil.which("ollama")), "running": False, "models": []}
    if providers.check_url(url) or urllib.parse.urlsplit(url).hostname not in providers.LOOPBACK:
        return out
    try:
        found = providers.fetch(f"{url}/api/tags", timeout=2)["models"]
        out["running"] = True
        out["models"] = [{"name": m["name"], "size": m.get("size", 0)} for m in found if "embedding" in (m.get("capabilities") or [])]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return out


def pull(model: str, url: str = "", tell: Callable[[str], None] = lambda line: print(line, flush=True)) -> Dict[str, Any]:
    """Downloads a model into ollama, and says how far it is."""
    url = (url or KINDS["ollama"]["url"]).rstrip("/")
    if urllib.parse.urlsplit(url).hostname not in providers.LOOPBACK or providers.check_url(url):
        raise Trouble("Models are only downloaded into the ollama on this computer.")
    request = urllib.request.Request(f"{url}/api/pull", json.dumps({"model": model, "stream": True}).encode("utf-8"),
                                     {"Content-Type": "application/json"}, method="POST")
    shown = -1
    try:
        with urllib.request.build_opener(providers.NoRedirect(), urllib.request.ProxyHandler({})).open(request, timeout=TIMEOUT_S) as response:
            for line in response:
                said = json.loads(line)
                if said.get("error"):
                    raise Trouble(f"ollama could not download it: {said['error']}")
                total, done = said.get("total") or 0, said.get("completed") or 0
                # A model is several files. Only the large one is worth a percentage
                if total > 10_000_000 and int(100 * done / total) != shown:
                    shown = int(100 * done / total)
                    tell(json.dumps({"done": done, "total": total}))
                if said.get("status") == "success":
                    return {"ok": True, "pulled": model}
    except (urllib.error.URLError, OSError) as exc:
        raise Trouble(f"ollama could not be reached: {getattr(exc, 'reason', exc)}") from None
    except ValueError:
        raise Trouble("ollama did not answer in the expected form.") from None
    raise Trouble("The download stopped before it was finished. Start it again to go on.")


class Embedder:
    def __init__(self, settings: Dict[str, Any]) -> None:
        self.kind = settings.get("kind") if settings.get("kind") in KINDS else "ollama"
        self.url = (settings.get("url") or KINDS[self.kind]["url"]).rstrip("/")
        self.model = settings.get("model") or KINDS[self.kind]["model"]
        self.key = settings.get("key") or ""

    def __call__(self, texts: Sequence[str]) -> List[List[float]]:
        """One vector of length 1 for every text."""
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        if self.kind == "ollama":
            said = call("POST", f"{self.url}/api/embed", {"model": self.model, "input": list(texts), "truncate": True}, headers)
            vectors = said.get("embeddings") if isinstance(said, dict) else None
        else:
            said = call("POST", f"{self.url}/embeddings", {"model": self.model, "input": list(texts)}, headers)
            rows = said.get("data") if isinstance(said, dict) else None
            vectors = [r.get("embedding") for r in sorted(rows, key=lambda r: r.get("index", 0))] if isinstance(rows, list) else None
        if not isinstance(vectors, list) or len(vectors) != len(texts) or not all(isinstance(v, list) and v for v in vectors):
            raise Trouble("The embedding model gave no vectors.")
        out = []
        for vector in vectors:
            length = math.sqrt(sum(x * x for x in vector)) or 1.0
            out.append([x / length for x in vector])
        return out


# ------------------------------------------------------------------------------
# Indexes. A row is (path, n, kind, hash, title, text, vector).
# ------------------------------------------------------------------------------

Row = Tuple[str, int, str, str, str, str, List[float]]


class LocalIndex:
    def __init__(self) -> None:
        path = index_folder() / "meaning-index.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(str(path), os.O_CREAT | os.O_RDWR, 0o600))  # it holds text of the notes
        self.path = path
        self.db = sqlite3.connect(str(path), timeout=30)
        self.db.execute("CREATE TABLE IF NOT EXISTS passages (path TEXT, n INTEGER, kind TEXT, hash TEXT, title TEXT, body TEXT, vec BLOB, PRIMARY KEY (path, n))")

    def hashes(self) -> Dict[str, str]:
        return dict(self.db.execute("SELECT path, hash FROM passages WHERE n = 0"))

    def put(self, path: str, rows: Sequence[Row]) -> None:
        with self.db:
            self.db.execute("DELETE FROM passages WHERE path = ?", (path,))
            self.db.executemany("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?, ?)",
                                [(*row[:6], array("f", row[6]).tobytes()) for row in rows])

    def drop(self, paths: Sequence[str]) -> None:
        with self.db:
            self.db.executemany("DELETE FROM passages WHERE path = ?", [(p,) for p in paths])

    def vectors(self, kind: str) -> Iterator[Tuple[str, str, str, "array[float]"]]:
        for path, title, body, blob in self.db.execute("SELECT path, title, body, vec FROM passages WHERE kind = ?", (kind,)):
            vector = array("f")
            vector.frombytes(blob)
            yield path, title, body, vector

    def search(self, vector: Sequence[float], kind: str, k: int) -> List[Tuple[float, str, str, str]]:
        found = [(sum(map(operator.mul, vector, other)), path, title, body) for path, title, body, other in self.vectors(kind)]
        return sorted(found, reverse=True)[:k]

    def destroy(self) -> None:
        self.db.close()
        self.path.unlink(missing_ok=True)


def _workspace() -> str:
    return "mnemosyne_" + hashlib.sha256(str(settings_file()).encode("utf-8")).hexdigest()[:10]


class QdrantIndex:
    def __init__(self, url: str, key: str, size: int) -> None:
        self.base = f"{url.rstrip('/')}/collections/{_workspace()}"
        self.headers = {"api-key": key} if key else {}
        said = call("GET", f"{url.rstrip('/')}/collections", headers=self.headers)
        there = [c.get("name") for c in (said.get("result") or {}).get("collections", [])]
        self.there = _workspace() in there
        if not self.there and size:
            call("PUT", self.base, {"vectors": {"size": size, "distance": "Cosine"}}, self.headers)
            self.there = True

    def _points(self, fields: List[str], kind: Optional[str] = None, vector: bool = False) -> Iterator[Dict[str, Any]]:
        offset = None
        while self.there:
            ask: Dict[str, Any] = {"limit": 500, "with_payload": fields, "with_vector": vector}
            if kind:
                ask["filter"] = {"must": [{"key": "kind", "match": {"value": kind}}]}
            if offset is not None:
                ask["offset"] = offset
            said = call("POST", f"{self.base}/points/scroll", ask, self.headers)["result"]
            yield from said["points"]
            offset = said.get("next_page_offset")
            if offset is None:
                return

    def hashes(self) -> Dict[str, str]:
        return {p["payload"]["path"]: p["payload"]["hash"] for p in self._points(["path", "hash", "n"]) if p["payload"]["n"] == 0}

    def put(self, path: str, rows: Sequence[Row]) -> None:
        self.drop([path])
        points = [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{p}#{n}")), "vector": vector,
                   "payload": {"path": p, "n": n, "kind": kind, "hash": mark, "title": title, "body": body}}
                  for p, n, kind, mark, title, body, vector in rows]
        if points:
            call("PUT", f"{self.base}/points?wait=true", {"points": points}, self.headers)

    def drop(self, paths: Sequence[str]) -> None:
        if paths and self.there:
            match = {"must": [{"key": "path", "match": {"any": list(paths)}}]}
            call("POST", f"{self.base}/points/delete?wait=true", {"filter": match}, self.headers)

    def vectors(self, kind: str) -> Iterator[Tuple[str, str, str, List[float]]]:
        for p in self._points(["path", "title", "body"], kind, vector=True):
            yield p["payload"]["path"], p["payload"]["title"], p["payload"]["body"], p["vector"]

    def search(self, vector: Sequence[float], kind: str, k: int) -> List[Tuple[float, str, str, str]]:
        if not self.there:
            return []
        ask = {"query": list(vector), "limit": k, "with_payload": True, "filter": {"must": [{"key": "kind", "match": {"value": kind}}]}}
        points = call("POST", f"{self.base}/points/query", ask, self.headers)["result"]["points"]
        return [(p["score"], p["payload"]["path"], p["payload"]["title"], p["payload"]["body"]) for p in points]

    def destroy(self) -> None:
        if self.there:
            call("DELETE", self.base, headers=self.headers)
            self.there = False


class PgIndex:
    TABLE = "mnemosyne.passages"

    def __init__(self, url: str) -> None:
        try:
            import psycopg
        except ImportError:
            raise Trouble("PostgreSQL needs the psycopg 3 driver: pip install 'psycopg[binary]'.") from None
        import mnemosyne_storage

        self.errors = psycopg.Error
        self.url = url
        options: Dict[str, Any] = {"connect_timeout": 8, "application_name": "mnemosyne"}
        host = urllib.parse.urlsplit(url).hostname or ""
        if host not in mnemosyne_storage.LOOPBACK_HOSTS and "sslmode" not in url and "PGSSLMODE" not in os.environ:
            options["sslmode"] = "require"
        self.db = self._do(lambda: psycopg.connect(url, autocommit=True, prepare_threshold=None, **options))
        if self._do(lambda: self.db.execute(f"SELECT to_regclass('{self.TABLE}')").fetchone()[0]) is None:
            self._do(lambda: self.db.execute("CREATE EXTENSION IF NOT EXISTS vector"))
            self._do(lambda: self.db.execute("CREATE SCHEMA IF NOT EXISTS mnemosyne"))
            self._do(lambda: self.db.execute(
                f"CREATE TABLE IF NOT EXISTS {self.TABLE} (workspace text NOT NULL, path text NOT NULL, n integer NOT NULL, "
                "kind text NOT NULL, hash text NOT NULL, title text NOT NULL, body text NOT NULL, vec vector NOT NULL, "
                "PRIMARY KEY (workspace, path, n))"))

    def _do(self, work: Any) -> Any:
        try:
            return work()
        except self.errors as exc:
            import mnemosyne_storage

            text = str(exc).strip().split("\n")[0]
            secret = urllib.parse.urlsplit(self.url).password
            if secret:
                text = text.replace(secret, "***")
            if 'extension "vector"' in text:
                text = "This PostgreSQL has no pgvector. Install the `vector` extension, or choose another place."
            raise Trouble(f"{mnemosyne_storage.redact_url(self.url)}: {text}") from None

    def _run(self, sql: str, *params: Any) -> List[Tuple[Any, ...]]:
        def work() -> List[Tuple[Any, ...]]:
            cur = self.db.execute(sql, params)
            return cur.fetchall() if cur.description else []
        return self._do(work)

    def hashes(self) -> Dict[str, str]:
        return dict(self._run(f"SELECT path, hash FROM {self.TABLE} WHERE workspace = %s AND n = 0", _workspace()))

    def put(self, path: str, rows: Sequence[Row]) -> None:
        def work() -> None:
            with self.db.transaction():
                self.db.execute(f"DELETE FROM {self.TABLE} WHERE workspace = %s AND path = %s", (_workspace(), path))
                for *row, vector in rows:
                    self.db.execute(f"INSERT INTO {self.TABLE} VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)",
                                    (_workspace(), *row, json.dumps(vector)))
        self._do(work)

    def drop(self, paths: Sequence[str]) -> None:
        if paths:
            self._run(f"DELETE FROM {self.TABLE} WHERE workspace = %s AND path = ANY(%s)", _workspace(), list(paths))

    def vectors(self, kind: str) -> Iterator[Tuple[str, str, str, List[float]]]:
        for path, title, body, vector in self._run(
            f"SELECT path, title, body, vec::text FROM {self.TABLE} WHERE workspace = %s AND kind = %s", _workspace(), kind
        ):
            yield path, title, body, json.loads(vector)

    def search(self, vector: Sequence[float], kind: str, k: int) -> List[Tuple[float, str, str, str]]:
        wanted = json.dumps(list(vector))
        return [(float(score), path, title, body) for score, path, title, body in self._run(
            f"SELECT 1 - (vec <=> %s::vector), path, title, body FROM {self.TABLE} "
            "WHERE workspace = %s AND kind = %s ORDER BY vec <=> %s::vector LIMIT %s",
            wanted, _workspace(), kind, wanted, k)]

    def destroy(self) -> None:
        self._run(f"DELETE FROM {self.TABLE} WHERE workspace = %s", _workspace())


def open_index(settings: Dict[str, Any], size: int = 0) -> Any:
    store = settings.get("store") or ""
    if not store:
        return LocalIndex()
    if store.startswith(("postgresql:", "postgres:")):
        return PgIndex(store)
    if store.startswith(("http://", "https://")):
        return QdrantIndex(store, settings.get("store_key") or "", size)
    raise Trouble("The index is kept in a file (leave it empty), in Qdrant (its http address) or in PostgreSQL (postgresql://...).")


# ------------------------------------------------------------------------------
# What is indexed
# ------------------------------------------------------------------------------

def note_files(gate: "engine.VaultGate") -> Iterator[Path]:
    """The Markdown files of the notes folder, without what is private, hidden or the progress data."""
    for folder, names, files in os.walk(gate.vault_root):  # links to folders are not followed
        here = Path(folder)
        names[:] = sorted(
            n for n in names
            if not n.startswith(".") and not gate.is_private(here / n) and (here / n).resolve() != gate.state_dir
        )
        for name in sorted(files):
            path = here / name
            if name.lower().endswith(".md") and not name.startswith(".") and not path.is_symlink() and not gate.is_private(path):
                yield path


def passages(name: str, text: str) -> List[Tuple[str, str]]:
    """(title, text) pieces of one note, cut at headings and empty lines."""
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end > 0:
            text = text[text.find("\n", end + 1) + 1:]
    pieces: List[Tuple[str, str]] = []
    heading, buffer = "", ""

    def put() -> None:
        nonlocal buffer
        if len(buffer.strip()) >= 30:
            pieces.append((f"{name} / {heading}" if heading else name, buffer.strip()))
        buffer = ""

    for block in text.split("\n\n"):
        lines = block.strip()
        if lines.startswith("#") and lines.lstrip("#").startswith(" "):
            put()
            first, _, lines = lines.partition("\n")
            heading = first.lstrip("#").strip()[:120]
        while lines:
            piece, lines = lines[:PASSAGE_CHARS], lines[PASSAGE_CHARS:]
            if len(buffer) + len(piece) > PASSAGE_CHARS:
                put()
            buffer += piece + "\n\n"
    put()
    return pieces[:MOST_PASSAGES]


def _mark(*texts: str) -> str:
    return hashlib.sha256("\x00".join(texts).encode("utf-8")).hexdigest()[:24]


def sources(store: "engine.StateStore") -> Tuple[Dict[str, Tuple[str, str, List[Tuple[str, str]]]], int]:
    """{path: (kind, mark, pieces)} of everything that belongs in the index, and how many notes were left out."""
    out: Dict[str, Tuple[str, str, List[Tuple[str, str]]]] = {}
    notes = left_out = 0
    for path in note_files(store.gate):
        try:
            if path.stat().st_size > LARGEST_NOTE or notes >= MOST_NOTES:
                left_out += 1
                continue
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            left_out += 1
            continue
        # Notes that Mnemosyne wrote would only tell it what it already said
        if "<!-- mnemosyne:start" in text or "\nmnemosyne_topic:" in text:
            continue
        pieces = passages(path.stem, text)
        if pieces:
            notes += 1
            out[path.relative_to(store.gate.vault_root).as_posix()] = ("note", _mark(text), pieces)
    for slug in store.list_topic_slugs():
        try:
            topic = store.load_topic(slug)
        except Exception:
            continue
        for node in topic.get("nodes", []):
            if node.get("archived") or not node.get("claim"):
                continue
            title = f"{topic.get('title') or slug} / {node.get('title') or node['id']}"
            out[f"idea:{slug}/{node['id']}"] = ("idea", _mark(title, node["claim"]), [(title, node["claim"])])
    return out, left_out


# ------------------------------------------------------------------------------
# Work
# ------------------------------------------------------------------------------

def open_store() -> "engine.StateStore":
    return engine.StateStore(engine.VaultGate())


def work(tell: Callable[[str], None] = lambda line: print(line, flush=True)) -> Dict[str, Any]:
    """Brings the index up to date: what changed gets a vector, what is gone or private now is dropped."""
    settings = load()
    if settings.get("on") is not True:
        return {"ok": True, "on": False}
    embed = Embedder(settings)
    store = open_store()
    with store.lock():
        wanted, left_out = sources(store)
    built_at = index_folder() / "meaning-built.json"
    built = _read(built_at)
    size = len(embed(["ready"])[0])
    index = open_index(settings, size)
    about = {"root": str(store.gate.vault_root), "model": f"{embed.kind}:{embed.url}:{embed.model}", "size": size, "store": settings.get("store") or ""}
    if any(built.get(k) != v for k, v in about.items()):
        index.destroy()  # vectors of another model or other notes cannot be compared
        index = open_index(settings, size)
    have = index.hashes()
    index.drop([path for path in have if path not in wanted])
    _write(built_at, {**built, **about, "notes": 0, "ideas": 0})
    changed = [path for path, (_, mark, _) in wanted.items() if have.get(path) != mark]
    for number, path in enumerate(changed):
        kind, mark, pieces = wanted[path]
        vectors: List[List[float]] = []
        for start in range(0, len(pieces), BATCH):
            vectors += embed([f"{title}\n{text}" for title, text in pieces[start:start + BATCH]])
        index.put(path, [(path, n, kind, mark, title, text, vector) for n, ((title, text), vector) in enumerate(zip(pieces, vectors))])
        if number % 5 == 0:
            tell(json.dumps({"read": number + 1, "of": len(changed)}))
    counts = {
        "notes": sum(kind == "note" for kind, _, _ in wanted.values()),
        "ideas": sum(kind == "idea" for kind, _, _ in wanted.values()),
        "left_out": left_out,
    }
    _write(built_at, {**about, **counts})
    _write(index_folder() / "meaning-near.json", near(index))
    return {"ok": True, "on": True, "changed": len(changed), **counts}


# How close two vectors are is a number up to 1. These were measured with bge-m3
NOTE_FLOOR = 0.50       # a passage that is about the idea
IDEA_FLOOR = 0.52       # a learned idea that a new one can build on
NEAR_FLOOR = 0.72       # two ideas that are easy to mix up


def near(index: Any) -> Dict[str, List[str]]:
    """For every idea the two ideas that are closest to it, when they are close enough to be mixed up."""
    ideas = [(path[len("idea:"):], vector) for path, _, _, vector in index.vectors("idea")]
    out: Dict[str, List[str]] = {}
    for name, vector in ideas:
        close = sorted(((sum(map(operator.mul, vector, other)), n) for n, other in ideas if n != name), reverse=True)
        found = [n for score, n in close[:2] if score >= NEAR_FLOOR]
        if found:
            out[name] = found
    return out


def query(asks: Sequence[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
    """For each {text, kind, k, floor?} the closest entries of the index, best first."""
    settings = load()
    if settings.get("on") is not True:
        return [[] for _ in asks]
    embed = Embedder(settings)
    store = open_store()
    vectors = embed([str(a["text"])[:4000] for a in asks]) if asks else []
    index = open_index(settings, len(vectors[0]) if vectors else 0)
    out = []
    for ask, vector in zip(asks, vectors):
        kind = "idea" if ask.get("kind") == "idea" else "note"
        floor = ask.get("floor", IDEA_FLOOR if kind == "idea" else NOTE_FLOOR)
        k = int(ask.get("k") or 3)
        found = []
        for score, path, title, text in index.search(vector, kind, k * 4):
            # The list of private folders may have changed since the index was made
            if score < floor or len(found) >= k or (kind == "note" and store.gate.is_private(store.gate.vault_root / path)):
                continue
            if ask.get("not") and path.startswith(f"idea:{ask['not']}/"):
                continue
            found.append({"score": round(score, 3), "path": path, "title": title, "text": text})
        out.append(found)
    return out


def turn_on(asked: Dict[str, Any]) -> Dict[str, Any]:
    """Saves the choice only when the model gives a vector and the index can be opened."""
    before = load()
    text = {key: str(asked.get(key) or "").strip() for key in ("kind", "url", "model", "store", "key", "store_key")}
    kind = text["kind"] or before.get("kind") or "ollama"
    if kind not in KINDS:
        raise Trouble(f"Unknown kind of model {kind!r}.")
    url = (text["url"] or KINDS[kind]["url"]).rstrip("/")
    why = providers.check_url(url)
    if why:
        raise Trouble(why)
    store = "" if text["store"] in ("", "local") else text["store"]
    if store and store == describe()["store"]:
        store = before["store"]  # the page only knows the address without its password
    # A key belongs to the address it was typed for
    same = lambda a, b: bool(a) and bool(b) and providers.origin(a) == providers.origin(b)
    key = text["key"] or (before.get("key") if same(before.get("url") or KINDS[before.get("kind") or "ollama"]["url"], url) else "") or ""
    if not key and kind == "openai" and providers.origin(url) == providers.origin(KINDS["openai"]["url"]):
        key = os.environ.get("OPENAI_API_KEY", "")
    store_key = text["store_key"] or (before.get("store_key") if store and store == before.get("store") else "") or ""
    new = {"on": True, "kind": kind, "url": url, "model": text["model"] or KINDS[kind]["model"], "key": key,
           "store": store, "store_key": store_key}
    size = len(Embedder(new)(["ready"])[0])
    open_index(new, size)
    if (before.get("store") or "") != store:
        forget(before)
    _write(settings_file(), new)
    return describe()


def forget(settings: Dict[str, Any]) -> Optional[str]:
    """Deletes the index. Returns why it could not, or None."""
    if not settings:
        return None
    try:
        open_index(settings).destroy()
    except (Trouble, OSError, sqlite3.Error) as exc:
        return str(exc)
    finally:
        for name in ("meaning-built.json", "meaning-near.json"):
            (index_folder() / name).unlink(missing_ok=True)
    return None


def turn_off() -> Dict[str, Any]:
    settings = load()
    kept = forget(settings) if settings.get("on") else None
    if settings:
        _write(settings_file(), {**settings, "on": False})
    return {**describe(), **({"kept": f"The index could not be deleted: {kept}"} if kept else {})}


def near_ideas() -> Dict[str, List[str]]:
    """What `work` found last. Empty when search by meaning is off."""
    return _read(index_folder() / "meaning-near.json") if is_on() else {}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Search by meaning over your notes and ideas")
    parser.add_argument("command", choices=("status", "on", "off", "work", "find", "query", "pull"))
    parser.add_argument("text", nargs="?", help="what to find, or - to read the choice as JSON")
    for name in ("kind", "url", "model", "store"):
        parser.add_argument(f"--{name}")
    args = parser.parse_args(argv)
    try:
        if args.command == "status":
            out: Any = {"ok": True, **describe()}
        elif args.command == "on":
            asked = json.load(sys.stdin) if args.text == "-" else {
                **{name: getattr(args, name) for name in ("kind", "url", "model", "store")},
                "key": os.environ.get(providers.KEY_VARIABLE), "store_key": os.environ.get(STORE_KEY_VARIABLE),
            }
            out = {"ok": True, **turn_on(asked)}
        elif args.command == "off":
            out = {"ok": True, **turn_off()}
        elif args.command == "work":
            out = work()
        elif args.command == "pull":
            asked = json.load(sys.stdin) if args.text == "-" else {"model": args.text, "url": args.url}
            out = pull(str(asked.get("model") or KINDS["ollama"]["model"]), str(asked.get("url") or ""))
        elif args.command == "query":
            out = {"ok": True, "found": query(json.load(sys.stdin)["ask"])}
        else:
            if not args.text:
                raise Trouble("Say what to look for.")
            if not is_on():
                raise Trouble("Search by meaning is off. Turn it on with `meaning.py on`.")
            notes, ideas = query([{"text": args.text, "kind": k, "k": 5, "floor": 0.0} for k in ("note", "idea")])
            out = {"ok": True, "notes": notes, "ideas": ideas}
    except (Trouble, engine.MnemosyneError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"ok": False, "error": getattr(exc, "message", str(exc))}, ensure_ascii=False))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
