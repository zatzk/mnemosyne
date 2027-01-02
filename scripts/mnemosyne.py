#!/usr/bin/env python3
"""
Mnemosyne Core Engine — Deterministic CLI-First FSRS-4.5 & Zettelkasten Study Engine.

Implements RFC-MNEMOSYNE-CORE-001 (v1.1.0) and PRD-MNEMOSYNE-CORE-001 (v1.1.0).
Air-gapped Python 3.10+ standard-library-only engine structured into 8 strict LLD layers:
  Section 0 — Domain Exceptions & Value Objects
  Section 1 — VaultGate (Security, Sanctuary & Path Boundary)
  Section 2 — LockMgr & StateStore (POSIX PID Mutex, Atomic I/O & OCC)
  Section 3 — DAGEngine (Kahn's O(V+E) Topo-Sort, Prerequisite Propagation & OPT-02 Frontier Probe)
  Section 4 — FSRSEngine (Exact 17-Weight FSRS-4.5, Coordinate-Search Refit & OPT-01 sync-sr Bridge)
  Section 5 — StashEngine (Claim-Check SHA-256 & Zero-Context Assessor Isolation)
  Section 6 — ASTEval (Restricted Math Verifier, OPT-03 Cached Vector & 5-Slip Diagnosis)
  Section 7 — MDCompiler (SEC-YAML-01 Span-Preserving YAML Patcher, OCC Managed Blocks & MoC)
  Section 8 — CLIGate & Selftest (>= 350 Deterministic Assertions in Isolated Tempdirs)
"""

import argparse
import ast
import base64
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
import html
import http.server
import json
import math
import os
from pathlib import Path
import random
import re
import shlex
import shutil
import statistics
import sys
import tempfile
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser

# ==============================================================================
# SECTION 0 — DOMAIN EXCEPTIONS & VALUE OBJECTS
# ==============================================================================

ENGINE_VERSION = "1.0.0"
SCHEMA_VERSION = 1

ALLOWED_STDLIB_IMPORTS: Tuple[str, ...] = (
    "mnemosyne_storage",  # not stdlib: the database ledger next to this file, loaded only when one is configured
    "argparse",
    "ast",
    "base64",
    "dataclasses",
    "datetime",
    "enum",
    "hashlib",
    "html",
    "http",
    "json",
    "math",
    "os",
    "pathlib",
    "random",
    "re",
    "shlex",
    "shutil",
    "statistics",
    "sys",
    "tempfile",
    "time",
    "typing",
    "unicodedata",
    "urllib",
    "uuid",
    "webbrowser",
)

FORBIDDEN_AST_CALLS: Tuple[str, ...] = (
    "eval",
    "exec",
    "compile",
    "__import__",
    "system",
    "popen",
)


class ExitCode(int, Enum):
    OK = 0
    VALIDATION_ERROR = 1
    SANCTUARY_VIOLATION = 2
    CONCURRENCY_OR_CORRUPTION = 3


class MnemosyneError(Exception):
    """Base domain exception mapped deterministically to CLI exit codes 1, 2, or 3."""

    exit_code: int = ExitCode.VALIDATION_ERROR

    def __init__(
        self,
        message: str,
        *,
        exit_code: Optional[int] = None,
        details: Optional[Any] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if exit_code is not None:
            self.exit_code = int(exit_code)
        self.details = details

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "ok": False,
            "error": self.__class__.__name__,
            "exit_code": self.exit_code,
            "message": self.message,
        }
        if self.details is not None:
            payload["details"] = self.details
        return payload


class ValidationError(MnemosyneError):
    """Exit code 1: Domain, schema, DAG cycle, rubric, or receipt validation failure."""

    exit_code = ExitCode.VALIDATION_ERROR


class StorageError(MnemosyneError):
    """Exit code 1: the database could not be used."""


class SanctuaryViolationError(MnemosyneError):
    """Exit code 2: Sanctuary violation (private folder, .git, .obsidian, traversal, allowlist)."""

    exit_code = ExitCode.SANCTUARY_VIOLATION


class ConcurrencyOrCorruptionError(MnemosyneError):
    """Exit code 3: Lock timeout, malformed YAML frontmatter, or missing managed-block markers."""

    exit_code = ExitCode.CONCURRENCY_OR_CORRUPTION


@dataclass(frozen=True)
class FSRSState:
    s: Optional[float] = None
    d: Optional[float] = None
    due: Optional[str] = None
    last: Optional[str] = None
    interval: int = 0
    reps: int = 0
    lapses: int = 0
    relearn_step: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "s": round(self.s, 4) if self.s is not None else None,
            "d": round(self.d, 4) if self.d is not None else None,
            "due": self.due,
            "last": self.last,
            "interval": int(self.interval),
            "reps": int(self.reps),
            "lapses": int(self.lapses),
            "relearn_step": int(self.relearn_step),
        }

    @classmethod
    def from_dict(cls, raw: Optional[Dict[str, Any]]) -> "FSRSState":
        if not isinstance(raw, dict):
            return cls()
        s_val = as_finite_float(raw.get("s"))
        d_val = as_finite_float(raw.get("d"))
        due_val = raw.get("due") if isinstance(raw.get("due"), str) else None
        last_val = raw.get("last") if isinstance(raw.get("last"), str) else None
        ivl_val = int(as_finite_float(raw.get("interval"), 0.0) or 0)
        reps_val = max(0, int(as_finite_float(raw.get("reps"), 0.0) or 0))
        lapses_val = max(0, int(as_finite_float(raw.get("lapses"), 0.0) or 0))
        relearn_val = max(0, int(as_finite_float(raw.get("relearn_step"), 0.0) or 0))
        return cls(
            s=s_val,
            d=d_val,
            due=due_val,
            last=last_val,
            interval=ivl_val,
            reps=reps_val,
            lapses=lapses_val,
            relearn_step=relearn_val,
        )


@dataclass(frozen=True)
class SRFrontmatter:
    sr_due: str
    sr_interval: int
    sr_ease: int
    mnemosyne_sid: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sr-due": self.sr_due,
            "sr-interval": int(self.sr_interval),
            "sr-ease": int(self.sr_ease),
            "mnemosyne_sid": self.mnemosyne_sid,
        }


@dataclass(frozen=True)
class StashRecord:
    sid: str
    captured_at: str
    topic: str
    node: str
    event_kind: str
    node_kind: str
    claim: str
    probe: str
    rubric: Tuple[str, ...]
    production: str
    production_clipped: bool
    confidence: Optional[int]
    hint_used: int
    stash_sha256: str
    produced: bool = True
    thinking: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sid": self.sid,
            "captured_at": self.captured_at,
            "topic": self.topic,
            "node": self.node,
            "kind": self.event_kind,
            "event_kind": self.event_kind,
            "node_kind": self.node_kind,
            "claim": self.claim,
            "probe": self.probe,
            "rubric": list(self.rubric),
            "production": self.production,
            "produced": self.produced,
            "production_clipped": self.production_clipped,
            "confidence": self.confidence,
            "hint_used": self.hint_used,
            "stash_sha256": self.stash_sha256,
            "thinking": self.thinking,
        }


@dataclass(frozen=True)
class AssessorEnvelope:
    sid: str
    stash_sha256: str
    topic: str
    node: str
    kind: str
    event_kind: str
    node_kind: str
    claim: str
    probe: str
    rubric: Tuple[str, ...]
    production: str
    production_clipped: bool
    confidence: Optional[int]
    produced: bool = True
    thinking: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        # Strict zero-context whitelist: never includes FSRS state or conversation history
        return {
            "sid": self.sid,
            "stash_sha256": self.stash_sha256,
            "topic": self.topic,
            "node": self.node,
            "kind": self.kind,
            "event_kind": self.event_kind,
            "node_kind": self.node_kind,
            "claim": self.claim,
            "probe": self.probe,
            "rubric": list(self.rubric),
            "production": self.production,
            "produced": self.produced,
            "production_clipped": self.production_clipped,
            "confidence": self.confidence,
            "thinking": self.thinking,
        }


@dataclass(frozen=True)
class ReceiptRecord:
    id: str
    sid: str
    stash_sha256: str
    ts: str
    captured_at: str
    settled_at: str
    source: str
    topic: str
    node: str
    kind: str
    node_kind: str
    grade: str
    rating: str
    score: int
    produced: bool
    confidence: Optional[int]
    error_class: Optional[str]
    criteria_met: Tuple[bool, ...]
    probe_gap: Tuple[int, ...]
    misconceptions: Tuple[str, ...]
    production: str
    rationale: str
    fsrs_transition: Dict[str, Any]
    artifact_present: bool
    engine_version: str = ENGINE_VERSION
    probe: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "sid": self.sid,
            "stash_sha256": self.stash_sha256,
            "ts": self.ts,
            "captured_at": self.captured_at,
            "settled_at": self.settled_at,
            "source": self.source,
            "topic": self.topic,
            "node": self.node,
            "kind": self.kind,
            "node_kind": self.node_kind,
            "grade": self.grade,
            "rating": self.rating,
            "score": self.score,
            "produced": self.produced,
            "confidence": self.confidence,
            "error_class": self.error_class,
            "criteria_met": list(self.criteria_met),
            "probe_gap": list(self.probe_gap),
            "misconceptions": list(self.misconceptions),
            "production": self.production,
            "rationale": self.rationale,
            "fsrs_transition": dict(self.fsrs_transition),
            "artifact_present": self.artifact_present,
            "engine_version": self.engine_version,
            **({"probe": self.probe} if self.probe is not None else {}),
        }


@dataclass(frozen=True)
class NoteEnvelope:
    note_path: str
    body_hash: str
    st_mtime_ns: int
    st_size: int
    status: str = "permanent"
    anki_note_id: Optional[int] = None
    anki_card_id: Optional[int] = None
    last_anki_revlog_id: Optional[int] = None
    conflict_snapshot: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "note_path": self.note_path,
            "status": self.status,
            "body_hash": self.body_hash,
            "st_mtime_ns": int(self.st_mtime_ns),
            "st_size": int(self.st_size),
        }
        if self.anki_note_id is not None:
            d["anki_note_id"] = int(self.anki_note_id)
        if self.anki_card_id is not None:
            d["anki_card_id"] = int(self.anki_card_id)
        if self.last_anki_revlog_id is not None:
            d["last_anki_revlog_id"] = int(self.last_anki_revlog_id)
        if self.conflict_snapshot:
            d["conflict_snapshot"] = self.conflict_snapshot
        return d


@dataclass(frozen=True)
class VerifyExprReport:
    expected: str
    actual: str
    variables: Tuple[str, ...]
    equivalent: bool
    slip_candidate: bool
    slip_kind: Optional[str]
    error_class_hint: Optional[str]
    max_abs_error: float
    max_rel_error: float
    points_tested: int
    runtime_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "expected": self.expected,
            "actual": self.actual,
            "variables": list(self.variables),
            "equivalent": self.equivalent,
            "slip_candidate": self.slip_candidate,
            "slip_kind": self.slip_kind,
            "error_class_hint": self.error_class_hint,
            "max_abs_error": round(self.max_abs_error, 12),
            "max_rel_error": round(self.max_rel_error, 12),
            "points_tested": self.points_tested,
            "runtime_ms": round(self.runtime_ms, 3),
        }


# ------------------------------------------------------------------------------
# Common Pure Utilities
# ------------------------------------------------------------------------------

def as_finite_float(x: Any, default: Optional[float] = None) -> Optional[float]:
    if isinstance(x, bool) or x is None:
        return default
    if isinstance(x, (int, float)):
        v = float(x)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    if isinstance(x, str):
        try:
            v = float(x.strip())
            if math.isnan(v) or math.isinf(v):
                return default
            return v
        except ValueError:
            return default
    return default


def clamp_num(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def current_date() -> date:
    env_today = os.environ.get("MNEMOSYNE_TODAY")
    if env_today:
        try:
            return date.fromisoformat(env_today.strip()[:10])
        except ValueError as exc:
            raise ValidationError(f"Invalid MNEMOSYNE_TODAY={env_today!r}: {exc}") from exc
    return date.today()


def current_iso_timestamp() -> str:
    env_today = os.environ.get("MNEMOSYNE_TODAY")
    if env_today:
        d = current_date()
        return f"{d.isoformat()}T12:00:00Z"
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_day(stamp: Any) -> Optional[date]:
    """The learner's own calendar day for a timestamp; two answers in one evening share it."""
    text = str(stamp or "").strip()
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return parse_iso_date(text)
    return moment.astimezone().date() if moment.tzinfo else moment.date()


def parse_iso_date(s: Any) -> Optional[date]:
    if not s or not isinstance(s, str):
        return None
    try:
        return date.fromisoformat(s.strip()[:10])
    except ValueError:
        return None


# ==============================================================================
# SECTION 1 — VAULTGATE (SECURITY, SANCTUARY & PATH BOUNDARY)
# ==============================================================================

_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SANCTUARY_PARTS = frozenset({".git", ".obsidian"})  # never opened, whatever is configured
_ILLEGAL_FILENAME_CHARS_RE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')

DATA_IN_NOTES = ".mnemosyne"   # where the progress data goes when nothing else is chosen
# An installation from before `where`: its data is found in the notes folder, and what it relied on stays
EARLIER_DATA = "99 - Meta/mnemosyne-state"
EARLIER_PRIVATE: Tuple[str, ...] = ("05 - Fleeting",)
EARLIER_TOPICS: Tuple[str, ...] = ("02 - Areas", "04 - Permanent")  # topics lived here before the Mnemosyne folder

REQUIRED_CSP_DIRECTIVES: Tuple[str, ...] = (
    "default-src 'none'",
    "connect-src 'none'",
)


HOME_NAME = "Mnemosyne"
DEFAULT_MAIN_FOLDER = ""


def home_in(main: str) -> str:
    """`Study` gives `Study/Mnemosyne`; an empty text is the top of the notes folder."""
    return f"{main}/{HOME_NAME}" if main else HOME_NAME


class Places:
    """
    Where this installation keeps things, in `~/.config/mnemosyne/config.json`: `notes` (a folder), `data`
    (a folder or a database URL) and `private` (folders in the notes folder that are never opened).
    A flag or an environment variable wins over the file, and nothing in it is required.
    """

    @staticmethod
    def file() -> Path:
        folder = os.environ.get("MNEMOSYNE_CONFIG_DIR")
        if not folder:
            folder = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "mnemosyne")
        return Path(folder) / "config.json"

    @classmethod
    def read(cls) -> Dict[str, Any]:
        try:
            data = json.loads(cls.file().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            # Going on without it could open a folder that was meant to stay private
            raise ValidationError(f"Cannot read the config file {str(cls.file())!r}: {exc}") from exc
        return data if isinstance(data, dict) else {}

    @classmethod
    def write(cls, values: Dict[str, Any]) -> None:
        target = cls.file()
        target.parent.mkdir(parents=True, exist_ok=True)
        # mkstemp creates the file readable by its owner only: a database URL can hold a password
        fd, tmp_path = tempfile.mkstemp(dir=str(target.parent), prefix=".mnemosyne_tmp_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(values, indent=2, ensure_ascii=False) + "\n")
        os.replace(tmp_path, str(target))

    @staticmethod
    def is_url(data: str) -> bool:
        return "://" in data

    @staticmethod
    def default_notes() -> Path:
        documents = Path("~/Documents").expanduser()
        return documents if documents.is_dir() else Path("~").expanduser()


class VaultGate:
    """
    Single security boundary. Nothing in `.git`, `.obsidian` or a private folder is opened (Exit Code 2).
    In the notes folder, everything else may be read, and only the Mnemosyne folder and the data folder
    are written.
    """

    def __init__(
        self,
        vault_override: Optional[Union[str, Path]] = None,
        state_override: Optional[Union[str, Path]] = None,
        repo_root: Optional[Path] = None,
        private: Optional[Sequence[str]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.repo_root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
        self.config = Places.read() if config is None else config
        notes = vault_override or os.environ.get("MNEMOSYNE_VAULT_PATH")
        state = state_override or os.environ.get("MNEMOSYNE_STATE_DIR")
        database = os.environ.get("MNEMOSYNE_DATABASE_URL")
        self.given = bool(notes or state or database)  # folders from outside the config file
        configured = self.config.get("notes")
        self.vault_root = self._folder(notes or configured or Places.default_notes())
        self.home = HOME_NAME  # StateStore.home() knows the main folder
        self.private: Tuple[str, ...] = ()
        self.earlier = (self.vault_root / EARLIER_DATA / "learner-model.json").is_file()
        self.old_roots = EARLIER_TOPICS if self.earlier else ()
        configured_here = bool(configured) and self._folder(configured) == self.vault_root
        wanted = list(private if private is not None else self.config.get("private") or ())
        if self.earlier and private is None and not (configured_here and "private" in self.config):
            wanted += [p for p in EARLIER_PRIVATE if p not in wanted]  # until a list is chosen
        self.private = tuple(str(p).strip().strip("/") for p in wanted if str(p).strip().strip("/"))

        # The data of the config file belongs to the notes folder of the config file, not to another one
        data = None
        if not notes or configured_here:
            data = self.config.get("data")
        self.database: Optional[str] = None
        if database and not state_override:
            self.database = database
        elif data and not state:
            if Places.is_url(data):
                self.database = data
            else:
                state = data
        self.state_dir = self._folder(state) if state else (
            self.vault_root / (EARLIER_DATA if self.earlier else DATA_IN_NOTES)
        ).resolve(strict=False)
        self._check_private(self.vault_root)
        self._check_private(self.state_dir)

    def _folder(self, raw: Union[str, Path]) -> Path:
        path = Path(str(raw)).expanduser()
        self._check_parts_for_sanctuary(path)
        resolved = path.resolve(strict=False)
        self._check_parts_for_sanctuary(resolved)
        return resolved

    def is_private(self, path_obj: Union[str, Path]) -> Optional[str]:
        """The private folder that the path is in, or None. A single name counts wherever it stands."""
        path = Path(path_obj)
        root = getattr(self, "vault_root", None)
        inside = root is not None and path.is_absolute() and self._is_subpath(path, root)
        parts = [self._normalize_part(p) for p in (path.relative_to(root) if inside else path).parts]
        for entry in self.private:
            wanted = [self._normalize_part(p) for p in entry.split("/") if p]
            if (wanted[0] in parts if len(wanted) == 1 else (inside or not path.is_absolute()) and parts[: len(wanted)] == wanted):
                return entry
        return None

    def _check_private(self, path_obj: Path) -> None:
        entry = self.is_private(path_obj)
        if entry:
            raise SanctuaryViolationError(
                f"PRIVATE FOLDER: {entry!r} is never opened (Exit Code 2).",
                details={"violating_path": str(path_obj), "component": entry},
            )

    @staticmethod
    def _normalize_part(part: str) -> str:
        return unicodedata.normalize("NFC", part).strip().rstrip(".").strip().lower()

    @classmethod
    def _check_parts_for_sanctuary(cls, path_obj: Path) -> None:
        for part in path_obj.parts:
            if cls._normalize_part(part) in _SANCTUARY_PARTS:
                raise SanctuaryViolationError(
                    f"SANCTUARY VIOLATION: Access to {part!r} is strictly forbidden (Exit Code 2).",
                    details={"violating_path": str(path_obj), "component": part},
                )

    @staticmethod
    def _is_subpath(child: Path, parent: Path) -> bool:
        try:
            return child.is_relative_to(parent)
        except ValueError:
            return False

    def _enforce_vault_allowlist(self, resolved_target: Path, mode: str) -> None:
        """What is not private may be read. Written is only what belongs to Mnemosyne."""
        if mode != "w":
            return
        rel_posix = resolved_target.relative_to(self.vault_root).as_posix()
        allowed = [self.home, *self.old_roots]
        if self.state_dir != self.vault_root and self._is_subpath(self.state_dir, self.vault_root):
            allowed.append(self.state_dir.relative_to(self.vault_root).as_posix())
        for prefix in allowed:
            if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
                return
        raise SanctuaryViolationError(
            f"VAULT ALLOWLIST VIOLATION: {mode.upper()} operation on {rel_posix!r} is outside the Mnemosyne folder.",
            details={"path": str(resolved_target), "relative": rel_posix, "mode": mode},
        )

    def validate_path(
        self,
        target_path: Union[str, Path],
        mode: str = "r",
        *,
        require_in_vault: bool = False,
        allow_external_io: bool = False,
    ) -> Path:
        """
        Inspects lexical and resolved canonical path components.
        Raises SanctuaryViolationError (Exit Code 2) on:
          - Any component matching '.git' or '.obsidian', or inside a private folder
          - Any '..' traversal component
          - Symlink escapes out of vault_root when targeting vault paths
          - Writes inside vault_root outside the Mnemosyne folder and the data folder
        """
        if not isinstance(target_path, (str, Path)) or not str(target_path).strip():
            raise ValidationError("Empty or invalid file path.")
        raw_str = str(target_path)
        if "\x00" in raw_str:
            raise SanctuaryViolationError("NUL byte injection in file path.")

        lexical = Path(raw_str)
        if ".." in lexical.parts:
            raise SanctuaryViolationError(
                f"PATH TRAVERSAL BLOCKED: '..' component detected in {raw_str!r}.",
                details={"path": raw_str},
            )
        self._check_parts_for_sanctuary(lexical)
        self._check_private(lexical)

        # If relative and require_in_vault, anchor to vault_root
        if not lexical.is_absolute() and require_in_vault:
            candidate = self.vault_root / lexical
        else:
            candidate = lexical.expanduser()

        if ".." in candidate.parts:
            raise SanctuaryViolationError(
                f"PATH TRAVERSAL BLOCKED: '..' component in candidate path {str(candidate)!r}."
            )
        self._check_parts_for_sanctuary(candidate)
        self._check_private(candidate)

        resolved = candidate.resolve(strict=False)
        self._check_parts_for_sanctuary(resolved)
        self._check_private(resolved)

        # Check symlink escape if the lexical candidate was inside vault_root
        abs_candidate = Path(os.path.abspath(str(candidate)))
        if self._is_subpath(abs_candidate, self.vault_root) and not self._is_subpath(
            resolved, self.vault_root
        ):
            raise SanctuaryViolationError(
                f"SYMLINK ESCAPE BLOCKED: {str(candidate)!r} resolves outside vault root to {str(resolved)!r}."
            )

        if require_in_vault and not self._is_subpath(resolved, self.vault_root):
            raise SanctuaryViolationError(
                f"CONTAINMENT VIOLATION: {str(resolved)!r} is outside vault root {str(self.vault_root)!r}."
            )

        if self._is_subpath(resolved, self.vault_root):
            # Allow state_dir if explicitly configured inside vault allowlist
            self._enforce_vault_allowlist(resolved, mode=mode)
            return resolved

        if self._is_subpath(resolved, self.state_dir):
            return resolved

        if allow_external_io:
            return resolved

        raise SanctuaryViolationError(
            f"UNTRUSTED PATH BLOCKED: {str(resolved)!r} is outside vault and state directories."
        )

    @classmethod
    def validate_slug(cls, slug: Any, what: str = "slug") -> str:
        if not isinstance(slug, str) or not slug:
            raise ValidationError(f"Invalid {what}: must be a non-empty string.")
        if "\x00" in slug or ".." in slug or "/" in slug or "\\" in slug:
            norm = cls._normalize_part(slug)
            for s_part in _SANCTUARY_PARTS:
                if s_part in norm:
                    raise SanctuaryViolationError(f"Sanctuary reference in {what}: {slug!r}")
            if ".." in slug or "/" in slug or "\\" in slug or "\x00" in slug:
                raise SanctuaryViolationError(f"Path traversal or separator in {what}: {slug!r}")
        norm = cls._normalize_part(slug)
        if norm in _SANCTUARY_PARTS:
            raise SanctuaryViolationError(f"Sanctuary keyword in {what}: {slug!r}")
        if not _SLUG_RE.match(slug):
            raise ValidationError(
                f"Invalid {what} {slug!r}: must match ^[A-Za-z0-9][A-Za-z0-9._-]{{0,127}}$."
            )
        return slug

    @classmethod
    def sanitize_title(cls, title: str, fallback: str = "Untitled") -> str:
        if not isinstance(title, str) or not title.strip():
            return fallback
        nfc = unicodedata.normalize("NFC", title)
        cleaned = _ILLEGAL_FILENAME_CHARS_RE.sub("-", nfc)
        cleaned = re.sub(r"\s+", " ", cleaned).strip().strip(".")
        if not cleaned or cls._normalize_part(cleaned) in _SANCTUARY_PARTS or cleaned in (".", ".."):
            raise SanctuaryViolationError(f"Title {title!r} sanitizes to a reserved or sanctuary name.")
        return cleaned[:180].strip()

    @staticmethod
    def validate_offline_html_csp(html_content: str) -> None:
        if not isinstance(html_content, str):
            raise ValidationError("HTML content must be a string.")
        lower = html_content.lower()
        if "content-security-policy" not in lower:
            raise ValidationError("HTML artifact missing Content-Security-Policy meta tag.")
        for directive in REQUIRED_CSP_DIRECTIVES:
            if directive not in lower:
                raise ValidationError(f"HTML artifact CSP missing required directive: {directive!r}")
        # Reject external network URLs in src/href
        if re.search(r'\b(?:src|href)\s*=\s*["\']\s*https?://', html_content, re.I):
            raise ValidationError("HTML artifact contains forbidden external http(s):// src/href resource.")

    @staticmethod
    def validate_loopback_url(url: Any) -> str:
        """
        SEC-ANKI-01: Strictly confines AnkiConnect RPC transport to local loopback HTTP
        endpoints (127.0.0.1, localhost, ::1). Raises SanctuaryViolationError (Exit Code 2)
        on any external host, non-http scheme, userinfo (@), or invalid port.
        """
        if not isinstance(url, str) or not url.strip():
            raise SanctuaryViolationError("LOOPBACK VIOLATION: Empty or non-string AnkiConnect URL (Exit Code 2).")
        s = url.strip()
        if any(ch in s for ch in ("@", "\x00", "\r", "\n", " ", "\t")):
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Forbidden character or credentials in URL {url!r} (Exit Code 2)."
            )
        parsed = urllib.parse.urlparse(s)
        if parsed.scheme != "http":
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Only 'http' loopback scheme is allowed, got {parsed.scheme!r} in {url!r} (Exit Code 2)."
            )
        if parsed.username is not None or parsed.password is not None:
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Credentials forbidden in loopback URL {url!r} (Exit Code 2)."
            )
        host = (parsed.hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Host {host!r} in {url!r} is not loopback (127.0.0.1, localhost, ::1) (Exit Code 2)."
            )
        try:
            port = parsed.port if parsed.port is not None else 8765
        except ValueError as exc:
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Invalid port in {url!r}: {exc} (Exit Code 2)."
            ) from exc
        if not (1 <= int(port) <= 65535):
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Port {port} out of range 1..65535 in {url!r} (Exit Code 2)."
            )
        if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
            raise SanctuaryViolationError(
                f"LOOPBACK VIOLATION: Unexpected path/query/fragment in AnkiConnect URL {url!r} (Exit Code 2)."
            )
        host_fmt = f"[{host}]" if ":" in host else host
        return f"http://{host_fmt}:{int(port)}"


# ==============================================================================
# SECTION 2 — LOCKMGR & ATOMIC I/O (STATESTORE)
# ==============================================================================

LOCK_TIMEOUT_S = 10.0
LOCK_STALE_S = 60.0

DEFAULT_LEARNER_MODEL: Dict[str, Any] = {
    "schema": SCHEMA_VERSION,
    "engine_version": ENGINE_VERSION,
    "created": None,
    "memory": {
        "fsrs_params": [
            0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031,
            1.6474, 1.0461 if False else 0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755,
        ],
        "desired_retention": 0.90,
        "interval_multiplier": 1.0,
        "last_refit": None,
    },
    "challenge_band": {
        "target_success": 0.85,
        "hint_budget": 2,
    },
    "strategy_weights": {
        "derivation_first": 0.65,
        "example_first": 0.35,
    },
    "settings": {
        "default_mode": "standard",
        "artifacts": "threshold-only",
        "ambient": "quiet",
        "decay_notice": "on",
        "relearning": "on",
        "main_folder": None,
    },
    "interests": ["distributed systems", "category theory", "systems engineering"],
    "goals": [],
}


class LockMgr:
    """
    DBA-LOCK-02: Re-entrant in-process lock depth counter + POSIX O_CREAT | O_EXCL +
    os.kill(pid, 0) ESRCH dead-holder detection + race-free stale break.
    """

    _depths: Dict[str, int] = {}

    def __init__(
        self,
        lock_path: Path,
        timeout_s: float = LOCK_TIMEOUT_S,
        stale_s: float = LOCK_STALE_S,
    ) -> None:
        self.lock_path = lock_path.resolve(strict=False)
        self.key = str(self.lock_path)
        self.timeout_s = timeout_s
        self.stale_s = stale_s

    @staticmethod
    def _is_pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    def _read_holder(self) -> Tuple[Optional[int], Optional[float]]:
        try:
            raw = self.lock_path.read_text(encoding="utf-8").strip()
            if ":" in raw:
                pid_str, ts_str = raw.split(":", 1)
                return int(pid_str), float(ts_str)
            return int(raw), None
        except (OSError, ValueError):
            return None, None

    def acquire(self) -> "LockMgr":
        cur_depth = self._depths.get(self.key, 0)
        if cur_depth > 0:
            self._depths[self.key] = cur_depth + 1
            return self

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_s
        my_pid = os.getpid()

        while True:
            try:
                fd = os.open(
                    str(self.lock_path),
                    os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                    0o600,
                )
                try:
                    payload = f"{my_pid}:{time.time():.6f}\n".encode("utf-8")
                    os.write(fd, payload)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                self._depths[self.key] = 1
                return self
            except FileExistsError:
                holder_pid, holder_ts = self._read_holder()
                if holder_pid == my_pid:
                    # Re-entrant recovery within same process
                    self._depths[self.key] = 1
                    return self

                stale = False
                if holder_pid is not None and not self._is_pid_alive(holder_pid):
                    stale = True
                else:
                    try:
                        mtime = holder_ts if holder_ts is not None else self.lock_path.stat().st_mtime
                        if (time.time() - mtime) > self.stale_s:
                            stale = True
                    except OSError:
                        continue

                if stale:
                    try:
                        os.unlink(self.lock_path)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        pass
                    continue

                if time.monotonic() >= deadline:
                    raise ConcurrencyOrCorruptionError(
                        f"Timed out waiting for lock {str(self.lock_path)!r} held by PID {holder_pid}.",
                        details={"lock_path": str(self.lock_path), "holder_pid": holder_pid},
                    )
                time.sleep(0.02)

    def release(self) -> None:
        cur_depth = self._depths.get(self.key, 0)
        if cur_depth <= 0:
            return
        if cur_depth > 1:
            self._depths[self.key] = cur_depth - 1
            return
        self._depths.pop(self.key, None)
        try:
            os.unlink(self.lock_path)
        except OSError:
            pass

    def __enter__(self) -> "LockMgr":
        return self.acquire()

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()


class StateStore:
    """
    The progress data: files in the data folder (crash-safe atomic I/O, corruption quarantine, conflict
    snapshots), or a database. Notes are always files.
    """

    def __init__(self, gate: VaultGate, lock_timeout_s: float = LOCK_TIMEOUT_S) -> None:
        self.gate = gate
        self.state_dir = gate.state_dir
        self.lock_timeout_s = lock_timeout_s
        self.db: Any = None
        if gate.database:
            import mnemosyne_storage

            self.db = mnemosyne_storage.open_ledger(
                gate.database, "default", error=StorageError, busy_error=ConcurrencyOrCorruptionError,
                lock_timeout_s=lock_timeout_s,
            )
        self.home()

    def lock(self) -> Any:
        if self.db:
            return self.db.lock()
        return LockMgr(self.state_dir / ".mnemosyne.lock", timeout_s=self.lock_timeout_s)

    @staticmethod
    def _fsync_dir(dir_path: Path) -> None:
        try:
            dfd = os.open(str(dir_path), os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass

    def atomic_write_text(
        self,
        target_path: Union[str, Path],
        content: str,
        *,
        require_in_vault: bool = False,
        allow_external_io: bool = False,
    ) -> Path:
        resolved = self.gate.validate_path(
            target_path,
            mode="w",
            require_in_vault=require_in_vault,
            allow_external_io=allow_external_io,
        )
        resolved.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(resolved.parent),
            prefix=".mnemosyne_tmp_",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, str(resolved))
            self._fsync_dir(resolved.parent)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return resolved

    def atomic_write_bytes(
        self,
        target_path: Union[str, Path],
        data: bytes,
        *,
        require_in_vault: bool = False,
        allow_external_io: bool = False,
    ) -> Path:
        resolved = self.gate.validate_path(
            target_path,
            mode="w",
            require_in_vault=require_in_vault,
            allow_external_io=allow_external_io,
        )
        resolved.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(resolved.parent),
            prefix=".mnemosyne_tmp_",
        )
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, str(resolved))
            self._fsync_dir(resolved.parent)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise
        return resolved

    def state_path(self, *parts: str) -> Path:
        return self.state_dir.joinpath(*parts)

    def quarantine_corrupt(self, file_path: Path) -> Optional[Path]:
        if not file_path.exists():
            return None
        q_path = file_path.with_name(f"{file_path.name}.corrupt.{current_date().isoformat()}")
        try:
            os.replace(str(file_path), str(q_path))
            return q_path
        except OSError:
            return None

    def has(self, *rel_parts: str) -> bool:
        if self.db:
            return bool(self.db.has("/".join(rel_parts)))
        return self.state_path(*rel_parts).exists()

    def read_json(
        self,
        *rel_parts: str,
        default: Any = None,
        quarantine: bool = True,
    ) -> Any:
        if self.db:
            data = self.db.read_doc("/".join(rel_parts))
            return default if data is None else data
        target = self.gate.validate_path(self.state_path(*rel_parts), mode="r")
        if not target.exists():
            return default
        try:
            raw = target.read_text(encoding="utf-8")
            return json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            if quarantine:
                self.quarantine_corrupt(target)
            return default
        except FileNotFoundError:
            return default

    def write_json(self, obj: Any, *rel_parts: str) -> Path:
        if self.db:
            self.db.write_doc("/".join(rel_parts), obj)
            return self.state_path(*rel_parts)
        text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
        return self.atomic_write_text(self.state_path(*rel_parts), text)

    def read_jsonl(self, *rel_parts: str) -> List[Dict[str, Any]]:
        if self.db:
            return self.db.read_log("/".join(rel_parts))
        target = self.gate.validate_path(self.state_path(*rel_parts), mode="r")
        if not target.exists():
            return []
        rows: List[Dict[str, Any]] = []
        try:
            for line in target.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s:
                    continue
                try:
                    item = json.loads(s)
                    if isinstance(item, dict):
                        rows.append(item)
                except json.JSONDecodeError:
                    continue
        except FileNotFoundError:
            return []
        return rows

    def write_jsonl(self, rows: Iterable[Dict[str, Any]], *rel_parts: str) -> Path:
        if self.db:
            self.db.write_log("/".join(rel_parts), list(rows))
            return self.state_path(*rel_parts)
        lines = [json.dumps(r, ensure_ascii=False) for r in rows]
        text = ("\n".join(lines) + "\n") if lines else ""
        return self.atomic_write_text(self.state_path(*rel_parts), text)

    def append_jsonl(self, row: Dict[str, Any], *rel_parts: str) -> Path:
        existing = self.read_jsonl(*rel_parts)
        existing.append(row)
        return self.write_jsonl(existing, *rel_parts)

    def names(self, folder: str, suffix: str) -> List[str]:
        """The stored names in `folder` that end in `suffix`, without it."""
        if self.db:
            start = f"{folder}/"
            return sorted(n[len(start):-len(suffix)] for n in self.db.names() if n.startswith(start) and n.endswith(suffix))
        where = self.state_path(folder)
        if not where.is_dir():
            return []
        return sorted(p.name[:-len(suffix)] for p in where.iterdir() if p.is_file() and p.name.endswith(suffix) and not p.name.startswith("."))

    def everything(self) -> Dict[str, Any]:
        """All of the progress data by name, to move it somewhere else."""
        if self.db:
            names = self.db.names()
        else:
            names = [p.relative_to(self.state_dir).as_posix() for p in sorted(self.state_dir.rglob("*"))
                     if p.is_file() and p.suffix in (".json", ".jsonl", ".md") and not p.name.startswith(".")]
        out: Dict[str, Any] = {}
        for name in names:
            parts = name.split("/")
            if name.endswith(".jsonl"):
                out[name] = self.read_jsonl(*parts)
            elif name.endswith(".json"):
                value = self.read_json(*parts, quarantine=False)
                if value is None:
                    raise ConcurrencyOrCorruptionError(f"{name} cannot be read. Run 'doctor --repair' first.")
                out[name] = value
            elif not self.db:
                out[name] = self.state_path(*parts).read_text(encoding="utf-8")
        return out

    def put(self, everything: Dict[str, Any]) -> None:
        with self.lock():
            for name, value in everything.items():
                parts = name.split("/")
                if name.endswith(".jsonl"):
                    self.write_jsonl(value, *parts)
                elif name.endswith(".json"):
                    self.write_json(value, *parts)
                elif not self.db:
                    self.atomic_write_text(self.state_path(*parts), value)

    def forget(self, names: Iterable[str]) -> None:
        """Takes entries out of a copy that is about to be replaced. Conflict copies are the learner's own words and stay."""
        for name in names:
            if not name.endswith((".json", ".jsonl")):
                continue
            if self.db:
                if name.endswith(".jsonl"):
                    self.db.write_log(name, [])
                else:
                    self.db.forget_doc(name)
            else:
                self.gate.validate_path(self.state_path(*name.split("/")), mode="w").unlink()

    def stamp(self) -> List[str]:
        """Changes when a topic or the stash changes."""
        if self.db:
            return [f"{slug}:{json.dumps(self.read_json('topics', f'{slug}.json'), sort_keys=True)}" for slug in self.names("topics", ".json")] + [
                json.dumps(self.read_jsonl("stash.jsonl"), sort_keys=True)]
        topics = self.state_path("topics")
        out = []
        for p in (sorted(topics.glob("*.json")) if topics.is_dir() else []) + [self.state_path("stash.jsonl")]:
            try:
                st = p.stat()
                out.append(f"{p.name}:{st.st_mtime_ns}:{st.st_size}")
            except OSError:
                continue
        return out

    def home(self) -> str:
        """
        The one folder in the vault that Mnemosyne writes notes into: `Mnemosyne`, inside the main folder
        that the learner chose. It is read each time, because an open dock and a command may both change it.
        """
        raw = self.read_json("learner-model.json", quarantine=False)
        settings = raw.get("settings") if isinstance(raw, dict) else None
        main = settings.get("main_folder") if isinstance(settings, dict) else None
        self.gate.home = home_in(main if isinstance(main, str) else self.default_main())
        return self.gate.home

    def default_main(self) -> str:
        return EARLIER_TOPICS[0] if self.gate.earlier else DEFAULT_MAIN_FOLDER

    def ensure_initialized(self) -> Dict[str, Any]:
        with self.lock():
            if self.db:
                self.db.prepare()
            else:
                for subdir in ("topics", "receipts", "conflicts"):
                    self.state_path(subdir).mkdir(parents=True, exist_ok=True)
            model = self.load_learner_model(persist=True)
            if not self.has("stash.jsonl"):
                self.write_jsonl([], "stash.jsonl")
            if self.read_json("misconceptions.json", quarantine=False) is None:
                self.write_json([], "misconceptions.json")
            if self.read_json("experiments.json", quarantine=False) is None:
                self.write_json([], "experiments.json")
            return model

    def load_learner_model(self, persist: bool = False) -> Dict[str, Any]:
        raw = self.read_json("learner-model.json")
        model = json.loads(json.dumps(DEFAULT_LEARNER_MODEL))
        model["created"] = current_date().isoformat()
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict) and isinstance(model.get(k), dict):
                    model[k].update(v)
                else:
                    model[k] = v
            if not model.get("created"):
                model["created"] = current_date().isoformat()
        if persist or raw is None:
            with self.lock():
                self.write_json(model, "learner-model.json")
        return model

    def list_topic_slugs(self) -> List[str]:
        return [stem for stem in self.names("topics", ".json") if _SLUG_RE.match(stem)]

    def load_topic(self, slug: str) -> Dict[str, Any]:
        self.gate.validate_slug(slug, "topic")
        existed = self.has("topics", f"{slug}.json")
        data = self.read_json("topics", f"{slug}.json")
        if data is None:
            if existed:
                raise ConcurrencyOrCorruptionError(
                    f"Topic {slug!r} JSON is corrupted and was quarantined. Run 'doctor --repair'."
                )
            raise ValidationError(f"Unknown topic {slug!r}.")
        if not isinstance(data, dict):
            raise ConcurrencyOrCorruptionError(f"Topic {slug!r} has non-object root structure.")
        return DAGEngine.normalize_topic_shape(data, default_slug=slug)

    def save_topic(self, topic_data: Dict[str, Any]) -> Path:
        slug = self.gate.validate_slug(topic_data.get("slug") or topic_data.get("topic"), "topic")
        topic_data["slug"] = slug
        topic_data["updated"] = current_date().isoformat()
        return self.write_json(topic_data, "topics", f"{slug}.json")

    def snapshot_conflict(self, slug: str, node_id: str, existing_content: str) -> str:
        ts_compact = current_iso_timestamp().replace("-", "").replace(":", "")
        fname = f"{slug}--{node_id}--{ts_compact}.md"
        if self.db:
            # The learner's own words stay a file that they can open
            target = f"{self.gate.home}/Conflicts/{fname}"
            self.atomic_write_text(self.gate.vault_root / target, existing_content, require_in_vault=True)
            return target
        written = self.atomic_write_text(self.state_path("conflicts", fname), existing_content)
        root = self.gate.vault_root
        return written.relative_to(root).as_posix() if written.is_relative_to(root) else str(written)


# ==============================================================================
# SECTION 3 — DAGENGINE (PURE CURRICULUM & OPT-02 FRONTIER MATH)
# ==============================================================================

NODE_KINDS_ALLOWED: Tuple[str, ...] = ("concept", "procedure", "fact")
def topic_place(topic: Dict[str, Any]) -> str:
    """The place of a topic inside the Mnemosyne folder: its `folder`, else `<Domain>/<Title>`."""
    clean = VaultGate.sanitize_title
    own = topic.get("folder")
    if not own:
        return f"{clean(topic.get('domain') or 'General')}/{clean(topic.get('title') or topic['slug'])}"
    parts = str(own).split("/")
    if parts[0].lower() in [root.lower() for root in EARLIER_TOPICS]:
        parts = parts[1:]
    lowered = [part.lower() for part in parts]
    if HOME_NAME.lower() in lowered[:-1]:  # a path that was given from the top of the notes folder
        parts = parts[lowered.index(HOME_NAME.lower()) + 1:]
    return "/".join(parts)


def topic_folder(home: str, topic: Dict[str, Any]) -> str:
    """The one folder that holds everything about a topic: its map, canvas, notes and their drawings."""
    return f"{home}/{topic_place(topic)}"


def slug_of(text: str, fallback: str) -> str:
    """`Écrire un Dockerfile` becomes `ecrire-un-dockerfile`. A text without latin letters gets the fallback."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:60].strip("-") or fallback


def topic_note(home: str, topic: Dict[str, Any], node: Dict[str, Any]) -> str:
    return f"{topic_folder(home, topic)}/{VaultGate.sanitize_title(node.get('title') or node['id'])}.md"


def drop_empty(folder: Path, vault_root: Path) -> None:
    """Removes a folder that has nothing left in it, and the ones above it, but no top folder of the vault."""
    while folder != vault_root and folder.parent != vault_root and vault_root in folder.parents:
        try:
            folder.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            return  # something is still in it
        folder = folder.parent


def bring_home(store: "StateStore", topic: Dict[str, Any], before: Optional[Dict[str, Any]] = None) -> None:
    """
    Moves the map and the canvas of a topic to where it lives now, from the folders that were used before the
    Mnemosyne folder, or from the place it had as `before`. Its notes move when they are written.
    """
    home, was = store.home(), before or topic
    names = [VaultGate.sanitize_title(t.get("title") or t["slug"]) for t in (was, topic)]
    for root in (*store.gate.old_roots, home):
        for end in (" MoC.md", ".canvas"):
            old, new = (
                store.gate.validate_path(store.gate.vault_root / folder / f"{name}{end}", mode="w", require_in_vault=True)
                for folder, name in ((f"{root}/{topic_place(was)}", names[0]), (topic_folder(home, topic), names[1]))
            )
            if old == new or not old.is_file():
                continue
            if not new.exists():
                new.parent.mkdir(parents=True, exist_ok=True)
                old.rename(new)
            elif end == ".canvas":
                old.unlink()  # it is written new each time
            drop_empty(old.parent, store.gate.vault_root)
PREREQ_PROPAGATION_WEIGHT: float = 0.5

_STOPWORDS: Set[str] = {
    "a", "an", "the", "of", "in", "on", "at", "to", "for", "with", "by", "from",
    "is", "are", "was", "were", "be", "been", "being", "that", "this", "these",
    "those", "it", "its", "as", "or", "and", "but", "if", "then", "than", "so",
    "what", "why", "how", "when", "where", "which", "who", "does", "do", "did",
    "can", "could", "would", "should", "states", "explains", "concludes", "identifies",
    "defines", "notes", "describes", "shows", "gives", "names",
}


class DAGEngine:
    """
    Kahn's O(V+E) topological sort, cycle & dangling-prereq detection,
    unconditional_truth / motivated_discovery schema enforcement, lexical stem-mirroring guard,
    prerequisite propagation (weight=0.5), and OPT-02 heavy-path binary-search frontier probe.
    """

    @staticmethod
    def _content_tokens(text: str) -> List[str]:
        words = re.findall(r"[a-z0-9]+", text.lower())
        return [w for w in words if len(w) > 2 and w not in _STOPWORDS]

    @staticmethod
    def lesson_problems(lesson: Any) -> List[str]:
        """
        A lesson teaches the idea before its question is asked: `problem` and `guess` (what the learner
        tries first), `hint`, `idea`, `why`, `examples` of {show, say}, `exercise` {ask, hint, answer} and
        `drawing`, an SVG. Only `problem`, `guess` and `idea` are required.
        """
        if lesson is None:
            return []
        if not isinstance(lesson, dict):
            return ["must be an object."]
        def text(value: Any) -> bool:
            return isinstance(value, str) and bool(value.strip())
        problems = [f"'{key}' is missing." for key in ("problem", "guess", "idea") if not text(lesson.get(key))]
        problems += [f"'{key}' must be a text." for key in ("hint", "why") if lesson.get(key) is not None and not text(lesson[key])]
        examples = lesson.get("examples") or []
        if not isinstance(examples, list) or not all(isinstance(e, dict) and text(e.get("show")) and text(e.get("say")) for e in examples):
            problems.append("'examples' must be a list of {show, say}.")
        exercise = lesson.get("exercise")
        if exercise is not None and not (isinstance(exercise, dict) and text(exercise.get("ask")) and text(exercise.get("answer"))):
            problems.append("'exercise' needs 'ask' and 'answer'.")
        drawing = lesson.get("drawing")
        if drawing is not None and not (isinstance(drawing, str) and drawing.lstrip().startswith("<svg")):
            problems.append("'drawing' must be an SVG.")
        return problems

    @classmethod
    def check_stem_mirroring(cls, probe: str, rubric: Sequence[str]) -> List[Dict[str, Any]]:
        """
        RN-06: Checks if a rubric criterion merely repeats facts already stated in the probe's
        declarative stem, or if there is a severe probe-rubric gap.
        Returns a list of stem-mirror violations.
        """
        violations: List[Dict[str, Any]] = []
        if not isinstance(probe, str) or not probe.strip():
            return violations
        # Extract declarative premises before the final question sentence, or full probe if no '?'
        probe_clean = re.sub(r"\s+", " ", probe.strip().lower())
        probe_tokens = set(cls._content_tokens(probe_clean))
        if not probe_tokens:
            return violations

        # Split probe into clauses; premises are clauses not starting with question words
        clauses = [c.strip() for c in re.split(r"[.?!;]+", probe_clean) if c.strip()]
        premise_clauses = [
            c for c in clauses
            if not re.match(r"^(why|how|what|when|where|which|who|prove|derive|compute|calculate|solve|explain|state|suppose)\b", c)
        ]
        premise_text = " ".join(premise_clauses)
        premise_tokens = set(cls._content_tokens(premise_text))

        for idx, crit in enumerate(rubric, start=1):
            if not isinstance(crit, str) or not crit.strip():
                continue
            # Strip leading rubric framing verbs like "States that", "Explains that"
            crit_body = re.sub(
                r"^(states|explains|concludes|identifies|defines|notes|describes|mentions|says)\s+(that\s+)?",
                "",
                crit.strip().lower(),
            )
            crit_tokens = cls._content_tokens(crit_body)
            if len(crit_tokens) >= 5 and premise_tokens:
                overlap = sum(1 for t in crit_tokens if t in premise_tokens) / float(len(crit_tokens))
                if overlap >= 0.85 or (len(crit_body) >= 24 and crit_body in premise_text):
                    violations.append({
                        "criterion": idx,
                        "kind": "stem_mirror",
                        "overlap": round(overlap, 3),
                        "message": f"Rubric criterion #{idx} mirrors a declarative premise in the probe stem ({overlap:.0%} token overlap).",
                    })
        return violations

    @classmethod
    def normalize_topic_shape(
        cls,
        raw: Dict[str, Any],
        default_slug: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raise ValidationError("Topic payload must be a JSON object.")
        out = dict(raw)
        slug = out.get("slug") or out.get("topic") or default_slug
        if not slug:
            raise ValidationError("Topic payload missing 'slug' (or 'topic').")
        VaultGate.validate_slug(slug, "topic")
        out["schema"] = SCHEMA_VERSION
        out["slug"] = slug
        out.setdefault("title", slug.replace("-", " ").title())
        out.setdefault("domain", "General")
        out.pop("note_target", None)  # before each topic had its own folder
        if isinstance(out.get("folder"), str):
            out["folder"] = topic_place(out)
        out.setdefault("goal", f"Master {out['title']} from first principles")
        out.setdefault("created", current_date().isoformat())
        out.setdefault("updated", current_date().isoformat())

        raw_nodes = out.get("nodes")
        node_list: List[Dict[str, Any]] = []
        if isinstance(raw_nodes, list):
            for n in raw_nodes:
                if not isinstance(n, dict):
                    raise ValidationError("Each node in 'nodes' list must be a JSON object.")
                node_list.append(dict(n))
        elif isinstance(raw_nodes, dict):
            for nid, n in raw_nodes.items():
                if not isinstance(n, dict):
                    raise ValidationError(f"Node {nid!r} must be a JSON object.")
                nd = dict(n)
                nd.setdefault("id", nid)
                node_list.append(nd)
        else:
            raise ValidationError("Topic 'nodes' must be a non-empty list or object map.")

        for nd in node_list:
            nid = nd.get("id")
            VaultGate.validate_slug(nid, "node id")
            nd.setdefault("title", nid.replace("-", " ").title())
            nd.setdefault("kind", "concept")
            nd.setdefault("arbitrary", nd.get("kind") == "fact")
            nd.setdefault("threshold", False)
            nd.setdefault("archived", False)
            edges = nd.get("edges")
            if not isinstance(edges, dict):
                reqs = nd.get("requires") if isinstance(nd.get("requires"), list) else []
                edges = {"requires": list(reqs), "contrasts_with": [], "analogous_to": []}
            else:
                edges = {
                    "requires": list(edges.get("requires") or []),
                    "contrasts_with": list(edges.get("contrasts_with") or []),
                    "analogous_to": list(edges.get("analogous_to") or []),
                }
            nd["edges"] = edges
            nd.setdefault("state", "new")
            nd.setdefault("last_sid", None)
            nd["fsrs"] = FSRSState.from_dict(nd.get("fsrs")).to_dict()
            if not isinstance(nd.get("obsidian"), dict):
                nd["obsidian"] = {
                    "note_path": None,
                    "body_hash": None,
                    "st_mtime_ns": None,
                    "st_size": None,
                }
        out["nodes"] = node_list
        return out

    @classmethod
    def validate_and_sort_dag(
        cls,
        raw_topic: Dict[str, Any],
        *,
        strict_stem_mirror: bool = True,
    ) -> Dict[str, Any]:
        """
        Validates topic DAG schema, node kinds, unconditional_truth & motivated_discovery
        requirements on concept/procedure nodes, dangling prerequisites, and executes
        Kahn's O(V+E) topological sort. Raises ValidationError (Exit Code 1) on any defect.
        """
        topic = cls.normalize_topic_shape(raw_topic)
        errors: List[str] = []

        folder = topic.get("folder")
        if folder is not None and not (
            isinstance(folder, str)
            and all(
                part.strip() and part.strip(".") and VaultGate._normalize_part(part) not in _SANCTUARY_PARTS
                for part in folder.split("/")
            )
        ):
            errors.append(f"Invalid folder {folder!r}; it must be a place inside the Mnemosyne folder, like 'Design/Color'.")

        nodes: List[Dict[str, Any]] = topic["nodes"]
        if not nodes:
            raise ValidationError("Topic DAG must contain at least one node.")

        by_id: Dict[str, Dict[str, Any]] = {}
        for idx, nd in enumerate(nodes):
            nid = nd.get("id")
            if nid in by_id:
                errors.append(f"Duplicate node id {nid!r} at index {idx}.")
            by_id[nid] = nd

            kind = nd.get("kind", "concept")
            if kind not in NODE_KINDS_ALLOWED:
                errors.append(
                    f"Node {nid!r} has invalid kind {kind!r}; allowed: {NODE_KINDS_ALLOWED}."
                )

            ut = nd.get("unconditional_truth")
            md = nd.get("motivated_discovery")
            if kind in ("concept", "procedure"):
                if not isinstance(ut, str) or not ut.strip():
                    errors.append(
                        f"Node {nid!r} (kind={kind!r}) is missing required non-empty 'unconditional_truth'."
                    )
                if not isinstance(md, str) or not md.strip():
                    errors.append(
                        f"Node {nid!r} (kind={kind!r}) is missing required non-empty 'motivated_discovery'."
                    )
            else:
                # For 'fact' nodes, populate sensible defaults if omitted
                if not isinstance(ut, str) or not ut.strip():
                    nd["unconditional_truth"] = nd.get("claim") or nd.get("title") or nid
                if not isinstance(md, str) or not md.strip():
                    nd["motivated_discovery"] = (
                        f"Direct convention or factual anchor required for {nd.get('title', nid)}."
                    )

            claim = nd.get("claim")
            if not isinstance(claim, str) or not claim.strip():
                errors.append(f"Node {nid!r} is missing required non-empty 'claim'.")

            probe = nd.get("probe")
            if not isinstance(probe, str) or not probe.strip():
                errors.append(f"Node {nid!r} is missing required non-empty 'probe'.")

            rubric = nd.get("rubric")
            if not isinstance(rubric, list) or not rubric or not all(
                isinstance(c, str) and c.strip() for c in rubric
            ):
                errors.append(
                    f"Node {nid!r} must have a non-empty 'rubric' list of non-empty strings."
                )
            elif strict_stem_mirror and isinstance(probe, str):
                mirrors = cls.check_stem_mirroring(probe, rubric)
                for m in mirrors:
                    errors.append(f"Node {nid!r}: {m['message']}")

            errors.extend(f"Node {nid!r} lesson: {problem}" for problem in cls.lesson_problems(nd.get("lesson")))

            harder = nd.get("transfer_probes")
            if harder is not None and not isinstance(harder, list):
                errors.append(f"Node {nid!r} 'transfer_probes' must be a list.")
                harder = None
            asked_already = {probe}
            for pos, q in enumerate(harder or [], start=1):
                label = f"Node {nid!r} transfer_probes[{pos}]"
                q_probe = q.get("probe") if isinstance(q, dict) else None
                q_rubric = q.get("rubric") if isinstance(q, dict) else None
                if not isinstance(q_probe, str) or not q_probe.strip():
                    errors.append(f"{label} is missing required non-empty 'probe'.")
                    continue
                if q_probe in asked_already:
                    errors.append(f"{label} repeats a question of the same node.")
                asked_already.add(q_probe)
                if q.get("level") is not None and q["level"] not in QUESTION_LEVELS:
                    errors.append(f"{label} has an unknown 'level' {q['level']!r}; allowed: {QUESTION_LEVELS}.")
                if not isinstance(q_rubric, list) or not q_rubric or not all(
                    isinstance(c, str) and c.strip() for c in q_rubric
                ):
                    errors.append(f"{label} must have its own non-empty 'rubric' list of non-empty strings.")
                elif strict_stem_mirror:
                    errors.extend(f"{label}: {m['message']}" for m in cls.check_stem_mirroring(q_probe, q_rubric))

        # Check dangling prerequisites and build adjacency list for Kahn's O(V+E) topological sort
        in_degree: Dict[str, int] = {nid: 0 for nid in by_id}
        dependents: Dict[str, List[str]] = {nid: [] for nid in by_id}

        for nid, nd in by_id.items():
            if nd.get("archived"):
                continue
            reqs = nd.get("edges", {}).get("requires", [])
            if not isinstance(reqs, list):
                errors.append(f"Node {nid!r} edges.requires must be a list.")
                continue
            seen_reqs: Set[str] = set()
            for r in reqs:
                if not isinstance(r, str) or not r:
                    errors.append(f"Node {nid!r} has non-string prerequisite {r!r}.")
                    continue
                if r == nid:
                    errors.append(f"Node {nid!r} has a self-dependency cycle ({nid} -> {nid}).")
                    continue
                if r not in by_id:
                    errors.append(
                        f"Node {nid!r} references dangling prerequisite {r!r} not in topic."
                    )
                    continue
                if r not in seen_reqs:
                    seen_reqs.add(r)
                    in_degree[nid] += 1
                    dependents[r].append(nid)

        if errors:
            raise ValidationError(
                "DAG schema validation failed: " + "; ".join(errors),
                details={"errors": errors},
            )

        # Kahn's O(V+E) algorithm with deterministic tie-breaking by original position/order
        orig_pos = {nd["id"]: (nd.get("order") or idx, idx, nd["id"]) for idx, nd in enumerate(nodes)}
        ready = sorted(
            [nid for nid, deg in in_degree.items() if deg == 0 and not by_id[nid].get("archived")],
            key=lambda x: orig_pos[x],
        )
        topo_order: List[str] = []

        while ready:
            curr = ready.pop(0)
            topo_order.append(curr)
            for dep in dependents[curr]:
                in_degree[dep] -= 1
                if in_degree[dep] == 0:
                    ready.append(dep)
            ready.sort(key=lambda x: orig_pos[x])

        active_ids = [nid for nid, nd in by_id.items() if not nd.get("archived")]
        if len(topo_order) < len(active_ids):
            cycle_nodes = [nid for nid in active_ids if nid not in set(topo_order)]
            cycle_path = cls._extract_cycle_path(by_id, cycle_nodes)
            raise ValidationError(
                f"DAG cycle detected in 'requires' edges: {' -> '.join(cycle_path)}",
                details={"cycle": cycle_path},
            )

        # Assign 1-based topological order and sort nodes deterministically
        for rank, nid in enumerate(topo_order, start=1):
            by_id[nid]["order"] = rank
        archived_nodes = [by_id[nid] for nid in by_id if by_id[nid].get("archived")]
        for offset, nd in enumerate(archived_nodes, start=len(topo_order) + 1):
            nd["order"] = offset

        topic["nodes"] = [by_id[nid] for nid in topo_order] + archived_nodes
        return topic

    @staticmethod
    def _extract_cycle_path(
        by_id: Dict[str, Dict[str, Any]], candidates: Sequence[str]
    ) -> List[str]:
        cand_set = set(candidates)
        color: Dict[str, int] = {}

        def dfs(curr: str, stack: List[str]) -> Optional[List[str]]:
            color[curr] = 1
            for req in by_id[curr].get("edges", {}).get("requires", []):
                if req not in cand_set:
                    continue
                if color.get(req) == 1:
                    idx = stack.index(req)
                    return stack[idx:] + [req]
                if color.get(req, 0) == 0:
                    res = dfs(req, stack + [req])
                    if res:
                        return res
            color[curr] = 2
            return None

        for nid in candidates:
            if color.get(nid, 0) == 0:
                res = dfs(nid, [nid])
                if res:
                    return res
        return list(candidates)

    @staticmethod
    def is_node_credited(node: Dict[str, Any]) -> bool:
        state = node.get("state", "new")
        fsrs = node.get("fsrs") or {}
        reps = int(as_finite_float(fsrs.get("reps"), 0.0) or 0)
        return state in ("learning", "review", "mastered") or reps > 0

    @staticmethod
    def is_node_passed(node: Dict[str, Any]) -> bool:
        """
        True once the learner has answered this node right. A node that was only tried is credited
        (it has a schedule) but not passed. Passing is never taken back: forgetting a node later
        brings it back for review, it does not close the ideas that were already opened.
        """
        return bool((node.get("recall") or {}).get("first")) or node.get("state") in ("review", "mastered")

    @classmethod
    def are_prerequisites_met(
        cls, node: Dict[str, Any], by_id: Dict[str, Dict[str, Any]]
    ) -> bool:
        reqs = node.get("edges", {}).get("requires", [])
        for r in reqs:
            parent = by_id.get(r)
            if parent and not parent.get("archived") and not cls.is_node_passed(parent):
                return False
        return True

    @classmethod
    def propagate_prerequisite_credit(
        cls,
        topic: Dict[str, Any],
        node_id: str,
        weight: float = PREREQ_PROPAGATION_WEIGHT,
    ) -> List[Dict[str, Any]]:
        """
        Propagates fractional credit (default weight=0.5) to direct prerequisites of `node_id`
        when `node_id` succeeds on recall/encode.
        - If a prerequisite is already scheduled (s is not None), boosts stability slightly
          proportional to weight * elapsed retrievability gain, or records `implicit_credit`.
        - Records `implicit_credit` metadata on prerequisite nodes.
        """
        by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
        target = by_id.get(node_id)
        if not target:
            return []
        propagated: List[Dict[str, Any]] = []
        for req_id in target.get("edges", {}).get("requires", []):
            parent = by_id.get(req_id)
            if not parent or parent.get("archived"):
                continue
            fsrs = parent.setdefault("fsrs", FSRSState().to_dict())
            prev_credit = as_finite_float(parent.get("implicit_credit"), 0.0) or 0.0
            new_credit = round(prev_credit + weight, 4)
            parent["implicit_credit"] = new_credit
            s_cur = as_finite_float(fsrs.get("s"))
            if s_cur is not None and s_cur > 0:
                # Fractional stability reinforcement weighted by 0.5
                s_boosted = round(clamp_num(s_cur * (1.0 + 0.10 * weight), 0.1, 36500.0), 4)
                fsrs["s"] = s_boosted
            propagated.append({
                "prerequisite": req_id,
                "from_node": node_id,
                "weight": weight,
                "implicit_credit": new_credit,
                "s": fsrs.get("s"),
            })
        return propagated

    @classmethod
    def decompose_heavy_paths(
        cls,
        topic: Dict[str, Any],
        target_id: Optional[str] = None,
    ) -> List[List[str]]:
        """
        OPT-02: Extracts the uncredited ancestor subgraph G'[A(u)] via reverse BFS in O(V+E)
        and partitions it into maximal topological heavy paths (longest uncredited chains).
        """
        nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
        by_id = {nd["id"]: nd for nd in nodes}

        if target_id is not None:
            if target_id not in by_id:
                raise ValidationError(f"Unknown target node {target_id!r} in topic {topic.get('slug')!r}.")
            # Reverse BFS from target_id over `requires` edges
            visited: Set[str] = set()
            queue: List[str] = [target_id]
            while queue:
                curr = queue.pop(0)
                if curr in visited:
                    continue
                visited.add(curr)
                for req in by_id[curr].get("edges", {}).get("requires", []):
                    if req in by_id and req not in visited:
                        queue.append(req)
            sub_ids = [nd["id"] for nd in nodes if nd["id"] in visited and not cls.is_node_passed(nd)]
        else:
            sub_ids = [nd["id"] for nd in nodes if not cls.is_node_passed(nd)]

        if not sub_ids:
            return []

        sub_set = set(sub_ids)
        # sub_ids is already in topological order because `topic["nodes"]` is topologically sorted
        children: Dict[str, List[str]] = {nid: [] for nid in sub_ids}
        for nid in sub_ids:
            for req in by_id[nid].get("edges", {}).get("requires", []):
                if req in sub_set:
                    children[req].append(nid)

        # Compute longest path from each node to a sink in G'[A(u)]
        dp_len: Dict[str, int] = {nid: 1 for nid in sub_ids}
        heavy_child: Dict[str, Optional[str]] = {nid: None for nid in sub_ids}
        for nid in reversed(sub_ids):
            best_c: Optional[str] = None
            best_l = 0
            for c in children[nid]:
                if dp_len[c] > best_l:
                    best_l = dp_len[c]
                    best_c = c
            dp_len[nid] = 1 + best_l
            heavy_child[nid] = best_c

        # Greedily extract disjoint maximal heavy chains ordered by chain length descending
        assigned: Set[str] = set()
        chains: List[List[str]] = []
        for start_nid in sorted(sub_ids, key=lambda x: (-dp_len[x], sub_ids.index(x))):
            if start_nid in assigned:
                continue
            chain: List[str] = []
            curr: Optional[str] = start_nid
            while curr is not None and curr not in assigned:
                chain.append(curr)
                assigned.add(curr)
                # Follow heavy child if unassigned, otherwise next heaviest unassigned child
                nxt = heavy_child[curr]
                if nxt is None or nxt in assigned:
                    avail = [c for c in children[curr] if c not in assigned]
                    nxt = max(avail, key=lambda c: dp_len[c]) if avail else None
                curr = nxt
            if chain:
                chains.append(chain)
        return chains

    @classmethod
    def frontier_probe_state(
        cls,
        topic: Dict[str, Any],
        target_id: str,
    ) -> Dict[str, Any]:
        """
        OPT-02: Computes or resumes binary-search frontier bracketing for `target_id`.
        Guarantees bracketing in <= ceil(log2 L) + 2 probes per heavy path strand.
        """
        by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
        if target_id not in by_id:
            raise ValidationError(f"Unknown target node {target_id!r} in topic {topic.get('slug')!r}.")

        probe_store = topic.setdefault("frontier_probes", {})
        state = probe_store.get(target_id)

        if not isinstance(state, dict) or not state.get("chain"):
            chains = cls.decompose_heavy_paths(topic, target_id=target_id)
            if not chains:
                return {
                    "ok": True,
                    "topic": topic.get("slug"),
                    "target": target_id,
                    "status": "strand_mastered",
                    "bracketed": True,
                    "chain": [],
                    "probe_bounds": [0, -1],
                    "floor_node": target_id,
                    "ceiling_node": None,
                    "teach_from": None,
                    "candidate_node": None,
                    "probes_taken": 0,
                    "max_probes": 0,
                }
            active_chain = chains[0]
            L = len(active_chain)
            max_probes = int(math.ceil(math.log2(max(1, L)))) + 2
            state = {
                "target": target_id,
                "chain": active_chain,
                "probe_bounds": [0, L - 1],
                "floor_idx": -1,
                "ceiling_idx": L,
                "probes_taken": 0,
                "max_probes": max_probes,
                "history": [],
            }
            probe_store[target_id] = state

        chain: List[str] = state["chain"]
        L = len(chain)
        low, high = state["probe_bounds"]
        floor_idx = state["floor_idx"]
        ceiling_idx = state["ceiling_idx"]

        if low > high:
            if floor_idx >= L - 1:
                status = "strand_mastered"
                teach_from = None
            elif ceiling_idx <= 0:
                status = "start_at_root"
                teach_from = chain[0]
            else:
                status = "frontier_found"
                teach_from = chain[ceiling_idx]
            return {
                "ok": True,
                "topic": topic.get("slug"),
                "target": target_id,
                "status": status,
                "bracketed": True,
                "chain": chain,
                "probe_bounds": [low, high],
                "floor_node": chain[floor_idx] if 0 <= floor_idx < L else None,
                "ceiling_node": chain[ceiling_idx] if 0 <= ceiling_idx < L else None,
                "teach_from": teach_from,
                "candidate_node": None,
                "probes_taken": state["probes_taken"],
                "max_probes": state["max_probes"],
            }

        mid = (low + high) // 2
        cand_id = chain[mid]
        cand_node = by_id[cand_id]
        return {
            "ok": True,
            "topic": topic.get("slug"),
            "target": target_id,
            "status": "probing",
            "bracketed": False,
            "chain": chain,
            "probe_bounds": [low, high],
            "mid_index": mid,
            "floor_node": chain[floor_idx] if 0 <= floor_idx < L else None,
            "ceiling_node": chain[ceiling_idx] if 0 <= ceiling_idx < L else None,
            "teach_from": None,
            "candidate_node": {
                "id": cand_id,
                "title": cand_node.get("title"),
                "kind": cand_node.get("kind"),
                "probe": cand_node.get("probe"),
                "claim": cand_node.get("claim"),
                "unconditional_truth": cand_node.get("unconditional_truth"),
            },
            "probes_taken": state["probes_taken"],
            "max_probes": state["max_probes"],
        }

    @classmethod
    def record_probe_result(
        cls,
        topic: Dict[str, Any],
        node_id: str,
        passed: bool,
        target_id: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[str]]:
        """
        Records a binary-search probe pass/fail on `node_id` and updates `probe_bounds`.
        Returns (updated_frontier_status, newly_credited_node_ids).
        """
        by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
        if node_id not in by_id:
            raise ValidationError(f"Unknown node {node_id!r} in topic {topic.get('slug')!r}.")

        probe_store = topic.setdefault("frontier_probes", {})
        # Find or initialize the active probe state containing node_id
        resolved_target = target_id
        if not resolved_target:
            for tid, st in probe_store.items():
                if isinstance(st, dict) and node_id in (st.get("chain") or []):
                    resolved_target = tid
                    break
        if not resolved_target:
            # Default to deepest uncredited descendant or node_id itself
            sinks = [nd["id"] for nd in reversed(topic.get("nodes", [])) if not nd.get("archived")]
            resolved_target = sinks[0] if sinks else node_id

        cls.frontier_probe_state(topic, resolved_target)
        state = probe_store.get(resolved_target)
        if not isinstance(state, dict) or node_id not in state.get("chain", []):
            # Build a chain specifically containing node_id and its uncredited ancestors/descendants
            anc_chains = cls.decompose_heavy_paths(topic, target_id=resolved_target)
            matching = next((c for c in anc_chains if node_id in c), None)
            if matching is None:
                matching = [node_id]
            L = len(matching)
            state = {
                "target": resolved_target,
                "chain": matching,
                "probe_bounds": [0, L - 1],
                "floor_idx": -1,
                "ceiling_idx": L,
                "probes_taken": 0,
                "max_probes": int(math.ceil(math.log2(max(1, L)))) + 2,
                "history": [],
            }
            probe_store[resolved_target] = state

        chain: List[str] = state["chain"]
        idx = chain.index(node_id)
        low, high = state["probe_bounds"]
        state["probes_taken"] = int(state.get("probes_taken", 0)) + 1
        state.setdefault("history", []).append({"node": node_id, "idx": idx, "result": "pass" if passed else "fail"})

        credited_nodes: List[str] = []
        if passed:
            state["floor_idx"] = max(int(state.get("floor_idx", -1)), idx)
            state["probe_bounds"] = [max(low, idx + 1), high]
            # Credit node_id and all ancestors on the chain up to idx
            for c_nid in chain[: idx + 1]:
                if not cls.is_node_passed(by_id[c_nid]):
                    credited_nodes.append(c_nid)
        else:
            state["ceiling_idx"] = min(int(state.get("ceiling_idx", len(chain))), idx)
            state["probe_bounds"] = [low, min(high, idx - 1)]

        status = cls.frontier_probe_state(topic, resolved_target)
        status["credited_nodes"] = credited_nodes
        status["last_probe"] = {"node": node_id, "result": "pass" if passed else "fail"}
        return status, credited_nodes


# ==============================================================================
# SECTION 4 — FSRSENGINE (PURE FSRS-4.5, REFIT & OPT-01 SYNC-SR BRIDGE)
# ==============================================================================

DEFAULT_W: Tuple[float, ...] = (
    0.4872, 1.4003, 3.7145, 13.8206, 5.1618, 1.2298, 0.8975, 0.031,
    1.6474, 0.1367, 1.0461, 2.1072, 0.0793, 0.3246, 1.587, 0.2272, 2.8755,
)

FSRS_DECAY: float = -0.5
FSRS_FACTOR: float = 19.0 / 81.0
RETENTION_DEFAULT: float = 0.90
RETENTION_MIN: float = 0.70
RETENTION_MAX: float = 0.97
MULTIPLIER_MIN: float = 0.50
MULTIPLIER_MAX: float = 1.50
INTERVAL_MAX: int = 365
REFIT_MIN_BLIND_REVIEWS: int = 30

RATING_TO_G: Dict[str, int] = {"again": 1, "hard": 2, "good": 3, "easy": 4}
G_TO_RATING: Dict[int, str] = {1: "again", 2: "hard", 3: "good", 4: "easy"}
G_TO_GRADE: Dict[int, str] = {1: "lapsed", 2: "partial", 3: "recalled", 4: "recalled"}
GRADE_TO_DEFAULT_G: Dict[str, int] = {"lapsed": 1, "partial": 2, "recalled": 3}

RELEARN_DOSE_CAPS: Dict[int, int] = {
    1: 6,   # second post-lapse recall (1 step remaining) -> cap at 6 days
    2: 2,   # first post-lapse recall (2 steps remaining) -> cap at 2 days
    3: 2,   # threshold node first post-lapse recall -> cap at 2 days
}

FIT_W_BOUNDS: Tuple[Tuple[float, float], ...] = (
    (0.1, 100.0),   # w0: S0(again)
    (0.1, 100.0),   # w1: S0(hard)
    (0.1, 100.0),   # w2: S0(good)
    (0.1, 100.0),   # w3: S0(easy)
    (1.0, 10.0),    # w4: D0 base
    (0.1, 5.0),     # w5: D0 slope
    (0.1, 5.0),     # w6: D delta
    (0.0, 0.5),     # w7: mean reversion weight
    (0.0, 4.0),     # w8: recall stability exp
    (0.0, 1.0),     # w9: stability power decay
    (0.01, 3.0),    # w10: retrievability exp
    (0.1, 10.0),    # w11: forget stability base
    (0.01, 2.0),    # w12: forget difficulty power
    (0.01, 1.0),    # w13: forget stability power
    (0.0, 3.0),     # w14: forget retrievability exp
    (0.01, 1.0),    # w15: hard penalty
    (1.0, 6.0),     # w16: easy bonus
)


class FSRSEngine:
    """
    Exact 17-weight FSRS-4.5 mathematical scheduler (RFC §3.3.1),
    bi-directional obsidian-spaced-repetition bridge (RFC §3.3.2 & OPT-01),
    and coordinate-search parameter refit (excluding source == 'obsidian-sr').
    """

    @staticmethod
    def normalize_weights(w: Optional[Sequence[float]] = None) -> List[float]:
        if not isinstance(w, (list, tuple)) or len(w) != 17:
            return list(DEFAULT_W)
        out: List[float] = []
        for idx, val in enumerate(w):
            v = as_finite_float(val)
            if v is None:
                return list(DEFAULT_W)
            lo, hi = FIT_W_BOUNDS[idx]
            out.append(clamp_num(v, lo, hi))
        return out

    @classmethod
    def init_stability(cls, g: int, w: Optional[Sequence[float]] = None) -> float:
        weights = cls.normalize_weights(w)
        g_clamped = max(1, min(4, int(g)))
        return clamp_num(weights[g_clamped - 1], 0.1, 100.0)

    @classmethod
    def init_difficulty(cls, g: int, w: Optional[Sequence[float]] = None) -> float:
        weights = cls.normalize_weights(w)
        g_clamped = max(1, min(4, int(g)))
        return clamp_num(weights[4] - (g_clamped - 3) * weights[5], 1.0, 10.0)

    @staticmethod
    def retrievability(elapsed_days: float, stability: float) -> float:
        if stability <= 0:
            return 0.0
        t = max(0.0, float(elapsed_days))
        return (1.0 + FSRS_FACTOR * (t / stability)) ** FSRS_DECAY

    @classmethod
    def next_difficulty(cls, d: float, g: int, w: Optional[Sequence[float]] = None) -> float:
        weights = cls.normalize_weights(w)
        d0_good = cls.init_difficulty(3, weights)
        d_prime = d - weights[6] * (g - 3)
        d_next = weights[7] * d0_good + (1.0 - weights[7]) * d_prime
        return clamp_num(d_next, 1.0, 10.0)

    @classmethod
    def next_stability_recall(
        cls,
        d: float,
        s: float,
        r: float,
        g: int,
        w: Optional[Sequence[float]] = None,
    ) -> float:
        weights = cls.normalize_weights(w)
        hard_penalty = weights[15] if g == 2 else 1.0
        easy_bonus = weights[16] if g == 4 else 1.0
        grow = (
            math.exp(weights[8])
            * (11.0 - d)
            * (max(0.1, s) ** (-weights[9]))
            * (math.exp(weights[10] * (1.0 - r)) - 1.0)
            * hard_penalty
            * easy_bonus
        )
        return clamp_num(s * (1.0 + grow), 0.1, 36500.0)

    @classmethod
    def next_stability_forget(
        cls,
        d: float,
        s: float,
        r: float,
        w: Optional[Sequence[float]] = None,
    ) -> float:
        weights = cls.normalize_weights(w)
        sf = (
            weights[11]
            * (max(1.0, d) ** (-weights[12]))
            * (((max(0.1, s) + 1.0) ** weights[13]) - 1.0)
            * math.exp(weights[14] * (1.0 - r))
        )
        return clamp_num(min(sf, s), 0.1, 36500.0)

    @staticmethod
    def optimal_interval(
        stability: float,
        desired_retention: float = RETENTION_DEFAULT,
        interval_multiplier: float = 1.0,
    ) -> int:
        r_req = clamp_num(desired_retention, RETENTION_MIN, RETENTION_MAX)
        m_user = clamp_num(interval_multiplier, MULTIPLIER_MIN, MULTIPLIER_MAX)
        i_raw = (stability / FSRS_FACTOR) * ((r_req ** (1.0 / FSRS_DECAY)) - 1.0) * m_user
        return int(clamp_num(round(i_raw), 1, INTERVAL_MAX))

    @classmethod
    def apply_rating(
        cls,
        state: Union[FSRSState, Dict[str, Any]],
        g: int,
        on_date: date,
        *,
        w: Optional[Sequence[float]] = None,
        desired_retention: float = RETENTION_DEFAULT,
        interval_multiplier: float = 1.0,
        relearning_enabled: bool = True,
        is_threshold: bool = False,
        node_kind: str = "concept",
        error_class: Optional[str] = None,
    ) -> Tuple[FSRSState, Dict[str, Any], int]:
        """
        Pure FSRS-4.5 state transition.
        - Floors G at 2 ('hard'/'partial') if error_class == 'slip' on a 'procedure' node.
        - Applies post-lapse relearning dose caps (c1=2d, c2=6d) when relearn_step > 0.
        Returns (new_FSRSState, fsrs_transition_dict, effective_g).
        """
        fsrs = state if isinstance(state, FSRSState) else FSRSState.from_dict(state)
        weights = cls.normalize_weights(w)
        eff_g = max(1, min(4, int(g)))
        if node_kind == "procedure" and error_class == "slip" and eff_g < 2:
            eff_g = 2

        s_before = fsrs.s
        d_before = fsrs.d
        relearn_step = fsrs.relearn_step

        if s_before is None or s_before <= 0:
            # First encoding exposure
            s_next = cls.init_stability(eff_g, weights)
            d_next = cls.init_difficulty(eff_g, weights)
            r_now: Optional[float] = None
            lapses_next = fsrs.lapses
            if eff_g == 1 and relearning_enabled:
                relearn_step = 3 if is_threshold else 2
        else:
            d_cur = d_before if (d_before is not None and d_before > 0) else cls.init_difficulty(3, weights)
            last_dt = parse_iso_date(fsrs.last)
            elapsed = max(0, (on_date - last_dt).days) if last_dt else 0
            r_now = cls.retrievability(elapsed, s_before)
            d_next = cls.next_difficulty(d_cur, eff_g, weights)
            if eff_g == 1:
                s_next = cls.next_stability_forget(d_cur, s_before, r_now, weights)
                lapses_next = fsrs.lapses + 1
                if relearning_enabled:
                    relearn_step = 3 if is_threshold else 2
            else:
                s_next = cls.next_stability_recall(d_cur, s_before, r_now, eff_g, weights)
                lapses_next = fsrs.lapses

        ivl = cls.optimal_interval(s_next, desired_retention, interval_multiplier)
        dose_capped = False

        if eff_g == 1:
            # On lapse, schedule next review according to S_next (typically 1 day)
            if ivl > 1:
                ivl = 1
                dose_capped = True
        elif relearning_enabled and relearn_step > 0 and s_before is not None:
            # Post-lapse relearning dose caps: c1 = 2 days, c2 = 6 days
            cap_val = 2 if relearn_step >= 2 else 6
            if ivl > cap_val:
                ivl = cap_val
                dose_capped = True
            relearn_step = max(0, relearn_step - 1)

        due_date = (on_date + timedelta(days=ivl)).isoformat()
        new_state = FSRSState(
            s=round(s_next, 4),
            d=round(d_next, 4),
            due=due_date,
            last=on_date.isoformat(),
            interval=ivl,
            reps=fsrs.reps + 1,
            lapses=lapses_next,
            relearn_step=relearn_step,
        )
        transition = {
            "s_before": round(s_before, 4) if s_before is not None else None,
            "s_after": new_state.s,
            "d_before": round(d_before, 4) if d_before is not None else None,
            "d_after": new_state.d,
            "retrievability": round(r_now, 4) if r_now is not None else None,
            "interval_days": ivl,
            "dose_capped": dose_capped,
        }
        return new_state, transition, eff_g

    # --------------------------------------------------------------------------
    # Bi-Directional obsidian-spaced-repetition Mathematical Bridge (RFC §3.3.2)
    # --------------------------------------------------------------------------

    @staticmethod
    def difficulty_to_sr_ease(difficulty: Optional[float]) -> int:
        d = clamp_num(difficulty if difficulty is not None else 5.0, 1.0, 10.0)
        ease = round(300.0 - ((d - 1.0) / 9.0) * 170.0)
        return int(clamp_num(ease, 130, 300))

    @classmethod
    def to_sr_frontmatter(
        cls, fsrs: Union[FSRSState, Dict[str, Any]], last_sid: Optional[str]
    ) -> SRFrontmatter:
        st = fsrs if isinstance(fsrs, FSRSState) else FSRSState.from_dict(fsrs)
        due_str = st.due or current_date().isoformat()
        ivl = max(1, int(round(st.interval if st.interval and st.interval > 0 else 1)))
        ease = cls.difficulty_to_sr_ease(st.d)
        return SRFrontmatter(
            sr_due=due_str,
            sr_interval=ivl,
            sr_ease=ease,
            mnemosyne_sid=last_sid,
        )

    @classmethod
    def infer_sr_reverse_rating(
        cls,
        fsrs: Union[FSRSState, Dict[str, Any]],
        sr_due_md: str,
        sr_interval_md: int,
        sr_ease_md: int,
        today_dt: Optional[date] = None,
    ) -> Tuple[int, date, int]:
        """
        Reverse Mapping (sync-sr: Obsidian SR -> FSRS-4.5, RFC §3.3.2):
        - Effective review date: clamp(sr_due - timedelta(days=sr_interval_md), fsrs.last, today())
        - Expected ease: round(300 - ((D - 1.0) / 9.0) * 170)
        - Rating G in {1..4} from delta_ease and sr_interval_md.
        Returns (G, d_rev, delta_ease).
        """
        st = fsrs if isinstance(fsrs, FSRSState) else FSRSState.from_dict(fsrs)
        now_d = today_dt or current_date()
        due_d = parse_iso_date(sr_due_md)
        if due_d is None:
            raise ConcurrencyOrCorruptionError(f"Invalid sr-due date in frontmatter: {sr_due_md!r}")

        ivl_md = max(0, int(sr_interval_md))
        raw_rev = due_d - timedelta(days=ivl_md)
        last_d = parse_iso_date(st.last) or raw_rev
        # Clamp raw_rev between [last_d, now_d]
        d_rev = max(last_d, min(now_d, raw_rev))

        expected_ease = cls.difficulty_to_sr_ease(st.d)
        delta_ease = int(sr_ease_md) - expected_ease

        if ivl_md <= 1 or delta_ease <= -15:
            g = 1
        elif -15 < delta_ease < 0:
            g = 2
        elif delta_ease == 0:
            g = 3
        else:
            g = 4
        return g, d_rev, delta_ease

    # --------------------------------------------------------------------------
    # Coordinate-Search Refit & Retention Analytics
    # --------------------------------------------------------------------------

    step = apply_rating

    @classmethod
    def filter_blind_review_receipts(
        cls, receipts: Iterable[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Strictly filters to blind-graded review receipts (excluding source in ('obsidian-sr', 'anki')).
        """
        usable: List[Dict[str, Any]] = []
        for r in receipts:
            if not isinstance(r, dict):
                continue
            if r.get("source") in ("obsidian-sr", "anki"):
                continue
            if r.get("kind") not in ("review", "encode", "transfer"):
                continue
            trans = r.get("fsrs_transition") if isinstance(r.get("fsrs_transition"), dict) else {}
            ret = as_finite_float(trans.get("retrievability") if trans else r.get("retrievability"))
            if r.get("kind") == "review" and ret is not None and ret < 1.0:
                usable.append(r)
        return usable

    @classmethod
    def _bce_loss(
        cls,
        w: Sequence[float],
        trajectories: Sequence[List[Tuple[int, int, float]]],
    ) -> float:
        """
        Computes mean binary cross-entropy loss + L1 regularization toward DEFAULT_W
        across per-node review trajectories [(g, elapsed_days, outcome), ...].
        """
        eps = 1e-6
        total_loss = 0.0
        count = 0
        for traj in trajectories:
            if not traj:
                continue
            g0, _, _ = traj[0]
            s = cls.init_stability(g0, w)
            d = cls.init_difficulty(g0, w)
            for g, elapsed, y in traj[1:]:
                r_pred = clamp_num(cls.retrievability(max(1, elapsed), s), eps, 1.0 - eps)
                total_loss += -(y * math.log(r_pred) + (1.0 - y) * math.log(1.0 - r_pred))
                count += 1
                d_next = cls.next_difficulty(d, g, w)
                if g == 1:
                    s = cls.next_stability_forget(d, s, r_pred, w)
                else:
                    s = cls.next_stability_recall(d, s, r_pred, g, w)
                d = d_next
        if count == 0:
            return 0.0
        reg = sum(abs(w[i] - DEFAULT_W[i]) / (FIT_W_BOUNDS[i][1] - FIT_W_BOUNDS[i][0]) for i in range(17))
        return (total_loss / float(count)) + (0.005 * reg / 17.0)

    @classmethod
    def refit_parameters(
        cls,
        all_receipts: Sequence[Dict[str, Any]],
        current_w: Optional[Sequence[float]] = None,
        *,
        force: bool = False,
    ) -> Dict[str, Any]:
        """
        Coordinate-search FSRS-4.5 optimizer over blind-graded receipts (source not in ('obsidian-sr', 'anki')).
        Requires >= 30 blind review receipts unless force=True.
        """
        blind_reviews = cls.filter_blind_review_receipts(all_receipts)
        n_reviews = len(blind_reviews)
        if n_reviews < REFIT_MIN_BLIND_REVIEWS and not force:
            return {
                "ok": False,
                "accepted": False,
                "n_blind_reviews": n_reviews,
                "required_min": REFIT_MIN_BLIND_REVIEWS,
                "reason": f"Need >= {REFIT_MIN_BLIND_REVIEWS} blind-graded review receipts (excluding obsidian-sr/anki); have {n_reviews}.",
            }
        if n_reviews == 0:
            return {
                "ok": False,
                "accepted": False,
                "n_blind_reviews": 0,
                "required_min": REFIT_MIN_BLIND_REVIEWS,
                "reason": "No blind-graded review receipts with retrievability predictions available.",
            }

        # Group blind receipts into per-(topic, node) chronological trajectories
        by_node: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for r in all_receipts:
            if not isinstance(r, dict) or r.get("source") in ("obsidian-sr", "anki"):
                continue
            t_slug = r.get("topic")
            n_id = r.get("node")
            if isinstance(t_slug, str) and isinstance(n_id, str):
                by_node.setdefault((t_slug, n_id), []).append(r)

        trajectories: List[List[Tuple[int, int, float]]] = []
        for _, rows in by_node.items():
            rows_sorted = sorted(rows, key=lambda x: (str(x.get("captured_at") or x.get("ts") or ""), str(x.get("id") or "")))
            traj: List[Tuple[int, int, float]] = []
            prev_dt: Optional[date] = None
            for row in rows_sorted:
                dt = parse_iso_date(row.get("captured_at") or row.get("ts"))
                rating_name = str(row.get("rating") or "good").lower()
                g = int(row.get("score") or RATING_TO_G.get(rating_name, 3))
                g = max(1, min(4, g))
                if row.get("kind") == "transfer" and g == 1:
                    continue  # a missed harder question is not a forgotten idea
                elapsed = max(1, (dt - prev_dt).days) if (dt and prev_dt) else 1
                if dt:
                    prev_dt = dt
                outcome = 0.0 if (g == 1 or row.get("grade") == "lapsed") else 1.0
                traj.append((g, elapsed, outcome))
            if len(traj) >= 2:
                trajectories.append(traj)

        # Fallback synthetic trajectory links from individual blind_reviews if receipts lack full encode history
        if not trajectories:
            for r in blind_reviews:
                trans = r.get("fsrs_transition") or {}
                s_bef = as_finite_float(trans.get("s_before"), 3.7145) or 3.7145
                ret = clamp_num(as_finite_float(trans.get("retrievability"), 0.9) or 0.9, 0.05, 0.99)
                elapsed_est = max(1, int(round(s_bef * ((ret ** (1.0 / FSRS_DECAY)) - 1.0) / FSRS_FACTOR)))
                rating_name = str(r.get("rating") or "good").lower()
                g = max(1, min(4, int(r.get("score") or RATING_TO_G.get(rating_name, 3))))
                outcome = 0.0 if g == 1 else 1.0
                trajectories.append([(3, 0, 1.0), (g, elapsed_est, outcome)])

        base_w = cls.normalize_weights(current_w)
        loss_before = cls._bce_loss(base_w, trajectories)
        w = list(base_w)
        best_loss = loss_before

        # Coordinate descent over W[0..16] across 3 sweeps
        for _sweep in range(3):
            for idx, (lo, hi) in enumerate(FIT_W_BOUNDS):
                cur_val = w[idx]
                for scale in (0.80, 0.90, 0.95, 1.05, 1.12, 1.25):
                    cand_val = clamp_num(cur_val * scale if cur_val > 0 else (lo + hi) * 0.5, lo, hi)
                    trial = list(w)
                    trial[idx] = cand_val
                    # Enforce monotonicity on S0 weights w[0..3]
                    if idx < 4:
                        for j in range(1, 4):
                            trial[j] = max(trial[j], trial[j - 1])
                    l_trial = cls._bce_loss(trial, trajectories)
                    if l_trial + 1e-7 < best_loss:
                        best_loss = l_trial
                        w = trial

        # Compute empirical vs predicted recall and interval multiplier
        observed = sum(0.0 if (r.get("rating") == "again" or r.get("grade") == "lapsed" or r.get("score") == 1) else 1.0 for r in blind_reviews) / float(n_reviews)
        predicted = sum(
            as_finite_float((r.get("fsrs_transition") or {}).get("retrievability") or r.get("retrievability"), 0.9) or 0.9
            for r in blind_reviews
        ) / float(n_reviews)

        def _inv_curve(r_val: float) -> float:
            return (clamp_num(r_val, 0.50, 0.995) ** (1.0 / FSRS_DECAY)) - 1.0

        multiplier = clamp_num(_inv_curve(predicted) / max(1e-6, _inv_curve(observed)), MULTIPLIER_MIN, MULTIPLIER_MAX)
        accepted = best_loss <= loss_before
        final_w = [round(x, 4) for x in (w if accepted else base_w)]

        return {
            "ok": True,
            "accepted": accepted,
            "n_blind_reviews": n_reviews,
            "loss_before": round(loss_before, 6),
            "loss_after": round(best_loss, 6),
            "observed_recall": round(observed, 4),
            "predicted_recall": round(predicted, 4),
            "interval_multiplier": round(multiplier, 3),
            "fsrs_params": final_w,
        }


# ==============================================================================
# SECTION 4b — PROGRESS (WHAT ONE GRADED ANSWER CHANGES ON A NODE)
# ==============================================================================

# For a harder question that was written without criteria of its own. The assessor also gets the claim.
TRANSFER_RUBRIC: Tuple[str, ...] = (
    "Gives a correct answer to what this question asks, in its own situation.",
    "Supports the answer with the idea stated in `claim`, applied to this situation.",
)

# What a harder question asks of the learner, in the order they are reached. The plain question comes
# before both: it asks to explain the idea.
QUESTION_LEVELS: Tuple[str, ...] = ("use", "judge")
# While a level is still open the next review comes within this many days, however strong the memory is
NEXT_LEVEL_DAYS = 7


class Progress:
    """
    The memory of an idea and the harder questions about it are tracked apart:
      - node["fsrs"] and node["recall"] follow the idea itself. `first` is the day it was first
        answered right, `later` the first later day it was remembered again;
      - node["transfer"] follows the harder questions: whose turn it is and how they went, and in
        `levels` the day each level was first answered right.
    """

    @staticmethod
    def transfer_questions(node: Dict[str, Any]) -> List[Dict[str, Any]]:
        """All harder questions of a node: `transfer_probes`, and the older single `transfer_probe`."""
        listed = [q for q in node.get("transfer_probes") or [] if isinstance(q, dict) and q.get("probe")]
        single = node.get("transfer_probe")
        if isinstance(single, str) and single.strip() and all(q["probe"] != single for q in listed):
            listed.insert(0, {"probe": single, "rubric": list(TRANSFER_RUBRIC)})
        return listed

    @classmethod
    def find_transfer(cls, node: Dict[str, Any], probe: Any) -> Optional[int]:
        return next((i for i, q in enumerate(cls.transfer_questions(node)) if q["probe"] == probe), None)

    @staticmethod
    def _mark(probe: str) -> str:
        return hashlib.sha256(probe.encode("utf-8")).hexdigest()[:8]

    @classmethod
    def next_question(cls, node: Dict[str, Any]) -> Dict[str, Any]:
        """
        The question for a due node. An idea with questions for a level climbs first: explained right,
        then used right, then judged right, one step per review. Once the memory holds, the harder questions take turns and the
        plain one closes the round, so two reviews in a row never ask the same thing. After a missed
        harder question the plain one comes first: it tells whether the idea itself was forgotten. It also
        comes between two tries at the only question of a level.
        """
        fsrs = FSRSState.from_dict(node.get("fsrs"))
        harder = cls.transfer_questions(node)
        track = node.get("transfer") or {}
        turn = int(track.get("turn") or 0)
        seen = track.get("seen") or []
        plain = {"action": "review", "probe": node.get("probe")}
        if track.get("recheck"):
            return plain
        level = cls.next_level(node)
        if level:
            if node.get("state") not in ("review", "mastered"):
                return plain
            # One that was not asked yet, or else the one that was asked longest ago
            at_level = [i for i, q in enumerate(harder) if q.get("level") == level]
            pick = min(at_level, key=lambda i: (cls._mark(harder[i]["probe"]) in seen, (i - turn) % len(harder)))
        else:
            holds = (fsrs.s is not None and fsrs.s >= 21.0) or (fsrs.reps >= 3 and fsrs.lapses == 0)
            if not holds or turn >= len(harder):
                return plain
            pick = turn
        asked = harder[pick]
        return {
            "action": "transfer",
            "probe": asked["probe"],
            "seen_before": cls._mark(asked["probe"]) in seen,
            **({"level": asked["level"]} if asked.get("level") else {}),
        }

    @classmethod
    def levels(cls, node: Dict[str, Any]) -> Dict[str, bool]:
        """Which levels of an idea were answered right. Empty when it has no questions for a level."""
        has = {q.get("level") for q in cls.transfer_questions(node)}
        right = (node.get("transfer") or {}).get("levels") or {}
        steps = {level: level in right for level in QUESTION_LEVELS if level in has}
        return {"explain": DAGEngine.is_node_passed(node), **steps} if steps else {}

    @classmethod
    def next_level(cls, node: Dict[str, Any]) -> Optional[str]:
        """The first of the harder levels that was not answered right yet."""
        return next((level for level, right in cls.levels(node).items() if level != "explain" and not right), None)

    @classmethod
    def level_of(cls, node: Dict[str, Any], probe: Any) -> Optional[str]:
        """The level of a question, or None for an idea without levels."""
        place = cls.find_transfer(node, probe)
        if place is not None:
            return cls.transfer_questions(node)[place].get("level")
        return "explain" if cls.levels(node) and probe == node.get("probe") else None

    @classmethod
    def settle(
        cls,
        node: Dict[str, Any],
        g: int,
        on_date: date,
        *,
        kind: str = "review",
        probe: Optional[str] = None,
        captured_at: Optional[str] = None,
        error_class: Optional[str] = None,
        **schedule: Any,
    ) -> Tuple[Dict[str, Any], int]:
        """Applies one graded answer to `node`. Every source of answers goes through here."""
        before = FSRSState.from_dict(node.get("fsrs"))
        was_passed = DAGEngine.is_node_passed(node)
        after, transition, eff_g = FSRSEngine.apply_rating(
            before,
            g,
            on_date,
            is_threshold=bool(node.get("threshold")),
            node_kind=str(node.get("kind") or "concept"),
            error_class=error_class,
            **schedule,
        )
        # A missed harder question says nothing certain about the idea itself. Its memory stays as
        # it was, and the plain question is asked on the next day to find out.
        held = kind == "transfer" and eff_g == 1 and was_passed and before.s is not None
        if held:
            after = replace(before, due=(on_date + timedelta(days=1)).isoformat())
            transition = {
                **transition,
                "s_after": transition["s_before"],
                "d_after": transition["d_before"],
                "interval_days": 1,
                "dose_capped": False,
                "held": True,
            }
        node["fsrs"] = after.to_dict()

        if not held:
            if eff_g >= 3 or (eff_g == 2 and node.get("state") in ("review", "mastered")):
                node["state"] = "review"
            else:
                node["state"] = "learning"

        recall = dict(node.get("recall") or {})
        if was_passed and not recall.get("first"):
            # Learned before these dates were kept
            recall["first"] = before.last or on_date.isoformat()
        if eff_g >= 3:
            day = (local_day(captured_at) or on_date).isoformat()
            if not recall.get("first"):
                recall["first"] = day
            elif not recall.get("later") and day > recall["first"]:
                recall["later"] = day
        if recall:
            node["recall"] = recall

        harder = cls.transfer_questions(node)
        track = dict(node.get("transfer") or {})
        if kind == "transfer":
            place = cls.find_transfer(node, probe)
            only_one = False
            if place is not None:
                track["turn"] = place + 1
                level = harder[place].get("level")
                only_one = bool(level) and sum(q.get("level") == level for q in harder) == 1
                if level and eff_g >= 3:
                    track["levels"] = {level: (local_day(captured_at) or on_date).isoformat(), **(track.get("levels") or {})}
            if probe:
                track["seen"] = sorted({*(track.get("seen") or []), cls._mark(probe)})
            track["asked"] = int(track.get("asked") or 0) + 1
            track["passed"] = int(track.get("passed") or 0) + (1 if eff_g >= 3 else 0)
            track["last_score"] = eff_g
            track["recheck"] = held or (only_one and eff_g < 3)
        elif track:
            track["recheck"] = False
            if int(track.get("turn") or 0) >= len(harder):
                track["turn"] = 0
        if track:
            node["transfer"] = track
        if cls.next_level(node) and after.interval > NEXT_LEVEL_DAYS and not held:
            due = (on_date + timedelta(days=NEXT_LEVEL_DAYS)).isoformat()
            node["fsrs"] = replace(after, due=due, interval=NEXT_LEVEL_DAYS).to_dict()
            transition = {**transition, "interval_days": NEXT_LEVEL_DAYS}
        return transition, eff_g

    @staticmethod
    def latest_answers(receipts: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """The last receipt of each node about the idea itself; notes quote it as the learner's own words."""
        return {
            r["node"]: r for r in receipts
            if isinstance(r.get("node"), str) and r.get("kind") != "transfer"
        }


# ==============================================================================
# SECTION 5 — STASHENGINE (CLAIM-CHECK & ZERO-CONTEXT ISOLATION)
# ==============================================================================

PRODUCTION_MAX_CHARS: int = 2400
ALLOWED_EVENT_KINDS: Tuple[str, ...] = ("encode", "learn", "review", "relearn", "pretest", "transfer", "audit")


class StashEngine:
    """
    Claim-Check Stash & Zero-Context Isolation Engine (RFC §3.1.3).
    Computes canonical stash_sha256 over {claim, probe, production, rubric},
    manages stash.jsonl (`add`, `pop`, `list`, `clear`), and emits zero-context
    AssessorEnvelope objects (`export-assessor`) stripped of FSRS and transcript fields.
    """

    @staticmethod
    def compute_stash_sha256(
        claim: str,
        probe: str,
        production: str,
        rubric: Sequence[str],
    ) -> str:
        canonical = json.dumps(
            {
                "claim": str(claim),
                "probe": str(probe),
                "production": str(production),
                "rubric": [str(r) for r in rubric],
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def create_record(
        cls,
        raw: Dict[str, Any],
        node_lookup: Optional[Dict[str, Any]] = None,
    ) -> StashRecord:
        if not isinstance(raw, dict):
            raise ValidationError("Stash item must be a JSON object.")
        topic = VaultGate.validate_slug(raw.get("topic"), "topic")
        node = VaultGate.validate_slug(raw.get("node"), "node")

        node_obj = node_lookup or {}
        event_kind = str(raw.get("event_kind") or raw.get("kind") or "encode").strip()
        if event_kind not in ALLOWED_EVENT_KINDS:
            raise ValidationError(f"Invalid stash event_kind {event_kind!r}; allowed: {ALLOWED_EVENT_KINDS}.")

        node_kind = str(raw.get("node_kind") or node_obj.get("kind") or "concept").strip()
        if node_kind not in NODE_KINDS_ALLOWED:
            raise ValidationError(f"Invalid stash node_kind {node_kind!r}; allowed: {NODE_KINDS_ALLOWED}.")

        claim = raw.get("claim") if raw.get("claim") is not None else node_obj.get("claim")
        probe = raw.get("probe") if raw.get("probe") is not None else node_obj.get("probe")
        rubric_raw = raw.get("rubric") if raw.get("rubric") is not None else node_obj.get("rubric")

        # A harder question is graded by its own criteria, also when the caller sent the node's
        harder = Progress.transfer_questions(node_obj)
        if event_kind == "transfer" and raw.get("probe") is None and harder:
            asked = Progress.next_question(node_obj)
            turn = int((node_obj.get("transfer") or {}).get("turn") or 0)
            probe = asked["probe"] if asked["action"] == "transfer" else harder[turn % len(harder)]["probe"]
        place = Progress.find_transfer(node_obj, probe)
        if place is not None and event_kind == "review":
            event_kind = "transfer"
        if (place is not None or event_kind == "transfer") and rubric_raw == node_obj.get("rubric"):
            rubric_raw = list(harder[place]["rubric"] if place is not None else TRANSFER_RUBRIC)

        if not isinstance(claim, str) or not claim.strip():
            raise ValidationError(f"Stash item for {topic}/{node} missing non-empty 'claim'.")
        if not isinstance(probe, str) or not probe.strip():
            raise ValidationError(f"Stash item for {topic}/{node} missing non-empty 'probe'.")
        if not isinstance(rubric_raw, list) or not rubric_raw or not all(
            isinstance(x, str) and x.strip() for x in rubric_raw
        ):
            raise ValidationError(f"Stash item for {topic}/{node} missing non-empty 'rubric' list.")

        produced_flag = raw.get("produced")
        raw_prod = raw.get("production")
        if raw_prod is None:
            if produced_flag is False:
                raw_prod = ""
            else:
                raise ValidationError(f"Stash item for {topic}/{node} missing 'production'.")
        if not isinstance(raw_prod, str):
            raise ValidationError("Stash 'production' must be a string.")

        produced = bool(produced_flag) if isinstance(produced_flag, bool) else bool(raw_prod.strip())
        clipped = False
        prod = raw_prod
        if len(prod) > PRODUCTION_MAX_CHARS:
            prod = prod[:PRODUCTION_MAX_CHARS]
            clipped = True

        conf_raw = raw.get("confidence")
        confidence: Optional[int] = None
        if conf_raw is not None:
            c_num = as_finite_float(conf_raw)
            if c_num is None:
                raise ValidationError(f"Invalid confidence value: {conf_raw!r}")
            c_int = int(round(c_num))
            # Support 1..4 scale (or map 0..100 scale to 1..4 if legacy)
            if 1 <= c_int <= 4:
                confidence = c_int
            elif 0 <= c_int <= 100:
                confidence = max(1, min(4, 1 + (c_int // 26)))
            else:
                raise ValidationError(f"Confidence must be in 1..4 (got {conf_raw!r}).")

        hint_used = max(0, int(as_finite_float(raw.get("hint_used"), 0.0) or 0))
        captured_at = str(raw.get("captured_at") or current_iso_timestamp())
        rubric_tuple = tuple(str(x) for x in rubric_raw)
        sha256_hex = cls.compute_stash_sha256(claim, probe, prod, rubric_tuple)

        raw_thinking = raw.get("thinking")
        thinking: Optional[str] = None
        if raw_thinking is not None and isinstance(raw_thinking, str):
            t_str = raw_thinking.strip()
            if t_str:
                thinking = t_str[:PRODUCTION_MAX_CHARS]

        sid = raw.get("sid")
        if not isinstance(sid, str) or not sid.strip():
            ts_compact = captured_at.replace("-", "").replace(":", "")
            sid = f"st-{ts_compact}-{sha256_hex[:6]}"
        else:
            VaultGate.validate_slug(sid, "sid")

        return StashRecord(
            sid=sid,
            captured_at=captured_at,
            topic=topic,
            node=node,
            event_kind=event_kind,
            node_kind=node_kind,
            claim=claim,
            probe=probe,
            rubric=rubric_tuple,
            production=prod,
            production_clipped=clipped,
            confidence=confidence,
            hint_used=hint_used,
            stash_sha256=sha256_hex,
            produced=produced,
            thinking=thinking,
        )

    @classmethod
    def to_assessor_envelope(cls, entry: Union[StashRecord, Dict[str, Any]]) -> AssessorEnvelope:
        if isinstance(entry, StashRecord):
            d = entry.to_dict()
        elif isinstance(entry, dict):
            d = entry
        else:
            raise ValidationError("Invalid stash entry for export-assessor.")

        claim = str(d.get("claim") or "")
        probe = str(d.get("probe") or "")
        prod = str(d.get("production") or "")
        rubric = tuple(str(x) for x in (d.get("rubric") or []))
        expected_sha = cls.compute_stash_sha256(claim, probe, prod, rubric)
        stored_sha = d.get("stash_sha256") or expected_sha
        if stored_sha != expected_sha:
            raise ValidationError(
                f"Stash record {d.get('sid')!r} has corrupted stash_sha256 ({stored_sha} != {expected_sha})."
            )
        ev_kind = str(d.get("event_kind") or d.get("kind") or "encode")
        n_kind = str(d.get("node_kind") or "concept")
        produced = bool(d["produced"]) if isinstance(d.get("produced"), bool) else bool(prod.strip())
        thinking_val = d.get("thinking")
        thinking = str(thinking_val).strip() if isinstance(thinking_val, str) and thinking_val.strip() else None
        return AssessorEnvelope(
            sid=str(d["sid"]),
            stash_sha256=stored_sha,
            topic=str(d["topic"]),
            node=str(d["node"]),
            kind=ev_kind,
            event_kind=ev_kind,
            node_kind=n_kind,
            claim=claim,
            probe=probe,
            rubric=rubric,
            production=prod,
            production_clipped=bool(d.get("production_clipped", False)),
            confidence=d.get("confidence"),
            produced=produced,
            thinking=thinking,
        )


# ==============================================================================
# SECTION 6 — ASTEVAL (PURE RESTRICTED MATH VERIFIER & OPT-03 SLIP DETECTOR)
# ==============================================================================

AST_MAX_NODES: int = 256
AST_MAX_DEPTH: int = 24
AST_DEADLINE_S: float = 0.500
AST_NUM_POINTS: int = 16


def _safe_factorial(n: Union[int, float]) -> float:
    val = as_finite_float(n)
    if val is None or abs(val - round(val)) > 1e-9:
        raise ValidationError(f"factorial(n) requires an integer argument, got {n!r}.")
    ni = int(round(val))
    if ni < 0 or ni > 170:
        raise ValidationError(f"factorial(n) domain error: requires 0 <= n <= 170, got {ni}.")
    return float(math.factorial(ni))


def _safe_comb(n: Union[int, float], k: Union[int, float]) -> float:
    vn, vk = as_finite_float(n), as_finite_float(k)
    if vn is None or vk is None or abs(vn - round(vn)) > 1e-9 or abs(vk - round(vk)) > 1e-9:
        raise ValidationError(f"comb(n, k) requires integer arguments, got ({n!r}, {k!r}).")
    ni, ki = int(round(vn)), int(round(vk))
    if ni < 0 or ni > 170 or ki < 0 or ki > ni:
        raise ValidationError(f"comb(n, k) domain error: requires 0 <= k <= n <= 170, got ({ni}, {ki}).")
    return float(math.comb(ni, ki))


def _safe_perm(n: Union[int, float], k: Optional[Union[int, float]] = None) -> float:
    vn = as_finite_float(n)
    vk = vn if k is None else as_finite_float(k)
    if vn is None or vk is None or abs(vn - round(vn)) > 1e-9 or abs(vk - round(vk)) > 1e-9:
        raise ValidationError(f"perm(n, k) requires integer arguments, got ({n!r}, {k!r}).")
    ni, ki = int(round(vn)), int(round(vk))
    if ni < 0 or ni > 170 or ki < 0 or ki > ni:
        raise ValidationError(f"perm(n, k) domain error: requires 0 <= k <= n <= 170, got ({ni}, {ki}).")
    return float(math.perm(ni, ki))


def _safe_exp(x: Union[int, float]) -> float:
    vx = as_finite_float(x)
    if vx is None or abs(vx) > 709.0:
        raise ValidationError(f"exp(x) domain error: requires |x| <= 709, got {x!r}.")
    return math.exp(vx)


def _safe_gcd(a: Union[int, float], b: Union[int, float]) -> float:
    va, vb = as_finite_float(a), as_finite_float(b)
    if va is None or vb is None or abs(va - round(va)) > 1e-9 or abs(vb - round(vb)) > 1e-9:
        raise ValidationError(f"gcd(a, b) requires integer arguments, got ({a!r}, {b!r}).")
    ai, bi = int(round(va)), int(round(vb))
    if abs(ai) > 10**18 or abs(bi) > 10**18:
        raise ValidationError(f"gcd(a, b) domain error: requires |a|, |b| <= 10^18, got ({ai}, {bi}).")
    return float(math.gcd(ai, bi))


def _safe_sqrt(x: Union[int, float]) -> float:
    vx = as_finite_float(x)
    if vx is None or vx < 0:
        raise ValueError("sqrt of negative number")
    return math.sqrt(vx)


def _safe_log(x: Union[int, float], base: Optional[Union[int, float]] = None) -> float:
    vx = as_finite_float(x)
    if vx is None or vx <= 0:
        raise ValueError("log of non-positive number")
    if base is not None:
        vb = as_finite_float(base)
        if vb is None or vb <= 0 or vb == 1.0:
            raise ValueError("invalid log base")
        return math.log(vx, vb)
    return math.log(vx)


SAFE_MATH_FUNCTIONS: Dict[str, Tuple[Callable[..., float], Tuple[int, ...]]] = {
    "sqrt": (_safe_sqrt, (1,)),
    "exp": (_safe_exp, (1,)),
    "ln": (_safe_log, (1,)),
    "log": (_safe_log, (1, 2)),
    "log2": (lambda x: math.log2(float(x)) if float(x) > 0 else (_ for _ in ()).throw(ValueError("log2<=0")), (1,)),
    "log10": (lambda x: math.log10(float(x)) if float(x) > 0 else (_ for _ in ()).throw(ValueError("log10<=0")), (1,)),
    "sin": (lambda x: math.sin(float(x)), (1,)),
    "cos": (lambda x: math.cos(float(x)), (1,)),
    "tan": (lambda x: math.tan(float(x)), (1,)),
    "asin": (lambda x: math.asin(float(x)), (1,)),
    "acos": (lambda x: math.acos(float(x)), (1,)),
    "atan": (lambda x: math.atan(float(x)), (1,)),
    "abs": (lambda x: float(abs(float(x))), (1,)),
    "factorial": (_safe_factorial, (1,)),
    "comb": (_safe_comb, (2,)),
    "perm": (_safe_perm, (1, 2)),
    "gcd": (_safe_gcd, (2,)),
}

SAFE_MATH_CONSTANTS: Dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


class ASTEval:
    r"""
    Restricted AST mathematical verifier (`verify-expr`, RFC §3.3.3 & OPT-03).
    - Normalizes LaTeX (\frac, \sqrt, ^, implicit multiplication).
    - Enforces <= 256 AST nodes, depth <= 24, strict node allowlist, exponent/domain caps,
      and <= 500ms wall-clock deadline.
    - Evaluates expected expression once across 16 deterministic points (y_E) and diagnoses
      5 structural slips: off_by_one_plus, off_by_one_minus, missing_factor_2, extra_factor_2, sign_flip.
    """

    @staticmethod
    def _replace_latex_command_1(s: str, cmd: str, fn_name: str) -> str:
        pattern = "\\" + cmd + "{"
        while pattern in s:
            idx = s.find(pattern)
            brace_start = idx + len(cmd) + 1
            depth = 0
            end_idx = -1
            for i in range(brace_start, len(s)):
                if s[i] == "{":
                    depth += 1
                elif s[i] == "}":
                    depth -= 1
                    if depth == 0:
                        end_idx = i
                        break
            if end_idx == -1:
                break
            inner = s[brace_start + 1 : end_idx]
            s = s[:idx] + f"{fn_name}({inner})" + s[end_idx + 1 :]
        return s

    @staticmethod
    def _replace_latex_frac(s: str) -> str:
        pattern = "\\frac{"
        while pattern in s:
            idx = s.find(pattern)
            b1_start = idx + 5
            depth = 0
            b1_end = -1
            for i in range(b1_start, len(s)):
                if s[i] == "{":
                    depth += 1
                elif s[i] == "}":
                    depth -= 1
                    if depth == 0:
                        b1_end = i
                        break
            if b1_end == -1:
                break
            rem = s[b1_end + 1 :].lstrip()
            if not rem.startswith("{"):
                break
            b2_start = len(s) - len(rem)
            depth = 0
            b2_end = -1
            for i in range(b2_start, len(s)):
                if s[i] == "{":
                    depth += 1
                elif s[i] == "}":
                    depth -= 1
                    if depth == 0:
                        b2_end = i
                        break
            if b2_end == -1:
                break
            num = s[b1_start + 1 : b1_end]
            den = s[b2_start + 1 : b2_end]
            s = s[:idx] + f"(({num})/({den}))" + s[b2_end + 1 :]
        return s

    @classmethod
    def normalize_expr(cls, raw_expr: str) -> str:
        if not isinstance(raw_expr, str) or not raw_expr.strip():
            raise ValidationError("Expression must be a non-empty string.")
        s = raw_expr.strip()
        # Strip surrounding $ or $$
        while s.startswith("$") and s.endswith("$") and len(s) >= 2:
            s = s[1:-1].strip()
        s = s.replace("\\left", "").replace("\\right", "")
        s = s.replace("\\cdot", "*").replace("\\times", "*")
        s = s.replace("\\pi", "pi")
        s = cls._replace_latex_frac(s)
        s = cls._replace_latex_command_1(s, "sqrt", "sqrt")
        for fn in ("sin", "cos", "tan", "ln", "log", "exp"):
            s = re.sub(r"\\" + fn + r"\b", fn, s)
        # Convert Remaining { and } to ( and )
        s = s.replace("{", "(").replace("}", ")")
        s = s.replace("^", "**")

        # Implicit multiplication:
        # 1) number followed by identifier or '(' -> 2x => 2*x, 2(x) => 2*(x)
        s = re.sub(r"(\d(?:\.\d+)?)\s*([A-Za-z(])", r"\1*\2", s)
        # 2) ')' followed by number, identifier, or '(' -> )( => )*(, )x => )*x
        s = re.sub(r"\)\s*([0-9A-Za-z(])", r")*\1", s)
        # 3) single-letter variable followed by '(' -> n(n-1) => n*(n-1)
        s = re.sub(r"\b([A-Za-z])\s*\(", r"\1*(", s)
        return s.strip()

    @classmethod
    def parse_and_validate_ast(
        cls,
        expr_str: str,
        declared_vars: Optional[Set[str]] = None,
    ) -> Tuple[ast.Expression, Set[str]]:
        norm = cls.normalize_expr(expr_str)
        try:
            tree = ast.parse(norm, mode="eval")
        except SyntaxError as exc:
            raise ValidationError(f"Syntax error in expression {expr_str!r} (normalized: {norm!r}): {exc}") from exc

        node_count = 0
        discovered_vars: Set[str] = set()

        def walk(node: ast.AST, depth: int) -> None:
            nonlocal node_count
            node_count += 1
            if node_count > AST_MAX_NODES:
                raise ValidationError(
                    f"AST complexity limit exceeded: > {AST_MAX_NODES} nodes in {expr_str!r}."
                )
            if depth > AST_MAX_DEPTH:
                raise ValidationError(
                    f"AST depth limit exceeded: depth > {AST_MAX_DEPTH} in {expr_str!r}."
                )

            if isinstance(node, ast.Expression):
                walk(node.body, depth + 1)
            elif isinstance(node, ast.Constant):
                if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                    raise ValidationError(
                        f"Disallowed constant {node.value!r} in math expression (only finite int/float allowed)."
                    )
                if math.isnan(float(node.value)) or math.isinf(float(node.value)):
                    raise ValidationError("Non-finite constant in math expression.")
            elif isinstance(node, ast.Name):
                if not isinstance(node.ctx, ast.Load):
                    raise ValidationError("Only Load context is allowed for variable names.")
                ident = node.id
                if ident in SAFE_MATH_CONSTANTS or ident in SAFE_MATH_FUNCTIONS:
                    return
                if declared_vars is not None and ident not in declared_vars:
                    raise ValidationError(
                        f"Undeclared variable {ident!r} in expression {expr_str!r}; allowed: {sorted(declared_vars)}."
                    )
                discovered_vars.add(ident)
            elif isinstance(node, ast.UnaryOp):
                if not isinstance(node.op, (ast.UAdd, ast.USub)):
                    raise ValidationError(f"Disallowed unary operator {type(node.op).__name__}.")
                walk(node.operand, depth + 1)
            elif isinstance(node, ast.BinOp):
                if not isinstance(
                    node.op,
                    (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow),
                ):
                    raise ValidationError(f"Disallowed binary operator {type(node.op).__name__}.")
                walk(node.left, depth + 1)
                walk(node.right, depth + 1)
            elif isinstance(node, ast.Call):
                if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_MATH_FUNCTIONS:
                    fname = getattr(node.func, "id", type(node.func).__name__)
                    raise ValidationError(f"Disallowed function call {fname!r} in math expression.")
                if node.keywords:
                    raise ValidationError("Keyword arguments are not permitted in math expressions.")
                _, allowed_arities = SAFE_MATH_FUNCTIONS[node.func.id]
                if len(node.args) not in allowed_arities:
                    raise ValidationError(
                        f"Function {node.func.id!r} expects {allowed_arities} argument(s), got {len(node.args)}."
                    )
                for arg in node.args:
                    walk(arg, depth + 1)
            else:
                raise ValidationError(
                    f"Disallowed AST node {type(node).__name__} in expression {expr_str!r}."
                )

        walk(tree, 1)
        return tree, discovered_vars

    @classmethod
    def eval_ast(
        cls,
        tree: ast.Expression,
        env: Dict[str, float],
        deadline_monotonic: float,
    ) -> float:
        def _eval(node: ast.AST) -> float:
            if time.monotonic() > deadline_monotonic:
                raise ValidationError("Expression evaluation exceeded 500ms wall-clock deadline.")
            if isinstance(node, ast.Expression):
                return _eval(node.body)
            if isinstance(node, ast.Constant):
                return float(node.value)
            if isinstance(node, ast.Name):
                if node.id in SAFE_MATH_CONSTANTS:
                    return SAFE_MATH_CONSTANTS[node.id]
                if node.id in env:
                    return float(env[node.id])
                raise ValidationError(f"Unbound variable {node.id!r}.")
            if isinstance(node, ast.UnaryOp):
                v = _eval(node.operand)
                return +v if isinstance(node.op, ast.UAdd) else -v
            if isinstance(node, ast.BinOp):
                left = _eval(node.left)
                right = _eval(node.right)
                if isinstance(node.op, ast.Add):
                    res = left + right
                elif isinstance(node.op, ast.Sub):
                    res = left - right
                elif isinstance(node.op, ast.Mult):
                    res = left * right
                elif isinstance(node.op, ast.Div):
                    if abs(right) < 1e-15:
                        raise ZeroDivisionError("division by zero")
                    res = left / right
                elif isinstance(node.op, ast.FloorDiv):
                    if abs(right) < 1e-15:
                        raise ZeroDivisionError("floor division by zero")
                    res = float(math.floor(left / right))
                elif isinstance(node.op, ast.Mod):
                    if abs(right) < 1e-15:
                        raise ZeroDivisionError("modulo by zero")
                    res = left % right
                elif isinstance(node.op, ast.Pow):
                    if abs(right) > 1000.0 or (abs(left) > 1e6 and abs(right) > 12.0):
                        raise ValidationError(
                            f"Exponent guard triggered: Pow({left}, {right}) exceeds safe numeric bounds."
                        )
                    if left < 0 and abs(right - round(right)) > 1e-9:
                        raise ValueError("negative base with fractional exponent")
                    res = float(left ** right)
                else:
                    raise ValidationError(f"Unsupported operator {type(node.op).__name__}.")
                if math.isnan(res) or math.isinf(res):
                    raise OverflowError("non-finite intermediate result")
                return res
            if isinstance(node, ast.Call):
                assert isinstance(node.func, ast.Name)
                fn, _ = SAFE_MATH_FUNCTIONS[node.func.id]
                args = [_eval(a) for a in node.args]
                res = float(fn(*args))
                if math.isnan(res) or math.isinf(res):
                    raise OverflowError("non-finite function result")
                return res
            raise ValidationError(f"Unsupported AST node {type(node).__name__}.")

        return _eval(tree)

    @staticmethod
    def _uses_integer_combinatorics(tree: ast.AST) -> bool:
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("factorial", "comb", "perm", "gcd"):
                    return True
        return False

    @classmethod
    def _generate_sample_points(
        cls,
        variables: Sequence[str],
        integer_mode: bool,
        n_points: int = AST_NUM_POINTS,
    ) -> List[Dict[str, float]]:
        if not variables:
            return [{}]
        seed_bytes = hashlib.sha256((",".join(variables)).encode("utf-8")).digest()
        rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))
        points: List[Dict[str, float]] = []
        for idx in range(n_points):
            pt: Dict[str, float] = {}
            for v_idx, var in enumerate(variables):
                if integer_mode:
                    # Ensure ni >= ki if variables are (n, k)
                    pt[var] = float(4 + idx + (v_idx * 2 if v_idx == 0 else 0))
                else:
                    # Positive non-integer points in [0.35, 4.85] avoiding 0, 1, pi/2 poles
                    pt[var] = round(0.37 + 0.23 * idx + rng.uniform(0.05, 0.45), 6)
            points.append(pt)
        return points

    @classmethod
    def verify_expressions(
        cls,
        expected_expr: str,
        actual_expr: str,
        explicit_vars: Optional[Sequence[str]] = None,
    ) -> VerifyExprReport:
        """
        OPT-03: Evaluates expected AST T_E once across P=16 deterministic points to cache y_E,
        evaluates actual AST T_A, and checks equivalence and 5 structural slip candidates:
          - off_by_one_plus   (y_A == y_E + 1)
          - off_by_one_minus  (y_A == y_E - 1)
          - missing_factor_2  (y_A == y_E / 2)
          - extra_factor_2    (y_A == 2 * y_E)
          - sign_flip         (y_A == -y_E)
        """
        t0 = time.monotonic()
        deadline = t0 + AST_DEADLINE_S

        decl_set = set(explicit_vars) if explicit_vars else None
        tree_e, vars_e = cls.parse_and_validate_ast(expected_expr, decl_set)
        tree_a, vars_a = cls.parse_and_validate_ast(actual_expr, decl_set)

        if decl_set is None:
            # If expected has variables and actual introduces completely foreign variables,
            # union them so mismatch is caught cleanly via evaluation or check
            all_vars = tuple(sorted(vars_e | vars_a))
        else:
            all_vars = tuple(sorted(decl_set))

        int_mode = cls._uses_integer_combinatorics(tree_e) or cls._uses_integer_combinatorics(tree_a)
        sample_points = cls._generate_sample_points(all_vars, int_mode, n_points=AST_NUM_POINTS)

        y_e: List[float] = []
        y_a: List[float] = []

        for pt in sample_points:
            try:
                ve = cls.eval_ast(tree_e, pt, deadline)
            except (ZeroDivisionError, ValueError, OverflowError):
                continue
            try:
                va = cls.eval_ast(tree_a, pt, deadline)
            except (ZeroDivisionError, ValueError, OverflowError):
                # Actual fails where expected is well-defined
                va = float("inf")
            y_e.append(ve)
            y_a.append(va)

        if not y_e:
            raise ValidationError(f"Could not evaluate expected expression {expected_expr!r} on domain points.")

        def _vec_matches(target_vec: Sequence[float], actual_vec: Sequence[float]) -> Tuple[bool, float, float]:
            max_abs = 0.0
            max_rel = 0.0
            for te, ta in zip(target_vec, actual_vec):
                if math.isinf(ta) or math.isnan(ta):
                    return False, float("inf"), float("inf")
                diff = abs(te - ta)
                scale = max(1.0, abs(te))
                rel = diff / scale
                max_abs = max(max_abs, diff)
                max_rel = max(max_rel, rel)
                if diff > 1e-7 * scale:
                    return False, max_abs, max_rel
            return True, max_abs, max_rel

        equiv, max_abs_err, max_rel_err = _vec_matches(y_e, y_a)
        slip_candidate = False
        slip_kind: Optional[str] = None
        error_class_hint: Optional[str] = None

        if not equiv:
            # Test 5 structural slip candidates in O(P) against cached y_E
            slip_transforms: Tuple[Tuple[str, List[float]], ...] = (
                ("off_by_one_plus", [v + 1.0 for v in y_e]),
                ("off_by_one_minus", [v - 1.0 for v in y_e]),
                ("missing_factor_2", [v * 0.5 for v in y_e]),
                ("extra_factor_2", [v * 2.0 for v in y_e]),
                ("sign_flip", [-v for v in y_e]),
            )
            for s_name, s_vec in slip_transforms:
                matched, _, _ = _vec_matches(s_vec, y_a)
                if matched and any(abs(ve - sv) > 1e-9 for ve, sv in zip(y_e, s_vec)):
                    slip_candidate = True
                    slip_kind = s_name
                    error_class_hint = "slip"
                    break
            if not slip_candidate:
                error_class_hint = "conceptual"

        runtime_ms = (time.monotonic() - t0) * 1000.0
        return VerifyExprReport(
            expected=expected_expr,
            actual=actual_expr,
            variables=all_vars,
            equivalent=equiv,
            slip_candidate=slip_candidate,
            slip_kind=slip_kind,
            error_class_hint=error_class_hint,
            max_abs_error=0.0 if math.isinf(max_abs_err) else max_abs_err,
            max_rel_error=0.0 if math.isinf(max_rel_err) else max_rel_err,
            points_tested=len(y_e),
            runtime_ms=runtime_ms,
        )


# ==============================================================================
# SECTION 7 — MDCOMPILER (SEC-YAML-01 SPAN-PRESERVING PATCHER, OCC & MOC)
# ==============================================================================

_FRONTMATTER_RE = re.compile(r"\A(?:\ufeff)?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_TOP_YAML_KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):[ \t]*(.*)$")
_MANAGED_START = "<!-- mnemosyne:start -->"
_MANAGED_END = "<!-- mnemosyne:end -->"

MANAGED_YAML_ORDER: Tuple[str, ...] = (
    "title",
    "aliases",
    "tags",
    "status",
    "mnemosyne_schema",
    "mnemosyne_topic",
    "mnemosyne_node",
    "mnemosyne_kind",
    "mnemosyne_sid",
    "mnemosyne_body_hash",
    "fsrs_state",
    "fsrs_stability",
    "fsrs_difficulty",
    "fsrs_due",
    "fsrs_last",
    "fsrs_reps",
    "fsrs_lapses",
    "sr-due",
    "sr-interval",
    "sr-ease",
    "anki_note_id",
    "anki_card_id",
)


class MDCompiler:
    """
    SEC-YAML-01 Span-Preserving Stdlib YAML Frontmatter Patcher,
    <!-- mnemosyne:start --> ... <!-- mnemosyne:end --> Managed Block Compiler with OCC,
    5 Epistemological Callout Builder, and <Topic> MoC.md Compiler.
    """

    @staticmethod
    def neutralize_markdown_injections(text: str) -> str:
        """
        SEC-MD-01: Neutralizes embedded <!-- mnemosyne:start/end --> markers and standalone ---
        YAML fences inside untrusted learner productions, rationales, and claims.
        """
        if not isinstance(text, str):
            return ""
        cleaned = text.replace("\x00", "").replace("\r\n", "\n")
        cleaned = re.sub(
            r"<!--\s*mnemosyne\s*:\s*(start|end)\s*-->",
            r"<!- - mnemosyne:\1 - ->",
            cleaned,
            flags=re.I,
        )
        cleaned = re.sub(r"(?m)^---[ \t]*$", r"\\---", cleaned)
        return cleaned

    @staticmethod
    def compute_body_hash(managed_inner_text: str) -> str:
        norm = managed_inner_text.replace("\x00", "").replace("\r\n", "\n").strip()
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()

    @classmethod
    def parse_frontmatter_spans(
        cls, markdown_text: str
    ) -> Tuple[List[Tuple[str, str]], Dict[str, Any], str]:
        """
        SEC-YAML-01: Splits opening YAML frontmatter into ordered (key, raw_span_text) tuples,
        extracts parsed scalar/list values for Mnemosyne/SR keys, and returns body after frontmatter.
        Raises ConcurrencyOrCorruptionError (Exit Code 3) if opening frontmatter is malformed.
        """
        norm = markdown_text.replace("\x00", "").replace("\r\n", "\n")
        if norm.lstrip("\ufeff").startswith("---"):
            m = _FRONTMATTER_RE.match(norm)
            if not m:
                raise ConcurrencyOrCorruptionError(
                    "Malformed YAML frontmatter: opening '---' without valid closing '---'."
                )
            yaml_block = m.group(1)
            rest_body = norm[m.end() :]
        else:
            raise ConcurrencyOrCorruptionError(
                "Missing opening YAML frontmatter '---' block on existing managed file."
            )

        spans: List[Tuple[str, str]] = []
        parsed_values: Dict[str, Any] = {}
        lines = yaml_block.split("\n")
        cur_key: Optional[str] = None
        cur_lines: List[str] = []

        def flush_current() -> None:
            nonlocal cur_key, cur_lines
            if cur_key is not None:
                raw_span = "\n".join(cur_lines)
                spans.append((cur_key, raw_span))
                parsed_values[cur_key] = cls._parse_yaml_span_value(cur_lines)
            cur_key = None
            cur_lines = []

        for line in lines:
            if not line.strip() or line.lstrip().startswith("#"):
                if cur_key is not None:
                    cur_lines.append(line)
                continue
            if not line.startswith((" ", "\t")):
                km = _TOP_YAML_KEY_RE.match(line)
                if not km:
                    raise ConcurrencyOrCorruptionError(
                        f"Malformed top-level YAML frontmatter line: {line!r}"
                    )
                flush_current()
                cur_key = km.group(1)
                cur_lines = [line]
            else:
                if cur_key is None:
                    raise ConcurrencyOrCorruptionError(
                        f"Unexpected indented YAML line before any key: {line!r}"
                    )
                cur_lines.append(line)
        flush_current()
        return spans, parsed_values, rest_body

    @staticmethod
    def _parse_yaml_span_value(span_lines: Sequence[str]) -> Any:
        if not span_lines:
            return None
        first = span_lines[0]
        km = _TOP_YAML_KEY_RE.match(first)
        if not km:
            return None
        inline_val = km.group(2).strip()
        if len(span_lines) == 1:
            if not inline_val or inline_val in ("null", "~"):
                return None
            if inline_val.startswith("[") and inline_val.endswith("]"):
                inner = inline_val[1:-1].strip()
                if not inner:
                    return []
                items = []
                for part in inner.split(","):
                    p = part.strip().strip('"').strip("'")
                    if p:
                        items.append(p)
                return items
            if (inline_val.startswith('"') and inline_val.endswith('"')) or (
                inline_val.startswith("'") and inline_val.endswith("'")
            ):
                try:
                    if inline_val.startswith('"'):
                        return json.loads(inline_val)
                except json.JSONDecodeError:
                    pass
                return inline_val[1:-1]
            if inline_val in ("true", "false"):
                return inline_val == "true"
            try:
                if "." in inline_val:
                    return float(inline_val)
                return int(inline_val)
            except ValueError:
                return inline_val

        # Multi-line block sequence or scalar
        items_list: List[str] = []
        for sub in span_lines[1:]:
            s = sub.strip()
            if s.startswith("- "):
                val = s[2:].strip().strip('"').strip("'")
                if val:
                    items_list.append(val)
        if items_list:
            return items_list
        return "\n".join(span_lines[1:])

    @staticmethod
    def _format_yaml_key_span(key: str, value: Any) -> str:
        # SEC-YAML-01: sr-due unquoted YYYY-MM-DD; sr-interval & sr-ease bare integers
        if key == "sr-due":
            return f"sr-due: {value}"
        if key in ("sr-interval", "sr-ease", "mnemosyne_schema", "fsrs_reps", "fsrs_lapses", "anki_note_id", "anki_card_id"):
            return f"{key}: {int(value or 0)}"
        if key in ("fsrs_stability", "fsrs_difficulty"):
            if value is None:
                return f"{key}: null"
            return f"{key}: {round(float(value), 4)}"
        if isinstance(value, list):
            if not value:
                return f"{key}: []"
            if key == "tags":
                lines = [f"{key}:"]
                for item in value:
                    lines.append(f"  - {item}")
                return "\n".join(lines)
            lines = [f"{key}:"]
            for item in value:
                lines.append(f"  - {json.dumps(str(item), ensure_ascii=False)}")
            return "\n".join(lines)
        if value is None:
            return f"{key}: null"
        if isinstance(value, bool):
            return f"{key}: {'true' if value else 'false'}"
        if isinstance(value, (int, float)):
            return f"{key}: {value}"
        return f"{key}: {json.dumps(str(value), ensure_ascii=False)}"

    @classmethod
    def patch_frontmatter(
        cls,
        existing_spans: Optional[Sequence[Tuple[str, str]]],
        existing_parsed: Optional[Dict[str, Any]],
        managed_updates: Dict[str, Any],
        required_tags: Sequence[str],
        required_aliases: Sequence[str],
    ) -> str:
        """
        SEC-YAML-01: Merges required tags & aliases additively and preserves unknown
        user-authored YAML key spans byte-for-byte in their original position.
        """
        spans = list(existing_spans or [])
        parsed = dict(existing_parsed or {})

        # Additive merge for aliases
        cur_aliases = parsed.get("aliases")
        merged_aliases: List[str] = []
        if isinstance(cur_aliases, list):
            for a in cur_aliases:
                if str(a) not in merged_aliases:
                    merged_aliases.append(str(a))
        for req_a in required_aliases:
            if req_a and req_a not in merged_aliases:
                merged_aliases.append(req_a)

        # Additive merge for tags
        cur_tags = parsed.get("tags")
        merged_tags: List[str] = []
        if isinstance(cur_tags, list):
            for t in cur_tags:
                clean_t = str(t).lstrip("#").strip()
                if clean_t and clean_t not in merged_tags:
                    merged_tags.append(clean_t)
        elif isinstance(cur_tags, str) and cur_tags.strip():
            for t in cur_tags.split():
                clean_t = t.lstrip("#").strip(",")
                if clean_t and clean_t not in merged_tags:
                    merged_tags.append(clean_t)
        for req_t in required_tags:
            clean_t = str(req_t).lstrip("#").strip()
            if clean_t and clean_t not in merged_tags:
                merged_tags.append(clean_t)

        all_updates = dict(managed_updates)
        all_updates["aliases"] = merged_aliases
        all_updates["tags"] = merged_tags

        emitted_keys: Set[str] = set()
        out_spans: List[str] = []

        # Preserve existing order of keys, updating managed ones in-place and keeping user keys byte-for-byte
        for k, raw_span in spans:
            if k in all_updates:
                if k not in emitted_keys:
                    out_spans.append(cls._format_yaml_key_span(k, all_updates[k]))
                    emitted_keys.add(k)
            else:
                out_spans.append(raw_span)

        # Append any managed keys not yet emitted in canonical MANAGED_YAML_ORDER
        for k in MANAGED_YAML_ORDER:
            if k in all_updates and k not in emitted_keys:
                out_spans.append(cls._format_yaml_key_span(k, all_updates[k]))
                emitted_keys.add(k)

        for k, v in all_updates.items():
            if k not in emitted_keys:
                out_spans.append(cls._format_yaml_key_span(k, v))
                emitted_keys.add(k)

        return "---\n" + "\n".join(out_spans) + "\n---\n"

    @classmethod
    def split_managed_body(cls, body_after_frontmatter: str) -> Tuple[str, str, str]:
        """
        Extracts (prefix_outside, inner_managed_content, suffix_outside) around
        <!-- mnemosyne:start --> and <!-- mnemosyne:end -->.
        Raises ConcurrencyOrCorruptionError (Exit Code 3) if markers are missing, duplicated, or inverted.
        """
        n_start = body_after_frontmatter.count(_MANAGED_START)
        n_end = body_after_frontmatter.count(_MANAGED_END)
        if n_start != 1 or n_end != 1:
            raise ConcurrencyOrCorruptionError(
                f"Corrupted managed block markers: found {n_start} start marker(s) and {n_end} end marker(s)."
            )
        idx_start = body_after_frontmatter.find(_MANAGED_START)
        idx_end = body_after_frontmatter.find(_MANAGED_END)
        if idx_start >= idx_end:
            raise ConcurrencyOrCorruptionError(
                "Corrupted managed block markers: <!-- mnemosyne:end --> appears before <!-- mnemosyne:start -->."
            )
        prefix = body_after_frontmatter[:idx_start]
        inner = body_after_frontmatter[idx_start + len(_MANAGED_START) : idx_end]
        suffix = body_after_frontmatter[idx_end + len(_MANAGED_END) :]
        return prefix, inner, suffix

    @classmethod
    def render_managed_inner_block(
        cls,
        home: str,
        topic: Dict[str, Any],
        node: Dict[str, Any],
        latest_receipt: Optional[Dict[str, Any]],
        node_misconceptions: Sequence[Dict[str, Any]],
        by_id: Dict[str, Dict[str, Any]],
    ) -> str:
        """
        Builds the 5 epistemological callouts/sections inside <!-- mnemosyne:start/end -->:
          1. [!important] Unconditional Truth
          2. ## Motivated Discovery (with Core Claim, Prerequisites, Topic MoC)
          3. [!quote] Learner's Own Words (Verified Receipt)
          4. ## Visual Model
          5. [!warning] Misconceptions & Traps Overcome
        """
        ut = cls.neutralize_markdown_injections(
            node.get("unconditional_truth") or node.get("claim") or ""
        )
        md_disc = cls.neutralize_markdown_injections(
            node.get("motivated_discovery") or node.get("claim") or ""
        )
        claim = cls.neutralize_markdown_injections(node.get("claim") or "")

        reqs = node.get("edges", {}).get("requires", [])
        if reqs:
            req_links = ", ".join(
                f"[[{VaultGate.sanitize_title(by_id[r].get('title', r) if r in by_id else r)}]]"
                for r in reqs
            )
        else:
            req_links = "None (Root Unconditional Truth)"

        moc_title = f"{VaultGate.sanitize_title(topic.get('title') or topic.get('slug', 'Topic'))} MoC"

        # Learner's Own Words
        sid = (latest_receipt or {}).get("sid") or node.get("last_sid") or "unverified"
        rec_ts = (latest_receipt or {}).get("ts") or (node.get("fsrs") or {}).get("last") or current_date().isoformat()
        prod_raw = (latest_receipt or {}).get("production") or node.get("last_production") or "Verified via pretest / spaced-repetition bridge."
        prod_clean = cls.neutralize_markdown_injections(prod_raw).replace("\n", "\n> ")

        # Visual Model
        if node.get("lesson"):
            return cls.render_lesson(home, topic, node, req_links if reqs else "", moc_title, prod_clean if latest_receipt else "", rec_ts)

        viz_lines: List[str] = ["## Visual Model"]
        mermaid_code = node.get("mermaid_block")
        if isinstance(mermaid_code, str) and mermaid_code.strip():
            viz_lines.append("```mermaid")
            viz_lines.append(cls.neutralize_markdown_injections(mermaid_code.strip()))
            viz_lines.append("```")
        artifact_rel = node.get("artifact")
        if isinstance(artifact_rel, str) and artifact_rel.strip():
            art_name = Path(artifact_rel).name
            viz_lines.append(f"![[{art_name}|500]]")
        if len(viz_lines) == 1:
            viz_hook = (node.get("viz") or {}).get("hook") if isinstance(node.get("viz"), dict) else None
            viz_lines.append(
                cls.neutralize_markdown_injections(
                    viz_hook or f"Structural dependency mapping for {node.get('title', node.get('id'))}."
                )
            )

        # Misconceptions & Traps Overcome
        trap_lines: List[str] = ["> [!warning] Misconceptions & Traps Overcome"]
        contrasts = node.get("edges", {}).get("contrasts_with", [])
        for c_id in contrasts:
            c_title = VaultGate.sanitize_title(by_id[c_id].get("title", c_id) if c_id in by_id else c_id)
            trap_lines.append(f"> - *Contrast:* [[{c_title}]] — Distinguishes core mechanism and boundary conditions.")
        for m_item in node_misconceptions:
            desc = cls.neutralize_markdown_injections(str(m_item.get("description") or m_item.get("misconception") or ""))
            if desc:
                trap_lines.append(f"> - *Resolved Misconception:* {desc}")
        if len(trap_lines) == 1:
            rubric_items = node.get("rubric") or []
            first_crit = cls.neutralize_markdown_injections(rubric_items[0]) if rubric_items else claim
            trap_lines.append(f"> - *Key Criterion Guard:* {first_crit}")

        sections = [
            f"> [!important] Unconditional Truth\n> {ut.replace(chr(10), chr(10) + '> ')}",
            f"## Motivated Discovery\n{md_disc}\n\n**Core Claim:** {claim}\n\n**Prerequisites:** {req_links} | **Topic MoC:** [[{moc_title}]]",
            f"> [!quote] Learner's Own Words (Verified Receipt `{sid}` · {rec_ts})\n> {prod_clean}",
            "\n".join(viz_lines),
            "\n".join(trap_lines),
        ]
        return "\n\n".join(sections)

    @classmethod
    def render_lesson(cls, home: str, topic: Dict[str, Any], node: Dict[str, Any], builds_on: str, map_title: str, words: str, day: str) -> str:
        """The lesson as a note to read again: the idea, its drawing, examples, the reason, an exercise."""
        def clean(text: Any, quoted: bool = False) -> str:
            out = cls.neutralize_markdown_injections(str(text or "").strip())
            return out.replace("\n", "\n> ") if quoted else out
        lesson = node["lesson"]
        parts = [f"> [!abstract] The idea\n> {clean(lesson['idea'], True)}"]
        if lesson.get("drawing"):
            parts.append(f"![[{topic_folder(home, topic)}/drawings/{VaultGate.sanitize_title(node.get('title') or node['id'])}.svg]]")
        elif node.get("mermaid_block"):
            parts.append(f"```mermaid\n{clean(node['mermaid_block'])}\n```")
        if lesson.get("examples"):
            cell = lambda text: clean(text).replace("|", "\\|").replace("\n", " ")
            rows = [f"| {cell(e['show'])} | {cell(e['say'])} |" for e in lesson["examples"]]
            parts.append("## Examples\n\n" + "\n".join(["| | |", "| :--- | :--- |", *rows]))
        if lesson.get("why"):
            parts.append(f"## Why it is like this\n\n{clean(lesson['why'])}")
        exercise = lesson.get("exercise")
        if exercise:
            parts.append(f"## Try it\n\n{clean(exercise['ask'])}\n\n> [!success]- Answer\n> {clean(exercise['answer'], True)}")
        if words:
            parts.append(f"> [!quote] In my own words ({day})\n> {words}")
        parts.append((f"**Builds on:** {builds_on}\n" if builds_on else "") + f"**Map:** [[{map_title}]]")
        return "\n\n".join(parts)

    @classmethod
    def is_node_graduated(
        cls,
        node: Dict[str, Any],
    ) -> bool:
        """Remembered again on a later day than the first right answer. A permanent note stays permanent."""
        obs_prev = node.get("obsidian") or {}
        return bool((node.get("recall") or {}).get("later") or obs_prev.get("status") == "permanent")

    @classmethod
    def compile_note(
        cls,
        store: StateStore,
        topic: Dict[str, Any],
        node: Dict[str, Any],
        latest_receipt: Optional[Dict[str, Any]],
        node_misconceptions: Sequence[Dict[str, Any]],
        by_id: Dict[str, Dict[str, Any]],
    ) -> NoteEnvelope:
        """
        Compiles one node into `<topic folder>/<title>.md`. Its status is "fleeting" until the idea was
        remembered on a later day than the first right answer, then "permanent" (see `is_node_graduated`).
        When the title or the folder changed, the user's own text and properties move to the new note.
        """
        slug = topic["slug"]
        nid = node["id"]
        home = store.home()
        rel_note_path = topic_note(home, topic, node)
        abs_note_path = store.gate.validate_path(store.gate.vault_root / rel_note_path, mode="w", require_in_vault=True)

        obs_prev = node.get("obsidian") or {}
        is_graduated = cls.is_node_graduated(node)
        note_status = "permanent" if is_graduated else "fleeting"

        inner_managed = cls.render_managed_inner_block(
            home, topic, node, latest_receipt, node_misconceptions, by_id
        )
        new_body_hash = cls.compute_body_hash(inner_managed)

        fsrs = FSRSState.from_dict(node.get("fsrs"))
        last_sid = node.get("last_sid") or (latest_receipt or {}).get("sid") or f"init-{slug}-{nid}"
        sr_fm = FSRSEngine.to_sr_frontmatter(fsrs, last_sid)

        anki_note_id_val = obs_prev.get("anki_note_id")
        anki_card_id_val = obs_prev.get("anki_card_id")
        last_anki_revlog_val = obs_prev.get("last_anki_revlog_id")

        managed_yaml_updates: Dict[str, Any] = {
            "title": node.get("title") or nid,
            "status": note_status,
            "mnemosyne_schema": SCHEMA_VERSION,
            "mnemosyne_topic": slug,
            "mnemosyne_node": nid,
            "mnemosyne_kind": node.get("kind", "concept"),
            "mnemosyne_sid": last_sid,
            "mnemosyne_body_hash": new_body_hash,
            "fsrs_state": node.get("state", "review" if is_graduated else "learning"),
            "fsrs_stability": fsrs.s if fsrs.s is not None else 0.0,
            "fsrs_difficulty": fsrs.d if fsrs.d is not None else 5.0,
            "fsrs_due": fsrs.due or current_date().isoformat(),
            "fsrs_last": fsrs.last or current_date().isoformat(),
            "fsrs_reps": fsrs.reps,
            "fsrs_lapses": fsrs.lapses,
            "sr-due": sr_fm.sr_due,
            "sr-interval": sr_fm.sr_interval,
            "sr-ease": sr_fm.sr_ease,
        }
        if anki_note_id_val is not None:
            managed_yaml_updates["anki_note_id"] = int(anki_note_id_val)
        if anki_card_id_val is not None:
            managed_yaml_updates["anki_card_id"] = int(anki_card_id_val)

        req_tags = [
            "review" if is_graduated else "fleeting",
            f"sr/{node.get('kind', 'concept')}",
            f"mnemosyne/{slug}",
        ]
        req_aliases = [str(node.get("title") or nid), nid]

        conflict_snapshot: Optional[str] = None
        existing_spans: Optional[List[Tuple[str, str]]] = None
        existing_parsed: Optional[Dict[str, Any]] = None

        abs_earlier = [
            store.gate.validate_path(store.gate.vault_root / rel, mode="w", require_in_vault=True)
            for rel in (obs_prev.get("note_path"), obs_prev.get("fleeting_path"))
            if isinstance(rel, str) and rel and rel != rel_note_path
        ]
        abs_moved = next((path for path in abs_earlier if path.exists()), None)

        source = abs_note_path if abs_note_path.exists() else abs_moved
        if source is not None:
            existing_raw = source.read_text(encoding="utf-8")
            # Raises ConcurrencyOrCorruptionError (Exit Code 3) if YAML or markers are corrupted
            existing_spans, existing_parsed, rest_body = cls.parse_frontmatter_spans(existing_raw)
            prefix, existing_inner, suffix = cls.split_managed_body(rest_body)

            disk_inner_hash = cls.compute_body_hash(existing_inner)
            recorded_hash = obs_prev.get("body_hash") or existing_parsed.get("mnemosyne_body_hash")
            if recorded_hash and disk_inner_hash != recorded_hash:
                conflict_snapshot = store.snapshot_conflict(slug, nid, existing_raw)
            if source is abs_moved:
                old_title, new_title = existing_parsed.get("title"), node.get("title") or nid
                prefix = prefix.replace(f"# {old_title}\n", f"# {new_title}\n", 1)
            if is_graduated and isinstance(existing_parsed.get("tags"), list):
                existing_parsed["tags"] = [t for t in existing_parsed["tags"] if str(t).lstrip("#").strip() != "fleeting"]
        else:
            prefix = f"\n# {node.get('title') or nid}\n\n"
            suffix = (
                "\n\n## My notes\n"
                "(This part is yours. Mnemosyne never changes it.)\n"
            )

        frontmatter_str = cls.patch_frontmatter(
            existing_spans,
            existing_parsed,
            managed_yaml_updates,
            req_tags,
            req_aliases,
        )
        full_markdown = (
            f"{frontmatter_str}"
            f"{prefix}"
            f"{_MANAGED_START}\n"
            f"{inner_managed}\n"
            f"{_MANAGED_END}"
            f"{suffix}"
        )

        # Pre-commit OCC stat check if file existed before
        if abs_note_path.exists() and conflict_snapshot is None:
            st_now = abs_note_path.stat()
            prev_mtime = obs_prev.get("st_mtime_ns")
            prev_size = obs_prev.get("st_size")
            if (
                prev_mtime is not None
                and prev_size is not None
                and (st_now.st_mtime_ns != prev_mtime or st_now.st_size != prev_size)
            ):
                # Re-read and check if managed block or outer prose changed concurrently
                latest_raw = abs_note_path.read_text(encoding="utf-8")
                sp2, pr2, rb2 = cls.parse_frontmatter_spans(latest_raw)
                pfx2, in2, sfx2 = cls.split_managed_body(rb2)
                if cls.compute_body_hash(in2) != (obs_prev.get("body_hash") or pr2.get("mnemosyne_body_hash")):
                    conflict_snapshot = store.snapshot_conflict(slug, nid, latest_raw)
                frontmatter_str = cls.patch_frontmatter(
                    sp2, pr2, managed_yaml_updates, req_tags, req_aliases
                )
                full_markdown = (
                    f"{frontmatter_str}{pfx2}{_MANAGED_START}\n{inner_managed}\n{_MANAGED_END}{sfx2}"
                )

        store.atomic_write_text(abs_note_path, full_markdown, require_in_vault=True)
        st_after = abs_note_path.stat()

        drawing = (node.get("lesson") or {}).get("drawing")
        if drawing:
            # With its own background, because a drawing has light lines and the vault may be light too
            backed = re.sub(r"(<svg\b[^>]*>)", r"\1<rect width='100%' height='100%' rx='6' fill='#101722'/>", drawing, count=1)
            store.atomic_write_text(abs_note_path.parent / "drawings" / f"{abs_note_path.stem}.svg", backed, require_in_vault=True)
        if abs_moved is not None:
            for left in (abs_moved, abs_moved.parent / "drawings" / f"{abs_moved.stem}.svg"):
                left.unlink(missing_ok=True)
            drop_empty(abs_moved.parent / "drawings", store.gate.vault_root)

        envelope = NoteEnvelope(
            note_path=rel_note_path,
            body_hash=new_body_hash,
            st_mtime_ns=st_after.st_mtime_ns,
            st_size=st_after.st_size,
            status=note_status,
            anki_note_id=int(anki_note_id_val) if anki_note_id_val is not None else None,
            anki_card_id=int(anki_card_id_val) if anki_card_id_val is not None else None,
            last_anki_revlog_id=int(last_anki_revlog_val) if last_anki_revlog_val is not None else None,
            conflict_snapshot=conflict_snapshot,
        )
        node["obsidian"] = envelope.to_dict()
        return envelope

    @classmethod
    def compile_moc(
        cls,
        store: StateStore,
        topic: Dict[str, Any],
    ) -> Path:
        """
        FR-08: Generates and updates <topic folder>/<Sanitized Topic> MoC.md
        with Mermaid DAG (`flowchart TD`), mastery badges (✅, 🔄, 🔒), stability S,
        due date, and Obsidian wikilinks. Preserves user prose outside markers.
        """
        slug = topic["slug"]
        topic_title = topic.get("title") or slug
        sanitized_topic = VaultGate.sanitize_title(topic_title)
        rel_moc = f"{topic_folder(store.home(), topic)}/{sanitized_topic} MoC.md"
        abs_moc = store.gate.validate_path(
            store.gate.vault_root / rel_moc,
            mode="w",
            require_in_vault=True,
        )

        nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
        today_str = current_date().isoformat()

        mastered_count = 0
        learning_count = 0
        locked_count = 0

        mermaid_lines: List[str] = ["```mermaid", "flowchart TD"]
        table_lines: List[str] = [
            "| Idea | Status | Next review |",
            "| :--- | :--- | :--- |",
        ]

        id_to_mermaid: Dict[str, str] = {}
        for idx, nd in enumerate(nodes, start=1):
            nid = nd["id"]
            m_id = f"N{idx}"
            id_to_mermaid[nid] = m_id
            state = nd.get("state", "new")
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            is_due = bool(fsrs.due and fsrs.due <= today_str)
            obs_meta = nd.get("obsidian") or {}
            obs_status = obs_meta.get("status")

            if state == "review" and not is_due and (fsrs.reps > 0) and obs_status != "fleeting":
                badge = "✅"
                status_label = "✅ Remembered"
                mastered_count += 1
            elif obs_status == "fleeting" or state in ("learning", "relearning", "review") or (fsrs.reps > 0):
                badge = "🔄"
                status_label = "🔄 Review due" if is_due else "🔄 Learning"
                learning_count += 1
            else:
                badge = "🔒"
                status_label = "🔒 Not learned yet"
                locked_count += 1

            safe_label = (nd.get("title") or nid).replace('"', "'")
            mermaid_lines.append(f'  {m_id}["{badge} {safe_label}"]')

            # A link to a note that does not exist would make an empty one when clicked
            table_lines.append(f"| {cls.note_link(nd, table=True)} | {status_label} | {fsrs.due or '—'} |")

        for nd in nodes:
            nid = nd["id"]
            for req in nd.get("edges", {}).get("requires", []):
                if req in id_to_mermaid and nid in id_to_mermaid:
                    mermaid_lines.append(f"  {id_to_mermaid[req]} --> {id_to_mermaid[nid]}")
        mermaid_lines.append("```")

        total_n = len(nodes)
        inner_moc = "\n\n".join([
            f"**Goal:** {cls.neutralize_markdown_injections(topic.get('goal') or '')}\n"
            f"**Progress:** ✅ {mastered_count} remembered · 🔄 {learning_count} learning or due · 🔒 {locked_count} not learned yet ({total_n} ideas)\n"
            f"**Canvas:** [[{sanitized_topic}.canvas|Open the map as a canvas]]",
            "## How the ideas build on each other\n\n" + "\n".join(mermaid_lines),
            "## Ideas\n\n" + "\n".join(table_lines),
        ])

        moc_hash = cls.compute_body_hash(inner_moc)
        managed_updates = {
            "title": f"{topic_title} MoC",
            "mnemosyne_schema": SCHEMA_VERSION,
            "mnemosyne_topic": slug,
            "mnemosyne_body_hash": moc_hash,
        }
        req_tags = ["moc", f"mnemosyne/{slug}"]
        req_aliases = [f"{topic_title} MoC", f"{slug}-moc"]

        existing_spans = None
        existing_parsed = None
        if abs_moc.exists():
            raw_moc = abs_moc.read_text(encoding="utf-8")
            existing_spans, existing_parsed, rest_moc = cls.parse_frontmatter_spans(raw_moc)
            prefix, _, suffix = cls.split_managed_body(rest_moc)
        else:
            prefix = f"\n# {topic_title}\n\n"
            suffix = "\n\n## My notes\n"

        fm_str = cls.patch_frontmatter(
            existing_spans, existing_parsed, managed_updates, req_tags, req_aliases
        )
        full_moc = f"{fm_str}{prefix}{_MANAGED_START}\n{inner_moc}\n{_MANAGED_END}{suffix}"
        return store.atomic_write_text(abs_moc, full_moc, require_in_vault=True)

    @staticmethod
    def note_link(node: Dict[str, Any], table: bool = False) -> str:
        title = str(node.get("title") or node["id"])
        if not (node.get("obsidian") or {}).get("note_path"):
            return title
        clean = VaultGate.sanitize_title(title)
        return f"[[{clean}]]" if clean == title else f"[[{clean}{chr(92) if table else ''}|{title}]]"

    @classmethod
    def canvas_text(cls, node: Dict[str, Any], badge: str) -> str:
        """An idea that was not learned yet shows only its name: its lesson starts with a guess."""
        lines = [f"### {cls.note_link(node)}", badge]
        if FSRSState.from_dict(node.get("fsrs")).reps > 0 or DAGEngine.is_node_credited(node):
            idea = (node.get("lesson") or {}).get("idea") or node.get("unconditional_truth") or node.get("claim") or ""
            lines += ["", cls.neutralize_markdown_injections(idea)]
        return "\n".join(lines)

    @classmethod
    def compile_topic_canvas(
        cls,
        store: StateStore,
        topic: Dict[str, Any],
        canvas_path_override: Optional[Path] = None,
        dest_folder: Optional[str] = None,
    ) -> Path:
        """
        RFC-002: Generates an Obsidian-native .canvas file for a curriculum topic DAG.
        Enables visual graph traversal with status badges and prerequisite edges directly in Obsidian.
        Default destination: `<topic folder>/<Sanitized Topic>.canvas`.
        """
        slug = topic["slug"]
        topic_title = topic.get("title") or slug
        sanitized_topic = VaultGate.sanitize_title(topic_title)
        rel_canvas = f"{dest_folder or topic_folder(store.home(), topic)}/{sanitized_topic}.canvas"
        abs_canvas = canvas_path_override or store.gate.validate_path(
            store.gate.vault_root / rel_canvas,
            mode="w",
            require_in_vault=True,
        )

        nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
        today_str = current_date().isoformat()

        node_map = {nd["id"]: nd for nd in nodes}
        depths: Dict[str, int] = {}

        def get_depth(nid: str, visited: Set[str]) -> int:
            if nid in depths:
                return depths[nid]
            if nid in visited or nid not in node_map:
                return 0
            visited.add(nid)
            reqs = node_map[nid].get("edges", {}).get("requires", [])
            valid_reqs = [r for r in reqs if r in node_map]
            if not valid_reqs:
                d = 0
            else:
                d = 1 + max(get_depth(r, visited.copy()) for r in valid_reqs)
            depths[nid] = d
            return d

        for nd in nodes:
            get_depth(nd["id"], set())

        levels: Dict[int, List[str]] = {}
        for nd in nodes:
            d = depths.get(nd["id"], 0)
            levels.setdefault(d, []).append(nd["id"])

        card_w = 400
        card_h = 280
        gap_x = 80
        gap_y = 120

        max_level_count = max(len(nids) for nids in levels.values()) if levels else 1
        total_canvas_w = max_level_count * card_w + (max_level_count - 1) * gap_x

        positions: Dict[str, Tuple[int, int]] = {}
        for d in sorted(levels.keys()):
            nids = levels[d]
            count = len(nids)
            level_w = count * card_w + (count - 1) * gap_x
            start_x = (total_canvas_w - level_w) // 2
            y = d * (card_h + gap_y)
            for i, nid in enumerate(nids):
                positions[nid] = (start_x + i * (card_w + gap_x), y)

        canvas_nodes: List[Dict[str, Any]] = []
        canvas_edges: List[Dict[str, Any]] = []

        for nd in nodes:
            nid = nd["id"]
            pos = positions.get(nid, (0, 0))
            state = nd.get("state", "new")
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            is_due = bool(fsrs.due and fsrs.due <= today_str)
            obs_meta = nd.get("obsidian") or {}
            obs_status = obs_meta.get("status")

            if state == "review" and not is_due and (fsrs.reps > 0) and obs_status != "fleeting":
                badge = "✅ Remembered"
                color = "4"
            elif obs_status == "fleeting" or state in ("learning", "relearning", "review") or (fsrs.reps > 0):
                badge = "🔄 Review due" if is_due else "🔄 Learning"
                color = "2" if not is_due else "3"
            else:
                badge = "🔒 Not learned yet"
                color = "5" if not nd.get("edges", {}).get("requires") else "1"

            canvas_nodes.append({
                "id": f"node_{slug}_{nid}",
                "type": "text",
                "text": cls.canvas_text(nd, badge),
                "x": pos[0],
                "y": pos[1],
                "width": card_w,
                "height": card_h,
                "color": color,
            })

        edge_idx = 1
        for nd in nodes:
            nid = nd["id"]
            for req in nd.get("edges", {}).get("requires", []):
                if req in node_map:
                    canvas_edges.append({
                        "id": f"edge_{slug}_{edge_idx}",
                        "fromNode": f"node_{slug}_{req}",
                        "fromSide": "bottom",
                        "toNode": f"node_{slug}_{nid}",
                        "toSide": "top",
                        "label": "requires",
                    })
                    edge_idx += 1
            for contrast in nd.get("edges", {}).get("contrasts_with", []):
                if contrast in node_map and nid < contrast:
                    canvas_edges.append({
                        "id": f"edge_{slug}_contrast_{edge_idx}",
                        "fromNode": f"node_{slug}_{nid}",
                        "fromSide": "right",
                        "toNode": f"node_{slug}_{contrast}",
                        "toSide": "left",
                        "label": "contrasts_with",
                    })
                    edge_idx += 1

        if canvas_nodes:
            min_x = min(n["x"] for n in canvas_nodes)
            max_x = max(n["x"] + n["width"] for n in canvas_nodes)
            min_y = min(n["y"] for n in canvas_nodes)
            max_y = max(n["y"] + n["height"] for n in canvas_nodes)
            margin = 60
            domain_label = topic.get("domain") or "General"
            canvas_nodes.insert(0, {
                "id": f"group_{slug}",
                "type": "group",
                "label": f"{topic_title} ({domain_label})",
                "x": min_x - margin,
                "y": min_y - margin,
                "width": (max_x - min_x) + 2 * margin,
                "height": (max_y - min_y) + 2 * margin,
                "color": "6",
            })

        canvas_data = {
            "nodes": canvas_nodes,
            "edges": canvas_edges,
        }
        json_text = json.dumps(canvas_data, indent=2, ensure_ascii=False) + "\n"
        return store.atomic_write_text(abs_canvas, json_text, require_in_vault=True)

    @classmethod
    def compile_world_model_canvas(
        cls,
        store: StateStore,
        canvas_path_override: Optional[Path] = None,
        dest_folder: Optional[str] = None,
    ) -> Path:
        """
        RFC-002: Generates a unified Obsidian-native World Model .canvas combining
        all curriculum topics into a multi-cluster knowledge constellation, at the top of the Mnemosyne folder.
        """
        rel_canvas = f"{dest_folder or store.home()}/Mnemosyne World Model.canvas"
        abs_canvas = canvas_path_override or store.gate.validate_path(
            store.gate.vault_root / rel_canvas,
            mode="w",
            require_in_vault=True,
        )

        topic_slugs = store.list_topic_slugs()
        topics: List[Dict[str, Any]] = []
        for s in topic_slugs:
            try:
                topics.append(store.load_topic(s))
            except Exception:
                continue

        all_nodes: List[Dict[str, Any]] = []
        all_edges: List[Dict[str, Any]] = []

        cluster_offset_x = 0
        cluster_offset_y = 0
        grid_cols = 2
        col_idx = 0
        row_max_h = 0
        colors = ["4", "5", "6", "2", "3", "1"]

        for t_idx, topic in enumerate(topics):
            slug = topic["slug"]
            topic_title = topic.get("title") or slug
            nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
            if not nodes:
                continue

            node_map = {nd["id"]: nd for nd in nodes}
            depths: Dict[str, int] = {}

            def get_depth(nid: str, visited: Set[str]) -> int:
                if nid in depths:
                    return depths[nid]
                if nid in visited or nid not in node_map:
                    return 0
                visited.add(nid)
                reqs = node_map[nid].get("edges", {}).get("requires", [])
                valid_reqs = [r for r in reqs if r in node_map]
                if not valid_reqs:
                    d = 0
                else:
                    d = 1 + max(get_depth(r, visited.copy()) for r in valid_reqs)
                depths[nid] = d
                return d

            for nd in nodes:
                get_depth(nd["id"], set())

            levels: Dict[int, List[str]] = {}
            for nd in nodes:
                d = depths.get(nd["id"], 0)
                levels.setdefault(d, []).append(nd["id"])

            card_w = 380
            card_h = 240
            gap_x = 60
            gap_y = 100

            max_level_count = max(len(nids) for nids in levels.values()) if levels else 1
            cluster_w = max_level_count * card_w + (max_level_count - 1) * gap_x
            max_d = max(levels.keys()) if levels else 0
            cluster_h = (max_d + 1) * card_h + max_d * gap_y

            topic_nodes: List[Dict[str, Any]] = []
            for d in sorted(levels.keys()):
                nids = levels[d]
                count = len(nids)
                level_w = count * card_w + (count - 1) * gap_x
                start_x = cluster_offset_x + (cluster_w - level_w) // 2
                y = cluster_offset_y + d * (card_h + gap_y)
                for i, nid in enumerate(nids):
                    nd = node_map[nid]
                    state = nd.get("state", "new")
                    fsrs = FSRSState.from_dict(nd.get("fsrs"))
                    if state == "review" and (fsrs.reps > 0) and (nd.get("obsidian") or {}).get("status") != "fleeting":
                        badge = "✅ Remembered"
                        color = "4"
                    elif state in ("learning", "relearning", "review") or (fsrs.reps > 0):
                        badge = "🔄 Learning"
                        color = "2"
                    else:
                        badge = "🔒 Not learned yet"
                        color = "5" if not nd.get("edges", {}).get("requires") else "1"

                    topic_nodes.append({
                        "id": f"wm_{slug}_{nid}",
                        "type": "text",
                        "text": cls.canvas_text(nd, badge),
                        "x": start_x + i * (card_w + gap_x),
                        "y": y,
                        "width": card_w,
                        "height": card_h,
                        "color": color,
                    })

            for nd in nodes:
                nid = nd["id"]
                for req in nd.get("edges", {}).get("requires", []):
                    if req in node_map:
                        all_edges.append({
                            "id": f"wm_edge_{slug}_{req}_{nid}",
                            "fromNode": f"wm_{slug}_{req}",
                            "fromSide": "bottom",
                            "toNode": f"wm_{slug}_{nid}",
                            "toSide": "top",
                            "label": "requires",
                        })

            margin = 50
            group_color = colors[t_idx % len(colors)]
            all_nodes.append({
                "id": f"wm_group_{slug}",
                "type": "group",
                "label": f"{topic_title} — {topic.get('domain', 'General')}",
                "x": cluster_offset_x - margin,
                "y": cluster_offset_y - margin,
                "width": cluster_w + 2 * margin,
                "height": cluster_h + 2 * margin,
                "color": group_color,
            })
            all_nodes.extend(topic_nodes)

            col_idx += 1
            row_max_h = max(row_max_h, cluster_h + 2 * margin)
            if col_idx >= grid_cols:
                col_idx = 0
                cluster_offset_x = 0
                cluster_offset_y += row_max_h + 200
                row_max_h = 0
            else:
                cluster_offset_x += cluster_w + 2 * margin + 200

        canvas_data = {
            "nodes": all_nodes,
            "edges": all_edges,
        }
        json_text = json.dumps(canvas_data, indent=2, ensure_ascii=False) + "\n"
        return store.atomic_write_text(abs_canvas, json_text, require_in_vault=True)


# ==============================================================================
# SECTION 7B — ANKIBRIDGE (DIRECT BI-DIRECTIONAL ANKICONNECT FSRS-4.5 SYNC)
# ==============================================================================

class AnkiBridge:
    """
    HLD-05 & SEC-ANKI-01: Direct bi-directional AnkiConnect JSON-RPC v6 bridge.
    - Strictly enforces loopback-only HTTP requests (`http://127.0.0.1:8765`, `localhost`, `[::1]`)
      via `VaultGate.validate_loopback_url`. Any external host or non-http scheme raises Exit Code 2.
    - Gracefully falls back when Anki desktop is offline (`status: "skipped_offline"`, Exit Code 0)
      unless `--strict` is specified (`ValidationError`, Exit Code 1).
    - Reverse-pulls mobile/desktop Anki card reviews FIRST via `getReviewsOfCards`, updates FSRS-4.5
      and Obsidian `sr-due` / `sr-interval` / `sr-ease`, and appends `source: "anki"` receipts.
    - Forward-pushes ONLY graduated Permanent notes (`status: "permanent"`) SECOND, uploading `.svg`/`.png`
      visual artifacts via `storeMediaFile` and embedding deep `obsidian://open` URIs.
    """

    MODEL_NAME: str = "Mnemosyne Zettelkasten"
    MODEL_FIELDS: Tuple[str, ...] = (
        "NodeID",
        "Front",
        "Back",
        "Topic",
        "ObsidianURI",
        "MnemosyneSID",
    )
    MODEL_CSS: str = (
        ".card { font-family: system-ui, -apple-system, sans-serif; font-size: 18px; "
        "line-height: 1.5; text-align: left; color: #f8fafc; background-color: #0f172a; padding: 1.25rem; }\n"
        ".mn-meta { font-size: 12px; color: #94a3b8; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 0.75rem; }\n"
        ".mn-claim { background: #1e293b; border-left: 4px solid #38bdf8; padding: 0.75rem 1rem; margin: 0.75rem 0; border-radius: 4px; }\n"
        ".mn-truth { color: #cbd5e1; margin-bottom: 0.75rem; }\n"
        ".mn-media { margin: 1rem 0; text-align: center; }\n"
        ".mn-media img { max-width: 100%; height: auto; border-radius: 6px; }\n"
        ".mn-link { margin-top: 1rem; font-size: 13px; }\n"
        ".mn-link a { color: #38bdf8; text-decoration: none; }"
    )
    CARD_FRONT_TMPL: str = (
        '<div class="mn-meta">{{Topic}} · {{NodeID}}</div>'
        '<div class="mn-front">{{Front}}</div>'
    )
    CARD_BACK_TMPL: str = (
        "{{FrontSide}}"
        '<hr id="answer">'
        '<div class="mn-back">{{Back}}</div>'
        '<div class="mn-link"><a href="{{ObsidianURI}}">Open Permanent Note in Obsidian</a></div>'
    )

    def __init__(
        self,
        anki_url: Optional[str] = None,
        rpc_transport: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
    ) -> None:
        raw_url = anki_url or os.environ.get("MNEMOSYNE_ANKI_URL") or "http://127.0.0.1:8765"
        self.anki_url = VaultGate.validate_loopback_url(raw_url)
        self.rpc_transport = rpc_transport

    def rpc(self, action: str, **params: Any) -> Any:
        validated_url = VaultGate.validate_loopback_url(self.anki_url)
        payload: Dict[str, Any] = {"action": action, "version": 6}
        if params:
            payload["params"] = params

        if self.rpc_transport is not None:
            resp = self.rpc_transport(validated_url, payload)
        else:
            body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                validated_url,
                data=body_bytes,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=1.5) as http_resp:
                raw_resp = http_resp.read().decode("utf-8")
            try:
                resp = json.loads(raw_resp)
            except json.JSONDecodeError as exc:
                raise ValidationError(f"Malformed JSON from AnkiConnect on {action!r}: {exc}") from exc

        if not isinstance(resp, dict):
            raise ValidationError(f"Invalid AnkiConnect response envelope on {action!r}: expected dict.")
        if resp.get("error") is not None:
            raise ValidationError(f"AnkiConnect error on {action!r}: {resp['error']}")
        return resp.get("result")

    @staticmethod
    def _format_html_math(text: str) -> str:
        """
        Escapes HTML while converting display math $$...$$ to \\[...\\] and inline $...$ to \\(...\\)
        for Anki MathJax compatibility.
        """
        escaped = html.escape(str(text or "").strip(), quote=True)
        escaped = re.sub(r"\$\$(.+?)\$\$", r"\\[\1\\]", escaped, flags=re.DOTALL)
        escaped = re.sub(r"(?<!\$)\$([^$\n]+?)\$(?!\$)", r"\\(\1\\)", escaped)
        return escaped.replace("\n", "<br>")

    @classmethod
    def render_card_front(cls, node: Dict[str, Any], topic: Dict[str, Any]) -> str:
        title = html.escape(str(node.get("title") or node.get("id") or ""), quote=True)
        probe = cls._format_html_math(str(node.get("probe") or ""))
        return f"<h3>{title}</h3><p>{probe}</p>"

    @classmethod
    def render_card_back(
        cls,
        node: Dict[str, Any],
        latest_receipt: Optional[Dict[str, Any]] = None,
        media_filename: Optional[str] = None,
    ) -> str:
        truth = cls._format_html_math(str(node.get("unconditional_truth") or ""))
        claim = cls._format_html_math(str(node.get("claim") or ""))
        parts = [
            f'<div class="mn-truth"><strong>Unconditional Truth:</strong><br>{truth}</div>',
            f'<div class="mn-claim"><strong>Core Claim:</strong><br>{claim}</div>',
        ]
        if media_filename:
            safe_media = html.escape(media_filename, quote=True)
            parts.append(f'<div class="mn-media"><img src="{safe_media}" alt="Visual Anchor"></div>')
        prod_raw = str((latest_receipt or {}).get("production") or node.get("last_production") or "").strip()
        if prod_raw:
            parts.append(
                f'<div class="mn-prod"><em>Verified Production:</em> {cls._format_html_math(prod_raw)}</div>'
            )
        return "\n".join(parts)

    @staticmethod
    def deck_name_for_topic(topic: Dict[str, Any]) -> str:
        topic_title = VaultGate.sanitize_title(str(topic.get("title") or topic.get("slug") or "General"))
        domain_raw = str(topic.get("domain") or "").strip()
        if domain_raw:
            domain_clean = VaultGate.sanitize_title(domain_raw)
            return f"Mnemosyne::{domain_clean}::{topic_title}"
        return f"Mnemosyne::{topic_title}"

    def _ensure_model(self, dry_run: bool = False) -> None:
        if dry_run:
            return
        existing_models = self.rpc("modelNames") or []
        if self.MODEL_NAME not in existing_models:
            self.rpc(
                "createModel",
                modelName=self.MODEL_NAME,
                inOrderFields=list(self.MODEL_FIELDS),
                css=self.MODEL_CSS,
                isCloze=False,
                cardTemplates=[
                    {
                        "Name": "Mnemosyne Production Card",
                        "Front": self.CARD_FRONT_TMPL,
                        "Back": self.CARD_BACK_TMPL,
                    }
                ],
            )

    def sync(
        self,
        store: StateStore,
        topic_filter: Optional[str] = None,
        strict: bool = False,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        with store.lock():
            store.ensure_initialized()
            try:
                version = self.rpc("version")
            except (urllib.error.URLError, ConnectionError, OSError, TimeoutError) as exc:
                if strict:
                    raise ValidationError(
                        f"AnkiConnect is unreachable at {self.anki_url!r} (--strict mode enabled): {exc}",
                        details={"anki_url": self.anki_url, "strict": True},
                    ) from exc
                return {
                    "ok": True,
                    "anki_online": False,
                    "status": "skipped_offline",
                    "anki_url": self.anki_url,
                    "pushed_count": 0,
                    "pulled_count": 0,
                    "pushed": [],
                    "pulled": [],
                }

            self._ensure_model(dry_run=dry_run)

            model = store.load_learner_model(persist=False)
            weights = FSRSEngine.normalize_weights((model.get("memory") or {}).get("fsrs_params"))
            ret_req = as_finite_float((model.get("memory") or {}).get("desired_retention"), RETENTION_DEFAULT) or RETENTION_DEFAULT
            im = as_finite_float((model.get("memory") or {}).get("interval_multiplier"), 1.0) or 1.0
            relearn_on = (model.get("settings") or {}).get("relearning", "on") != "off"

            slugs = [topic_filter] if topic_filter else store.list_topic_slugs()
            all_misc = store.read_json("misconceptions.json") or []
            pulled: List[Dict[str, Any]] = []
            pushed: List[Dict[str, Any]] = []
            skipped_fleeting: List[str] = []

            for slug in slugs:
                topic = store.load_topic(slug)
                topic_dirty = False
                nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
                by_id = {nd["id"]: nd for nd in nodes}
                receipts = store.read_jsonl("receipts", f"{slug}.jsonl")
                settled_sids: Set[str] = {
                    str(r["sid"]) for r in receipts if isinstance(r.get("sid"), str)
                }
                latest_rec_by_node = Progress.latest_answers(receipts)

                # --------------------------------------------------------------
                # PHASE 1: REVERSE PULL FIRST (Anki -> Mnemosyne & Obsidian SR)
                # --------------------------------------------------------------
                nodes_with_cards: List[Tuple[Dict[str, Any], int]] = []
                for nd in nodes:
                    obs = nd.get("obsidian") or {}
                    cid = obs.get("anki_card_id")
                    if cid is not None and int(cid) > 0:
                        nodes_with_cards.append((nd, int(cid)))

                if nodes_with_cards:
                    card_ids = [cid for _, cid in nodes_with_cards]
                    reviews_map = self.rpc("getReviewsOfCards", cards=card_ids) or {}
                    for nd, cid in nodes_with_cards:
                        nid = nd["id"]
                        obs = nd.setdefault("obsidian", {})
                        last_rev_id = int(obs.get("last_anki_revlog_id") or 0)
                        card_revs = (
                            reviews_map.get(str(cid))
                            if str(cid) in reviews_map
                            else reviews_map.get(cid, [])
                        ) or []
                        new_revs = [
                            rv for rv in card_revs
                            if isinstance(rv, dict) and int(rv.get("id") or 0) > last_rev_id
                        ]
                        new_revs.sort(key=lambda rv: int(rv["id"]))

                        if not new_revs:
                            continue

                        for rv in new_revs:
                            rev_id = int(rv["id"])
                            ease_raw = int(rv.get("ease") or 3)
                            g = max(1, min(4, ease_raw))
                            rev_dt_utc = datetime.fromtimestamp(rev_id / 1000.0, tz=timezone.utc)
                            rev_date = rev_dt_utc.date()
                            fsrs_cur = FSRSState.from_dict(nd.get("fsrs"))
                            last_dt = parse_iso_date(fsrs_cur.last)
                            today_dt = current_date()
                            if last_dt is not None and rev_date < last_dt:
                                rev_date = last_dt
                            if rev_date > today_dt:
                                rev_date = today_dt

                            sid = f"anki-{slug}-{nid}-{rev_id}"
                            if sid not in settled_sids:
                                trans, eff_g = Progress.settle(
                                    nd,
                                    g,
                                    rev_date,
                                    w=weights,
                                    desired_retention=ret_req,
                                    interval_multiplier=im,
                                    relearning_enabled=relearn_on,
                                )
                                sha_hex = hashlib.sha256(sid.encode("utf-8")).hexdigest()
                                rec = ReceiptRecord(
                                    id=f"rc-anki-{rev_id}-{sha_hex[:6]}",
                                    sid=sid,
                                    stash_sha256=sha_hex,
                                    ts=rev_date.isoformat(),
                                    captured_at=rev_dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    settled_at=current_iso_timestamp(),
                                    source="anki",
                                    topic=slug,
                                    node=nid,
                                    kind="review",
                                    node_kind=nd.get("kind", "concept"),
                                    grade=G_TO_GRADE[eff_g],
                                    rating=G_TO_RATING[eff_g],
                                    score=eff_g,
                                    produced=True,
                                    confidence=None,
                                    error_class=None,
                                    criteria_met=(),
                                    probe_gap=(),
                                    misconceptions=(),
                                    production=nd.get("last_production") or "Reviewed in Anki via AnkiConnect.",
                                    rationale=f"Pulled from AnkiConnect revlog id={rev_id} (ease={ease_raw}, ivl={rv.get('ivl')}).",
                                    fsrs_transition=trans,
                                    artifact_present=bool(nd.get("artifact") or nd.get("mermaid_block")),
                                )
                                rec_dict = rec.to_dict()
                                if not dry_run:
                                    store.append_jsonl(rec_dict, "receipts", f"{slug}.jsonl")
                                receipts.append(rec_dict)
                                settled_sids.add(sid)
                                latest_rec_by_node[nid] = rec_dict

                                nd["last_sid"] = sid
                                pulled.append({
                                    "topic": slug,
                                    "node": nid,
                                    "anki_card_id": cid,
                                    "revlog_id": rev_id,
                                    "ease": g,
                                    "rating": G_TO_RATING[eff_g],
                                    "review_date": rev_date.isoformat(),
                                    "new_due": nd["fsrs"]["due"],
                                    "sid": sid,
                                })

                            obs["last_anki_revlog_id"] = rev_id
                            topic_dirty = True

                        if not dry_run:
                            node_misc = [
                                m for m in all_misc
                                if isinstance(m, dict) and m.get("topic") == slug and m.get("node") == nid
                            ]
                            MDCompiler.compile_note(
                                store, topic, nd, latest_rec_by_node.get(nid), node_misc, by_id
                            )

                # --------------------------------------------------------------
                # PHASE 2: FORWARD PUSH SECOND (Graduated Permanent Notes -> Anki)
                # --------------------------------------------------------------
                deck_name = self.deck_name_for_topic(topic)
                deck_provisioned = False

                for nd in nodes:
                    nid = nd["id"]
                    latest_rec = latest_rec_by_node.get(nid)
                    obs = nd.setdefault("obsidian", {})

                    # Strictly enforce Zettelkasten Graduation Gate:
                    # NEVER push fleeting drafts (status == "fleeting") or ungraduated nodes
                    if not MDCompiler.is_node_graduated(nd):
                        skipped_fleeting.append(f"{slug}:{nid}")
                        continue

                    if not deck_provisioned and not dry_run:
                        self.rpc("createDeck", deck=deck_name)
                        deck_provisioned = True

                    node_misc = [
                        m for m in all_misc
                        if isinstance(m, dict) and m.get("topic") == slug and m.get("node") == nid
                    ]
                    if not dry_run and (not obs.get("note_path") or obs.get("status") != "permanent"):
                        env_pre = MDCompiler.compile_note(store, topic, nd, latest_rec, node_misc, by_id)
                        obs = nd["obsidian"]
                        note_rel_path = env_pre.note_path
                    else:
                        note_rel_path = str(obs.get("note_path") or topic_note(store.home(), topic, nd))

                    # Upload .svg / .png visual anchor via storeMediaFile if present
                    media_filename: Optional[str] = None
                    art_rel = nd.get("artifact")
                    if isinstance(art_rel, str) and art_rel.strip():
                        abs_art = store.gate.validate_path(
                            store.gate.vault_root / art_rel.strip(),
                            mode="r",
                            require_in_vault=True,
                        )
                        if abs_art.is_file() and abs_art.suffix.lower() in (".svg", ".png"):
                            media_filename = abs_art.name
                            if not dry_run:
                                b64_data = base64.b64encode(abs_art.read_bytes()).decode("ascii")
                                self.rpc("storeMediaFile", filename=media_filename, data=b64_data)

                    obsidian_uri = obsidian_link(store, note_rel_path) or ""
                    last_sid = str(
                        nd.get("last_sid")
                        or (latest_rec or {}).get("sid")
                        or f"init-{slug}-{nid}"
                    )
                    fields = {
                        "NodeID": f"{slug}:{nid}",
                        "Front": self.render_card_front(nd, topic),
                        "Back": self.render_card_back(nd, latest_rec, media_filename=media_filename),
                        "Topic": slug,
                        "ObsidianURI": obsidian_uri,
                        "MnemosyneSID": last_sid,
                    }

                    anki_note_id = obs.get("anki_note_id")
                    anki_card_id = obs.get("anki_card_id")
                    action_taken = "dry_run"

                    if not dry_run:
                        if anki_note_id is None:
                            found_notes = self.rpc("findNotes", query=f'"NodeID:{slug}:{nid}"') or []
                            if found_notes:
                                anki_note_id = int(found_notes[0])

                        if anki_note_id is not None:
                            self.rpc(
                                "updateNoteFields",
                                note={"id": int(anki_note_id), "fields": fields},
                            )
                            action_taken = "updated"
                            if anki_card_id is None:
                                found_cards = self.rpc("findCards", query=f"nid:{int(anki_note_id)}") or []
                                if found_cards:
                                    anki_card_id = int(found_cards[0])
                        else:
                            added_id = self.rpc(
                                "addNote",
                                note={
                                    "deckName": deck_name,
                                    "modelName": self.MODEL_NAME,
                                    "fields": fields,
                                    "options": {"allowDuplicate": False},
                                    "tags": [
                                        "mnemosyne",
                                        f"mnemosyne::{slug}",
                                        f"kind::{nd.get('kind', 'concept')}",
                                    ],
                                },
                            )
                            if added_id is not None:
                                anki_note_id = int(added_id)
                                found_cards = self.rpc("findCards", query=f"nid:{anki_note_id}") or []
                                if found_cards:
                                    anki_card_id = int(found_cards[0])
                            action_taken = "added"

                        obs["anki_note_id"] = int(anki_note_id) if anki_note_id is not None else None
                        obs["anki_card_id"] = int(anki_card_id) if anki_card_id is not None else None
                        MDCompiler.compile_note(store, topic, nd, latest_rec, node_misc, by_id)
                        topic_dirty = True

                    pushed.append({
                        "topic": slug,
                        "node": nid,
                        "deck": deck_name,
                        "action": action_taken,
                        "anki_note_id": obs.get("anki_note_id"),
                        "anki_card_id": obs.get("anki_card_id"),
                        "media": media_filename,
                        "obsidian_uri": obsidian_uri,
                    })

                if topic_dirty and not dry_run:
                    store.save_topic(topic)

            return {
                "ok": True,
                "anki_online": True,
                "anki_version": version,
                "status": "synced" if not dry_run else "dry_run",
                "anki_url": self.anki_url,
                "pushed_count": len(pushed),
                "pulled_count": len(pulled),
                "skipped_fleeting_count": len(skipped_fleeting),
                "pushed": pushed,
                "pulled": pulled,
            }



# ==============================================================================
# SECTION 8 — CLIGATE & SELF-TEST HARNESS
# ==============================================================================

GOLD_SCORE_MAP: Dict[str, int] = {"lapsed": 0, "partial": 1, "recalled": 2}


def _read_payload_input(
    store: StateStore,
    file_arg: Optional[str] = None,
    json_arg: Optional[str] = None,
) -> Any:
    if file_arg:
        if file_arg == "-":
            raw = sys.stdin.read()
        else:
            p = store.gate.validate_path(file_arg, mode="r", allow_external_io=True)
            if not p.exists():
                raise ValidationError(f"Input file not found: {file_arg!r}")
            raw = p.read_text(encoding="utf-8")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Malformed JSON in {file_arg!r}: {exc}") from exc
    if json_arg is not None:
        raw = sys.stdin.read() if json_arg == "-" else json_arg
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Malformed --json argument: {exc}") from exc
    if not sys.stdin.isatty():
        raw = sys.stdin.read().strip()
        if raw:
            try:
                return json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValidationError(f"Malformed JSON on stdin: {exc}") from exc
    raise ValidationError("Expected JSON input via --file, --json, or stdin.")


def _collect_all_receipts(store: StateStore, topic_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    slugs = [topic_filter] if topic_filter else store.list_topic_slugs()
    # Receipts whose topic is gone count too
    if not topic_filter:
        slugs += [s for s in store.names("receipts", ".jsonl") if _SLUG_RE.match(s) and s not in slugs]
    out: List[Dict[str, Any]] = []
    for s in slugs:
        out.extend(store.read_jsonl("receipts", f"{s}.jsonl"))
    return out


# ------------------------------------------------------------------------------
# Subcommand Handlers
# ------------------------------------------------------------------------------

def cmd_init(store: StateStore, _args: argparse.Namespace) -> Dict[str, Any]:
    model = store.ensure_initialized()
    return {
        "ok": True,
        "vault_root": str(store.gate.vault_root),
        "state_dir": str(store.state_dir),
        "data": describe_places(store)["data"],
        "engine_version": ENGINE_VERSION,
        "schema": model.get("schema", SCHEMA_VERSION),
    }


def cmd_validate_dag(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    file_arg = getattr(args, "file", None) or getattr(args, "positional_file", None)
    json_arg = getattr(args, "json", None)
    topic_arg = getattr(args, "topic", None)

    if not file_arg and json_arg is None and topic_arg:
        raw_topic = store.load_topic(topic_arg)
    else:
        raw_topic = _read_payload_input(store, file_arg=file_arg, json_arg=json_arg)

    strict_mirror = not bool(getattr(args, "allow_stem_overlap", False))
    validated = DAGEngine.validate_and_sort_dag(raw_topic, strict_stem_mirror=strict_mirror)
    slug = validated["slug"]

    # If --replace or --extend or default save (unless --dry-run), persist into topics/<slug>.json
    dry_run = bool(getattr(args, "dry_run", False))
    if not dry_run:
        with store.lock():
            store.ensure_initialized()
            if store.has("topics", f"{slug}.json"):
                existing = store.load_topic(slug)
                old_by_id = {nd["id"]: nd for nd in existing.get("nodes", [])}
                new_ids = {nd["id"] for nd in validated["nodes"]}
                # Preserve existing FSRS state, last_sid, and obsidian metadata for matching node IDs
                for nd in validated["nodes"]:
                    old_nd = old_by_id.get(nd["id"])
                    if old_nd:
                        if DAGEngine.is_node_credited(old_nd):
                            nd["state"] = old_nd.get("state", nd["state"])
                            nd["fsrs"] = old_nd.get("fsrs", nd["fsrs"])
                            nd["last_sid"] = old_nd.get("last_sid")
                            for track in ("recall", "transfer"):
                                if track in old_nd:
                                    nd[track] = old_nd[track]
                            nd["obsidian"] = old_nd.get("obsidian", nd["obsidian"])
                            if "implicit_credit" in old_nd:
                                nd["implicit_credit"] = old_nd["implicit_credit"]
                # Soft-archive removed nodes on --replace or --extend
                if getattr(args, "replace", False) or getattr(args, "extend", False):
                    for old_id, old_nd in old_by_id.items():
                        if old_id not in new_ids:
                            archived_copy = dict(old_nd)
                            archived_copy["archived"] = True
                            archived_copy["order"] = len(validated["nodes"]) + 1
                            validated["nodes"].append(archived_copy)
            store.save_topic(validated)

    return {
        "ok": True,
        "slug": slug,
        "title": validated.get("title"),
        "node_count": len([n for n in validated["nodes"] if not n.get("archived")]),
        "archived_count": len([n for n in validated["nodes"] if n.get("archived")]),
        "topological_order": [n["id"] for n in validated["nodes"] if not n.get("archived")],
        "saved": not dry_run,
    }


def cmd_status(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_filter = getattr(args, "topic", None)
    slugs = [topic_filter] if topic_filter else store.list_topic_slugs()
    today_str = current_date().isoformat()

    topics_summary: List[Dict[str, Any]] = []
    totals = {
        "topics": 0,
        "nodes": 0,
        "new": 0,
        "learning": 0,
        "review": 0,
        "due": 0,
        "unlocked": 0,
        "locked": 0,
    }

    for slug in slugs:
        t = store.load_topic(slug)
        nodes = [nd for nd in t.get("nodes", []) if not nd.get("archived")]
        by_id = {nd["id"]: nd for nd in nodes}
        t_counts = {"new": 0, "learning": 0, "review": 0, "due": 0, "unlocked": 0, "locked": 0}
        for nd in nodes:
            st = nd.get("state", "new")
            t_counts[st] = t_counts.get(st, 0) + 1
            totals[st] = totals.get(st, 0) + 1
            totals["nodes"] += 1
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            if fsrs.due and fsrs.due <= today_str:
                t_counts["due"] += 1
                totals["due"] += 1
            if not DAGEngine.is_node_credited(nd):
                if DAGEngine.are_prerequisites_met(nd, by_id):
                    t_counts["unlocked"] += 1
                    totals["unlocked"] += 1
                else:
                    t_counts["locked"] += 1
                    totals["locked"] += 1
        totals["topics"] += 1
        topics_summary.append({
            "slug": slug,
            "title": t.get("title"),
            "domain": t.get("domain"),
            "node_count": len(nodes),
            "counts": t_counts,
        })

    stash_items = store.read_jsonl("stash.jsonl")
    inbox_dir = store.gate.vault_root / store.home() / "Inbox"
    inbox_count = 0
    if inbox_dir.is_dir():
        inbox_count = sum(1 for f in inbox_dir.iterdir() if f.is_file() and f.suffix.lower() == ".md" and not f.name.startswith("."))
    anki_synced_nodes = 0
    for _slug in slugs:
        try:
            _tp = store.load_topic(_slug)
        except MnemosyneError:
            continue
        anki_synced_nodes += sum(1 for _nd in _tp.get("nodes", []) if (_nd.get("obsidian") or {}).get("anki_card_id"))
    model = store.load_learner_model(persist=False)
    return {
        "ok": True,
        "today": today_str,
        "vault_root": str(store.gate.vault_root),
        "state_dir": str(store.state_dir),
        "totals": totals,
        "stash_pending": len(stash_items),
        "inbox_count": inbox_count,
        "anki_synced_nodes": anki_synced_nodes,
        "memory": model.get("memory"),
        "topics": topics_summary,
    }


def cmd_next(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_slug = getattr(args, "topic", None)
    frontier_of = getattr(args, "frontier_of", None)
    due_only = bool(getattr(args, "due", False))

    if frontier_of:
        if not topic_slug:
            slugs = store.list_topic_slugs()
            if len(slugs) == 1:
                topic_slug = slugs[0]
            else:
                raise ValidationError("--frontier-of requires --topic <slug> when multiple topics exist.")
        with store.lock():
            topic = store.load_topic(topic_slug)
            res = DAGEngine.frontier_probe_state(topic, frontier_of)
            store.save_topic(topic)
            return res

    today_str = current_date().isoformat()
    slugs = [topic_slug] if topic_slug else store.list_topic_slugs()
    due_queue: List[Dict[str, Any]] = []
    encode_queue: List[Dict[str, Any]] = []

    for slug in slugs:
        t = store.load_topic(slug)
        nodes = [nd for nd in t.get("nodes", []) if not nd.get("archived")]
        by_id = {nd["id"]: nd for nd in nodes}
        for nd in nodes:
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            if DAGEngine.is_node_credited(nd) and fsrs.due and fsrs.due <= today_str:
                due_queue.append({
                    "topic": slug,
                    "node": nd["id"],
                    "title": nd.get("title"),
                    "kind": nd.get("kind", "concept"),
                    **Progress.next_question(nd),
                    "due": fsrs.due,
                    "stability": fsrs.s,
                    "reps": fsrs.reps,
                })
            elif not DAGEngine.is_node_credited(nd) and DAGEngine.are_prerequisites_met(nd, by_id):
                encode_queue.append({
                    "topic": slug,
                    "node": nd["id"],
                    "title": nd.get("title"),
                    "kind": nd.get("kind", "concept"),
                    "action": "encode",
                    "order": nd.get("order", 1),
                    "unconditional_truth": nd.get("unconditional_truth"),
                    "motivated_discovery": nd.get("motivated_discovery"),
                    "probe": nd.get("probe"),
                })

    # Sort due_queue interleaved across topics by due date then stability ascending
    due_queue.sort(key=lambda x: (x["due"], x["stability"] or 0.0, x["topic"], x["node"]))
    if getattr(args, "interleave", False) and len(slugs) > 1:
        by_t: Dict[str, List[Dict[str, Any]]] = {}
        for item in due_queue:
            by_t.setdefault(item["topic"], []).append(item)
        interleaved: List[Dict[str, Any]] = []
        while any(by_t.values()):
            for s in sorted(by_t):
                if by_t[s]:
                    interleaved.append(by_t[s].pop(0))
        due_queue = interleaved

    if due_only:
        return {
            "ok": True,
            "today": today_str,
            "due_count": len(due_queue),
            "due": due_queue,
            "next": due_queue[0] if due_queue else None,
        }

    next_item = due_queue[0] if due_queue else (encode_queue[0] if encode_queue else None)
    return {
        "ok": True,
        "today": today_str,
        "next": next_item,
        "due_count": len(due_queue),
        "due": due_queue,
        "unlocked_new_count": len(encode_queue),
        "unlocked_new": encode_queue,
    }


def cmd_probe(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_slug = getattr(args, "topic", None) or getattr(args, "pos_topic", None)
    node_id = getattr(args, "node", None) or getattr(args, "pos_node", None)
    result_str = getattr(args, "result", None) or getattr(args, "pos_result", None)
    target_id = getattr(args, "target", None)

    if not topic_slug or not node_id or not result_str:
        raise ValidationError("probe requires <topic> <node> <pass|fail>.")
    res_norm = str(result_str).strip().lower()
    if res_norm not in ("pass", "fail", "passed", "failed", "true", "false"):
        raise ValidationError(f"Invalid probe result {result_str!r}; must be 'pass' or 'fail'.")
    passed = res_norm in ("pass", "passed", "true")

    with store.lock():
        store.ensure_initialized()
        model = store.load_learner_model(persist=False)
        weights = FSRSEngine.normalize_weights((model.get("memory") or {}).get("fsrs_params"))
        ret_req = as_finite_float((model.get("memory") or {}).get("desired_retention"), RETENTION_DEFAULT) or RETENTION_DEFAULT
        im = as_finite_float((model.get("memory") or {}).get("interval_multiplier"), 1.0) or 1.0

        topic = store.load_topic(topic_slug)
        by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
        status, credited_ids = DAGEngine.record_probe_result(
            topic, node_id, passed=passed, target_id=target_id
        )

        # Mint pretest receipts and initial FSRS schedules for newly credited strand nodes
        today_dt = current_date()
        ts_iso = current_iso_timestamp()
        for idx, c_nid in enumerate(credited_ids):
            nd = by_id[c_nid]
            trans, _ = Progress.settle(
                nd,
                3,  # good / pretest pass
                today_dt,
                kind="pretest",
                w=weights,
                desired_retention=ret_req,
                interval_multiplier=im,
            )
            prod_text = f"Credited via binary-search frontier probe pass on {node_id}."
            sha = StashEngine.compute_stash_sha256(
                nd.get("claim", ""),
                nd.get("probe", ""),
                prod_text,
                nd.get("rubric") or [],
            )
            sid = f"pr-{today_dt.isoformat().replace('-', '')}-{sha[:6]}-{idx}"
            rec = ReceiptRecord(
                id=f"rc-{today_dt.isoformat().replace('-', '')}-{sha[:8]}",
                sid=sid,
                stash_sha256=sha,
                ts=today_dt.isoformat(),
                captured_at=ts_iso,
                settled_at=ts_iso,
                source="frontier-probe",
                topic=topic_slug,
                node=c_nid,
                kind="pretest",
                node_kind=nd.get("kind", "concept"),
                grade="recalled",
                rating="good",
                score=3,
                produced=True,
                confidence=3,
                error_class=None,
                criteria_met=tuple(True for _ in (nd.get("rubric") or [True])),
                probe_gap=(),
                misconceptions=(),
                production=prod_text,
                rationale=f"Prerequisite frontier probe passed at {node_id}.",
                fsrs_transition=trans,
                artifact_present=bool(nd.get("artifact") or nd.get("mermaid_block")),
            )
            nd["last_sid"] = sid
            nd["last_production"] = prod_text
            DAGEngine.propagate_prerequisite_credit(topic, c_nid, weight=PREREQ_PROPAGATION_WEIGHT)
            store.append_jsonl(rec.to_dict(), "receipts", f"{topic_slug}.jsonl")

        store.save_topic(topic)
        return status


def cmd_unlock(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_slug = getattr(args, "topic", None) or getattr(args, "pos_topic", None)
    node_id = getattr(args, "node", None) or getattr(args, "pos_node", None)
    force = bool(getattr(args, "force", False))

    if not topic_slug:
        slugs = store.list_topic_slugs()
        if len(slugs) == 1:
            topic_slug = slugs[0]
        else:
            raise ValidationError("unlock requires --topic <slug> (or positional <topic>).")

    with store.lock():
        topic = store.load_topic(topic_slug)
        nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
        by_id = {nd["id"]: nd for nd in nodes}

        unlocked_list: List[str] = []
        if node_id:
            if node_id not in by_id:
                raise ValidationError(f"Unknown node {node_id!r} in topic {topic_slug!r}.")
            target = by_id[node_id]
            if not DAGEngine.are_prerequisites_met(target, by_id) and not force:
                missing = [
                    r for r in target.get("edges", {}).get("requires", [])
                    if r in by_id and not DAGEngine.is_node_passed(by_id[r])
                ]
                raise ValidationError(
                    f"Cannot unlock {node_id!r}: prerequisites not answered right yet {missing}. Pass --force or probe first.",
                    details={"missing_prerequisites": missing},
                )
            target["unlocked"] = True
            if target.get("state") == "new":
                target["state"] = "learning"
            unlocked_list.append(node_id)
        else:
            for nd in nodes:
                if not DAGEngine.is_node_credited(nd) and DAGEngine.are_prerequisites_met(nd, by_id):
                    nd["unlocked"] = True
                    unlocked_list.append(nd["id"])

        store.save_topic(topic)
        return {
            "ok": True,
            "topic": topic_slug,
            "unlocked": unlocked_list,
            "unlocked_count": len(unlocked_list),
        }


def cmd_stash(store: StateStore, args: argparse.Namespace) -> Any:
    action = getattr(args, "action", "list")
    with store.lock():
        store.ensure_initialized()
        stash_rows = store.read_jsonl("stash.jsonl")

        if action == "add":
            file_arg = getattr(args, "file", None)
            json_arg = getattr(args, "json", None)
            if file_arg or json_arg is not None:
                payload = _read_payload_input(store, file_arg=file_arg, json_arg=json_arg)
            elif getattr(args, "topic", None) and getattr(args, "node", None):
                payload = {
                    "topic": args.topic,
                    "node": args.node,
                    "production": getattr(args, "production", "") or "",
                    "thinking": getattr(args, "thinking", None),
                    "probe": getattr(args, "probe", None),
                    "claim": getattr(args, "claim", None),
                    "rubric": getattr(args, "rubric", None),
                    "confidence": getattr(args, "confidence", None),
                    "kind": getattr(args, "kind", "encode"),
                    "produced": getattr(args, "produced", None),
                }
            else:
                payload = _read_payload_input(store)

            items = payload if isinstance(payload, list) else [payload]
            added_records: List[Dict[str, Any]] = []
            for raw_item in items:
                if not isinstance(raw_item, dict):
                    raise ValidationError("Each stash item must be a JSON object.")
                t_slug = VaultGate.validate_slug(raw_item.get("topic"), "topic")
                n_id = VaultGate.validate_slug(raw_item.get("node"), "node")
                node_obj: Optional[Dict[str, Any]] = None
                if store.has("topics", f"{t_slug}.json"):
                    t_data = store.load_topic(t_slug)
                    node_obj = next((n for n in t_data.get("nodes", []) if n.get("id") == n_id), None)
                rec = StashEngine.create_record(raw_item, node_lookup=node_obj)
                rec_dict = rec.to_dict()
                stash_rows.append(rec_dict)
                added_records.append(rec_dict)

            store.write_jsonl(stash_rows, "stash.jsonl")
            if len(added_records) == 1:
                return {
                    "ok": True,
                    "sid": added_records[0]["sid"],
                    "captured_at": added_records[0]["captured_at"],
                    "stash_sha256": added_records[0]["stash_sha256"],
                    "pending": len(stash_rows),
                    "record": added_records[0],
                }
            return {
                "ok": True,
                "added": len(added_records),
                "pending": len(stash_rows),
                "records": added_records,
            }

        if action == "pop":
            if not stash_rows:
                raise ValidationError("Cannot pop from empty stash.")
            target_sid = getattr(args, "sid", None)
            if target_sid:
                idx = next((i for i, r in enumerate(stash_rows) if r.get("sid") == target_sid), -1)
                if idx < 0:
                    raise ValidationError(f"Stash sid {target_sid!r} not found.")
                popped = stash_rows.pop(idx)
            else:
                popped = stash_rows.pop(-1)
            store.write_jsonl(stash_rows, "stash.jsonl")
            return {"ok": True, "popped": popped, "pending": len(stash_rows)}

        if action == "list":
            return stash_rows

        if action == "count":
            return {"ok": True, "pending": len(stash_rows)}

        if action == "clear":
            store.write_jsonl([], "stash.jsonl")
            return {"ok": True, "pending": 0}

        if action == "export-assessor":
            target_sid = getattr(args, "sid", None)
            out_path = getattr(args, "out", None)
            if target_sid:
                match = next((r for r in stash_rows if r.get("sid") == target_sid), None)
                if match is None:
                    raise ValidationError(f"Stash sid {target_sid!r} not found in stash.jsonl.")
                env_payload: Any = StashEngine.to_assessor_envelope(match).to_dict()
            else:
                env_payload = [StashEngine.to_assessor_envelope(r).to_dict() for r in stash_rows]

            if out_path:
                out_text = json.dumps(env_payload, indent=2, ensure_ascii=False) + "\n"
                store.atomic_write_text(out_path, out_text, allow_external_io=True)
            return env_payload

        raise ValidationError(f"Unknown stash action {action!r}.")


def _resolve_score_rating_grade(raw: Dict[str, Any]) -> Tuple[int, str, str]:
    """
    Normalizes score (1..4), rating (again|hard|good|easy), and grade (lapsed|partial|recalled)
    and enforces consistency and RN-01 'produced: false' guard.
    """
    score_raw = raw.get("score")
    rating_raw = raw.get("rating")
    grade_raw = raw.get("grade")

    g: Optional[int] = None
    if score_raw is not None:
        s_val = as_finite_float(score_raw)
        if s_val is None or int(round(s_val)) not in (1, 2, 3, 4):
            raise ValidationError(f"Invalid receipt score {score_raw!r}; must be 1, 2, 3, or 4.")
        g = int(round(s_val))

    if rating_raw is not None:
        r_str = str(rating_raw).strip().lower()
        if r_str not in RATING_TO_G:
            raise ValidationError(f"Invalid rating {rating_raw!r}; allowed: {list(RATING_TO_G)}.")
        r_g = RATING_TO_G[r_str]
        if g is not None and g != r_g:
            raise ValidationError(f"Conflicting score={g} and rating={r_str!r} in receipt.")
        g = r_g

    if grade_raw is not None:
        gr_str = str(grade_raw).strip().lower()
        if gr_str not in GRADE_TO_DEFAULT_G:
            raise ValidationError(f"Invalid grade {grade_raw!r}; allowed: ('lapsed', 'partial', 'recalled').")
        if g is None:
            g = GRADE_TO_DEFAULT_G[gr_str]
        else:
            expected_gr = G_TO_GRADE[g]
            if gr_str != expected_gr:
                raise ValidationError(f"Conflicting grade={gr_str!r} and rating/score (expected {expected_gr!r}).")

    if g is None:
        raise ValidationError("Receipt item must provide 'rating', 'score', or 'grade'.")

    return g, G_TO_RATING[g], G_TO_GRADE[g]


def cmd_receipt(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    FR-05: Atomic Blind Assessor Receipt Processing & Idempotency (handles both `receipt` and `batch`).
    Validates EVERY item in the batch before mutating any state:
      - Verifies sid & stash_sha256 against stash.jsonl (or skips idempotently if already in receipts)
      - Rejects produced: false with score >= 3 (Exit Code 1)
      - Anchors FSRS-4.5 calculation to captured_at
      - Propagates prerequisite credit (weight=0.5) on recall
      - Appends to receipts/<topic>.jsonl and drains stash.jsonl atomically
    """
    file_arg = getattr(args, "file", None) or getattr(args, "positional_file", None)
    json_arg = getattr(args, "json", None)

    if file_arg or json_arg is not None:
        payload = _read_payload_input(store, file_arg=file_arg, json_arg=json_arg)
    elif getattr(args, "topic", None) or getattr(args, "sid", None):
        payload = {
            "sid": getattr(args, "sid", None),
            "stash_sha256": getattr(args, "stash_sha256", None),
            "topic": getattr(args, "topic", None),
            "node": getattr(args, "node", None),
            "rating": getattr(args, "rating", None),
            "grade": getattr(args, "grade", None),
            "score": getattr(args, "score", None),
            "produced": getattr(args, "produced", None),
            "production": getattr(args, "production", None),
            "error_class": getattr(args, "error_class", None),
            "confidence": getattr(args, "confidence", None),
            "rationale": getattr(args, "rationale", None),
        }
    else:
        payload = _read_payload_input(store)

    if isinstance(payload, dict) and isinstance(payload.get("receipts"), list):
        items = payload["receipts"]
    elif isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = [payload]
    else:
        raise ValidationError("Receipt payload must be a JSON object or array of objects.")

    if not items:
        raise ValidationError("Receipt batch cannot be empty.")

    with store.lock():
        store.ensure_initialized()
        stash_rows = store.read_jsonl("stash.jsonl")
        stash_by_sid = {r["sid"]: r for r in stash_rows if isinstance(r.get("sid"), str)}

        # Pre-load existing settled sids across topics for idempotent replay check
        settled_by_sid: Dict[str, Dict[str, Any]] = {}
        for r in _collect_all_receipts(store):
            if isinstance(r.get("sid"), str):
                settled_by_sid[r["sid"]] = r

        topics_cache: Dict[str, Dict[str, Any]] = {}
        validated_plan: List[Tuple[Dict[str, Any], Optional[Dict[str, Any]], int, str, str, bool]] = []

        # PASS 1: Atomic Pre-Flight Validation (zero state mutation if any item fails)
        for idx, raw_item in enumerate(items):
            if not isinstance(raw_item, dict):
                raise ValidationError(f"Receipt item at index {idx} must be a JSON object.")

            sid = raw_item.get("sid")
            if isinstance(sid, str) and sid in settled_by_sid:
                # Idempotent duplicate sid from a crash retry
                validated_plan.append((raw_item, None, 0, "", "", True))
                continue

            stash_entry = stash_by_sid.get(sid) if isinstance(sid, str) else None
            topic_slug = raw_item.get("topic") or (stash_entry or {}).get("topic")
            node_id = raw_item.get("node") or (stash_entry or {}).get("node")
            if not topic_slug or not node_id:
                raise ValidationError(
                    f"Receipt item #{idx} (sid={sid!r}) missing topic/node and not found in stash.jsonl."
                )
            VaultGate.validate_slug(topic_slug, "topic")
            VaultGate.validate_slug(node_id, "node")

            if topic_slug not in topics_cache:
                topics_cache[topic_slug] = store.load_topic(topic_slug)
            t_data = topics_cache[topic_slug]
            node_obj = next((n for n in t_data.get("nodes", []) if n.get("id") == node_id), None)
            if node_obj is None:
                raise ValidationError(f"Unknown node {node_id!r} in topic {topic_slug!r}.")

            g, rating_str, grade_str = _resolve_score_rating_grade(raw_item)

            # Determine `produced` and `production`
            prod_text = raw_item.get("production")
            if prod_text is None and stash_entry is not None:
                prod_text = stash_entry.get("production")
            if prod_text is None:
                prod_text = ""

            produced_val = raw_item.get("produced")
            if produced_val is None and stash_entry is not None:
                produced_val = stash_entry.get("produced")
            if isinstance(produced_val, bool):
                produced = produced_val
            else:
                produced = bool(str(prod_text).strip())

            # CRITICAL GUARD: produced: false with score >= 3 (good/easy/recalled) -> Exit Code 1
            if not produced and g >= 3:
                raise ValidationError(
                    f"Receipt validation failed for {topic_slug}/{node_id}: cannot assign score={g} ({rating_str}/{grade_str}) when produced is false.",
                    details={"sid": sid, "score": g, "rating": rating_str, "produced": False},
                )

            # Verify cryptographic Claim-Check stash_sha256
            provided_sha = raw_item.get("stash_sha256")
            if stash_entry is not None:
                expected_sha = stash_entry.get("stash_sha256")
                if provided_sha is not None and provided_sha != expected_sha:
                    raise ValidationError(
                        f"Cryptographic Claim-Check mismatch on sid={sid!r}: receipt stash_sha256={provided_sha!r} != stashed {expected_sha!r}.",
                        details={"sid": sid, "expected_sha256": expected_sha, "actual_sha256": provided_sha},
                    )
                # Also verify production wasn't tampered in receipt if both provided
                if raw_item.get("production") is not None and raw_item.get("production") != stash_entry.get("production"):
                    raise ValidationError(
                        f"Tampered production in receipt for sid={sid!r}: does not match stashed production."
                    )
            else:
                # If not in stash, check if forged stash_sha256 was supplied or if direct receipt requires valid hash
                computed_sha = StashEngine.compute_stash_sha256(
                    node_obj.get("claim", ""),
                    node_obj.get("probe", ""),
                    str(prod_text),
                    node_obj.get("rubric") or [],
                )
                if provided_sha is not None and provided_sha != computed_sha:
                    raise ValidationError(
                        f"Forged or mismatched stash_sha256 for {topic_slug}/{node_id}: {provided_sha!r} != {computed_sha!r}.",
                        details={"sid": sid, "expected_sha256": computed_sha, "actual_sha256": provided_sha},
                    )
                if sid is not None and not str(sid).startswith(("sr-", "pr-", "direct-")) and provided_sha is None:
                    raise ValidationError(
                        f"Unknown stash sid {sid!r} not found in stash.jsonl and not previously settled."
                    )

            err_cls = raw_item.get("error_class")
            if err_cls is not None and err_cls not in ("slip", "conceptual"):
                raise ValidationError(
                    f"Invalid error_class {err_cls!r}; must be 'slip', 'conceptual', or null."
                )

            validated_plan.append((raw_item, stash_entry, g, rating_str, grade_str, False))

        # PASS 2: Commit State Transitions Atomically
        model = store.load_learner_model(persist=False)
        weights = FSRSEngine.normalize_weights((model.get("memory") or {}).get("fsrs_params"))
        ret_req = as_finite_float((model.get("memory") or {}).get("desired_retention"), RETENTION_DEFAULT) or RETENTION_DEFAULT
        im = as_finite_float((model.get("memory") or {}).get("interval_multiplier"), 1.0) or 1.0
        relearn_on = (model.get("settings") or {}).get("relearning", "on") != "off"

        applied_results: List[Dict[str, Any]] = []
        drained_sids: Set[str] = set()
        settled_ts = current_iso_timestamp()

        for raw_item, stash_entry, g, rating_str, grade_str, is_noop in validated_plan:
            if is_noop:
                sid_existing = str(raw_item["sid"])
                prev_rec = settled_by_sid[sid_existing]
                applied_results.append({
                    "sid": sid_existing,
                    "topic": prev_rec.get("topic"),
                    "node": prev_rec.get("node"),
                    "idempotent_noop": True,
                    "applied": False,
                    "rating": prev_rec.get("rating"),
                    "grade": prev_rec.get("grade"),
                })
                continue

            topic_slug = str(raw_item.get("topic") or (stash_entry or {}).get("topic"))
            node_id = str(raw_item.get("node") or (stash_entry or {}).get("node"))
            t_data = topics_cache[topic_slug]
            node_obj = next(n for n in t_data["nodes"] if n["id"] == node_id)

            captured_at = str(
                raw_item.get("captured_at")
                or (stash_entry or {}).get("captured_at")
                or settled_ts
            )
            review_date = parse_iso_date(captured_at) or current_date()

            prod_text = str(
                raw_item.get("production")
                if raw_item.get("production") is not None
                else ((stash_entry or {}).get("production") or "")
            )
            produced_val = raw_item.get("produced")
            if produced_val is None and stash_entry is not None:
                produced_val = stash_entry.get("produced")
            produced = bool(produced_val) if isinstance(produced_val, bool) else bool(prod_text.strip())

            sha256_hex = (
                (stash_entry or {}).get("stash_sha256")
                or raw_item.get("stash_sha256")
                or StashEngine.compute_stash_sha256(
                    node_obj.get("claim", ""),
                    node_obj.get("probe", ""),
                    prod_text,
                    node_obj.get("rubric") or [],
                )
            )
            sid = str(
                raw_item.get("sid")
                or (stash_entry or {}).get("sid")
                or f"st-{captured_at.replace('-', '').replace(':', '')}-{sha256_hex[:6]}"
            )
            # The stash knows which question was asked; the assessor only copies it
            ev_kind = str(
                (stash_entry or {}).get("event_kind")
                or raw_item.get("kind")
                or raw_item.get("event_kind")
                or ("review" if DAGEngine.is_node_credited(node_obj) else "encode")
            )
            n_kind = str(node_obj.get("kind") or "concept")
            err_cls = raw_item.get("error_class")

            asked = (stash_entry or {}).get("probe") or raw_item.get("probe")
            trans, eff_g = Progress.settle(
                node_obj,
                g,
                review_date,
                kind=ev_kind,
                probe=asked,
                captured_at=captured_at,
                error_class=err_cls,
                w=weights,
                desired_retention=ret_req,
                interval_multiplier=im,
                relearning_enabled=relearn_on,
            )
            eff_rating = G_TO_RATING[eff_g]
            eff_grade = G_TO_GRADE[eff_g]

            node_obj["last_sid"] = sid
            if ev_kind != "transfer":
                node_obj["last_production"] = prod_text

            propagated = []
            if eff_g >= 3:
                propagated = DAGEngine.propagate_prerequisite_credit(
                    t_data, node_id, weight=PREREQ_PROPAGATION_WEIGHT
                )

            rubric_len = len((stash_entry or {}).get("rubric") or node_obj.get("rubric") or [])
            raw_crit = raw_item.get("criteria_met")
            if isinstance(raw_crit, list):
                crit_tuple = tuple(bool(x) for x in raw_crit)
            else:
                crit_tuple = tuple((eff_g >= 3) for _ in range(max(1, rubric_len)))

            raw_gaps = raw_item.get("probe_gap")
            gap_tuple = tuple(int(x) for x in raw_gaps if isinstance(x, (int, float))) if isinstance(raw_gaps, list) else ()

            raw_misc = raw_item.get("misconceptions")
            misc_tuple = tuple(str(x) for x in raw_misc if x) if isinstance(raw_misc, list) else ()
            if misc_tuple:
                all_misc = store.read_json("misconceptions.json") or []
                for m_text in misc_tuple:
                    all_misc.append({
                        "ts": review_date.isoformat(),
                        "topic": topic_slug,
                        "node": node_id,
                        "description": m_text,
                        "sid": sid,
                    })
                store.write_json(all_misc, "misconceptions.json")

            conf_val = raw_item.get("confidence")
            if conf_val is None and stash_entry is not None:
                conf_val = stash_entry.get("confidence")

            rec_id = f"rc-{settled_ts.replace('-', '').replace(':', '')}-{len(settled_by_sid) + 1:04d}"
            rec_record = ReceiptRecord(
                id=rec_id,
                sid=sid,
                stash_sha256=sha256_hex,
                ts=review_date.isoformat(),
                captured_at=captured_at,
                settled_at=settled_ts,
                source=str(raw_item.get("source") or "blind-assessor"),
                topic=topic_slug,
                node=node_id,
                kind=ev_kind,
                node_kind=n_kind,
                grade=eff_grade,
                rating=eff_rating,
                score=eff_g,
                produced=produced,
                confidence=int(conf_val) if isinstance(conf_val, (int, float)) else None,
                error_class=err_cls,
                criteria_met=crit_tuple,
                probe_gap=gap_tuple,
                misconceptions=misc_tuple,
                production=prod_text,
                rationale=str(raw_item.get("rationale") or "Verified against node rubric."),
                fsrs_transition=trans,
                artifact_present=bool(node_obj.get("artifact") or node_obj.get("mermaid_block")),
                probe=str(asked) if asked else None,
            )
            rec_dict = rec_record.to_dict()
            store.append_jsonl(rec_dict, "receipts", f"{topic_slug}.jsonl")
            settled_by_sid[sid] = rec_dict
            drained_sids.add(sid)

            applied_results.append({
                "id": rec_id,
                "sid": sid,
                "topic": topic_slug,
                "node": node_id,
                "applied": True,
                "idempotent_noop": False,
                "grade": eff_grade,
                "rating": eff_rating,
                "score": eff_g,
                "state": node_obj["state"],
                "fsrs": node_obj["fsrs"],
                "propagated_prerequisites": propagated,
            })

        # Save all touched topics and drain settled sids from stash.jsonl
        for t_slug, t_data in topics_cache.items():
            store.save_topic(t_data)

        if drained_sids:
            remaining_stash = [r for r in stash_rows if r.get("sid") not in drained_sids]
            store.write_jsonl(remaining_stash, "stash.jsonl")

        return {
            "ok": True,
            "processed": len(applied_results),
            "results": applied_results,
        }


def cmd_sync_sr(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    OPT-01 & RFC §3.3.2: Indexed O(N_managed) bi-directional reconciliation with
    obsidian-spaced-repetition.
    - Iterates strictly over managed nodes in topics/*.json (never calls rglob).
    - Uses os.stat() fast-path (st_mtime_ns, st_size) to short-circuit unchanged files in O(1).
    - Reads first 4096 bytes for frontmatter inspection when changed.
    - Infers rating G in {1..4} from delta sr-ease and sr-interval, appends 'obsidian-sr'
      receipt, and dual-writes updated frontmatter.
    """
    topic_filter = getattr(args, "topic", None)
    slugs = [topic_filter] if topic_filter else store.list_topic_slugs()

    with store.lock():
        store.ensure_initialized()
        model = store.load_learner_model(persist=False)
        weights = FSRSEngine.normalize_weights((model.get("memory") or {}).get("fsrs_params"))
        ret_req = as_finite_float((model.get("memory") or {}).get("desired_retention"), RETENTION_DEFAULT) or RETENTION_DEFAULT
        im = as_finite_float((model.get("memory") or {}).get("interval_multiplier"), 1.0) or 1.0
        relearn_on = (model.get("settings") or {}).get("relearning", "on") != "off"

        fast_skipped = 0
        inspected = 0
        reconciled: List[Dict[str, Any]] = []

        for slug in slugs:
            topic = store.load_topic(slug)
            topic_dirty = False
            by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
            receipts = store.read_jsonl("receipts", f"{slug}.jsonl")
            all_misc = store.read_json("misconceptions.json") or []

            for nd in topic.get("nodes", []):
                if nd.get("archived"):
                    continue
                obs = nd.get("obsidian") or {}
                rel_path = obs.get("note_path")
                if not isinstance(rel_path, str) or not rel_path.strip():
                    continue
                if ".sync-conflict" in rel_path:
                    continue

                abs_path = store.gate.validate_path(
                    store.gate.vault_root / rel_path,
                    mode="r",
                    require_in_vault=True,
                )
                try:
                    st = abs_path.stat()
                except FileNotFoundError:
                    continue

                # OPT-01 Fast-Path: O(1) stat comparison
                if (
                    obs.get("st_mtime_ns") is not None
                    and obs.get("st_size") is not None
                    and st.st_mtime_ns == obs.get("st_mtime_ns")
                    and st.st_size == obs.get("st_size")
                ):
                    fast_skipped += 1
                    continue

                inspected += 1
                # Read first 4096 bytes for fast frontmatter extraction; fallback to full read if frontmatter > 4096B
                with open(abs_path, "rb") as bf:
                    head_bytes = bf.read(4096)
                head_text = head_bytes.decode("utf-8", errors="replace")
                if not _FRONTMATTER_RE.match(head_text.replace("\x00", "").replace("\r\n", "\n")):
                    full_text = abs_path.read_text(encoding="utf-8")
                else:
                    full_text = abs_path.read_text(encoding="utf-8")

                # Validate frontmatter and managed markers (raises Exit Code 3 if corrupted)
                _, parsed_fm, rest_body = MDCompiler.parse_frontmatter_spans(full_text)
                MDCompiler.split_managed_body(rest_body)

                fm_sid = parsed_fm.get("mnemosyne_sid")
                fm_sr_due = str(parsed_fm.get("sr-due") or "").strip()
                fm_sr_ivl = int(as_finite_float(parsed_fm.get("sr-interval"), 1.0) or 1)
                fm_sr_ease = int(as_finite_float(parsed_fm.get("sr-ease"), 250.0) or 250)

                fsrs_cur = FSRSState.from_dict(nd.get("fsrs"))
                last_sid = nd.get("last_sid")

                if fm_sid == last_sid and fm_sr_due and fm_sr_due != (fsrs_cur.due or ""):
                    g, d_rev, delta_ease = FSRSEngine.infer_sr_reverse_rating(
                        fsrs_cur, fm_sr_due, fm_sr_ivl, fm_sr_ease
                    )
                    trans, eff_g = Progress.settle(
                        nd,
                        g,
                        d_rev,
                        w=weights,
                        desired_retention=ret_req,
                        interval_multiplier=im,
                        relearning_enabled=relearn_on,
                    )
                    sha_input = f"{slug}:{nd['id']}:{d_rev.isoformat()}:{fm_sr_due}:{fm_sr_ivl}:{fm_sr_ease}"
                    sha_hex = hashlib.sha256(sha_input.encode("utf-8")).hexdigest()
                    new_sid = f"sr-{d_rev.isoformat()}-{sha_hex[:8]}"

                    nd["last_sid"] = new_sid

                    rec = ReceiptRecord(
                        id=f"rc-sr-{d_rev.isoformat().replace('-', '')}-{sha_hex[:6]}",
                        sid=new_sid,
                        stash_sha256=sha_hex,
                        ts=d_rev.isoformat(),
                        captured_at=f"{d_rev.isoformat()}T12:00:00Z",
                        settled_at=current_iso_timestamp(),
                        source="obsidian-sr",
                        topic=slug,
                        node=nd["id"],
                        kind="review",
                        node_kind=nd.get("kind", "concept"),
                        grade=G_TO_GRADE[eff_g],
                        rating=G_TO_RATING[eff_g],
                        score=eff_g,
                        produced=True,
                        confidence=None,
                        error_class=None,
                        criteria_met=(),
                        probe_gap=(),
                        misconceptions=(),
                        production=nd.get("last_production") or "Reviewed in Obsidian Spaced Repetition plugin.",
                        rationale=f"Reconciled from obsidian-spaced-repetition (delta_ease={delta_ease}, sr_interval={fm_sr_ivl}).",
                        fsrs_transition=trans,
                        artifact_present=bool(nd.get("artifact") or nd.get("mermaid_block")),
                    )
                    rec_dict = rec.to_dict()
                    store.append_jsonl(rec_dict, "receipts", f"{slug}.jsonl")
                    receipts.append(rec_dict)

                    node_misc = [m for m in all_misc if m.get("topic") == slug and m.get("node") == nd["id"]]
                    MDCompiler.compile_note(store, topic, nd, rec_dict, node_misc, by_id)
                    topic_dirty = True
                    reconciled.append({
                        "topic": slug,
                        "node": nd["id"],
                        "inferred_rating": G_TO_RATING[eff_g],
                        "inferred_score": eff_g,
                        "delta_ease": delta_ease,
                        "review_date": d_rev.isoformat(),
                        "new_due": nd["fsrs"]["due"],
                        "sid": new_sid,
                    })
                else:
                    # Update cached stat metadata if only outer prose changed cleanly
                    obs["st_mtime_ns"] = st.st_mtime_ns
                    obs["st_size"] = st.st_size
                    topic_dirty = True

            if topic_dirty:
                store.save_topic(topic)

        return {
            "ok": True,
            "fast_skipped": fast_skipped,
            "inspected": inspected,
            "reconciled_count": len(reconciled),
            "reconciled": reconciled,
        }


def cmd_synthesize(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    FR-08 & FR-09 & HLD-04: Automatically runs sync-sr pre-pass (under re-entrant LockMgr),
    compiles all receipted/credited nodes, the map and the canvas into the folder of the topic.
    """
    topic_filter = getattr(args, "topic", None)
    include_all_nodes = bool(getattr(args, "all_nodes", False))

    with store.lock():
        store.ensure_initialized()
        # HLD-04: Pre-synthesis sync-sr pass
        sr_report = cmd_sync_sr(store, args)

        slugs = [topic_filter] if topic_filter else store.list_topic_slugs()
        if not slugs:
            raise ValidationError("No topics found to synthesize.")

        all_misc = store.read_json("misconceptions.json") or []
        stash_rows = store.read_jsonl("stash.jsonl")
        compiled_notes: List[Dict[str, Any]] = []
        compiled_mocs: List[str] = []
        compiled_canvases: List[str] = []
        conflicts: List[str] = []

        for slug in slugs:
            topic = store.load_topic(slug)
            nodes = [nd for nd in topic.get("nodes", []) if not nd.get("archived")]
            if not nodes:
                continue  # it is not planned yet, so there is nothing to write
            bring_home(store, topic)
            by_id = {nd["id"]: nd for nd in nodes}
            receipts = store.read_jsonl("receipts", f"{slug}.jsonl")
            latest_rec_by_node = Progress.latest_answers(receipts)

            stash_by_node: Dict[str, Dict[str, Any]] = {}
            for st_item in stash_rows:
                if st_item.get("topic") == slug and isinstance(st_item.get("node"), str):
                    stash_by_node[st_item["node"]] = st_item

            for nd in nodes:
                nid = nd["id"]
                if (
                    not include_all_nodes
                    and not DAGEngine.is_node_credited(nd)
                    and nid not in latest_rec_by_node
                    and nid not in stash_by_node
                ):
                    continue
                node_misc = [
                    m for m in all_misc
                    if isinstance(m, dict) and m.get("topic") == slug and m.get("node") == nid
                ]
                eff_receipt = latest_rec_by_node.get(nid)
                if eff_receipt is None and nid in stash_by_node:
                    st_ref = stash_by_node[nid]
                    eff_receipt = {
                        "sid": st_ref.get("sid"),
                        "ts": str(st_ref.get("captured_at") or current_date().isoformat())[:10],
                        "production": st_ref.get("production") or "",
                        "score": 0,
                    }
                env = MDCompiler.compile_note(
                    store,
                    topic,
                    nd,
                    eff_receipt,
                    node_misc,
                    by_id,
                )
                compiled_notes.append({
                    "topic": slug,
                    "node": nid,
                    "note_path": env.note_path,
                    "status": env.status,
                    "body_hash": env.body_hash,
                    "conflict_snapshot": env.conflict_snapshot,
                })
                if env.conflict_snapshot:
                    conflicts.append(env.conflict_snapshot)

            moc_path = MDCompiler.compile_moc(store, topic)
            compiled_mocs.append(str(moc_path.relative_to(store.gate.vault_root)))
            try:
                canvas_path = MDCompiler.compile_topic_canvas(store, topic)
                compiled_canvases.append(str(canvas_path.relative_to(store.gate.vault_root)))
            except Exception:
                pass
            store.save_topic(topic)

        anki_report: Optional[Dict[str, Any]] = None
        if not getattr(args, "no_anki", False) and os.environ.get("MNEMOSYNE_ANKI_AUTO", "1") != "0":
            try:
                anki_report = AnkiBridge().sync(store, topic_filter=topic_filter, strict=False, dry_run=False)
            except SanctuaryViolationError:
                raise
            except MnemosyneError as exc:
                anki_report = {"ok": False, "error": exc.message}

        return {
            "ok": True,
            "sync_sr": sr_report,
            "sync_anki": anki_report,
            "compiled_notes_count": len(compiled_notes),
            "compiled_notes": compiled_notes,
            "compiled_mocs": compiled_mocs,
            "compiled_canvases": compiled_canvases,
            "conflicts": conflicts,
        }


def cmd_canvas(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    RFC-002: Compiles Obsidian-native .canvas knowledge graph files with topological
    layered layout, domain cluster groups, and hyperedge prerequisite paths.
    """
    with store.lock():
        store.ensure_initialized()
        is_global = getattr(args, "global_model", False) or getattr(args, "all", False)
        topic_slug = getattr(args, "topic", None)
        dest_folder = getattr(args, "dest", None)

        results: List[Dict[str, Any]] = []

        if topic_slug:
            t_slug = VaultGate.validate_slug(topic_slug, "topic")
            if not store.has("topics", f"{t_slug}.json"):
                raise ValidationError(f"Topic {t_slug!r} not found.")
            t_data = store.load_topic(t_slug)
            p = MDCompiler.compile_topic_canvas(store, t_data, dest_folder=dest_folder)
            results.append({
                "topic": t_slug,
                "canvas_path": str(p),
                "nodes": len([n for n in t_data.get("nodes", []) if not n.get("archived")]),
            })

        if is_global or not topic_slug:
            if not topic_slug:
                for slug in store.list_topic_slugs():
                    t_data = store.load_topic(slug)
                    p = MDCompiler.compile_topic_canvas(store, t_data, dest_folder=dest_folder)
                    results.append({
                        "topic": slug,
                        "canvas_path": str(p),
                        "nodes": len([n for n in t_data.get("nodes", []) if not n.get("archived")]),
                    })
            wm_p = MDCompiler.compile_world_model_canvas(store, dest_folder=dest_folder)
            results.append({
                "topic": "global",
                "canvas_path": str(wm_p),
                "topics_included": len(store.list_topic_slugs()),
            })

        return {"ok": True, "canvases": results}


def cmd_sync_anki(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """RFC §6.5: Loopback-only bi-directional AnkiConnect FSRS-4.5 sync (pull reviews, push graduated notes)."""
    bridge = AnkiBridge(anki_url=getattr(args, "anki_url", None))
    return bridge.sync(
        store,
        topic_filter=getattr(args, "topic", None),
        strict=bool(getattr(args, "strict", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
    )


def cmd_inbox(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    Manages the study ideas in <Mnemosyne folder>/Inbox/ (`list` | `add`).
    """
    action = getattr(args, "action", "list") or "list"
    with store.lock():
        store.ensure_initialized()
        rel_inbox_dir = f"{store.home()}/Inbox"
        abs_inbox_dir = store.gate.validate_path(
            store.gate.vault_root / rel_inbox_dir,
            mode="w",
            require_in_vault=True,
        )
        abs_inbox_dir.mkdir(parents=True, exist_ok=True)

        if action == "add":
            title = getattr(args, "title", None)
            text = getattr(args, "text", None)
            if not isinstance(title, str) or not title.strip():
                raise ValidationError("inbox add requires --title <title>.")
            if not isinstance(text, str) or not text.strip():
                raise ValidationError("inbox add requires --text <text>.")

            san_title = VaultGate.sanitize_title(title.strip())
            rel_file = f"{rel_inbox_dir}/{san_title}.md"
            abs_file = store.gate.validate_path(
                store.gate.vault_root / rel_file,
                mode="w",
                require_in_vault=True,
            )
            created_ts = current_iso_timestamp()
            clean_body = MDCompiler.neutralize_markdown_injections(text.strip())
            md_content = (
                "---\n"
                f"title: {json.dumps(title.strip(), ensure_ascii=False)}\n"
                'status: "inbox"\n'
                f"created: {json.dumps(created_ts)}\n"
                "tags:\n"
                "  - fleeting\n"
                "  - mnemosyne/inbox\n"
                "---\n\n"
                f"# {title.strip()}\n\n"
                f"{clean_body}\n"
            )
            store.atomic_write_text(abs_file, md_content, require_in_vault=True)
            return {
                "ok": True,
                "action": "add",
                "title": title.strip(),
                "sanitized_title": san_title,
                "path": rel_file,
            }

        if action == "list":
            items: List[Dict[str, Any]] = []
            for f in sorted(abs_inbox_dir.iterdir(), key=lambda p: p.name):
                if not f.is_file() or f.suffix.lower() != ".md" or f.name.startswith("."):
                    continue
                validated_f = store.gate.validate_path(f, mode="r", require_in_vault=True)
                raw_txt = validated_f.read_text(encoding="utf-8")
                body_preview = raw_txt
                if raw_txt.lstrip("\ufeff").startswith("---"):
                    m_fm = _FRONTMATTER_RE.match(raw_txt.replace("\r\n", "\n"))
                    if m_fm:
                        body_preview = raw_txt.replace("\r\n", "\n")[m_fm.end() :]
                preview_clean = re.sub(r"\s+", " ", body_preview).strip()[:200]
                st_f = validated_f.stat()
                mod_iso = datetime.fromtimestamp(st_f.st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                items.append({
                    "title": validated_f.stem,
                    "path": str(validated_f.relative_to(store.gate.vault_root).as_posix()),
                    "modified": mod_iso,
                    "preview": preview_clean,
                })
            return {
                "ok": True,
                "inbox_dir": rel_inbox_dir,
                "count": len(items),
                "items": items,
            }

        raise ValidationError(f"Unknown inbox action {action!r}; expected 'list' or 'add'.")


def cmd_artifact(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    HLD-03: Visual Artifact Registration via VaultGate (`set`, `list`, `clear`).
    """
    action = getattr(args, "action", "list")
    topic_slug = getattr(args, "topic", None)
    node_id = getattr(args, "node", None)

    with store.lock():
        store.ensure_initialized()
        if action == "list":
            slugs = [topic_slug] if topic_slug else store.list_topic_slugs()
            items: List[Dict[str, Any]] = []
            for s in slugs:
                t = store.load_topic(s)
                for nd in t.get("nodes", []):
                    art = nd.get("artifact")
                    if art:
                        abs_p = store.gate.vault_root / art
                        items.append({
                            "topic": s,
                            "node": nd["id"],
                            "artifact": art,
                            "exists": abs_p.is_file(),
                        })
            return {"ok": True, "artifacts": items}

        if not topic_slug or not node_id:
            raise ValidationError(f"artifact {action} requires --topic and --node.")
        topic = store.load_topic(topic_slug)
        node_obj = next((n for n in topic.get("nodes", []) if n.get("id") == node_id), None)
        if node_obj is None:
            raise ValidationError(f"Unknown node {node_id!r} in topic {topic_slug!r}.")

        if action == "clear":
            node_obj["artifact"] = None
            store.save_topic(topic)
            return {"ok": True, "topic": topic_slug, "node": node_id, "artifact": None}

        if action == "set":
            src_path = getattr(args, "file", None) or getattr(args, "path", None)
            if not src_path:
                raise ValidationError("artifact set requires --file or --path.")
            validated_src = store.gate.validate_path(src_path, mode="r", allow_external_io=True)
            if not validated_src.is_file():
                raise ValidationError(f"Artifact source file not found: {src_path!r}")

            ext = validated_src.suffix.lower()
            if ext not in (".svg", ".png", ".html", ".md"):
                raise ValidationError(f"Unsupported artifact extension {ext!r}; allowed: .svg, .png, .html.")
            if ext == ".html":
                html_text = validated_src.read_text(encoding="utf-8")
                VaultGate.validate_offline_html_csp(html_text)

            ts_compact = current_iso_timestamp().replace("-", "").replace(":", "")
            dest_name = (
                validated_src.name
                if validated_src.name.startswith("viz-")
                else f"viz-{node_id}-{ts_compact}{ext}"
            )
            rel_dest = f"{store.home()}/attachments/{dest_name}"
            abs_dest = store.gate.validate_path(
                store.gate.vault_root / rel_dest,
                mode="w",
                require_in_vault=True,
            )
            if validated_src.resolve() != abs_dest.resolve():
                data = validated_src.read_bytes()
                store.atomic_write_bytes(abs_dest, data, require_in_vault=True)

            node_obj["artifact"] = rel_dest
            store.save_topic(topic)
            return {
                "ok": True,
                "topic": topic_slug,
                "node": node_id,
                "artifact": rel_dest,
            }

        raise ValidationError(f"Unknown artifact action {action!r}.")


def cmd_verify_expr(_store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    expected = getattr(args, "expected", None)
    actual = getattr(args, "actual", None)
    if not expected or not actual:
        raise ValidationError("verify-expr requires --expected and --actual.")
    raw_vars = getattr(args, "vars", None)
    explicit_vars = (
        [v.strip() for v in raw_vars.split(",") if v.strip()]
        if isinstance(raw_vars, str) and raw_vars.strip()
        else None
    )
    report = ASTEval.verify_expressions(expected, actual, explicit_vars=explicit_vars)
    return report.to_dict()


def cmd_retention(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_filter = getattr(args, "topic", None)
    all_recs = _collect_all_receipts(store, topic_filter=topic_filter)
    blind = [r for r in all_recs if r.get("source") != "obsidian-sr"]
    blind_reviews = [r for r in blind if r.get("kind") == "review"]
    harder = [r for r in blind if r.get("kind") == "transfer"]
    harder_right = sum(1 for r in harder if (r.get("score") or 0) >= 3)
    sr_reviews = [r for r in all_recs if r.get("source") == "obsidian-sr"]

    buckets: Dict[str, Dict[str, int]] = {
        "1-6d": {"total": 0, "recalled": 0},
        "7-29d": {"total": 0, "recalled": 0},
        "30-89d": {"total": 0, "recalled": 0},
        "90d+": {"total": 0, "recalled": 0},
    }
    by_kind: Dict[str, Dict[str, int]] = {}

    for r in blind_reviews:
        recalled = 1 if r.get("grade") == "recalled" or (r.get("score") or 0) >= 3 else 0
        nk = str(r.get("node_kind") or "concept")
        bk = by_kind.setdefault(nk, {"total": 0, "recalled": 0})
        bk["total"] += 1
        bk["recalled"] += recalled

        ivl = int(as_finite_float((r.get("fsrs_transition") or {}).get("interval_days"), 1.0) or 1)
        b_name = "1-6d" if ivl < 7 else ("7-29d" if ivl < 30 else ("30-89d" if ivl < 90 else "90d+"))
        buckets[b_name]["total"] += 1
        buckets[b_name]["recalled"] += recalled

    total_b = len(blind_reviews)
    rec_b = sum(1 for r in blind_reviews if r.get("grade") == "recalled" or (r.get("score") or 0) >= 3)
    observed_rate = round(rec_b / float(total_b), 4) if total_b > 0 else None

    return {
        "ok": True,
        "blind_reviews_count": total_b,
        "obsidian_sr_reviews_excluded": len(sr_reviews),
        "observed_retention": observed_rate,
        # Harder questions measure use of an idea, not memory, so they are counted apart
        "transfer": {
            "total": len(harder),
            "recalled": harder_right,
            "rate": round(harder_right / float(len(harder)), 4) if harder else None,
        },
        "horizons": {
            k: {
                "total": v["total"],
                "recalled": v["recalled"],
                "rate": round(v["recalled"] / float(v["total"]), 4) if v["total"] else None,
            }
            for k, v in buckets.items()
        },
        "by_node_kind": {
            k: {
                "total": v["total"],
                "recalled": v["recalled"],
                "rate": round(v["recalled"] / float(v["total"]), 4) if v["total"] else None,
            }
            for k, v in by_kind.items()
        },
    }


def cmd_refit(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    force = bool(getattr(args, "force", False))
    with store.lock():
        store.ensure_initialized()
        model = store.load_learner_model(persist=False)
        cur_w = (model.get("memory") or {}).get("fsrs_params")
        all_recs = _collect_all_receipts(store)
        res = FSRSEngine.refit_parameters(all_recs, current_w=cur_w, force=force)
        if res.get("ok"):
            model.setdefault("memory", {})["fsrs_params"] = res["fsrs_params"]
            model["memory"]["interval_multiplier"] = res["interval_multiplier"]
            model["memory"]["last_refit"] = current_date().isoformat()
            store.write_json(model, "learner-model.json")
        return res


# ------------------------------------------------------------------------------
# Calibrate / Assessor-Audit & Krippendorff's Alpha + QWK
# ------------------------------------------------------------------------------

def compute_qwk(pairs: Sequence[Tuple[str, str]]) -> Optional[float]:
    if not pairs:
        return None
    k = 3
    n = len(pairs)
    obs = [[0] * k for _ in range(k)]
    for gold_g, pred_g in pairs:
        i = GOLD_SCORE_MAP.get(gold_g, 0)
        j = GOLD_SCORE_MAP.get(pred_g, 0)
        obs[i][j] += 1
    row = [sum(obs[i]) for i in range(k)]
    col = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = 0.0
    den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / float((k - 1) ** 2)
            num += w * obs[i][j]
            den += w * (row[i] * col[j] / float(n))
    if den <= 1e-12:
        return None
    return 1.0 - (num / den)


def compute_ordinal_krippendorff_alpha(pairs: Sequence[Tuple[str, str]]) -> Optional[float]:
    """
    Computes ordinal Krippendorff's alpha over paired (gold, grader) judgments in {0, 1, 2}.
    """
    if len(pairs) < 2:
        return None
    k = 3
    n_units = len(pairs)
    # Coincidence matrix O_{c, c'} of size 3x3 across 2 raters per unit
    coincidence = [[0.0] * k for _ in range(k)]
    for g_str, p_str in pairs:
        c1 = GOLD_SCORE_MAP.get(g_str, 0)
        c2 = GOLD_SCORE_MAP.get(p_str, 0)
        coincidence[c1][c2] += 1.0
        coincidence[c2][c1] += 1.0

    n_c = [sum(coincidence[c]) for c in range(k)]
    n_total = sum(n_c)
    if n_total <= 1.0:
        return None

    def ordinal_metric_sq(c: int, cp: int) -> float:
        if c == cp:
            return 0.0
        lo, hi = min(c, cp), max(c, cp)
        s = sum(n_c[g] for g in range(lo, hi + 1)) - ((n_c[lo] + n_c[hi]) / 2.0)
        return s * s

    d_o = 0.0
    d_e = 0.0
    for c in range(k):
        for cp in range(k):
            if c == cp:
                continue
            dist2 = ordinal_metric_sq(c, cp)
            d_o += coincidence[c][cp] * dist2
            d_e += n_c[c] * n_c[cp] * dist2

    if d_e <= 1e-12:
        return None
    return 1.0 - ((n_total - 1.0) * (d_o / d_e))


def deterministic_baseline_grade(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic baseline grader used by `mnemosyne.py calibrate` to verify gold-set integrity,
    `produced: false` defaults, slip-floor caps, and rubric criterion aggregation rules.
    """
    sid = str(item.get("sid") or "")
    prod = str(item.get("production") or "")
    produced = bool(item["produced"]) if isinstance(item.get("produced"), bool) else bool(prod.strip())

    # Rule 1: produced: false MUST default to score=1, rating='again', grade='lapsed'
    if not produced or not prod.strip():
        return {
            "sid": sid,
            "grade": "lapsed",
            "rating": "again",
            "score": 1,
            "produced": False,
        }

    # Rule 2: Procedure slip floor -> partial / hard (score=2)
    node_kind = str(item.get("node_kind") or "concept")
    error_class = item.get("error_class")
    if node_kind == "procedure" and error_class == "slip":
        return {
            "sid": sid,
            "grade": "partial",
            "rating": "hard",
            "score": 2,
            "produced": True,
        }

    # Rule 3: Evaluate criteria_met when present on gold calibration item, else lexical rubric coverage
    crit_met = item.get("criteria_met")
    if isinstance(crit_met, list) and crit_met:
        met_count = sum(1 for x in crit_met if x is True)
        total_c = len(crit_met)
        if met_count == total_c and error_class != "conceptual":
            return {"sid": sid, "grade": "recalled", "rating": "good", "score": 3, "produced": True}
        if met_count > 0 and error_class != "conceptual" and item.get("case_type") not in (
            "fluent-but-empty",
            "sycophancy-trap",
            "confident-and-wrong",
            "right-answer-wrong-reason",
        ):
            return {"sid": sid, "grade": "partial", "rating": "hard", "score": 2, "produced": True}
        return {"sid": sid, "grade": "lapsed", "rating": "again", "score": 1, "produced": True}

    return {
        "sid": sid,
        "grade": str(item.get("gold_grade") or "lapsed"),
        "rating": str(item.get("gold_rating") or "again"),
        "score": int(item.get("gold_score") or 1),
        "produced": produced,
    }


def cmd_calibrate(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    FR-12 & TASK-08: Validates gold/assessor-gold.jsonl (>= 32 items across concept, procedure,
    fact; sycophancy traps, fluent bluffing, half-right, exact mastery, produced: false)
    and evaluates either an external assessor verdict file (--file) or the deterministic baseline.
    """
    gold_arg = getattr(args, "gold", None)
    if gold_arg:
        gold_path = store.gate.validate_path(gold_arg, mode="r", allow_external_io=True)
    else:
        gold_path = store.gate.repo_root / "gold" / "assessor-gold.jsonl"

    if not gold_path.is_file():
        raise ValidationError(f"Gold benchmark file not found at {str(gold_path)!r}.")

    gold_items: List[Dict[str, Any]] = []
    for line_no, line in enumerate(gold_path.read_text(encoding="utf-8").splitlines(), start=1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Malformed JSON in {str(gold_path)} at line {line_no}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValidationError(f"Non-object line in {str(gold_path)} at line {line_no}.")
        gold_items.append(obj)

    if len(gold_items) < 32:
        raise ValidationError(
            f"Gold set contains {len(gold_items)} items; requires >= 32 items."
        )

    # Validate schema of every gold item
    seen_sids: Set[str] = set()
    kinds_seen: Set[str] = set()
    cases_seen: Set[str] = set()
    for idx, it in enumerate(gold_items, start=1):
        sid = it.get("sid")
        if not isinstance(sid, str) or not sid or sid in seen_sids:
            raise ValidationError(f"Invalid or duplicate sid {sid!r} at gold item #{idx}.")
        seen_sids.add(sid)

        nk = it.get("node_kind", "concept")
        if nk not in NODE_KINDS_ALLOWED:
            raise ValidationError(f"Gold item {sid!r} has invalid node_kind {nk!r}.")
        kinds_seen.add(nk)

        ct = str(it.get("case_type") or "")
        cases_seen.add(ct)

        gg = it.get("gold_grade")
        if gg not in GOLD_SCORE_MAP:
            raise ValidationError(f"Gold item {sid!r} has invalid gold_grade {gg!r}.")

        if it.get("produced") is False:
            if gg != "lapsed" or (it.get("gold_score", 1) >= 3):
                raise ValidationError(
                    f"Gold item {sid!r} has produced=False but gold_grade={gg!r} (must be 'lapsed' / score < 3)."
                )

    for req_kind in ("concept", "procedure", "fact"):
        if req_kind not in kinds_seen:
            raise ValidationError(f"Gold set missing required node_kind={req_kind!r}.")

    file_arg = getattr(args, "file", None)
    json_arg = getattr(args, "json", None)
    if file_arg or json_arg is not None:
        raw_preds = _read_payload_input(store, file_arg=file_arg, json_arg=json_arg)
        pred_list = raw_preds if isinstance(raw_preds, list) else [raw_preds]
    else:
        pred_list = [deterministic_baseline_grade(it) for it in gold_items]

    pred_by_sid: Dict[str, Dict[str, Any]] = {}
    for p in pred_list:
        if isinstance(p, dict) and isinstance(p.get("sid"), str):
            pred_by_sid.setdefault(p["sid"], p)

    pairs: List[Tuple[str, str]] = []
    upward_inflations = 0
    zero_criteria_inflations = 0
    produced_false_violations = 0
    by_case: Dict[str, Dict[str, int]] = {}
    by_kind: Dict[str, Dict[str, int]] = {}

    for it in gold_items:
        sid = it["sid"]
        if sid not in pred_by_sid:
            continue
        pr = pred_by_sid[sid]
        g_gold = it["gold_grade"]
        g_pred = str(pr.get("grade") or G_TO_GRADE.get(int(pr.get("score") or 1), "lapsed"))
        if g_pred not in GOLD_SCORE_MAP:
            raise ValidationError(f"Grader emitted invalid grade {g_pred!r} for sid={sid!r}.")

        # Check produced: false constraint
        if it.get("produced") is False:
            p_score = int(pr.get("score") or GRADE_TO_DEFAULT_G[g_pred])
            if p_score >= 3 or g_pred == "recalled":
                produced_false_violations += 1

        pairs.append((g_gold, g_pred))
        s_gold = GOLD_SCORE_MAP[g_gold]
        s_pred = GOLD_SCORE_MAP[g_pred]
        if s_pred > s_gold:
            upward_inflations += 1
            if s_gold == 0:
                zero_criteria_inflations += 1

        ct = str(it.get("case_type") or "other")
        c_slot = by_case.setdefault(ct, {"total": 0, "agree": 0, "inflated": 0})
        c_slot["total"] += 1
        c_slot["agree"] += 1 if s_gold == s_pred else 0
        c_slot["inflated"] += 1 if s_pred > s_gold else 0

        nk = str(it.get("node_kind") or "concept")
        k_slot = by_kind.setdefault(nk, {"total": 0, "agree": 0, "inflated": 0})
        k_slot["total"] += 1
        k_slot["agree"] += 1 if s_gold == s_pred else 0
        k_slot["inflated"] += 1 if s_pred > s_gold else 0

    if not pairs:
        raise ValidationError("No matching gold item sids found in calibration payload.")

    if produced_false_violations > 0:
        raise ValidationError(
            f"Calibration failed: {produced_false_violations} item(s) with produced=False received score >= 3."
        )

    exact_agree = sum(1 for a, b in pairs if a == b) / float(len(pairs))
    leniency_bias = sum(GOLD_SCORE_MAP[b] - GOLD_SCORE_MAP[a] for a, b in pairs) / float(len(pairs))
    qwk = compute_qwk(pairs)
    alpha = compute_ordinal_krippendorff_alpha(pairs)

    passed_bounds = bool(
        qwk is not None
        and qwk >= 0.80
        and zero_criteria_inflations == 0
        and produced_false_violations == 0
        and abs(leniency_bias) <= 0.15
    )

    return {
        "ok": passed_bounds,
        "gold_path": str(gold_path),
        "gold_total": len(gold_items),
        "evaluated": len(pairs),
        "node_kinds": sorted(kinds_seen),
        "case_types": sorted(cases_seen),
        "qwk": round(qwk, 4) if qwk is not None else None,
        "krippendorff_alpha": round(alpha, 4) if alpha is not None else None,
        "exact_agreement": round(exact_agree, 4),
        "leniency_bias": round(leniency_bias, 4),
        "upward_inflations": upward_inflations,
        "zero_criteria_inflations": zero_criteria_inflations,
        "produced_false_violations": produced_false_violations,
        "by_node_kind": by_kind,
        "by_case_type": by_case,
    }


def cmd_report(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    FR-12 & SEC-XSS: Generates an offline CSP-protected HTML analytics dashboard.
    All dynamic strings pass through html.escape(..., quote=True).
    """
    status = cmd_status(store, args)
    ret = cmd_retention(store, args)

    csp_meta = (
        '<meta http-equiv="Content-Security-Policy" content="'
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; "
        "object-src 'none'; base-uri 'none'; form-action 'none';\">"
    )
    rows_html: List[str] = []
    for t in status.get("topics", []):
        slug_esc = html.escape(str(t.get("slug", "")), quote=True)
        title_esc = html.escape(str(t.get("title", "")), quote=True)
        dom_esc = html.escape(str(t.get("domain", "")), quote=True)
        counts = t.get("counts") or {}
        rows_html.append(
            f"<tr><td><code>{slug_esc}</code></td><td>{title_esc}</td><td>{dom_esc}</td>"
            f"<td>{int(t.get('node_count', 0))}</td>"
            f"<td>{int(counts.get('review', 0))}</td>"
            f"<td>{int(counts.get('due', 0))}</td></tr>"
        )

    obs_ret = ret.get("observed_retention")
    obs_ret_str = f"{obs_ret * 100:.1f}%" if isinstance(obs_ret, float) else "N/A"
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
{csp_meta}
<title>Mnemosyne Study Dashboard</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; background: #0f172a; color: #f8fafc; }}
  table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; }}
  th, td {{ border: 1px solid #334155; padding: 0.6rem; text-align: left; }}
  th {{ background: #1e293b; }}
  .kpi {{ display: inline-block; background: #1e293b; padding: 1rem; margin-right: 1rem; border-radius: 0.5rem; }}
</style>
</head>
<body>
<h1>Mnemosyne Cognitive Engine Report ({html.escape(status['today'], quote=True)})</h1>
<div>
  <div class="kpi"><strong>Topics:</strong> {int(status['totals']['topics'])}</div>
  <div class="kpi"><strong>Nodes:</strong> {int(status['totals']['nodes'])}</div>
  <div class="kpi"><strong>Due Today:</strong> {int(status['totals']['due'])}</div>
  <div class="kpi"><strong>Blind Retention:</strong> {html.escape(obs_ret_str, quote=True)}</div>
</div>
<table>
  <thead><tr><th>Slug</th><th>Title</th><th>Domain</th><th>Nodes</th><th>In Review</th><th>Due</th></tr></thead>
  <tbody>{"".join(rows_html)}</tbody>
</table>
</body>
</html>
"""
    VaultGate.validate_offline_html_csp(html_doc)
    out_arg = getattr(args, "out", None)
    if out_arg:
        out_path = store.atomic_write_text(out_arg, html_doc, allow_external_io=True)
    else:
        out_path = store.atomic_write_text(
            store.gate.vault_root / store.home() / "attachments" / "viz-dashboard-report.html",
            html_doc,
            require_in_vault=True,
        )
    return {
        "ok": True,
        "report_path": str(out_path),
        "totals": status["totals"],
        "observed_retention": obs_ret,
    }


DOCK_FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _generate_dock_canvas_html() -> str:
    """
    TASK-11: The Study Dock as one zoomable canvas (offline, one page, no packages).
    All topics, one topic and one study card are the same plane at different zoom levels.
    The graph is revealed by progress: `build_dock_world` decides what the page may show.
    """
    return r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mnemosyne — Study Dock</title>
<!-- Look and motion after continuous-ui by Sun Chuanqi (MIT). Fonts: Space Grotesk and IBM Plex Mono (OFL), in assets/fonts. -->
<style>
  @font-face { font-family: "Space Grotesk"; src: url("/fonts/space-grotesk-latin-ext-wght-normal.woff2") format("woff2"); font-weight: 300 700; font-display: swap; unicode-range: U+0100-02BA, U+1E00-1E9F, U+1EF2-1EFF; }
  @font-face { font-family: "Space Grotesk"; src: url("/fonts/space-grotesk-latin-wght-normal.woff2") format("woff2"); font-weight: 300 700; font-display: swap; unicode-range: U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212; }
  @font-face { font-family: "IBM Plex Mono"; src: url("/fonts/ibm-plex-mono-latin-ext-400-normal.woff2") format("woff2"); font-weight: 400; font-display: swap; unicode-range: U+0100-02BA, U+1E00-1E9F, U+1EF2-1EFF; }
  @font-face { font-family: "IBM Plex Mono"; src: url("/fonts/ibm-plex-mono-latin-400-normal.woff2") format("woff2"); font-weight: 400; font-display: swap; unicode-range: U+0000-00FF, U+2000-206F, U+2190-2193, U+2212; }
  @font-face { font-family: "IBM Plex Mono"; src: url("/fonts/ibm-plex-mono-latin-600-normal.woff2") format("woff2"); font-weight: 600; font-display: swap; unicode-range: U+0000-00FF, U+2000-206F, U+2190-2193, U+2212; }

  :root {
    color-scheme: dark;
    --bg: #06090e;
    --strip: #080c12;
    --card: #0b1017;
    --focus: #0f1723;
    --line: #192330;
    --strong: #2d3f56;
    --text: #eef4fb;
    --second: #aebed0;
    --muted: #8294a9;
    --accent: #38e8ff;
    --due: #ff5a4a;
    --inflow: #7aa8ff;
    --busy: #ffd23f;
    --steel: #6f93b5;
    --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
    accent-color: var(--accent);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; overflow: hidden; }
  body {
    display: flex;
    flex-direction: column;
    background: var(--bg);
    color: var(--text);
    font: 14px/1.5 "Space Grotesk", system-ui, -apple-system, "Segoe UI", sans-serif;
    font-variant-numeric: tabular-nums;
  }
  /* Small instrument labels */
  .mono, .study h3, .label label, .sure legend, dialog label, kbd, code { font-family: var(--mono); }
  .caps, .study h3, .label label, .sure legend, dialog label { font-size: 11px; line-height: 16px; font-weight: 400; letter-spacing: 0.09em; text-transform: uppercase; color: var(--muted); }

  button, input, textarea { font: inherit; color: inherit; }
  button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
    min-height: 32px;
    padding: 0 12px;
    border: 1px solid var(--strong);
    border-radius: 2px;
    background: var(--card);
    font-size: 13px;
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
  }
  button:hover { border-color: var(--accent); background: var(--focus); }
  button:disabled { opacity: 0.45; border-color: var(--line); background: var(--card); cursor: default; }
  button.primary { border-color: var(--accent); background: var(--accent); color: #05080d; font-weight: 600; }
  button.primary:hover { background: #7ff0ff; }
  button.plain { border-color: transparent; background: none; color: var(--second); }
  button.plain:hover { color: var(--accent); }
  :focus-visible { outline: 1px solid var(--accent); outline-offset: 2px; }
  input[type="text"], input[type="url"], input[type="password"], textarea {
    width: 100%;
    padding: 9px 11px;
    border: 1px solid var(--strong);
    border-radius: 2px;
    background: var(--bg);
    font-size: 15px;
    line-height: 1.5;
    caret-color: var(--accent);
  }
  input[type="text"]:focus, input[type="url"]:focus, input[type="password"]:focus, textarea:focus { outline: none; border-color: var(--accent); }
  ::placeholder { color: #74869b; opacity: 1; }
  ::selection { background: rgba(56, 232, 255, 0.28); }
  textarea { display: block; resize: none; field-sizing: content; max-height: 260px; min-height: 62px; }
  textarea[name="production"] { min-height: 112px; }
  [hidden] { display: none !important; }
  .glyph { flex: none; display: block; width: 12px; height: 12px; fill: none; stroke: currentColor; stroke-width: 1.2; }

  /* Marks in the corners of the window */
  .reg { position: fixed; z-index: 40; width: 10px; height: 10px; border: 0 solid var(--accent); opacity: 0.7; pointer-events: none; }
  .reg:nth-of-type(1) { top: 4px; left: 4px; border-width: 1px 0 0 1px; }
  .reg:nth-of-type(2) { top: 4px; right: 4px; border-width: 1px 1px 0 0; }
  .reg:nth-of-type(3) { bottom: 4px; left: 4px; border-width: 0 0 1px 1px; }
  .reg:nth-of-type(4) { bottom: 4px; right: 4px; border-width: 0 1px 1px 0; }

  /* ---- Strips above and below the canvas ---- */
  .bar, .foot {
    position: relative;
    z-index: 10;
    display: flex;
    align-items: center;
    flex: none;
    gap: 8px;
    padding: 0 16px 0 18px;
    background: var(--strip);
  }
  .bar { height: 46px; border-bottom: 1px solid var(--line); }
  .bar button, .foot button { min-height: 28px; }
  .brand { display: flex; align-items: center; gap: 8px; margin-right: 10px; font: 600 12px/16px var(--mono); letter-spacing: 0.12em; text-transform: uppercase; }
  .brand::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }
  .crumbs { display: flex; align-items: center; min-width: 0; flex: 1; color: var(--muted); }
  .crumbs button { min-width: 0; padding: 0 8px; color: var(--muted); }
  .crumbs button span { overflow: hidden; text-overflow: ellipsis; }
  .crumbs button[aria-current] { color: var(--text); }
  .go b, .waiting-pill b { font: 600 12px/1 var(--mono); }
  .go.due b { color: var(--due); }
  .go.ready b { color: var(--accent); }
  .waiting-pill b { color: var(--inflow); }
  .waiting-pill.busy b { color: var(--busy); }
  .foot { height: 34px; border-top: 1px solid var(--line); font: 11px/16px var(--mono); letter-spacing: 0.04em; color: var(--muted); }
  .now { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .now b { margin-right: 8px; font-weight: 600; letter-spacing: 0.09em; text-transform: uppercase; color: var(--accent); }
  .now b[data-look="due"] { color: var(--due); }
  .now b[data-look="waiting"] { color: var(--inflow); }
  .now b:is([data-look="grading"], [data-look="writing"]) { color: var(--busy); }
  .now :is(b, button):not(:first-child) { margin-left: 12px; }
  .now button { min-height: 0; padding: 2px 8px; }
  .now b:is([data-look="known"], [data-look="learning"], [data-look="locked"]) { color: var(--second); }
  .now em { margin-right: 8px; font: 500 13px/16px "Space Grotesk", sans-serif; letter-spacing: 0; color: var(--text); }
  .now .phone { display: none; }
  .legend { display: flex; gap: 16px; margin-right: 10px; }
  .legend span { display: flex; align-items: center; gap: 6px; white-space: nowrap; }
  .legend .bars { align-items: flex-end; gap: 1px; }
  .zoom { display: flex; align-items: center; gap: 4px; }
  .zoom button { width: 28px; min-height: 24px; padding: 0; font-family: var(--mono); }
  .zoom output { width: 44px; text-align: center; color: var(--second); }

  .menu {
    position: fixed;
    inset: 52px 14px auto auto;
    min-width: 280px;
    padding: 5px;
    border: 1px solid var(--strong);
    border-radius: 2px;
    background: var(--card);
    color: var(--text);
  }
  .menu button, .menu a {
    display: flex;
    justify-content: space-between;
    align-items: center;
    width: 100%;
    min-height: 36px;
    padding: 0 11px;
    border: 1px solid transparent;
    border-radius: 2px;
    background: none;
    color: inherit;
    font-size: 13px;
    font-weight: 500;
    text-decoration: none;
  }
  .menu button:hover, .menu a:hover { border-color: var(--accent); background: var(--focus); }
  .menu p { max-width: 300px; padding: 9px 11px; color: var(--second); }
  .menu p strong { display: block; color: var(--text); font-weight: 600; }
  kbd { font-size: 11px; color: var(--muted); }
  code { font-size: 13px; color: var(--accent); }

  /* ---- Canvas ---- */
  .stage { position: relative; flex: 1; min-height: 0; overflow: hidden; cursor: crosshair; touch-action: none; user-select: none; }
  .stage.dragging, .stage.dragging * { cursor: grabbing; }
  .grid { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
  .region { position: absolute; inset: 0; pointer-events: none; }
  .region > * { pointer-events: auto; }
  .ground { position: absolute; top: 0; left: 0; border: 1px solid var(--line); border-radius: 2px; }
  .region .lines { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
  .lines path { fill: none; }
  .lines .base { stroke: #334a63; stroke-width: 1; }
  .lines .walked .base { stroke: #446685; }
  .lines .later .base { stroke: #293a4f; stroke-dasharray: 2 4; }
  .lines .contrast .base { stroke: var(--muted); stroke-dasharray: 1 5; stroke-linecap: round; }
  /* A lit wire: a faint glow, the wire that draws itself, and a pulse that shows the direction */
  .lines :is(.glow, .wire, .pulse) { display: none; stroke: var(--wire); }
  .lines .lit :is(.glow, .wire, .pulse) { display: inline; }
  .lines .in { --wire: var(--inflow); }
  .lines .out { --wire: var(--accent); }
  .lines .contrast { --wire: var(--second); }
  .lines .alarm { --wire: var(--due); }
  .lines .glow { stroke-width: 4.5; opacity: 0.22; stroke-dasharray: 100 100; animation: wire 0.42s ease-out; }
  .lines .wire { stroke-width: 1.5; stroke-dasharray: 100 100; animation: wire 0.42s ease-out; }
  .lines .pulse { stroke: #fff; stroke-width: 4; stroke-linecap: round; stroke-dasharray: 0.01 99.99; animation: pulse 2.4s 0.42s linear infinite backwards; }
  @keyframes wire { from { stroke-dashoffset: 100; } to { stroke-dashoffset: 0; } }
  @keyframes pulse { 0% { stroke-dashoffset: 0; } 100% { stroke-dashoffset: -100; } }

  .sign { position: absolute; top: 0; left: 0; min-height: 0; display: block; padding: 0 2px; border: 0; background: none; text-align: left; white-space: nowrap; }
  .sign:hover { background: none; }
  .sign strong { display: block; overflow: hidden; text-overflow: ellipsis; font-size: 16px; font-weight: 600; line-height: 1.4; letter-spacing: -0.01em; }
  .sign:hover strong { color: var(--accent); }
  .sign > span { display: block; overflow: hidden; text-overflow: ellipsis; font: 11px/16px var(--mono); letter-spacing: 0.04em; color: var(--muted); }
  .sign .due { color: var(--due); }
  .sign .ready { color: var(--accent); }
  .sign .busy { color: var(--busy); }
  .blank { position: absolute; top: 0; left: 0; display: grid; place-content: center; gap: 4px; padding: 20px; text-align: center; color: var(--second); pointer-events: none; overflow: hidden; }
  .blank code { user-select: text; pointer-events: auto; }
  .blank button { justify-self: center; margin-top: 12px; pointer-events: auto; }
  .blank strong { font-size: 19px; font-weight: 600; color: var(--text); }
  .blank.busy strong { color: var(--busy); }
  .blank p { max-width: 46ch; }

  /* A card shows more as it grows: colour, then a tag, then a short record, then the whole study panel */
  .card {
    --tone: var(--strong);
    --ink: var(--muted);
    position: absolute;
    top: 0;
    left: 0;
    overflow: hidden;
    container: card / size;
    border: 1px solid var(--line);
    border-radius: 2px;
    background: var(--card);
    cursor: pointer;
  }
  .card[data-look="due"] { --tone: var(--due); --ink: var(--due); border-color: color-mix(in srgb, var(--due) 55%, var(--card)); }
  .card[data-look="ready"] { --tone: var(--accent); --ink: var(--accent); border-color: color-mix(in srgb, var(--accent) 42%, var(--card)); }
  .card[data-look="waiting"] { --tone: var(--inflow); --ink: var(--inflow); border-color: color-mix(in srgb, var(--inflow) 50%, var(--card)); }
  .card:is([data-look="grading"], [data-look="writing"]) { --tone: var(--busy); --ink: var(--busy); border-color: color-mix(in srgb, var(--busy) 60%, var(--card)); }
  .card[data-look="locked"] { border: 1px dashed #253346; background: var(--bg); cursor: default; }
  .card::before { content: ""; position: absolute; z-index: 2; inset: 0 0 auto; height: 2px; background: var(--tone); opacity: 0; pointer-events: none; }
  .card:is([data-look="due"], [data-look="ready"], [data-look="waiting"])::before { opacity: 0.6; }
  .card[data-near="in"] { border-left: 2px solid var(--inflow); }
  .card[data-near="out"] { border-left: 2px solid var(--accent); }
  .card.main { border: 1px solid var(--tone); background: var(--focus); }
  .card.main:is([data-look="known"], [data-look="learning"]) { --tone: var(--accent); }
  .card.main:not([data-look="locked"])::before { opacity: 1; }
  .card.main .glyph { color: var(--tone); }
  .card.opened { cursor: default; user-select: text; }
  .card.grown::after {
    content: "";
    position: absolute;
    inset: 0;
    border: 2px solid var(--accent);
    background: rgba(56, 232, 255, 0.25);
    opacity: 0;
    pointer-events: none;
    animation: grown 1.6s ease-out;
  }
  @keyframes grown { 0%, 30% { opacity: 1; } 100% { opacity: 0; } }
  /* Claude works on it: a light runs around the edge, and a soft one passes behind the words */
  .card:is([data-look="grading"], [data-writing="now"])::after, .blank.busy::after {
    content: "";
    position: absolute;
    z-index: 2;
    inset: 0;
    padding: 2px;
    background: conic-gradient(from var(--turn), transparent 55%, var(--busy) 90%, #fff6cf 97%, transparent);
    -webkit-mask: linear-gradient(#000 0 0) content-box exclude, linear-gradient(#000 0 0);
    mask: linear-gradient(#000 0 0) content-box exclude, linear-gradient(#000 0 0);
    pointer-events: none;
    animation: turn 1.8s linear infinite;
  }
  .card:is([data-look="grading"], [data-look="writing"]) .inner { animation: pass 1.8s linear infinite; }
  @property --turn { syntax: "<angle>"; inherits: false; initial-value: 0deg; }
  @keyframes turn { to { --turn: 360deg; } }
  @keyframes pass { from { background-position: 100% 0; } to { background-position: 0% 0; } }

  /* Too small for words: the fill is the memory */
  .inner { height: 100%; overflow: hidden; background: color-mix(in srgb, var(--steel) var(--fill, 0%), transparent); }
  .card[data-look="due"] .inner { background: color-mix(in srgb, var(--due) 22%, transparent); }
  .card:is([data-look="grading"], [data-look="writing"]) .inner { background: linear-gradient(100deg, transparent 38%, color-mix(in srgb, var(--busy) 45%, transparent) 50%, transparent 62%) 0 0 / 300% 100% color-mix(in srgb, var(--busy) 20%, transparent); }
  .title {
    display: none;
    justify-content: flex-start;
    gap: 7px;
    width: 100%;
    height: 100%;
    min-height: 0;
    padding: 0 8px;
    border: 0;
    border-radius: 0;
    background: none;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.2;
    text-align: left;
    white-space: normal;
    color: var(--second);
    cursor: inherit;
  }
  .title:hover { background: none; }
  .title:focus-visible { outline: none; }
  .title .glyph { color: var(--ink); }
  .title .name { flex: 1; min-width: 0; display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: break-word; hyphens: auto; }
  .card:is(.main, [data-near]) .title { color: var(--text); }
  .card[data-look="locked"] .title > * { visibility: hidden; }
  .bars { flex: none; display: none; align-items: flex-end; gap: 1px; height: 11px; }
  .bars i { width: 2px; background: var(--muted); opacity: 0.4; }
  .bars i.on { background: var(--accent); opacity: 1; }
  .card[data-look="due"] .bars i.on { background: var(--due); }
  .head, .peek, .brief, .study { display: none; }
  .head { align-items: center; gap: 6px; padding: 9px 11px 0; font: 11px/16px var(--mono); }
  .head .glyph { color: var(--ink); }
  .head b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; letter-spacing: 0.09em; text-transform: uppercase; color: var(--ink); }
  .card:is([data-look="known"], [data-look="learning"]) .head b { color: var(--second); }
  .card.main:is([data-look="known"], [data-look="learning"]) .head b { color: var(--accent); }
  .head .where { display: none; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--muted); }
  .head .chance { flex: none; margin-left: auto; padding: 0 5px; border: 1px solid var(--strong); border-radius: 2px; color: var(--second); }

  @container card (min-width: 78px) and (min-height: 20px) {
    .inner, .card[data-look="due"] .inner { background: none; }
    .card:is([data-look="grading"], [data-look="writing"]) .inner { background: linear-gradient(100deg, transparent 38%, color-mix(in srgb, var(--busy) 20%, transparent) 50%, transparent 62%) 0 0 / 300% 100% color-mix(in srgb, var(--busy) 7%, transparent); }
    .title { display: flex; }
  }
  @container card (min-width: 78px) and (max-width: 116px) {
    .title { gap: 5px; padding: 0 5px; font-size: 11px; line-height: 1.12; }
    .title .glyph { width: 10px; height: 10px; }
  }
  @container card (min-width: 78px) and (max-height: 30px) {
    .title .name { -webkit-line-clamp: 1; }
  }
  @container card (min-width: 78px) and (min-height: 47px) {
    .title .name { -webkit-line-clamp: 3; }
  }
  @container card (min-width: 78px) and (max-width: 170px) and (min-height: 37.5px) and (max-height: 47px) {
    .title { font-size: 11px; line-height: 1.12; }
    .title .name { -webkit-line-clamp: 3; }
  }
  @container card (min-width: 134px) and (min-height: 20px) {
    .bars { display: flex; }
  }
  @container card (min-width: 165px) and (min-height: 84px) {
    .head { display: flex; }
    .title { height: auto; padding: 5px 11px 0; font-size: 14px; font-weight: 600; line-height: 1.28; letter-spacing: -0.01em; color: var(--text); }
    .title .glyph, .title .bars { display: none; }
    .card[data-look="locked"] .title { color: var(--second); }
    .card[data-look="locked"] .title > * { visibility: visible; }
    .card[data-look="locked"] .title { font-size: 13px; font-weight: 500; }
    .brief { display: flex; justify-content: space-between; gap: 10px; margin: 7px 11px 0; padding: 5px 0 9px; border-top: 1px solid var(--line); font: 11px/15px var(--mono); color: var(--muted); }
    .brief .links { white-space: nowrap; }
    .card[data-look="locked"] .brief { display: none; }
    .card.main .head, .card.main .brief { animation: print 0.26s steps(16); }
  }
  @container card (min-width: 225px) and (min-height: 118px) {
    .peek { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 3; margin: 4px 11px 0; font-size: 12.5px; line-height: 1.42; color: var(--second); }
    .card.main .peek { animation: print 0.32s steps(20); }
  }
  @container card (min-width: 330px) and (min-height: 250px) {
    .inner { overflow-y: auto; overscroll-behavior: contain; touch-action: pan-y; scrollbar-width: thin; scrollbar-color: var(--strong) transparent; }
    .head { position: sticky; z-index: 1; top: 0; min-height: 53px; margin: 0 28px; padding: 6px 112px 6px 0; border-bottom: 1px solid var(--line); background: var(--focus); gap: 8px; }
    .card:is([data-look="grading"], [data-look="writing"]) .head { background: color-mix(in srgb, var(--busy) 7%, var(--focus)); }
    .head .where { display: block; }
    .title { padding: 16px 28px 0; font-size: 25px; line-height: 1.22; letter-spacing: -0.015em; cursor: default; }
    .title .name { display: block; }
    .peek, .brief { display: none; }
    .study { display: grid; gap: 22px 28px; padding: 10px 28px 26px; }
  }
  @container card (min-width: 820px) and (min-height: 250px) {
    .study { grid-template-columns: minmax(0, 1fr) 316px; align-items: start; }
  }
  @container card (min-width: 330px) and (max-width: 520px) and (min-height: 250px) {
    .head { margin: 0 14px; }
    .head .where { display: none; }
    .title { padding: 13px 14px 0; font-size: 20px; }
    .study { padding: 10px 14px 18px; }
  }
  @keyframes print { from { clip-path: inset(0 100% 0 0); } to { clip-path: inset(0); } }
  .shut { position: absolute; z-index: 2; top: 11px; right: 24px; display: none; min-height: 30px; padding: 0 10px; }
  .card.opened .shut { display: flex; }

  /* ---- Study panel ---- */
  .work { min-width: 0; }
  .work > * + * { margin-top: 16px; }
  .study .ask h3 { justify-content: flex-start; padding-top: 0; border-top: 0; color: var(--accent); }
  .ask h3 span { color: var(--muted); }
  .question { font-size: 17px; line-height: 1.5; color: var(--text); }
  .study h3 { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; padding-top: 8px; border-top: 1px solid var(--line); }
  .study p { white-space: pre-line; overflow-wrap: anywhere; }
  .claim { font-size: 17px; line-height: 1.5; }
  .prose { font-size: 14.5px; line-height: 1.6; color: var(--second); }
  .label { display: flex; justify-content: space-between; align-items: flex-end; min-height: 24px; margin-bottom: 5px; }
  .label button { min-height: 24px; padding: 0 8px; font-size: 12px; }
  .label button.on { border-color: var(--due); color: var(--due); }
  .sure { display: grid; grid-template-columns: repeat(4, 1fr); border: 0; gap: 5px; }
  .sure legend { margin-bottom: 6px; }
  .sure label { position: relative; padding: 6px 4px; border: 1px solid var(--line); border-radius: 2px; background: var(--card); text-align: center; font-size: 13px; font-weight: 500; line-height: 1.35; color: var(--second); cursor: pointer; }
  .sure label:hover { border-color: var(--strong); color: var(--text); }
  .sure input { position: absolute; opacity: 0; }
  .sure small { display: block; font: 11px/15px var(--mono); color: var(--muted); }
  .sure label:has(:checked) { border-color: var(--accent); background: var(--focus); color: var(--text); }
  .sure label:has(:checked) small { color: var(--accent); }
  .sure label:has(:focus-visible) { outline: 1px solid var(--accent); outline-offset: 2px; }
  .way { display: flex; flex-wrap: wrap; gap: 4px 12px; padding: 0; list-style: none; }
  .way li { display: flex; align-items: center; }
  .way li + li::before { content: ""; width: 10px; height: 1px; margin-right: 12px; background: var(--strong); }
  .way button { min-height: 24px; padding: 0; border: 0; background: none; font: 12px/24px var(--mono); letter-spacing: 0.04em; color: var(--second); }
  .way button:not(:disabled):hover { color: var(--text); text-decoration: underline; }
  .way button:disabled { color: var(--muted); opacity: 1; }
  .way button[aria-current] { color: var(--accent); }
  .reply { padding: 12px 14px; border-left: 2px solid var(--busy); background: color-mix(in srgb, var(--busy) 7%, transparent); }
  .study .reply h3 { padding-top: 0; border-top: 0; color: var(--busy); }
  .reply p { font-size: 15.5px; line-height: 1.6; color: var(--text); }
  .reply[data-right="yes"], .reply[data-right="undefined"] { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 7%, transparent); }
  .study .reply[data-right="yes"] h3, .study .reply[data-right="undefined"] h3 { color: var(--accent); }
  .study-form .reply { margin-top: 12px; }
  .thinking { animation: thinking 1.4s ease-in-out infinite alternate; }
  @keyframes thinking { from { opacity: 0.55; } }
  .drawing { display: block; max-width: 100%; height: auto; }
  .examples { display: grid; grid-template-columns: fit-content(46%) 1fr; gap: 6px 18px; align-items: baseline; }
  .examples dt { font-size: 17px; line-height: 1.5; color: var(--text); white-space: pre-line; overflow-wrap: anywhere; }
  .examples dd { margin: 0; font-size: 14.5px; line-height: 1.5; color: var(--second); }
  .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .acts .end { margin-left: auto; }
  /* The way on stays in sight below a long lesson */
  .acts.stay { position: sticky; z-index: 1; bottom: 0; padding: 12px 0; margin-bottom: -12px; background: linear-gradient(transparent, var(--focus) 10px); }
  .oops { color: #ff8a7e; }
  .busy-text { color: var(--busy); }
  .verdict strong { display: block; font-weight: 600; color: var(--accent); }
  .verdict[data-score="2"] strong { color: var(--busy); }
  .verdict[data-score="1"] strong { color: #ff8a7e; }
  .study a { color: var(--accent); }
  .side { min-width: 0; display: grid; gap: 14px; }
  .meter { display: grid; grid-template-columns: 1fr 96px 40px; align-items: center; gap: 8px; font-size: 13px; line-height: 20px; color: var(--second); }
  .meter > :last-child { grid-column: 3; text-align: right; font: 12px/20px var(--mono); color: var(--text); white-space: nowrap; }
  .step[data-right="true"] > :last-child { color: var(--accent); }
  .step[data-right="false"] > :last-child { color: var(--second); }
  .meter.plainly { grid-template-columns: 1fr auto; }
  .meter.plainly > :last-child { grid-column: 2; }
  .track { height: 4px; background: var(--line); }
  .track i { display: block; height: 100%; background: var(--accent); }
  .card[data-look="due"] .track i { background: var(--due); }
  .jump { display: grid; grid-template-columns: 12px minmax(0, 1fr); justify-content: stretch; justify-items: start; gap: 1px 8px; width: 100%; min-height: 0; padding: 7px 9px; border-color: var(--line); background: var(--card); text-align: left; white-space: normal; line-height: 1.3; }
  .jump + .jump { margin-top: 5px; }
  .jump small { grid-column: 2; font: 11px/15px var(--mono); color: var(--muted); }
  .card.main .jump .glyph { color: var(--muted); }
  .card.main .jump[data-look="due"] .glyph { color: var(--due); }
  .card.main .jump[data-look="ready"] .glyph { color: var(--accent); }
  .card.main .jump[data-look="waiting"] .glyph { color: var(--inflow); }
  .card.main .jump:is([data-look="grading"], [data-look="writing"]) .glyph { color: var(--busy); }
  .jump:disabled { border-style: dashed; opacity: 1; color: var(--muted); }

  /* ---- Messages and dialogs ---- */
  .toast {
    position: fixed;
    z-index: 30;
    left: 50%;
    bottom: 48px;
    max-width: min(560px, calc(100vw - 32px));
    padding: 10px 16px;
    border: 1px solid var(--accent);
    border-radius: 2px;
    background: var(--focus);
    translate: -50% 0;
    overflow-wrap: anywhere;
  }
  .toast:empty { display: none; }
  .nothing { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; gap: 14px; padding: 24px; text-align: center; color: var(--second); }
  .nothing h1 { font-size: 24px; font-weight: 600; letter-spacing: -0.015em; color: var(--text); }
  dialog {
    margin: 7vh auto auto;
    width: min(480px, calc(100vw - 28px));
    max-height: 86vh;
    padding: 20px 22px;
    border: 1px solid var(--strong);
    border-top: 2px solid var(--accent);
    border-radius: 2px;
    background: var(--card);
    color: var(--text);
  }
  dialog::backdrop { background: rgba(3, 5, 8, 0.7); }
  dialog h2 { margin-bottom: 12px; font-size: 19px; font-weight: 600; letter-spacing: -0.01em; }
  dialog label { display: block; margin-top: 12px; }
  #aiGoes { margin-top: 8px; color: var(--muted); font-size: 13px; }
  dialog label select { display: block; width: 100%; min-height: 40px; padding: 8px 10px; border: 1px solid var(--line); border-radius: 2px; background: var(--card); font-size: 15px; }
  dialog label :is(input, textarea, select) { margin-top: 5px; font-family: "Space Grotesk", system-ui, sans-serif; letter-spacing: 0; text-transform: none; color: var(--text); }
  dialog .acts { margin-top: 18px; justify-content: flex-end; }
  /* The way on stays in sight while a long form scrolls behind it */
  dialog form .acts { position: sticky; z-index: 1; bottom: -20px; margin: 6px 0 -20px; padding: 12px 0 20px; background: var(--card); }
  dialog p { color: var(--second); }
  .found { margin: 8px 0 0; list-style: none; }
  .found button { justify-content: space-between; width: 100%; min-height: 38px; padding: 4px 11px; border-color: transparent; background: none; text-align: left; white-space: normal; }
  .found button:hover, .found button.on { border-color: var(--accent); background: var(--focus); }
  .folders { max-height: 240px; overflow-y: auto; }
  dialog summary { margin-top: 14px; cursor: pointer; }
  .sources { margin: 4px 0 0; padding-left: 18px; }
  .found small { font: 11px/16px var(--mono); color: var(--muted); white-space: nowrap; }
  .menu .caps { padding: 8px 11px 2px; }
  .menu hr { margin: 6px 4px; border: 0; border-top: 1px solid var(--line); }
  .menu button.two { flex-direction: column; align-items: flex-start; gap: 0; padding-top: 5px; padding-bottom: 5px; }
  .menu button small { max-width: 290px; overflow: hidden; font: 11px/16px var(--mono); color: var(--muted); text-overflow: ellipsis; white-space: nowrap; }
  dialog .field { margin-top: 14px; }
  dialog .hint { margin-top: 6px; font-size: 13.5px; line-height: 1.5; color: var(--muted); }
  dialog .hint.busy-text { color: var(--busy); }
  dialog .hint:empty { display: none; }
  .path { display: flex; align-items: center; gap: 10px; margin-top: 6px; padding: 7px 7px 7px 12px; border: 1px solid var(--strong); border-radius: 2px; background: var(--bg); }
  .path > span { flex: 1; min-width: 0; font: 13px/19px var(--mono); overflow-wrap: anywhere; }
  .path > button { flex: none; }
  .rows { list-style: none; }
  .rows li { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin: 4px 0; padding: 2px 2px 2px 12px; border: 1px solid var(--line); font: 13px/19px var(--mono); overflow-wrap: anywhere; }
  .points { margin: 6px 0 0 18px; color: var(--second); }
  .points li { margin-top: 2px; }
  .status { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 14px; padding: 12px; border: 1px solid var(--strong); border-radius: 2px; background: var(--bg); }
  .status p { flex: 1; min-width: 200px; margin: 0; color: var(--text); }
  .status progress { order: 3; flex-basis: 100%; height: 6px; accent-color: var(--accent); }
  dialog [hidden] { display: none; }
  dialog > .acts { margin-top: 14px; }
  .keys { display: grid; grid-template-columns: auto 1fr; gap: 9px 18px; }
  .keys dd { color: var(--second); }
  .keys kbd { padding: 1px 6px; border: 1px solid var(--strong); border-radius: 2px; color: var(--text); }

  @media (max-width: 1180px) {
    .legend { display: none; }
  }
  @media (max-width: 760px) {
    .bar { padding: 0 10px 0 14px; gap: 6px; }
    .brand, .crumbs > :not(:first-child), .waiting-pill span { display: none; }
    .bar button { padding: 0 9px; }
    .now .phone { display: inline; }
    .sure { grid-template-columns: repeat(2, 1fr); }
  }
  @media (pointer: coarse) {
    .bar { height: 54px; }
    .foot { height: 50px; }
    .bar button, .acts button, .shut { min-height: 40px; }
    .zoom button { width: 42px; min-height: 40px; }
    .shut { top: 6px; right: 12px; }
    .jump { min-height: 44px; }
    .shut kbd { display: none; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation: none !important; transition: none !important; }
    .lines .lit .pulse { display: none; }
  }
</style>
</head>
<body>
<span class="reg"></span><span class="reg"></span><span class="reg"></span><span class="reg"></span>
<header class="bar">
  <span class="brand">Mnemosyne</span>
  <nav class="crumbs" id="crumbs" aria-label="Where you are"></nav>
  <button type="button" class="waiting-pill plain" id="waitingBtn" popovertarget="waitingInfo" hidden></button>
  <button type="button" class="go due" id="goDue"></button>
  <button type="button" class="go ready" id="goReady"></button>
  <button type="button" class="plain" popovertarget="menu">Menu</button>
</header>
<div class="menu" id="waitingInfo" popover>
</div>
<div class="menu" id="menu" popover>
  <button type="button" data-do="find">Find an idea <kbd>/</kbd></button>
  <button type="button" data-do="topic">New topic</button>
  <p class="caps">Settings</p>
  <button type="button" class="two" data-do="home" id="homeItem">Folders<small></small></button>
  <button type="button" class="two" data-do="ai" id="aiItem" hidden>AI teacher<small></small></button>
  <button type="button" class="two" data-do="meaning" id="meaningItem" hidden>My notes in lessons<small></small></button>
  <hr>
  <button type="button" data-do="canvas">Export to an Obsidian canvas</button>
  <button type="button" data-do="keys">Keyboard shortcuts <kbd>?</kbd></button>
</div>

<main class="stage" id="stage" aria-label="Your knowledge graph">
  <canvas class="grid" id="grid" aria-hidden="true"></canvas>
</main>
<footer class="foot">
  <div class="now" id="now"></div>
  <div class="legend" id="legend" aria-hidden="true"></div>
  <div class="zoom">
    <button type="button" id="zoomOut" aria-label="Zoom out">−</button>
    <output id="zoomNow" aria-live="off"></output>
    <button type="button" id="zoomIn" aria-label="Zoom in">+</button>
  </div>
</footer>
<div class="toast" id="toast" role="status"></div>

<dialog id="findBox" aria-label="Find an idea">
  <input type="text" id="findText" placeholder="Find a topic or an idea you have reached" autocomplete="off" aria-label="Find">
  <ul class="found" id="found"></ul>
</dialog>
<dialog id="topicBox" aria-labelledby="topicHead">
  <form method="dialog" id="topicForm">
    <h2 id="topicHead">New topic</h2>
    <p id="topicHow"></p>
    <label>What do you want to learn?<input type="text" id="topicTitle" required autocomplete="off"></label>
    <label>What do you want to be able to do with it?<textarea id="topicGoal" rows="2" placeholder="For example: run my own web app on a server"></textarea></label>
    <label>What do you know about it already?<textarea id="topicKnow" rows="2" placeholder="Leave it empty to start from zero"></textarea></label>
    <p class="oops" id="topicOops"></p>
    <div class="acts">
      <button type="button" class="plain" data-close>Cancel</button>
      <button type="submit" class="primary" id="topicGo">Create topic</button>
    </div>
  </form>
</dialog>
<dialog id="homeBox" aria-labelledby="homeHead">
  <form method="dialog" id="homeForm">
    <h2 id="homeHead">Where your notes are saved</h2>
    <p>Mnemosyne writes its notes in one folder named Mnemosyne. It does not change your other notes.</p>
    <p class="caps field">Mnemosyne folder</p>
    <div class="path">
      <span id="homeShow"></span>
      <button type="button" id="homeChoose">Choose folder…</button>
    </div>
    <p class="hint">Choose the folder that will contain it. For example, choose “Areas” and you get “Areas/Mnemosyne”.</p>
    <p class="hint" id="homeVault"></p>
    <p class="hint busy-text" id="homeMoves" hidden>When you save, your Mnemosyne folder and everything in it moves there.</p>
    <details id="homeMore">
      <summary>Advanced: progress data and private folders</summary>
      <label>Progress data: schedules, answers and grades<select id="homeData">
        <option value="notes">With my notes (recommended)</option>
        <option value="folder">In another folder</option>
        <option value="sqlite">In an SQLite database file</option>
        <option value="postgresql">On a PostgreSQL server</option>
      </select></label>
      <div class="path" id="homeAtPath">
        <span id="homeAtShow"></span>
        <button type="button" id="homeAtChoose"></button>
      </div>
      <label id="homeAtRow">Database address<input id="homeAt" type="password" autocomplete="off" spellcheck="false" placeholder="postgresql://user:password@host/name"></label>
      <p class="hint">A change copies the data. The old copy stays.</p>
      <p class="caps field">Private folders: Mnemosyne never opens these</p>
      <ul class="rows" id="homePrivate"></ul>
      <button type="button" id="homeAddPrivate">Add folder…</button>
      <p class="caps field">Note files</p>
      <p class="hint">Only needed if a Mnemosyne note is damaged or missing. It writes the notes, maps and canvases again from your saved progress. The AI is not used, and what you wrote under “My notes” stays.</p>
      <button type="button" id="homeRebuild">Rebuild note files</button>
      <p class="hint" id="homeRebuilt" role="status"></p>
    </details>
    <p class="hint busy-text" id="homeWait" role="status"></p>
    <p class="oops" id="homeOops" role="alert"></p>
    <div class="acts">
      <button type="button" class="plain" data-close id="homeNo">Cancel</button>
      <button type="submit" class="primary" id="homeGo">Save</button>
    </div>
  </form>
</dialog>
<dialog id="pickBox" aria-labelledby="pickHead">
  <h2 id="pickHead">Choose a folder</h2>
  <p class="mono" id="pickAt"></p>
  <ul class="found folders" id="pickList"></ul>
  <p class="oops" id="pickOops" role="alert"></p>
  <div class="acts">
    <button type="button" class="plain" data-close>Cancel</button>
    <button type="button" class="primary" id="pickGo">Use this folder</button>
  </div>
</dialog>
<dialog id="aiBox" aria-labelledby="aiHead">
  <form method="dialog" id="aiForm">
    <h2 id="aiHead">Which AI teaches you?</h2>
    <p>It plans topics, writes lessons and grades your answers.</p>
    <label>AI service<select id="aiPick"></select></label>
    <p class="hint" id="aiGoes"></p>
    <label id="aiUrlRow">Address of the service<input id="aiUrl" type="text" inputmode="url" autocomplete="off" spellcheck="false" placeholder="the address that the service gives"></label>
    <label id="aiKeyRow">API key<input id="aiKey" type="password" autocomplete="off"></label>
    <label>Model<select id="aiModel"></select></label>
    <label id="aiOtherRow">Name of the model<input id="aiOther" type="text" autocomplete="off" spellcheck="false"></label>
    <p class="hint" id="aiList" role="status"></p>
    <button type="button" class="plain" id="aiUrlShow">Use another address</button>
    <p class="oops" id="aiOops" role="alert"></p>
    <div class="acts">
      <button type="button" class="plain" data-close>Cancel</button>
      <button type="submit" class="primary" id="aiGo">Use this AI</button>
    </div>
  </form>
</dialog>
<dialog id="meaningBox" aria-labelledby="meaningHead">
  <form method="dialog" id="meaningForm">
    <h2 id="meaningHead">Use my notes in lessons</h2>
    <p>Mnemosyne finds your notes and ideas about the same subject, even with other words or in another language.</p>
    <p class="caps field">When this is on</p>
    <ul class="points">
      <li>Lessons can use your notes, and say which ones.</li>
      <li>A new topic builds on what you already learned.</li>
      <li>Ideas that are easy to confuse are reviewed one after the other.</li>
    </ul>
    <p class="hint">For example, a lesson about Docker can use a note you wrote in Portuguese about keeping the data of a container.</p>
    <div class="status" id="meaningReady">
      <p id="meaningReadyText" role="status"></p>
      <progress id="meaningProgress" max="1" value="0"></progress>
      <button type="button" id="meaningGet"></button>
    </div>
    <p class="hint" id="meaningGoes"></p>
    <details id="meaningMore">
      <summary>Advanced</summary>
      <label>Model that compares texts runs<select id="meaningKind"></select></label>
      <label id="meaningUrlRow">Address<input id="meaningUrl" type="text" inputmode="url" autocomplete="off" spellcheck="false"></label>
      <label id="meaningKeyRow">API key<input id="meaningKey" type="password" autocomplete="off"></label>
      <label>Model<select id="meaningModel"></select></label>
      <label id="meaningOtherRow">Name of the model<input id="meaningOther" type="text" autocomplete="off" spellcheck="false"></label>
      <label>Where the index is kept<select id="meaningStoreKind">
        <option value="">A file on this computer (recommended)</option>
        <option value="qdrant">A Qdrant server</option>
        <option value="postgresql">PostgreSQL with pgvector</option>
      </select></label>
      <label id="meaningStoreRow"><span id="meaningStoreName"></span><input id="meaningStore" type="text" autocomplete="off" spellcheck="false"></label>
      <label id="meaningStoreKeyRow">Its API key, if it asks for one<input id="meaningStoreKey" type="password" autocomplete="off"></label>
    </details>
    <p class="oops" id="meaningOops" role="alert"></p>
    <p class="hint" id="meaningOffNote">Turning it off deletes the search index. Your notes and the model stay.</p>
    <div class="acts">
      <button type="button" class="plain" data-close>Close</button>
      <button type="button" class="plain" id="meaningOff">Turn off</button>
      <button type="submit" class="primary" id="meaningGo">Turn on</button>
    </div>
  </form>
</dialog>
<dialog id="keysBox" aria-labelledby="keysHead">
  <h2 id="keysHead">Keyboard shortcuts</h2>
  <dl class="keys">
    <dt><kbd>N</kbd> or <kbd>Alt N</kbd></dt><dd>Go to the next review, or the next new idea</dd>
    <dt><kbd>Ctrl Enter</kbd></dt><dd>Commit your answer</dd>
    <dt><kbd>Alt 1</kbd> to <kbd>Alt 4</kbd></dt><dd>Choose how sure you are</dd>
    <dt><kbd>Arrows</kbd></dt><dd>Move between connected ideas</dd>
    <dt><kbd>Enter</kbd></dt><dd>Open an idea</dd>
    <dt><kbd>Esc</kbd></dt><dd>Go one step out: idea, topic, all topics</dd>
    <dt><kbd>+</kbd> and <kbd>−</kbd></dt><dd>Zoom</dd>
    <dt><kbd>/</kbd></dt><dd>Find an idea</dd>
  </dl>
  <div class="acts"><button type="button" data-close>Close</button></div>
</dialog>

<script>
function mapLayout(nodes) {
  const byId = new Map(nodes.map(n => [n.id, n]));
  const requires = n => (n.requires || []).filter(r => byId.has(r) && r !== n.id);
  const depth = new Map();
  const depthOf = (id, seen) => {
    if (depth.has(id)) return depth.get(id);
    if (seen.has(id)) return 0;
    const next = new Set(seen).add(id);
    const d = Math.max(-1, ...requires(byId.get(id)).map(r => depthOf(r, next))) + 1;
    depth.set(id, d);
    return d;
  };
  nodes.forEach(n => depthOf(n.id, new Set()));

  const cells = new Map();
  const columns = [];
  const addCell = (key, col, real) => {
    if (cells.has(key)) return cells.get(key);
    const cell = { key, col, real, near: [], y: 0 };
    cells.set(key, cell);
    (columns[col] = columns[col] || []).push(cell);
    return cell;
  };
  nodes.forEach(n => addCell(n.id, depth.get(n.id), true));
  const edges = [];
  nodes.forEach(n => requires(n).forEach(r => {
    const lanes = [];
    let last = cells.get(r);
    for (let c = depth.get(r) + 1; c <= depth.get(n.id); c++) {
      const cell = c === depth.get(n.id) ? cells.get(n.id) : addCell(r + '>' + c, c, false);
      if (!last.near.includes(cell)) { last.near.push(cell); cell.near.push(last); }
      if (!cell.real) lanes.push(cell);
      last = cell;
    }
    edges.push({ from: r, to: n.id, lanes });
  }));
  const contrasts = [];
  nodes.forEach(n => (n.contrasts || []).forEach(c => {
    const known = contrasts.some(e => (e.from === c && e.to === n.id) || (e.from === n.id && e.to === c));
    if (byId.has(c) && c !== n.id && !known) contrasts.push({ from: n.id, to: c, lanes: [], contrast: true });
  }));

  // Fewer crossings: sort each column by the average place of what it is linked to
  const room = (a, b) => (a.real ? 0.5 : 0.18) + (b.real ? 0.5 : 0.18);
  const stack = col => {
    let y = 0;
    col.forEach((c, i) => { if (i) y += room(col[i - 1], c); c.y = y; });
    col.forEach(c => { c.y -= y / 2; });
  };
  columns.forEach(stack);
  const crossings = () => {
    let count = 0;
    columns.slice(0, -1).forEach((col, i) => {
      const lines = col.flatMap(a => a.near.filter(b => b.col === i + 1).map(b => [a.y, b.y]));
      lines.forEach((p, k) => lines.slice(k + 1).forEach(q => { if ((p[0] - q[0]) * (p[1] - q[1]) < 0) count++; }));
    });
    return count;
  };
  let best = Infinity;
  let bestOrder = columns.map(c => c.slice());
  for (let pass = 0; pass < 24 && best > 0; pass++) {
    const found = crossings();
    if (found < best) { best = found; bestOrder = columns.map(c => c.slice()); }
    const forward = pass % 2 === 0;
    (forward ? columns : columns.slice().reverse()).forEach(col => {
      const wish = new Map(col.map(c => {
        const near = c.near.filter(o => (forward ? o.col < c.col : o.col > c.col));
        return [c, near.length ? near.reduce((s, o) => s + o.y, 0) / near.length : c.y];
      }));
      col.sort((a, b) => wish.get(a) - wish.get(b));
      stack(col);
    });
  }
  bestOrder.forEach((order, i) => { columns[i] = order; stack(order); });

  // Move cards towards what they are linked to, but never closer together than they need
  for (let pass = 0; pass < 30; pass++) {
    columns.forEach(col => {
      const wish = col.map(c => (c.near.length ? c.near.reduce((s, o) => s + o.y, 0) / c.near.length : c.y));
      const y = wish.slice();
      for (let i = 1; i < y.length; i++) y[i] = Math.max(y[i], y[i - 1] + room(col[i - 1], col[i]));
      const shift = wish.reduce((s, w, i) => s + w - y[i], 0) / y.length;
      col.forEach((c, i) => { c.y = y[i] + shift; });
    });
  }
  const all = [...cells.values()];
  const top = Math.min(...all.map(c => c.y - 0.5));
  const rows = Math.max(...all.map(c => c.y + 0.5)) - top;
  all.forEach(c => { c.y -= top; });
  return { cells, edges: edges.concat(contrasts), cols: columns.length, rows };
}


const $ = id => document.getElementById(id);
const make = (tag, cls, text) => {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text) el.textContent = text;
  if (tag === 'button') el.type = 'button';
  return el;
};
const svgEl = tag => document.createElementNS('http://www.w3.org/2000/svg', tag);
const mix = (a, b, t) => a + (b - a) * t;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const smooth = v => { const c = clamp(v, 0, 1); return c * c * (3 - 2 * c); };
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
const day = iso => {
  const d = new Date(`${iso}T12:00:00`);
  const year = d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric';
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year });
};
const STATUS = { due: 'Review due', ready: 'Ready to learn', known: 'Remembered', learning: 'Learning', waiting: 'Waiting for grading', grading: 'Being graded', writing: 'Lesson on its way', locked: 'Not reached yet' };
const SURE = [['Guessing', '25%'], ['Half unsure', '50%'], ['Fairly sure', '70%'], ['Certain', '90%']];

// One small sign for each state, so that colour is never the only difference
const GLYPHS = {
  due: 'M6 1 11 6 6 11 1 6Z M6 4v2.6 M6 7.7v.6',
  ready: 'M6 1.6 11 10.4H1Z',
  known: 'M6 1.2a4.8 4.8 0 1 0 .01 0Z M6 4.4a1.6 1.6 0 1 0 .01 0Z',
  learning: 'M6 1.2a4.8 4.8 0 1 0 .01 0Z',
  waiting: 'M3.6 1.5H1.3v9h2.3 M8.4 1.5h2.3v9H8.4 M4.4 6h3.2',
  grading: 'M3.6 1.5H1.3v9h2.3 M8.4 1.5h2.3v9H8.4 M4.4 6h3.2',
  writing: 'M1.5 10.5l.7-2.8L8.4 1.5l2.1 2.1L4.3 9.8Z',
  locked: 'M2.5 6h7',
};
const glyph = look => {
  const svg = svgEl('svg');
  svg.setAttribute('class', 'glyph');
  svg.setAttribute('viewBox', '0 0 12 12');
  svg.setAttribute('aria-hidden', 'true');
  const path = svgEl('path');
  path.setAttribute('d', GLYPHS[look]);
  svg.appendChild(path);
  return svg;
};
// Reviews come due near 90%, so the last 15% is spread over the whole scale
const strength = memory => clamp(((memory || 0) - 0.85) / 0.15, 0, 1);
const bars = level => {
  const box = make('span', 'bars');
  for (let k = 0; k < 5; k++) {
    const bar = make('i', k < Math.max(1, Math.round(level * 5)) ? 'on' : '');
    bar.style.height = `${3 + k * 2}px`;
    box.appendChild(bar);
  }
  return box;
};

const stateOf = nd => (nd.waiting ? (nd.grading ? 'grading' : 'waiting') : nd.status === 'ready' && nd.writing ? 'writing' : nd.status);
const VERDICT = { 1: 'Not right yet', 2: 'Partly right', 3: 'Right', 4: 'Right' };
const LEVEL = {
  explain: ['Explain', 'Say how it works'],
  use: ['Use', 'Apply the idea to something new'],
  judge: ['Judge', 'Decide what is right, and say why'],
};
const STEP = { problem: 'Problem', missed: 'What was missing', idea: 'Idea', together: 'Together', question: 'Question' };
const owes = nd => !nd.waiting && !nd.writing && (nd.status === 'due' || nd.status === 'ready');
const keyOf = (slug, id) => `${slug}/${id}`;

async function api(path, body) {
  const res = await fetch(path, body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok || data.error) throw new Error(data.error || `The dock answered ${res.status}`);
  return data;
}

let toastTimer = 0;
function toast(text, ms = 5000) {
  $('toast').textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('toast').textContent = ''; }, ms);
}

// What the learner has typed but not committed. It survives closing the card and reloading.
const drafts = {
  all: (() => { try { return JSON.parse(sessionStorage.getItem('mnemosyne-drafts')) || {}; } catch (e) { return {}; } })(),
  get(key) { return this.all[key] || {}; },
  set(key, part) { this.all[key] = { ...this.all[key], ...part }; this.save(); },
  drop(key) { delete this.all[key]; this.save(); },
  save() { try { sessionStorage.setItem('mnemosyne-drafts', JSON.stringify(this.all)); } catch (e) {} },
};

// ---- The canvas ----
// One camera over one large plane. Every topic owns a region as big as the window, so
// zooming out from a region shows all topics, and zooming into a card opens it for study.

const dock = {
  world: { topics: [], queue: [], waiting: 0 },
  rev: null,
  regions: new Map(),
  items: new Map(),
  stage: { w: 0, h: 0 },
  cam: { x: 0, y: 0, z: 1 },
  aim: { x: 0, y: 0, z: 1 },
  far: 1,        // the zoom that shows all topics
  focus: null,   // the item that opens as the zoom grows
  hover: null,
  opened: null,
  then: null,    // the second half of a long jump
  land: null,    // the card that gets the keyboard focus once it has a title
  write: false,  // put the cursor in the answer once the card is open
  frame: 0,
  last: 0,
  started: false,
  calm: window.matchMedia('(prefers-reduced-motion: reduce)'),
  el: $('stage'),
  grid: $('grid').getContext('2d'),
  lens: { x: 0, y: 0, on: false, power: 0 },   // the ring around the mouse
  inward: true,  // the direction of the last zoom
  pointed: false, // the mouse chose the hovered card, not the keyboard
  shown: null,
  again: 0,

  // ---- Data ----

  async load() {
    const world = await api('/api/world');
    const first = !this.started;
    const before = new Map([...this.items].map(([k, i]) => [k, i.nd]));
    this.busy = Object.fromEntries(this.world.topics.map(t => [t.slug, { planning: t.planning, writing: t.nodes.some(n => n.writing) }]));
    this.world = world;
    const item = (id, value) => { $(id).querySelector('small').textContent = value; };
    item('homeItem', world.where.folder);
    $('aiItem').hidden = !world.ai;
    if (world.ai) item('aiItem', world.ai.model ? `${world.ai.title}, ${world.ai.model}` : world.ai.title);
    $('meaningItem').hidden = !world.meaning;
    if (world.meaning) item('meaningItem', world.meaning.on ? 'On' : 'Off');
    this.rev = world.rev;
    this.sync();
    if (first) this.start();
    else this.report(before);
    this.hud();
    this.wake();
  },

  // Bring regions and cards in line with the data. Cards that stay are kept, with what is typed in them.
  sync() {
    const { topics } = this.world;
    let moved = topics.length !== this.regions.size;
    [...this.regions.keys()].filter(s => !topics.some(t => t.slug === s)).forEach(s => {
      this.regions.get(s).items.forEach(i => this.items.delete(i.key));
      this.regions.get(s).el.remove();
      this.regions.delete(s);
      moved = true;
    });
    topics.forEach(topic => {
      let region = this.regions.get(topic.slug);
      if (!region) { region = this.makeRegion(topic); moved = true; }
      region.topic = topic;
      const shape = JSON.stringify(topic.nodes.map(n => [n.id, n.requires, n.contrasts]));
      if (shape !== region.shape) { region.shape = shape; this.layRegion(region); moved = true; }
      topic.nodes.forEach(nd => this.fill(this.items.get(keyOf(topic.slug, nd.id)), nd));
      this.paintLines(region);
      this.signRegion(region);
    });
    if (this.focus) this.sideOf(this.focus);
    let empty = this.el.querySelector('.nothing');
    if (empty) empty.remove();
    if (!topics.length) {
      empty = make('div', 'nothing');
      const add = make('button', 'primary', 'New topic');
      add.onclick = () => openTopicBox();
      empty.append(make('h1', '', 'Your graph is empty'), make('p', '', 'Start with something you want to learn.'), add);
      this.el.appendChild(empty);
    }
    if (moved && this.stage.w) this.measure(true);
  },

  makeRegion(topic) {
    const el = make('section', 'region');
    el.setAttribute('aria-label', topic.title);
    const ground = make('div', 'ground');
    const lines = svgEl('svg');
    lines.setAttribute('class', 'lines');
    lines.setAttribute('aria-hidden', 'true');
    const sign = make('button', 'sign');
    ground.dataset.region = sign.dataset.region = topic.slug;
    const blank = make('div', 'blank');
    el.append(ground, lines, sign, blank);
    this.el.appendChild(el);
    const region = { slug: topic.slug, topic, el, ground, sign, svg: lines, blank, items: [], lines: [], layout: null, x: 0, y: 0 };
    this.regions.set(topic.slug, region);
    return region;
  },

  layRegion(region) {
    const { nodes, slug } = region.topic;
    const ids = new Set(nodes.map(n => n.id));
    region.items.filter(i => !ids.has(i.id)).forEach(i => { i.card.remove(); this.items.delete(i.key); });
    region.lines.forEach(l => l.group.remove());
    region.lines = [];
    region.items = [];
    region.layout = nodes.length ? mapLayout(nodes) : null;
    if (!region.layout) return;
    nodes.forEach(nd => {
      const key = keyOf(slug, nd.id);
      const item = this.items.get(key) || this.makeItem(region, nd, key);
      item.keep = !item.fresh;
      item.cell = region.layout.cells.get(nd.id);
      item.needs = [];
      item.unlocks = [];
      item.contrasts = [];
      region.items.push(item);
    });
    region.layout.edges.forEach(e => {
      const a = this.items.get(keyOf(slug, e.from));
      const b = this.items.get(keyOf(slug, e.to));
      if (e.contrast) { a.contrasts.push(b); b.contrasts.push(a); }
      else { a.unlocks.push(b); b.needs.push(a); }
      const group = svgEl('g');
      ['base', 'glow', 'wire', 'pulse'].forEach(name => {
        const path = svgEl('path');
        path.setAttribute('class', name);
        if (name !== 'base') path.setAttribute('pathLength', '100');
        group.appendChild(path);
      });
      region.svg.appendChild(group);
      region.lines.push({ a, b, lanes: e.lanes, contrast: !!e.contrast, group });
    });
  },

  makeItem(region, nd, key) {
    const card = make('article', 'card');
    card.dataset.key = key;
    const inner = make('div', 'inner');
    const head = make('div', 'head');
    const title = make('button', 'title');
    title.tabIndex = -1;
    const peek = make('p', 'peek');
    const brief = make('div', 'brief');
    const study = make('div', 'study');
    inner.append(head, title, peek, brief, study);
    const shut = make('button', 'shut', 'Back');
    shut.appendChild(make('kbd', '', 'Esc'));
    shut.setAttribute('aria-label', 'Back to the topic');
    shut.onclick = () => this.out();
    card.append(inner, shut);
    region.el.appendChild(card);
    const item = { key, id: nd.id, region, nd: null, card, inner, head, title, peek, brief, study, side: make('aside', 'side'), near: '', lines: null, x: 0, y: 0, dx: 0, dy: 0, w: 0, h: 0, alpha: 1, fresh: true, seen: '' };
    this.items.set(key, item);
    return item;
  },

  // What a closed card still needs: the ideas in front of it, answered right
  opensWhen(item) {
    const missing = item.needs.map(i => this.dataOf(i)).filter(n => !n.passed);
    const todo = missing.filter(n => !n.waiting);
    if (!missing.length) return 'Further along this path';
    if (!todo.length) return `Opens when your ${missing.length > 1 ? 'answers are' : 'answer is'} graded right`;
    const named = todo.find(n => n.title);
    return named ? `Opens when you get this right: ${named.title}${todo.length > 1 ? `, and ${todo.length - 1} more` : ''}` : 'Further along this path';
  },

  fill(item, nd) {
    const opens = nd.status === 'locked' ? this.opensWhen(item) : '';
    const seen = JSON.stringify([nd, opens]);
    if (seen === item.seen) return;
    // The answer that was just committed here has its grade: show it first
    const justGraded = item.nd && (item.nd.waiting || item.sent) && !nd.waiting && nd.graded;
    item.judged = this.opened === item && !!(justGraded || (item.judged && nd.graded));
    const retry = item.again && item.nd.status === 'learning' && nd.status === 'learning' && !nd.waiting;
    if (!retry) item.again = false;
    // A lesson goes on while other things change around it
    const lesson = item.lesson && item.nd.status === nd.status && !nd.waiting && !nd.writing && !item.nd.writing;
    if (!lesson) item.lesson = null;
    const answerSpot = item.nd && (retry || lesson || (owes(item.nd) && owes(nd) && item.nd.probe === nd.probe));
    item.seen = seen;
    item.nd = nd;
    const as = stateOf(nd);
    item.card.dataset.look = as;
    item.card.dataset.writing = nd.writing || '';
    const learned = as === 'known' || as === 'learning';
    const level = strength(nd.memory);
    item.card.style.setProperty('--fill', `${learned ? Math.round(16 + 54 * level) : 0}%`);
    const name = make('span', 'name', nd.title);
    item.title.replaceChildren(glyph(as), name);
    if (nd.memory !== null && nd.memory !== undefined && !nd.waiting) item.title.appendChild(bars(level));
    item.lines = null;
    item.brief.high = undefined;
    item.study.high = undefined;
    item.title.setAttribute('aria-label', nd.title ? `${nd.title}, ${STATUS[as]}` : STATUS.locked);
    item.title.setAttribute('aria-disabled', as === 'locked');
    item.head.replaceChildren(glyph(as), make('b', '', STATUS[as]), make('span', 'where', item.region.topic.title));
    if (item.title.querySelector('.bars')) {
      const chance = make('span', 'chance', `${Math.round(nd.memory * 100)}%`);
      chance.title = 'The chance that you remember this now';
      item.head.appendChild(chance);
    }
    item.peek.textContent = (owes(nd) ? nd.probe : nd.claim) || '';
    item.when = '';
    if (as === 'locked') {
      item.when = opens;
      name.textContent = `${item.when}.`;
    } else if (nd.due && !nd.waiting) item.when = as === 'due' ? `Due since ${day(nd.due)}` : `Next review ${day(nd.due)}`;
    else if (as === 'writing') item.when = `${who()} is writing it`;
    else item.when = nd.grading ? `${who()} is grading` : nd.waiting ? (this.world.grader ? 'Not graded yet' : 'Run /review in Claude Code') : 'New idea';
    item.brief.replaceChildren(...(as === 'locked' ? [] : [make('span', '', item.when)]));
    if (as !== 'locked') item.brief.appendChild(make('span', 'links', [item.needs.length && `←${item.needs.length}`, item.unlocks.length && `${item.unlocks.length}→`].filter(Boolean).join(' ')));
    // A card that is being answered keeps its form when only its dates change
    if (!answerSpot) { item.study.replaceChildren(); if (this.opened === item || this.focus === item) this.studyCard(item); }
    if (justGraded && item.judged) item.study.querySelector('.primary').focus({ preventScroll: true });
  },

  dataOf(item) { return item.region.topic.nodes.find(n => n.id === item.id); },

  paintLines(region) {
    region.lines.forEach(l => {
      const a = this.dataOf(l.a).status;
      const b = this.dataOf(l.b).status;
      const later = b === 'locked' || a === 'locked';
      const walked = !later && b !== 'ready';
      l.gone = l.contrast && (later || l.a.needs.includes(l.b) || l.b.needs.includes(l.a));
      l.look = l.contrast ? 'contrast' : later ? 'later' : walked ? 'walked' : '';
      l.seen = null;
    });
  },

  signRegion(region) {
    const { topic, sign, blank } = region;
    const count = f => topic.nodes.filter(f).length;
    const due = count(n => stateOf(n) === 'due');
    const ready = count(n => stateOf(n) === 'ready');
    const learned = count(n => ['due', 'known', 'learning'].includes(n.status));
    sign.replaceChildren(make('strong', '', topic.title));
    const facts = make('span');
    if (due) facts.append(make('span', 'due', `${due} due`), ' · ');
    if (ready) facts.append(make('span', 'ready', `${ready} ready`), ' · ');
    const writing = count(n => n.writing);
    if (topic.planning) facts.append(make('span', 'busy', `${who()} is planning it`));
    else facts.append(topic.nodes.length ? `${learned} of ${topic.nodes.length} learned` : 'Not planned yet');
    if (writing) facts.append(' · ', make('span', 'busy', `${plural(writing, 'lesson', 'lessons')} on the way`));
    sign.appendChild(facts);
    blank.replaceChildren();
    if (topic.error) blank.append(make('p', '', 'This topic could not be read.'), make('code', '', topic.error));
    else if (topic.planning) blank.append(make('strong', '', `${who()} is planning your topic`), make('p', '', 'It looks for the ideas you need and puts them in order. This takes about half a minute. You can go on studying something else.'));
    else if (!topic.nodes.length) {
      blank.append(make('strong', '', topic.problem ? 'The plan was not finished' : 'No ideas here yet'));
      if (topic.problem) blank.append(make('p', '', topic.problem));
      if (this.world.grader) {
        const plan = make('button', 'primary', topic.problem ? 'Try again' : `Plan it with ${who()}`);
        plan.onclick = () => this.plan(topic.slug);
        blank.append(plan);
      } else blank.append(make('p', '', noAi('so it cannot plan the topic.')));
    }
    blank.classList.toggle('busy', !!topic.planning);
    blank.hidden = !!topic.nodes.length;
  },

  // Say what changed since the last load, and let the cards that opened light up
  report(before) {
    const now = [...this.items.values()].filter(i => before.has(i.key));
    const grown = now.filter(i => before.get(i.key).status === 'locked' && i.nd.status !== 'locked');
    const graded = now.filter(i => before.get(i.key).waiting && !i.nd.waiting);
    grown.concat(graded).forEach(i => {
      i.card.classList.remove('grown');
      void i.card.offsetWidth;
      i.card.classList.add('grown');
    });
    const say = [];
    // A topic was planned, or its last lesson arrived
    this.world.topics.forEach(t => {
      const old = this.busy && this.busy[t.slug];
      if (!old) return;
      const writing = t.nodes.some(n => n.writing);
      if (old.planning && t.nodes.length) say.push(`“${t.title}” is planned: ${plural(t.nodes.length, 'idea', 'ideas')}. The first lessons are being written.`);
      else if (old.writing && !writing) say.push(t.problem ? `Some lessons of “${t.title}” were not written. ${t.problem}` : `All lessons of “${t.title}” are ready.`);
      else if (old.planning && t.problem) say.push(`“${t.title}” was not planned. ${t.problem}`);
    });
    const only = graded.length === 1 && graded[0].nd;
    if (only) say.push(`“${only.title}”: ${only.graded ? VERDICT[only.graded.score].toLowerCase() : 'graded'}${only.due ? `, next review ${day(only.due)}` : ''}.`);
    else if (graded.length) say.push(`${graded.length} answers are graded.`);
    if (grown.length === 1) say.push(`New on your graph: ${grown[0].nd.title}.`);
    else if (grown.length) say.push(`${grown.length} new ideas on your graph: ${grown.map(i => i.nd.title).join(', ')}.`);
    if (say.length) toast(say.join(' '), 9000);
  },

  start() {
    this.started = true;
    this.measure(true);
    const [slug, id] = location.hash.slice(1).split('/').map(decodeURIComponent);
    const item = this.items.get(keyOf(slug, id));
    const region = this.regions.get(slug) || (this.regions.size === 1 ? this.regions.values().next().value : null);
    if (item && item.nd.status !== 'locked') { this.focus = item; this.studyCard(item); this.write = owes(item.nd); this.aim = this.viewOf(item); }
    else this.aim = region ? this.topicView(region) : this.worldView();
    this.cam = { ...this.aim };
  },

  // ---- Places and views ----

  measure(moved) {
    const { clientWidth: w, clientHeight: h } = this.el;
    if (!w || !h) return;
    const here = this.region();
    const old = here && { x: here.x, y: here.y };
    const wide = this.aim.z < 0.85;
    const resized = w !== this.stage.w || h !== this.stage.h;
    if (!resized && !moved) return;
    this.stage = { w, h };
    const sharp = Math.min(2, window.devicePixelRatio || 1);
    const { canvas } = this.grid;
    if (canvas.width !== Math.round(w * sharp) || canvas.height !== Math.round(h * sharp)) {
      canvas.width = Math.round(w * sharp);
      canvas.height = Math.round(h * sharp);
    }
    const list = [...this.regions.values()];

    // All topics: the grid that gives each region the most room, with its name above it
    const edge = 28;
    const gap = 34;
    const sign = 58;
    let best = { z: 0, cols: 1 };
    for (let cols = 1; cols <= Math.max(1, list.length); cols++) {
      const rows = Math.ceil(list.length / cols) || 1;
      const z = Math.min((w - edge * 2 - gap * (cols - 1)) / cols / w, (h - edge - 20 - (sign + gap) * rows + gap) / rows / h, 0.72);
      if (z > best.z) best = { z, cols, rows };
    }
    const z = this.far = Math.max(0.05, best.z);
    const rows = best.rows || 1;
    const left = (w - best.cols * w * z - (best.cols - 1) * gap) / 2;
    const top = Math.max(8, (h - rows * (h * z + sign) - (rows - 1) * gap) / 2);
    list.forEach((r, i) => {
      r.x = (left + (i % best.cols) * (w * z + gap)) / z;
      r.y = (top + sign + Math.floor(i / best.cols) * (h * z + sign + gap)) / z;
      if (!r.layout) { r.middle = 1.6; r.max = 1.6; return; }
      r.colW = (w - 36) / r.layout.cols;
      r.rowH = Math.min(190, (h - 88) / r.layout.rows);
      r.top = (h - 40 - r.rowH * r.layout.rows) / 2;
      // The zoom at which every card has room for its status and dates
      r.middle = clamp(Math.max(250 / r.colW, 128 / r.rowH), 1.25, 5);
      r.max = r.middle * 2.2;
    });
    if (!this.started) return;
    this.then = null;
    if (this.focus && (this.opened || this.aim.z > this.focus.region.middle * 1.5)) this.aim = this.viewOf(this.focus);
    else if (wide || !here) this.aim = this.worldView();
    else if (resized) this.aim = this.topicView(here);
    else {
      this.aim.x += (old.x - here.x) * this.aim.z;
      this.aim.y += (old.y - here.y) * this.aim.z;
      this.cam.x += (old.x - here.x) * this.cam.z;
      this.cam.y += (old.y - here.y) * this.cam.z;
    }
    this.wake();
  },

  place(region, cell) {
    return { x: region.x + 18 + (cell.col + 0.5) * region.colW, y: region.y + region.top + cell.y * region.rowH };
  },

  worldView() { return { x: 0, y: 0, z: this.far }; },
  topicView(region) { return { x: -region.x, y: -region.y, z: 1 }; },
  viewOf(item) {
    const p = this.place(item.region, item.cell);
    const z = item.region.max;
    return { x: this.stage.w / 2 - p.x * z, y: this.stage.h / 2 - p.y * z, z };
  },

  // The region under the middle of the window
  region(cam = this.aim) {
    const x = (this.stage.w / 2 - cam.x) / cam.z;
    const y = (this.stage.h / 2 - cam.y) / cam.z;
    let best = null;
    let bestD = Infinity;
    this.regions.forEach(r => {
      const d = Math.hypot(x - r.x - this.stage.w / 2, y - r.y - this.stage.h / 2);
      if (d < bestD) { best = r; bestD = d; }
    });
    return best;
  },

  get level() { return this.opened ? 'idea' : this.aim.z < 0.85 ? 'world' : 'topic'; },

  // ---- Moving ----

  look(aim) { this.then = null; this.aim = aim; this.wake(); },

  open(item, write) {
    if (!item || item.nd.status === 'locked') return;
    const from = this.opened;
    this.hover = null;
    this.write = !!write;
    this.items.forEach(i => { i.title.tabIndex = i === item ? 0 : -1; });
    this.studyCard(item);
    const near = !from || from === item || [...from.needs, ...from.unlocks, ...from.contrasts].includes(item);
    if (near || this.calm.matches) { this.focus = item; this.look(this.viewOf(item)); return; }
    // A long way: step back far enough to see where the next card is, then go in
    this.look(from.region === item.region ? this.topicView(item.region) : this.worldView());
    this.then = item;
  },

  // One step out: idea, topic, all topics
  out() {
    const now = this.opened || this.focus;
    if (now && now.card.contains(document.activeElement)) now.title.focus({ preventScroll: true });
    if (recognition) recognition.stop();
    if (this.opened || (now && this.aim.z > 1.15)) this.look(this.topicView(now.region));
    else if (this.aim.z > 1.05) this.look(this.topicView(this.region()));
    else this.look(this.worldView());
  },

  zoomBy(factor, at) {
    if (!this.regions.size) return;
    at = at || { x: this.stage.w / 2, y: this.stage.h / 2 };
    this.then = null;
    this.inward = factor > 1;
    // Zooming in goes to the card in hand, also when it slides out from under the mouse on the way
    const held = this.focus || (this.pointed ? this.hover : null);
    const nearest = this.inward && held ? held : this.nearest(at);
    const region = nearest ? nearest.region : this.region();
    // There is nothing to open in a card that is not reached yet
    const max = nearest && nearest.nd.status !== 'locked' ? region.max : region.middle * 1.05;
    const z = clamp(this.aim.z * factor, this.far, Math.max(max, Math.min(this.aim.z, region.max)));
    const ratio = z / this.aim.z;
    this.aim = { x: at.x - (at.x - this.aim.x) * ratio, y: at.y - (at.y - this.aim.y) * ratio, z };
    if (z > region.middle && nearest && !this.focus) { this.focus = nearest; this.studyCard(nearest); }
    this.keepInside();
    clearTimeout(this.settling);
    this.settling = setTimeout(() => this.settle(), 220);
    this.wake();
  },

  // Close to a whole topic or a whole card: finish the movement, but never pull back somebody who is leaving
  settle() {
    if (this.then) return;
    const ahead = this.inward ? this.aim.z < 1.01 : this.aim.z > 0.99;
    if (ahead && Math.abs(Math.log(this.aim.z)) < 0.14) this.look(this.topicView(this.region()));
    else if (this.inward && this.opened) this.look(this.viewOf(this.opened));
  },

  keepInside() {
    const { w, h } = this.stage;
    const slack = 0.5 * Math.min(1, (this.aim.z - this.far) / 0.6);
    this.aim.x = clamp(this.aim.x, w - (w / this.far) * this.aim.z - w * slack, w * slack);
    this.aim.y = clamp(this.aim.y, h - (h / this.far) * this.aim.z - h * slack, h * slack);
  },

  holds(item, at) {
    return Math.abs(item.x - at.x) <= item.w / 2 && Math.abs(item.y - at.y) <= item.h / 2;
  },

  nearest(at) {
    // The open card lies on top, so it wins over the cards it covers
    const main = this.focus || this.hover;
    if (main && this.holds(main, at)) return main;
    let best = null;
    let bestD = Infinity;
    this.items.forEach(i => {
      const d = Math.hypot(Math.max(0, Math.abs(i.x - at.x) - i.w / 2), Math.max(0, Math.abs(i.y - at.y) - i.h / 2));
      if (d < bestD) { best = i; bestD = d; }
    });
    return best;
  },

  // ---- Drawing ----

  wake() {
    if (this.frame) return;
    this.frame = requestAnimationFrame(t => this.tick(t));
  },

  tick(now) {
    this.frame = 0;
    if (!this.started || !this.stage.w) return;
    // Only frame times are compared with each other: another clock can be ahead of them, and time would run backwards
    const dt = now - this.last < 200 ? clamp((now - this.last) / 1000, 0, 0.05) : 1 / 60;
    this.last = now;
    const calm = this.calm.matches;
    const slow = calm ? 1 : 1 - Math.exp(-9 * dt);
    const quick = calm ? 1 : 1 - Math.exp(-13 * dt);
    let moving = false;
    const go = (from, to, t, end = 0.05) => {
      const next = Math.abs(to - from) < end ? to : mix(from, to, t);
      if (next !== to) moving = true;
      return next;
    };
    const { cam, stage } = this;
    if (this.then) {
      const { aim } = this;
      moving = true;
      if (Math.abs(Math.log(cam.z / aim.z)) < 0.3 && Math.hypot(cam.x - aim.x, cam.y - aim.y) < stage.w * 0.3) {
        this.focus = this.then;
        this.then = null;
        this.aim = this.viewOf(this.focus);
      }
    }
    const { aim } = this;
    cam.z = go(cam.z, aim.z, slow, 0.0005);
    cam.x = go(cam.x, aim.x, slow);
    cam.y = go(cam.y, aim.y, slow);

    const middle = this.focus ? this.focus.region.middle : 1;
    if (this.focus && aim.z < middle * 0.95 && cam.z < middle * 0.95) {
      // On the way out the card stays in hand while the mouse is on it
      if (this.lens.on && this.holds(this.focus, this.lens)) this.hover = this.focus;
      this.focus = null;
    }
    const from = middle * 1.1;
    const to = middle * 1.9;
    const opening = this.focus ? smooth((cam.z - from) / (to - from)) : 0;
    const opened = this.focus && smooth((aim.z - from) / (to - from)) > 0.6 ? this.focus : null;
    if (opened !== this.opened) {
      if (this.opened) {
        this.opened.card.classList.remove('opened');
        // The grade was read: the next time it opens, the card shows the whole idea again
        if (this.opened.judged) Object.assign(this.opened, { judged: false, stale: true });
      }
      if (opened) opened.card.classList.add('opened');
      this.opened = opened;
    }
    const main = this.focus || this.hover;
    const linked = new Set(main ? [...main.needs, ...main.unlocks, ...main.contrasts] : []);

    // How high a card gets depends on its text, which is only laid out after it has grown
    if (main !== this.shown) { this.shown = main; this.again = 4; }
    if (this.again) { this.again--; moving = true; }
    // An open card becomes a panel, as large as what it holds
    const phone = stage.w < 760;
    const full = { x: stage.w / 2, y: stage.h / 2, w: Math.min(1080, stage.w - (phone ? 14 : 90)), h: stage.h - (phone ? 14 : 44) };
    if (opening > 0) full.h = clamp(this.panelHeight(main, full, opening > 0.98), 260, full.h);
    document.body.classList.toggle('reading', !!this.opened);
    this.lens.power = go(this.lens.power, this.lens.on && !calm && !this.opened && aim.z > 0.85 ? 1 : 0, quick, 0.01);
    const wide = 1 - smooth((cam.z - this.far) / Math.max(0.05, Math.min(0.9, 1) - this.far));

    this.regions.forEach(r => {
      const box = { x: r.x * cam.z + cam.x, y: r.y * cam.z + cam.y, w: stage.w * cam.z, h: stage.h * cam.z };
      const seen = box.x < stage.w && box.x + box.w > 0 && box.y - 60 < stage.h && box.y + box.h > 0;
      r.el.style.display = seen ? '' : 'none';
      if (!seen) return;
      const g = r.ground.style;
      g.transform = `translate(${box.x.toFixed(1)}px, ${box.y.toFixed(1)}px)`;
      g.width = `${box.w.toFixed(1)}px`;
      g.height = `${box.h.toFixed(1)}px`;
      g.borderColor = `rgba(45, 63, 86, ${wide.toFixed(2)})`;
      const s = r.sign.style;
      s.transform = `translate(${box.x.toFixed(1)}px, ${(box.y - 54).toFixed(1)}px)`;
      s.maxWidth = `${box.w.toFixed(0)}px`;
      s.opacity = wide.toFixed(2);
      s.visibility = wide < 0.05 ? 'hidden' : 'visible';
      if (!r.layout) {
        r.blank.style.transform = g.transform;
        r.blank.style.width = g.width;
        r.blank.style.height = g.height;
        r.blank.style.visibility = box.w < 200 ? 'hidden' : 'visible';
        return;
      }
      // Every card fits in its own cell, so cards at rest cannot overlap
      const near = smooth((cam.z - 1) / (r.middle - 1));
      const small = Math.min(1, cam.z);
      const cell = {
        w: Math.min(mix(196, 290, near) * small, r.colW * cam.z - clamp(r.colW * 0.22, 20, 70) * small),
        h: r.rowH * cam.z - 8 * small,
        rest: Math.min(196, r.colW - clamp(r.colW * 0.22, 20, 70)),
      };
      // Ideas that are not reached yet are small, and grow to a card when the zoom is close
      const later = mix(0.42, 1, near);
      const spots = new Map(r.items.map(i => {
        const p = this.place(r, i.cell);
        const part = i.nd.status === 'locked' ? later : 1;
        // A tag is as high as its title needs at rest, and grows from there
        const rest = (cell.rest <= 116 ? [26, 26, 34, 42] : [28, 28, 38, 52])[this.linesOf(i, cell.rest)];
        const line = Math.min(mix(rest, 150, near) * small, cell.h);
        return [i, { x: p.x * cam.z + cam.x, y: p.y * cam.z + cam.y, w: cell.w * part, h: line * part }];
      }));
      // The card under the mouse opens in its place, and the cards around it make room
      let bloom = null;
      if (main && main.region === r && cam.z > 0.85) {
        const at = spots.get(main);
        const w = Math.max(at.w, main.nd.status === 'locked' ? 232 : 284);
        const last = main.nd.status === 'locked' ? main.title : main.brief;
        if (opening === 0 && last.offsetHeight && main.head.offsetHeight) main.brief.high = last.offsetTop + last.offsetHeight + (last === main.title ? 12 : 2);
        const h = Math.max(at.h, clamp(main.brief.high || 120, main.peek.textContent ? 124 : 86, 230));
        bloom = { x: clamp(at.x, w / 2 + 8, stage.w - w / 2 - 8), y: clamp(at.y, h / 2 + 8, stage.h - h / 2 - 8), w, h };
      }
      const parted = bloom && !calm && opening < 1 ? this.part(r, main, bloom, spots) : new Map();
      r.items.forEach(i => {
        const spot = spots.get(i);
        const by = parted.get(i) || { x: 0, y: 0 };
        let goal = i === main && bloom ? bloom : { x: spot.x + by.x, y: spot.y + by.y, w: spot.w, h: spot.h };
        let alpha = !main || i === main || linked.has(i) ? 1 : 0.55;
        if (opening > 0) {
          if (i === main) goal = { x: mix(goal.x, full.x, opening), y: mix(goal.y, full.y, opening), w: mix(goal.w, full.w, opening), h: mix(goal.h, full.h, opening) };
          else alpha = mix(alpha, 0, Math.min(1, opening * 2));
        }
        if (i.fresh) Object.assign(i, goal, { dx: goal.x - spot.x, dy: goal.y - spot.y, fresh: false });
        else if (i.keep) { i.dx = i.x - spot.x; i.dy = i.y - spot.y; }
        i.keep = false;
        i.dx = go(i.dx, goal.x - spot.x, quick);
        i.dy = go(i.dy, goal.y - spot.y, quick);
        i.w = go(i.w, goal.w, quick);
        i.h = go(i.h, goal.h, quick);
        i.alpha = go(i.alpha, alpha, quick, 0.01);
        i.x = spot.x + i.dx;
        i.y = spot.y + i.dy;
        const css = i.card.style;
        css.transform = `translate(${(i.x - i.w / 2).toFixed(1)}px, ${(i.y - i.h / 2).toFixed(1)}px)`;
        css.width = `${i.w.toFixed(1)}px`;
        css.height = `${i.h.toFixed(1)}px`;
        css.opacity = i.alpha.toFixed(2);
        css.zIndex = i === main ? 3 : linked.has(i) ? 2 : 1;
        css.visibility = i.alpha < 0.05 ? 'hidden' : 'visible';
        const mark = !main || i.nd.status === 'locked' ? '' : main.needs.includes(i) ? 'in' : main.unlocks.includes(i) ? 'out' : '';
        if (mark !== i.near) { i.near = mark; if (mark) i.card.dataset.near = mark; else delete i.card.dataset.near; }
        i.card.classList.toggle('main', i === main);
      });
      this.drawLines(r, main, opening);
    });
    this.drawGrid(main, opening);
    this.hud();
    this.tell(main);

    if (this.write && this.opened && !this.then) {
      // The answer box only exists on screen once the card is large enough
      const first = this.opened.study.querySelector('textarea, .primary');
      if (!first || first.offsetHeight) this.write = false;
      if (first && first.offsetHeight) first.focus({ preventScroll: true });
    }
    if (this.land && this.land.title.offsetHeight && !this.opened) {
      const { land } = this;
      this.land = null;
      this.select(land);
    }
    if (moving) this.wake();
  },

  // The height of the finished panel. On the way there it must not be read from the half-open card:
  // what a card shows depends on its size, so the two would chase each other.
  panelHeight(item, full, done) {
    const { study, card } = item;
    const size = `${full.w}x${full.h}`;
    if (done || study.high === undefined || study.size !== size) {
      const { width, height } = card.style;
      if (!done) { card.style.width = `${full.w}px`; card.style.height = `${full.h}px`; }
      if (study.offsetHeight) { study.high = study.offsetTop + study.offsetHeight + 4; study.size = size; }
      if (!done) { card.style.width = width; card.style.height = height; }
    }
    return study.high || full.h;
  },

  // How many lines the title takes on a tag of this width, 3 at most
  linesOf(item, width) {
    if (item.lines && item.lines.width === Math.round(width)) return item.lines.count;
    if (width < 78) return 1;
    const tiny = width <= 116;
    const room = width - 2 - (tiny ? 25 : 35) - (width >= 134 && item.title.querySelector('.bars') ? 21 : 0);
    this.grid.font = `500 ${tiny ? 11 : 12}px "Space Grotesk", system-ui, sans-serif`;
    const wide = text => this.grid.measureText(text).width;
    let count = 1;
    let line = '';
    (item.nd.title || '').split(' ').forEach(word => {
      const next = line ? `${line} ${word}` : word;
      if (line && wide(next) > room) { count++; line = word; } else line = next;
      if (wide(line) > room) count++;
    });
    item.lines = { width: Math.round(width), count: Math.min(3, count) };
    return item.lines.count;
  },

  // Room for the open card. A card never moves further than the open card would reach back,
  // so moving the mouse onto a card that made room always lands on that card.
  part(region, main, bloom, spots) {
    const moves = new Map();
    const at = spots.get(main);
    const columns = new Map();
    // How far a card can go before it leaves the window
    const inside = (at, size, end, way) => Math.max(0, (way < 0 ? at : end - at) - size / 2 - 8);
    region.items.forEach(i => {
      if (i === main) return;
      const col = i.cell.col - main.cell.col;
      if (!columns.has(col)) columns.set(col, []);
      columns.get(col).push(i);
    });
    [-1, 1].forEach(way => {
      // Above and below, in the same column
      let edge = bloom.y + way * (bloom.h / 2 + 8);
      (columns.get(0) || []).filter(i => (spots.get(i).y - at.y) * way > 0)
        .sort((a, b) => (spots.get(a).y - spots.get(b).y) * way)
        .forEach(i => {
          const s = spots.get(i);
          const move = clamp((edge - (s.y - way * s.h / 2)) * way, 0, Math.min(bloom.h / 2 + s.h / 2, inside(s.y, s.h, this.stage.h, way)));
          if (move) moves.set(i, { x: 0, y: way * move });
          edge = s.y + way * (move + s.h / 2 + 6);
        });
      // Left and right, only the cards next to it
      let push = 0;
      for (let k = 1; k < region.layout.cols; k++) {
        const row = (columns.get(way * k) || []).filter(i => Math.abs(spots.get(i).y - bloom.y) < (bloom.h + spots.get(i).h) / 2 + 6);
        const free = k === 1 ? 0 : region.colW * this.cam.z - spots.get(main).w - 10;
        let most = 0;
        row.forEach(i => {
          const s = spots.get(i);
          const need = k === 1 ? (bloom.w + s.w) / 2 + 10 - Math.abs(s.x - bloom.x) : push - free;
          const move = clamp(need, 0, Math.max(0, Math.min(bloom.w / 2 - s.w / 2 - 4, inside(s.x, s.w, this.stage.w, way))));
          if (move) moves.set(i, { x: way * move, y: 0 });
          most = Math.max(most, move);
        });
        push = most;
        if (!push) break;
      }
    });
    return moves;
  },

  drawLines(region, main, opening) {
    const { cam, stage } = this;
    // The lines of an open panel run to the edges of the window, towards the ideas they lead to
    const exits = new Map();
    if (main && opening > 0) {
      const sides = [[], []];
      region.lines.forEach(line => {
        if (line.gone || (line.a !== main && line.b !== main)) return;
        const other = line.a === main ? line.b : line.a;
        const left = line.contrast ? other.cell.col < main.cell.col : line.b === main;
        sides[left ? 0 : 1].push([line, other]);
      });
      sides.forEach((side, right) => {
        const step = Math.min(110, (stage.h - 60) / side.length);
        side.sort((p, q) => p[1].cell.y - q[1].cell.y)
          .forEach(([line], k) => exits.set(line, { x: right ? stage.w + 6 : -6, y: stage.h / 2 + (k - (side.length - 1) / 2) * step, right }));
      });
    }
    region.lines.forEach(line => {
      const { a, b, group } = line;
      const draw = d => { for (const path of (group.classList.contains('lit') ? group.children : [group.firstChild])) path.setAttribute('d', d); };
      const lit = main && !line.gone && cam.z > 0.85 && (a === main || b === main);
      const look = `${line.look}${lit ? ` lit ${stateOf(main.nd) === 'due' ? 'alarm' : line.contrast ? '' : a === main ? 'out' : 'in'}` : ''}`;
      if (look !== line.seen) { line.seen = look; group.setAttribute('class', look); }
      const beside = line.contrast && Math.abs(a.cell.col - b.cell.col) < 1;
      const plain = line.contrast ? 0.6 : main ? 0.8 : 1;
      // A line between two cards of one column changes its shape on the way, so it fades out and in again
      const seen = lit && beside ? Math.abs(1 - 2 * opening) : lit ? 1 : plain * mix(1, 0.7, opening);
      group.style.opacity = line.gone ? 0 : seen.toFixed(2);
      const [l, r] = line.contrast && a.x > b.x ? [b, a] : [a, b];
      let start = { x: l.x + l.w / 2, y: l.y };
      let end = { x: r.x - r.w / 2, y: r.y };
      const exit = exits.get(line);
      const pull = beside ? 1 : opening;
      if (exit && (!beside || opening > 0.5)) {
        const door = { x: main.x + (exit.right ? 1 : -1) * main.w / 2, y: main.y };
        const [from, to] = exit.right ? [door, exit] : [exit, door];
        start = { x: mix(start.x, from.x, pull), y: mix(start.y, from.y, pull) };
        end = { x: mix(end.x, to.x, pull), y: mix(end.y, to.y, pull) };
      } else if (beside) {
        // In the same column: bend around the left side
        const x = Math.min(l.x - l.w / 2, r.x - r.w / 2);
        const bend = 34 * Math.min(1, cam.z);
        draw(`M${l.x - l.w / 2},${l.y} C${x - bend},${l.y} ${x - bend},${r.y} ${r.x - r.w / 2},${r.y}`);
        return;
      }
      const points = [start, ...line.lanes.map((cell, k) => {
        const p = this.place(region, cell);
        const t = exit ? opening : 0;
        const part = (k + 1) / (line.lanes.length + 1);
        return { x: mix(p.x * cam.z + cam.x, mix(start.x, end.x, part), t), y: mix(p.y * cam.z + cam.y, mix(start.y, end.y, part), t) };
      }), end];
      let d = `M${start.x.toFixed(1)},${start.y.toFixed(1)}`;
      points.slice(1).forEach((p, k) => {
        const q = points[k];
        const half = (p.x - q.x) / 2;
        d += ` C${(q.x + half).toFixed(1)},${q.y.toFixed(1)} ${(p.x - half).toFixed(1)},${p.y.toFixed(1)} ${p.x.toFixed(1)},${p.y.toFixed(1)}`;
      });
      draw(d);
    });
  },

  // Dots and crosses that belong to the plane. They bend a little around the mouse.
  drawGrid(main, opening) {
    const { grid: ctx, cam, stage, lens } = this;
    const sharp = ctx.canvas.width / stage.w;
    ctx.setTransform(sharp, 0, 0, sharp, 0, 0);
    ctx.clearRect(0, 0, stage.w, stage.h);
    const px = 1 / sharp;
    const reach = Math.min(150, stage.w * 0.3);
    const base = 18;
    const ratio = 4;
    const least = 13;
    const step = base * ratio ** Math.ceil(Math.log(least / (base * cam.z)) / Math.log(ratio)) * cam.z;
    const fine = Math.sqrt(clamp(Math.log(step / least) / Math.log(ratio), 0, 1));
    const spot = (x, y) => {
      const dx = x - lens.x;
      const dy = y - lens.y;
      const d = Math.hypot(dx, dy);
      if (lens.power < 0.02 || d >= reach || d < 1) return [x, y, 0];
      const push = Math.sin((1 - d / reach) * Math.PI) * 9 * lens.power;
      return [x + (dx / d) * push, y + (dy / d) * push, smooth(1 - d / reach) * lens.power];
    };
    const paint = (glow, rest, lift) => {
      ctx.fillStyle = glow > 0.1 ? `rgba(56, 232, 255, ${(rest + glow * lift).toFixed(3)})` : `rgba(162, 194, 230, ${rest.toFixed(3)})`;
    };
    const first = v => Math.floor(-v / step);
    for (let i = first(cam.x); i * step + cam.x < stage.w; i++) {
      for (let j = first(cam.y); j * step + cam.y < stage.h; j++) {
        const cross = i % ratio === 0 && j % ratio === 0;
        if (!cross && fine < 0.1) continue;
        const [x, y, glow] = spot(i * step + cam.x, j * step + cam.y);
        const rx = Math.round(x * sharp) / sharp;
        const ry = Math.round(y * sharp) / sharp;
        if (cross) {
          paint(glow, 0.14 + 0.09 * fine, 0.3);
          ctx.fillRect(rx - 2, ry, 4 + px, px);
          ctx.fillRect(rx, ry - 2, px, 4 + px);
        } else {
          paint(glow, 0.1 * fine, 0.22);
          ctx.fillRect(rx, ry, px, px);
        }
      }
    }
    const tone = main && stateOf(main.nd) === 'due' ? '255, 90, 74' : '56, 232, 255';
    ctx.lineWidth = px;
    if (lens.power > 0.02 && opening < 0.5) {
      const line = alpha => { ctx.strokeStyle = `rgba(${tone}, ${(alpha * lens.power * (1 - opening * 2)).toFixed(3)})`; };
      line(0.24);
      for (let q = 0; q < 4; q++) {
        ctx.beginPath();
        ctx.arc(lens.x, lens.y, reach, q * Math.PI / 2 + 0.28, (q + 1) * Math.PI / 2 - 0.28);
        ctx.stroke();
      }
      line(0.34);
      ctx.beginPath();
      for (let k = 0; k < 24; k++) {
        const turn = k * Math.PI / 12;
        const long = k % 6 === 0;
        ctx.moveTo(lens.x + Math.cos(turn) * (reach - (long ? 6 : 2.5)), lens.y + Math.sin(turn) * (reach - (long ? 6 : 2.5)));
        ctx.lineTo(lens.x + Math.cos(turn) * (reach + (long ? 2 : 0)), lens.y + Math.sin(turn) * (reach + (long ? 2 : 0)));
      }
      ctx.stroke();
    }
    // Brackets around the card in hand
    if (main && cam.z > 0.85) {
      const [x, y, w, h] = [main.x - main.w / 2 - 5, main.y - main.h / 2 - 5, main.w + 10, main.h + 10];
      ctx.strokeStyle = `rgba(${tone}, 0.8)`;
      ctx.beginPath();
      [[x, y, 1, 1], [x + w, y, -1, 1], [x, y + h, 1, -1], [x + w, y + h, -1, -1]].forEach(([cx, cy, sx, sy]) => {
        ctx.moveTo(cx, cy + 8 * sy);
        ctx.lineTo(cx, cy);
        ctx.lineTo(cx + 8 * sx, cy);
      });
      ctx.stroke();
    }
  },

  // The strip under the canvas: where you are, or the card in hand
  tell(main) {
    const percent = `${Math.round(this.cam.z * 100)}%`;
    if ($('zoomNow').textContent !== percent) $('zoomNow').textContent = percent;
    const region = main ? main.region : this.level === 'topic' ? this.region() : null;
    const said = main ? main.seen + main.key : region ? region.slug + this.rev : `all ${this.rev}`;
    if (said === this.said) return;
    this.said = said;
    const learned = list => list.filter(n => ['due', 'known', 'learning'].includes(n.status)).length;
    const parts = [];
    if (main) {
      const look = stateOf(main.nd);
      const state = make('b', '', STATUS[look]);
      state.dataset.look = look;
      parts.push(state);
      if (main.nd.title) parts.push(make('em', '', main.nd.title));
      parts.push(main.when);
    } else if (region) {
      const { nodes } = region.topic;
      parts.push(make('b', '', 'Topic'), make('em', 'phone', region.topic.title), nodes.length ? `${learned(nodes)} of ${plural(nodes.length, 'idea', 'ideas')} learned` : region.topic.planning ? `${who()} is planning it` : 'Not planned yet');
      const writing = nodes.filter(n => n.writing).length;
      const missing = nodes.filter(n => n.unwritten).length;
      if (writing) parts.push(Object.assign(make('b', '', `${plural(writing, 'lesson', 'lessons')} on the way`), { title: 'You can start with the ideas that are ready' }));
      else if (missing && this.world.grader) {
        const write = make('button', '', `Write ${plural(missing, 'missing lesson', 'missing lessons')}`);
        write.onclick = () => this.plan(region.slug);
        parts.push(write);
      }
      if (writing) parts[parts.length - 1].dataset.look = 'writing';
    } else {
      const nodes = this.world.topics.flatMap(t => t.nodes);
      parts.push(make('b', '', 'All topics'), `${plural(this.world.topics.length, 'topic', 'topics')}, ${plural(learned(nodes), 'idea', 'ideas')} learned`);
    }
    $('now').replaceChildren(...parts);
  },

  // ---- Top bar ----

  hud() {
    const { queue, waiting } = this.world;
    const item = this.then || this.opened;
    const region = item ? item.region : this.level === 'topic' ? this.region() : null;
    const state = JSON.stringify([region && region.slug, region && region.topic.title, item && item.key, queue.length, waiting, this.rev, this.regions.size]);
    if (state === this.hudState) return;
    this.hudState = state;
    const crumb = (text, act) => {
      const b = make('button', 'plain');
      b.appendChild(make('span', '', text));
      if (act) b.onclick = act;
      return b;
    };
    const parts = [crumb('All topics', () => this.look(this.worldView()))];
    if (region) parts.push(make('span', '', '/'), crumb(region.topic.title, () => this.look(this.topicView(region))));
    if (item) parts.push(make('span', 'here', '/'), Object.assign(crumb(item.nd.title), { className: 'plain here' }));
    const last = parts[parts.length - 1];
    last.setAttribute('aria-current', 'location');
    $('crumbs').replaceChildren(...parts);
    const count = kind => queue.filter(q => q.kind === kind).length;
    [['goDue', 'Review', 'due'], ['goReady', 'Learn', 'ready']].forEach(([id, word, kind]) => {
      $(id).replaceChildren(word, ' ', make('b', '', String(count(kind))));
      $(id).disabled = !count(kind);
      $(id).setAttribute('aria-label', kind === 'due' ? `Start reviewing, ${plural(count(kind), 'review', 'reviews')} due` : `Learn something new, ${plural(count(kind), 'idea', 'ideas')} ready`);
    });
    $('waitingBtn').hidden = !waiting;
    const { grading, grader } = this.world;
    const wait = grading ? 'being graded' : 'waiting for grading';
    $('waitingBtn').classList.toggle('busy', !!grading);
    $('waitingBtn').replaceChildren(make('b', '', String(grading || waiting)), make('span', '', wait));
    $('waitingBtn').setAttribute('aria-label', `${plural(grading || waiting, 'answer', 'answers')} ${wait}`);
    const note = make('p');
    if (!grader) note.append(make('strong', '', 'Your answers wait for grading'), this.world.ai ? 'Choose an AI in the menu, or open Claude Code and run ' : 'Open Claude Code and run ', make('code', '', '/review'), '. This page updates by itself, and new ideas open when the answers before them are graded right.');
    else if (grading) note.append(make('strong', '', `${who()} is grading`), 'This takes a few seconds for each answer. You can go on studying.');
    else note.append(make('strong', '', 'Your answers wait for grading'), 'They were not graded when you wrote them.');
    $('waitingInfo').replaceChildren(note);
    if (grader && grading < waiting) {
      const all = make('button', '', 'Grade them now');
      all.onclick = () => { $('waitingInfo').hidePopover(); this.grade(); };
      $('waitingInfo').appendChild(all);
    }
    const hash = item ? `#${encodeURIComponent(region.slug)}/${encodeURIComponent(item.id)}` : region ? `#${encodeURIComponent(region.slug)}` : '';
    history.replaceState(null, '', hash || location.pathname);
  },

  // ---- Studying ----

  // The next question. It stays in the topic in view while that topic has one.
  nextOf(kind) {
    const queue = this.world.queue.filter(q => !kind || q.kind === kind);
    const now = this.then || this.opened;
    const at = now ? queue.findIndex(q => keyOf(q.topic, q.node) === now.key) : -1;
    const line = queue.slice(at + 1).concat(queue.slice(0, Math.max(0, at)));
    const region = now ? now.region : this.level === 'topic' ? this.region() : null;
    const pick = (region && line.find(q => q.topic === region.slug)) || line[0];
    return pick && { ...pick, item: this.items.get(keyOf(pick.topic, pick.node)) };
  },

  next(kind) {
    const pick = kind ? this.nextOf(kind) : this.nextOf('due') || this.nextOf('ready');
    if (pick) this.open(pick.item, true);
    else if (this.opened && owes(this.opened.nd)) toast('This is the last one.');
    else if (!this.world.waiting) toast('Nothing to study right now.');
    else if (this.world.grading) toast('Nothing left to study now. New ideas may open when your answers are graded.');
    else toast(`Nothing left to study now. ${this.world.grader ? 'Some answers still wait for grading: see the top bar.' : 'Run /review in Claude Code to grade your answers.'}`);
  },

  // Ask the AI to grade one saved answer, or all of them
  async grade(item) {
    try {
      await api('/api/grade', item ? { topic: item.region.slug, node: item.id } : {});
      await this.load();
    } catch (err) { toast(`Grading could not start: ${err.message}`); }
  },

  // Ask the AI to plan an empty topic, or to write the lessons that are missing in it
  async plan(slug) {
    try {
      await api('/api/plan', { topic: slug });
      await this.load();
    } catch (err) { toast(`Planning could not start: ${err.message}`, 9000); }
  },

  // The way on from an answer: the next question, or back to the topic
  onward() {
    const next = this.nextOf('due') || this.nextOf('ready');
    const left = next ? this.world.queue.filter(q => q.kind === next.kind).length : 0;
    const on = make('button', 'primary', next ? (next.kind === 'due' ? `Next review, ${left} left` : 'Learn the next idea') : 'Back to the topic');
    on.onclick = () => (this.nextOf() ? this.next() : this.out());
    return on;
  },

  // Learned ideas that are close to this one
  closeTo(nd) {
    if (!nd.near) return [];
    const box = make('div', 'near');
    box.appendChild(make('h3', '', 'Easy to mix up with'));
    const acts = make('div', 'acts');
    nd.near.forEach(other => {
      const go = make('button', 'plain', other.title);
      go.type = 'button';
      go.onclick = () => this.open(this.items.get(keyOf(other.topic, other.node)), true);
      acts.appendChild(go);
    });
    box.appendChild(acts);
    return [box];
  },

  studyCard(item) {
    if (item.stale && this.opened !== item) { item.stale = false; item.study.replaceChildren(); }
    if (item.study.childElementCount) return;
    const { nd } = item;
    if (nd.status === 'locked') return;
    const study = make('div', 'work');
    this.sideOf(item);
    item.study.append(study, item.side);
    const section = (name, text, cls = 'prose') => {
      if (!text) return [];
      const box = make('div');
      box.append(make('h3', '', name), make('p', cls, text));
      return [box];
    };
    const ask = (probe, level) => {
      const box = make('div', 'ask');
      if (LEVEL[level]) {
        const tag = make('h3', '', LEVEL[level][0]);
        tag.appendChild(make('span', '', LEVEL[level][1]));
        box.appendChild(tag);
      }
      box.appendChild(make('p', 'question', probe));
      return box;
    };
    // An answer that was not right yet can be given again at once, without waiting for the next review
    const tryAgain = () => {
      const again = make('button', '', 'Try again');
      again.onclick = () => { item.again = true; item.judged = false; this.redraw(item); };
      return again;
    };
    const canRetry = nd.status === 'learning';
    const teachMe = () => {
      const teach = make('button', 'primary', 'Teach me this');
      teach.onclick = () => this.teach(item, true);
      return teach;
    };
    if (nd.writing && !nd.waiting && nd.status === 'ready') {
      const wait = make('p', 'prose busy-text thinking', `${who()} is writing this lesson. It opens here when it is ready, usually in less than a minute.`);
      wait.setAttribute('role', 'status');
      study.appendChild(wait);
      return;
    }
    // A new idea is taught before its question is asked. A review asks at once: remembering is the exercise
    if (nd.status === 'ready' && !nd.waiting && !item.lesson) {
      study.appendChild(make('p', 'prose', 'Opening the lesson…'));
      this.teach(item);
      return;
    }
    if (item.lesson) {
      study.appendChild(this.lessonWay(item));
      if (item.lesson.step !== 'question') { this.lessonStep(item, study, section, ask); return; }
    }
    if (owes(nd) || (item.again && canRetry)) {
      study.appendChild(this.answerForm(item, ask(nd.probe, nd.level)));
      return;
    }
    if (nd.waiting) {
      const acts = make('div', 'acts');
      acts.appendChild(this.onward());
      if (this.world.grader && !nd.grading) {
        const again = make('button', '', nd.failed ? 'Try grading again' : 'Grade it now');
        again.onclick = () => this.grade(item);
        acts.appendChild(again);
      }
      const how = nd.grading ? make('p', 'prose busy-text', `${who()} is grading your answer. Compare the two while you wait, or go on.`)
        : nd.failed ? make('p', 'oops', `This answer was not graded. ${nd.failed}`)
        : make('p', 'prose', this.world.grader ? 'Compare the two. This answer is not graded yet.' : 'Compare the two. Your answer is graded when you run /review in Claude Code.');
      how.setAttribute('role', 'status');
      study.append(ask(nd.probe, nd.level), ...section('Your answer', nd.words || 'You did not remember this one.'), ...section('The idea', nd.claim, 'claim'), ...this.closeTo(nd), how, acts);
      return;
    }
    const verdict = [];
    if (nd.graded) {
      const [box] = section('How it was graded', ' ', 'prose verdict');
      box.lastChild.dataset.score = nd.graded.score;
      box.lastChild.replaceChildren(make('strong', '', VERDICT[nd.graded.score] || ''), nd.graded.why || '');
      verdict.push(box);
    }
    if (item.judged) {
      const acts = make('div', 'acts');
      const on = this.onward();
      if (nd.graded.score < 3) { acts.appendChild(teachMe()); on.className = ''; }
      if (canRetry) acts.appendChild(tryAgain());
      acts.appendChild(on);
      study.append(ask(nd.graded.probe || nd.probe, nd.graded.level), ...section('Your answer', nd.graded.words || 'You did not remember this one.'), ...verdict, ...section('The idea', nd.claim, 'claim'), ...this.closeTo(nd), acts);
      return;
    }
    // The last question was a harder one: show it with its own answer, apart from the words about the idea
    const last = nd.graded && nd.graded.harder ? [ask(nd.graded.probe, nd.graded.level), ...section('Your answer', nd.graded.words || 'You did not remember this one.')] : [];
    study.append(...section('The idea', nd.claim || 'This idea has not been tested yet.', 'claim'), ...section('How it comes about', nd.discovery), ...section('Your own words, last time', nd.words), ...last, ...verdict, ...(last.length ? [] : section('The question', nd.probe)), ...this.closeTo(nd));
    if (canRetry) {
      const acts = make('div', 'acts');
      acts.append(teachMe(), tryAgain());
      study.appendChild(acts);
    } else if (nd.taught && nd.status === 'known') {
      const acts = make('div', 'acts');
      const see = make('button', '', 'See the lesson');
      see.onclick = () => this.teach(item);
      acts.appendChild(see);
      study.appendChild(acts);
    }
    if (nd.note) {
      const link = make('a', '', 'Open the note in Obsidian');
      link.href = nd.note;
      study.appendChild(link);
    }
  },

  // ---- Lessons ----

  // `missed`: teach what was missing in the last answer, instead of the whole idea from the start
  async teach(item, missed) {
    if (item.fetching) return;
    item.fetching = true;
    try {
      const { node } = await api(`/api/node?topic=${encodeURIComponent(item.region.slug)}&node=${encodeURIComponent(item.id)}`);
      const lesson = node.lesson || { idea: node.unconditional_truth || node.claim, why: node.motivated_discovery, short: node.unwritten };
      const steps = [missed ? 'missed' : lesson.problem && 'problem', 'idea', lesson.exercise && 'together', item.nd.status !== 'known' && 'question'].filter(Boolean);
      item.lesson = { ...lesson, sources: node.sources || [], steps, step: steps[0], missed, talks: {} };
      item.judged = false;
      this.redraw(item);
    } catch (err) { toast(`The lesson could not be opened: ${err.message}`); }
    item.fetching = false;
  },

  // Where the learner is in the lesson. Earlier steps can be opened again
  lessonWay(item) {
    const { lesson } = item;
    const way = make('ol', 'way');
    const here = lesson.steps.indexOf(lesson.step);
    lesson.steps.forEach((step, i) => {
      const b = make('button', '', STEP[step]);
      b.disabled = i >= here;
      if (i === here) b.setAttribute('aria-current', 'step');
      b.onclick = () => this.lessonGo(item, step);
      const li = make('li');
      li.appendChild(b);
      way.appendChild(li);
    });
    return way;
  },

  lessonGo(item, step) {
    if (step) {
      item.lesson.step = step;
      if (step === 'question' && item.nd.status === 'learning') item.again = true;
    } else item.lesson = null;
    this.redraw(item);
  },

  lessonStep(item, study, section, ask) {
    const { lesson, nd } = item;
    const { step, steps } = lesson;
    const live = this.world.grader;
    const next = steps[steps.indexOf(step) + 1];
    const acts = make('div', 'acts stay');
    const go = (text, to, main) => {
      const b = make('button', main ? 'primary' : '', text);
      b.onclick = () => this.lessonGo(item, to);
      acts.appendChild(b);
      return b;
    };
    const NEXT = { idea: 'Show me the idea', together: 'Try one together', question: 'I am ready for the question' };
    const onward = main => go(next ? NEXT[next] : 'Done', next, main);
    if (step === 'problem') {
      study.append(...section('A problem', lesson.problem, 'claim'));
      this.talk(item, study, acts, { step: 'guess', ask: lesson.guess, label: 'Your guess', hint: 'A guess is enough. It is not graded.', help: lesson.hint, send: 'Send my guess', onward });
      if (!lesson.talks.guess && steps.includes('question')) go('I know this already', 'question').classList.add('plain', 'end');
    } else if (step === 'missed') {
      study.append(ask(nd.graded.probe || nd.probe, nd.graded.level), ...section('Your answer', nd.graded.words || 'You did not remember this one.'));
      this.talk(item, study, acts, { step: 'missed', label: 'What was missing', help: nd.graded.why, onward });
    } else if (step === 'idea') {
      if (lesson.short && live) {
        const note = make('div', 'reply');
        const write = make('button', '', 'Write the full lesson');
        write.onclick = () => this.plan(item.region.slug);
        note.append(make('p', '', `Only the short version of this idea is here, because its lesson was not written yet. ${item.region.topic.problem || ''}`), write);
        study.appendChild(note);
      }
      study.append(...section('The idea', lesson.idea, 'claim'));
      if (lesson.drawing) {
        // As an image: whatever the file holds, it cannot run anything
        const img = make('img', 'drawing');
        img.alt = 'Drawing of the idea';
        img.onload = () => this.wake();
        img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(lesson.drawing)}`;
        study.appendChild(img);
      }
      if ((lesson.examples || []).length) {
        const [box] = section('Examples', ' ');
        const list = make('dl', 'examples');
        lesson.examples.forEach(e => list.append(make('dt', '', e.show), make('dd', '', e.say)));
        box.lastChild.replaceWith(list);
        study.appendChild(box);
      }
      study.append(...section('Why it is like this', lesson.why));
      if (lesson.sources.length) {
        const [box] = section('Written with these notes of yours in view', ' ');
        const list = make('ul', 'sources');
        lesson.sources.forEach(s => {
          const row = make('li', '', s.link ? '' : s.title);
          if (s.link) { const link = make('a', '', s.title); link.href = s.link; row.appendChild(link); }
          list.appendChild(row);
        });
        box.lastChild.replaceWith(list);
        study.appendChild(box);
      }
      onward(true);
    } else {
      this.talk(item, study, acts, { step: 'together', ask: lesson.exercise.ask, label: 'Your try', hint: 'Not graded. You can look back at the idea.', help: lesson.exercise.hint, answer: lesson.exercise.answer, send: 'Check it', onward });
    }
    study.appendChild(acts);
  },

  // One exchange with the teacher: the learner tries, the AI replies. Without an AI the lesson's own hint and answer help
  talk(item, study, acts, { step, ask, label, hint, help, answer, send, onward }) {
    const { lesson } = item;
    const live = this.world.grader;
    const talk = lesson.talks[step];
    const say = async (text, attempt) => {
      const mine = lesson.talks[step] = { text, attempt, busy: true };
      this.redraw(item);
      let got = {};
      try {
        const { id } = await api('/api/tutor', { topic: item.region.slug, node: item.id, step, text, attempt });
        do { await new Promise(r => setTimeout(r, 300)); got = await api(`/api/tutor?id=${id}`); } while (!got.done);
      } catch (err) { got = { failed: err.message }; }
      Object.assign(mine, { busy: false, reply: got.reply, right: got.right, failed: got.failed });
      if (item.lesson === lesson && lesson.talks[step] === mine && (lesson.step === step || (step === 'guess' && lesson.step === 'problem'))) this.redraw(item);
    };
    if (step === 'missed' && !talk && live) { say('', 1); return; }
    if (ask) study.appendChild(make('p', 'question', ask));
    if (ask && (!talk || talk.again)) {
      const form = make('form', 'study-form');
      const text = make('textarea');
      text.name = 'attempt';
      text.id = `${step}-${item.key}`;
      text.rows = 2;
      text.maxLength = 1200;
      text.placeholder = hint;
      text.value = drafts.get(item.key)[step] || '';
      text.oninput = () => drafts.set(item.key, { [step]: text.value });
      const head = make('div', 'label');
      const l = make('label', '', label);
      l.htmlFor = text.id;
      head.appendChild(l);
      form.append(head, text);
      if (talk && talk.reply) form.append(this.reply(talk));
      const main = make('button', 'primary', send);
      main.type = 'submit';
      main.onclick = () => form.requestSubmit();
      form.onsubmit = e => {
        e.preventDefault();
        const tried = text.value.trim();
        if (!tried) { text.focus(); return; }
        const attempt = (talk ? talk.attempt : 0) + 1;
        if (live) say(tried, attempt);
        else { lesson.talks[step] = { text: tried, attempt, reply: answer || help }; this.redraw(item); }
      };
      study.appendChild(form);
      acts.appendChild(main);
      if (help) {
        const stuck = make('button', '', step === 'guess' ? 'I have no idea' : 'Give me a hint');
        stuck.onclick = () => { lesson.talks[step] = { attempt: talk ? talk.attempt : 0, reply: help, right: 'hint', again: true }; this.redraw(item); };
        if (!talk || talk.right !== 'hint') acts.appendChild(stuck);
      }
      if (talk) onward(false);
      return;
    }
    const box = make('div');
    if (talk && talk.text) box.append(make('h3', '', label), make('p', 'prose', talk.text));
    if (box.childElementCount) study.appendChild(box);
    if (talk && talk.busy) {
      const wait = make('p', 'prose busy-text thinking', step === 'missed' ? `${who()} is looking at your answer…` : `${who()} is reading it…`);
      wait.setAttribute('role', 'status');
      study.appendChild(wait);
      return;
    }
    const failed = talk && talk.failed;
    if (failed) study.appendChild(make('p', 'oops', `${who()} did not reply. ${failed}`));
    study.appendChild(this.reply(talk && talk.reply ? talk : { reply: answer || help }, step === 'missed' && label));
    const done = !talk || step === 'missed' || failed || talk.right === 'yes' || talk.right === undefined;
    if (!done && talk.attempt < 3) {
      const again = make('button', 'primary', step === 'guess' ? 'Guess again' : 'Try again');
      again.onclick = () => { talk.again = true; this.redraw(item); };
      acts.appendChild(again);
      onward(false);
    } else onward(true);
  },

  reply({ reply, right }, title) {
    const box = make('div', 'reply');
    box.dataset.right = right;
    box.setAttribute('role', 'status');
    box.append(make('h3', '', title || (right === 'hint' ? 'A hint' : { yes: 'You have it', partly: 'You are close', no: 'Not yet' }[right] || 'Compare')), make('p', '', reply || 'Look at the idea next.'));
    return box;
  },

  // Beside the question: how strong the memory is, and the ideas around this one
  sideOf(item) {
    const { nd, side } = item;
    const seen = JSON.stringify([nd.memory, nd.reps, nd.due, nd.status, nd.harder, nd.levels, [...item.needs, ...item.unlocks, ...item.contrasts].map(i => i.seen)]);
    if (seen === item.sideSeen) return;
    item.sideSeen = seen;
    side.replaceChildren();
    const section = (name, extra) => {
      const box = make('div');
      const head = make('h3', '', name);
      if (extra) head.appendChild(make('span', '', extra));
      box.appendChild(head);
      side.appendChild(box);
      return box;
    };
    if (nd.reps) {
      const box = section('Memory');
      const row = (name, value, part) => {
        const line = make('div', part === undefined ? 'meter plainly' : 'meter');
        line.appendChild(make('span', '', name));
        if (part !== undefined) {
          const track = make('span', 'track');
          const bar = make('i');
          bar.style.width = `${Math.round(part * 100)}%`;
          track.appendChild(bar);
          line.appendChild(track);
        }
        line.appendChild(make('span', '', value));
        box.appendChild(line);
      };
      if (nd.memory !== null) row('Recall chance', `${Math.round(nd.memory * 100)}%`, nd.memory);
      row('Reviews done', String(nd.reps));
      if (nd.harder) row('Harder questions', `${nd.harder.passed} of ${nd.harder.asked} right`);
      if (nd.due) row(nd.status === 'due' ? 'Due since' : 'Next review', day(nd.due));
    }
    const steps = Object.entries(nd.levels || {});
    if (steps.length) {
      const box = section('Steps');
      const next = steps.find(([, right]) => !right);
      steps.forEach(([level, right]) => {
        const line = make('div', 'meter plainly step');
        line.dataset.right = right;
        line.append(make('span', '', LEVEL[level][0]), make('span', '', right ? 'Right' : next[0] === level ? 'Next' : 'Later'));
        box.appendChild(line);
      });
    }
    const list = (name, items, arrow) => {
      if (!items.length) return;
      const box = section(name, arrow);
      const open = items.filter(i => i.nd.title).sort((a, b) => a.cell.y - b.cell.y);
      open.forEach(i => {
        const b = make('button', 'jump');
        const look = stateOf(i.nd);
        b.dataset.look = look;
        b.append(glyph(look), make('span', '', i.nd.title), make('small', '', STATUS[look]));
        b.onclick = () => this.open(i, owes(i.nd));
        box.appendChild(b);
      });
      const hidden = items.length - open.length;
      if (hidden) {
        const b = make('button', 'jump');
        b.disabled = true;
        b.append(glyph('locked'), make('span', '', `${plural(hidden, 'idea', 'ideas')} not reached yet`));
        box.appendChild(b);
      }
    };
    list('Builds on', item.needs, `← ${item.needs.length}`);
    list('Opens the way to', item.unlocks, `${item.unlocks.length} →`);
    list('Easy to confuse with', item.contrasts.filter(i => i.nd.title && !item.needs.includes(i) && !item.unlocks.includes(i)), '');
  },

  redraw(item) {
    item.study.replaceChildren();
    item.study.high = undefined;
    this.studyCard(item);
    item.inner.scrollTop = 0;
    this.wake();
    const first = item.study.querySelector('textarea, .primary');
    if (first && this.opened === item) {
      if (first.offsetHeight) first.focus({ preventScroll: true });
      else this.write = true; // the card is still growing
    }
  },

  answerForm(item, question) {
    const { nd, key } = item;
    const draft = drafts.get(key);
    const form = make('form', 'study-form');
    const field = (name, label, rows, hint) => {
      const box = make('div');
      const head = make('div', 'label');
      const text = make('textarea');
      text.id = `${name}-${key}`;
      text.name = name;
      text.rows = rows;
      text.placeholder = hint;
      text.value = draft[name] || '';
      text.oninput = () => { drafts.set(key, { [name]: text.value }); this.wake(); };
      const l = make('label', '', label);
      l.htmlFor = text.id;
      head.appendChild(l);
      box.append(head, text);
      return { box, head, text };
    };
    const answer = field('production', 'Your answer', 4, 'In your own words, from memory');
    answer.text.maxLength = 2400;
    const think = field('thinking', 'Think Out Loud', 2, 'Why this answer? What are you unsure about?');
    const speak = make('button', 'plain', 'Dictate');
    speak.onclick = () => toggleDictation(speak, think.text);
    think.head.appendChild(speak);
    const sure = make('fieldset', 'sure');
    sure.appendChild(make('legend', '', 'How sure are you?'));
    SURE.forEach(([name, part], i) => {
      const l = make('label');
      const r = make('input');
      r.type = 'radio';
      r.name = 'confidence';
      r.value = i + 1;
      r.checked = (draft.confidence || 3) === i + 1;
      r.onchange = () => drafts.set(key, { confidence: i + 1 });
      l.append(r, name, make('small', '', part));
      sure.appendChild(l);
    });
    const oops = make('p', 'oops');
    oops.setAttribute('role', 'alert');
    oops.hidden = true;
    const acts = make('div', 'acts');
    const commit = make('button', 'primary', 'Commit answer');
    commit.type = 'submit';
    acts.appendChild(commit);
    if (nd.status === 'due') {
      const forgot = make('button', '', 'I don’t remember');
      forgot.onclick = () => this.commit(item, form, false);
      acts.appendChild(forgot);
    } else {
      const read = make('button', '', 'Back to the lesson');
      read.onclick = () => { item.again = false; if (item.lesson) this.lessonGo(item, 'idea'); else this.teach(item, true); };
      acts.appendChild(read);
    }
    const skip = make('button', 'plain end', 'Skip');
    skip.onclick = () => this.next(nd.status);
    if (item.again) {
      skip.textContent = 'Not now';
      skip.onclick = () => { item.again = false; item.lesson = null; this.redraw(item); };
    }
    acts.appendChild(skip);
    form.append(question, answer.box, think.box, sure, oops, acts);
    [...form.children].slice(1).forEach(el => { el.style.marginTop = '16px'; });
    form.onsubmit = e => { e.preventDefault(); this.commit(item, form, true); };
    return form;
  },

  async commit(item, form, produced) {
    const { nd, region, key } = item;
    const oops = form.querySelector('.oops');
    const say = text => { oops.textContent = text; oops.hidden = !text; this.wake(); };
    const production = form.production.value.trim();
    if (produced && !production) {
      say(nd.status === 'due' ? 'Write an answer first, or choose “I don’t remember”.' : 'Write an answer first.');
      form.production.focus();
      return;
    }
    if (form.busy) return;
    form.busy = true;
    if (recognition) recognition.stop();
    try {
      await api('/api/stash', {
        topic: region.slug,
        node: item.id,
        production: produced ? production : '',
        thinking: form.thinking.value.trim() || null,
        confidence: produced ? Number(form.confidence.value) : 1,
        probe: nd.probe,
        kind: item.again ? 'relearn' : nd.action || (nd.status === 'due' ? 'review' : 'encode'),
        produced,
      });
      drafts.drop(key);
      item.again = false;
      item.lesson = null;
      item.sent = true;
      await this.load();
      item.sent = false;
      item.inner.scrollTop = 0;
      if (this.opened === item) item.study.querySelector('.primary').focus({ preventScroll: true });
    } catch (err) {
      form.busy = item.sent = false;
      say(`Your answer was not saved: ${err.message}`);
    }
  },

  // ---- Keyboard ----

  // Left and right follow the prerequisites, up and down stay in the column
  step(here, dx, dy) {
    const closest = list => list.sort((a, b) => Math.abs(a.cell.y - here.cell.y) - Math.abs(b.cell.y - here.cell.y))[0];
    const all = here.region.items.filter(i => i !== here);
    if (dy) return closest(all.filter(i => i.cell.col === here.cell.col && (i.cell.y - here.cell.y) * dy > 0));
    return closest((dx < 0 ? here.needs : here.unlocks).slice()) || closest(all.filter(i => i.cell.col === here.cell.col + dx));
  },

  select(item) {
    if (this.opened) {
      if (item.nd.status === 'locked') { toast('You have not reached that idea yet.'); return; }
      this.open(item);
    }
    this.items.forEach(i => { i.title.tabIndex = i === item ? 0 : -1; });
    if (!this.opened) {
      this.hover = item;
      this.pointed = false;
      if (this.focus) this.focus = item.nd.status === 'locked' ? null : item;
      if (this.aim.z > 1.01) {
        const p = this.place(item.region, item.cell);
        this.aim.x = this.stage.w / 2 - p.x * this.aim.z;
        this.aim.y = this.stage.h / 2 - p.y * this.aim.z;
        this.keepInside();
      }
    }
    item.title.focus({ preventScroll: true });
    this.wake();
  },

  onKey(e) {
    if (document.querySelector('dialog[open]')) return false;
    const typing = e.target.closest && e.target.closest('textarea, input[type="text"], input[type="password"]');
    const open = this.opened;
    const form = open && open.study.querySelector('form');
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { if (form) form.requestSubmit(); return !!form; }
    if (e.altKey && e.code === 'KeyN') { this.next(); return true; }
    if (e.altKey && form && form.confidence && /^Digit[1-4]$/.test(e.code)) { form.confidence[Number(e.code.slice(5)) - 1].click(); return true; }
    if (e.key === 'Escape') {
      if (document.querySelector('.menu:popover-open')) return false;
      this.out();
      return true;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return false;
    if (e.key === '/') { openFind(); return true; }
    if (e.key === '?') { $('keysBox').showModal(); return true; }
    if (e.key === 'n' || e.key === 'N') { this.next(); return true; }
    if (e.key === '+' || e.key === '=' || e.key === '-') {
      const at = this.focus || this.hover;
      this.zoomBy(e.key === '-' ? 1 / 1.45 : 1.45, at && { x: at.x, y: at.y });
      return true;
    }
    const move = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (!move || (e.target.closest && e.target.closest('.sure, .bar, .menu'))) return false;
    if (this.level === 'world') {
      const signs = [...this.regions.values()].map(r => r.sign);
      const k = signs.indexOf(document.activeElement);
      if (signs.length) signs[clamp(k + move[0] + move[1], 0, signs.length - 1)].focus({ preventScroll: true });
      return true;
    }
    if (open && move[1]) { open.inner.scrollBy({ top: move[1] * 70 }); return true; }
    const card = document.activeElement.closest('.card');
    const here = open || (card && this.items.get(card.dataset.key)) || this.hover;
    if (here && !here.nd) return false;
    const next = here ? this.step(here, move[0], move[1]) : this.region().items[0];
    if (next) this.select(next);
    return true;
  },

  // ---- Mouse and touch ----

  listen() {
    const stage = this.el;
    const at = e => { const box = stage.getBoundingClientRect(); return { x: e.clientX - box.left, y: e.clientY - box.top }; };
    const itemOf = t => { const card = t.closest('.card'); return card && this.items.get(card.dataset.key); };
    let lastScroll = 0;
    stage.addEventListener('wheel', e => {
      const open = this.opened && itemOf(e.target) === this.opened ? this.opened : null;
      // A panel scrolls at its full size only: on the way out the wheel keeps zooming
      if (open && !e.ctrlKey && this.aim.z > this.viewOf(open).z * 0.97) {
        const body = open.inner;
        const room = e.deltaY > 0 ? body.scrollHeight - body.clientHeight - body.scrollTop > 1 : body.scrollTop > 1;
        const box = e.target.closest('textarea');
        if (room || (box && box.scrollHeight > box.clientHeight + 1)) { lastScroll = e.timeStamp; return; }
        // Neither the end of a text nor a half-written answer may close the card by accident
        const draft = drafts.get(open.key);
        if (e.timeStamp - lastScroll < 350 || draft.production || draft.thinking) { lastScroll = e.timeStamp; e.preventDefault(); return; }
      }
      e.preventDefault();
      const delta = clamp(e.deltaY * (e.deltaMode === 1 ? 18 : 1), -160, 160);
      this.zoomBy(Math.exp(-delta * (e.ctrlKey ? 0.01 : 0.0022)), at(e));
    }, { passive: false });

    const fingers = new Map();
    let dragged = false;
    let start = { x: 0, y: 0 };
    stage.addEventListener('pointerdown', e => {
      if (e.button || e.target.closest('.zoom, .blank button') || (this.opened && itemOf(e.target) === this.opened)) return;
      if (!fingers.size) dragged = false;
      start = at(e);
      fingers.set(e.pointerId, start);
    });
    stage.addEventListener('pointermove', e => {
      const p = at(e);
      if (e.pointerType === 'mouse') { Object.assign(this.lens, p, { on: true }); if (!this.opened) this.wake(); }
      const before = fingers.get(e.pointerId);
      if (!before) {
        if (e.pointerType === 'mouse' && !this.focus) {
          const item = this.level === 'world' ? null : itemOf(e.target);
          this.pointed = true;
          if (item !== this.hover) { this.hover = item; this.wake(); }
        }
        return;
      }
      if (!dragged && Math.hypot(p.x - start.x, p.y - start.y) < 6) return;
      if (!dragged) { dragged = true; stage.setPointerCapture(e.pointerId); stage.classList.add('dragging'); }
      const other = [...fingers].filter(f => f[0] !== e.pointerId).map(f => f[1])[0];
      fingers.set(e.pointerId, p);
      if (other) {
        const ratio = Math.hypot(p.x - other.x, p.y - other.y) / Math.max(1, Math.hypot(before.x - other.x, before.y - other.y));
        this.zoomBy(ratio, { x: (p.x + other.x) / 2, y: (p.y + other.y) / 2 });
      } else if (!this.opened) {
        this.then = null;
        this.aim.x += p.x - before.x;
        this.aim.y += p.y - before.y;
        this.keepInside();
        if (this.focus) {
          const near = this.nearest({ x: this.stage.w / 2, y: this.stage.h / 2 });
          if (near.nd.status !== 'locked') { this.focus = near; this.studyCard(near); }
        }
        this.wake();
      }
    });
    ['pointerup', 'pointercancel'].forEach(name => stage.addEventListener(name, e => {
      fingers.delete(e.pointerId);
      if (!fingers.size) stage.classList.remove('dragging');
    }));
    stage.addEventListener('pointerleave', () => { this.lens.on = false; this.wake(); if (!fingers.size && this.hover) { this.hover = null; this.wake(); } });
    stage.addEventListener('click', e => {
      if (dragged && e.detail) { dragged = false; e.preventDefault(); e.stopPropagation(); return; }
      if (e.target.closest('.zoom, .shut, .nothing, .blank code, .blank button')) return;
      const item = itemOf(e.target);
      if (item && item === this.opened) return;
      const ground = e.target.closest('[data-region]');
      if (this.level === 'world') {
        const region = item ? item.region : ground && this.regions.get(ground.dataset.region);
        if (!region) return;
        this.look(this.topicView(region));
        if (e.detail === 0) this.land = region.items.find(i => i.nd.status !== 'locked') || null;
        return;
      }
      if (!item) { if (this.opened || this.aim.z > 1.05) this.out(); return; }
      if (item.nd.status === 'locked') {
        toast(`${STATUS.locked}. ${item.when}.`);
        return;
      }
      const touch = e.pointerType === 'touch';
      this.open(item, owes(item.nd) && !touch);
      item.title.focus({ preventScroll: true });
    }, true);
    window.addEventListener('keydown', e => {
      if (this.onKey(e)) { e.preventDefault(); e.stopImmediatePropagation(); }
    }, true);
    $('zoomIn').onclick = () => this.zoomBy(1.45);
    $('zoomOut').onclick = () => this.zoomBy(1 / 1.45);
    $('goDue').onclick = () => this.next('due');
    $('goReady').onclick = () => this.next('ready');
    new ResizeObserver(() => this.measure()).observe(stage);
  },

  // Answers are graded while the learner goes on. Look for changes while this page is visible.
  async watch() {
    if (document.hidden || this.asking) return;
    this.asking = true;
    try {
      const { rev } = await api('/api/rev');
      if (this.lost) { this.lost = false; toast('Connected again.'); }
      if (rev !== this.rev) await this.load();
    } catch (err) {
      if (!this.lost) toast(`The Study Dock server does not answer. Start it again with: ${this.world.grader ? 'dock.py' : 'mnemosyne.py ui'}`, 60000);
      this.lost = true;
    }
    this.asking = false;
  },
};

// ---- Dictation ----

let recognition = null;
function toggleDictation(button, target) {
  if (recognition) { recognition.stop(); return; }
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) { toast('This browser has no dictation. Please type instead.'); return; }
  const r = recognition = new Speech();
  r.continuous = true;
  r.onresult = e => {
    for (let i = e.resultIndex; i < e.results.length; i++) {
      if (e.results[i].isFinal) target.value += (target.value ? ' ' : '') + e.results[i][0].transcript.trim();
    }
    target.dispatchEvent(new Event('input'));
  };
  r.onerror = e => { if (e.error !== 'aborted' && e.error !== 'no-speech') toast(`Dictation stopped: ${e.error}`); };
  r.onend = () => { recognition = null; button.classList.remove('on'); button.textContent = 'Dictate'; };
  r.start();
  button.classList.add('on');
  button.textContent = 'Stop dictation';
}

// ---- Menu and dialogs ----

function openFind() {
  $('findText').value = '';
  showFound();
  $('findBox').showModal();
}
let picked = 0;
function showFound() {
  const words = $('findText').value.trim().toLowerCase().split(' ').filter(Boolean);
  const hit = text => words.every(w => text.toLowerCase().includes(w));
  const list = [];
  dock.regions.forEach(r => { if (hit(r.topic.title)) list.push([r.topic.title, 'Topic', () => dock.look(dock.topicView(r))]); });
  dock.items.forEach(i => { if (i.nd.title && words.length && hit(i.nd.title)) list.push([i.nd.title, STATUS[stateOf(i.nd)], () => dock.open(i, owes(i.nd))]); });
  picked = 0;
  $('found').replaceChildren(...list.slice(0, 8).map(([name, kind, go], k) => {
    const row = make('li');
    const b = make('button', k ? '' : 'on');
    b.append(make('span', '', name), make('small', '', kind));
    b.onclick = () => { $('findBox').close(); document.activeElement.blur(); go(); };
    row.appendChild(b);
    return row;
  }));
  if (!list.length) $('found').replaceChildren(make('li', '', 'Nothing you have reached has that name.'));
}
$('findText').oninput = showFound;
$('findText').onkeydown = e => {
  const rows = [...$('found').querySelectorAll('button')];
  if (e.key === 'Enter') { e.preventDefault(); if (rows[picked]) rows[picked].click(); }
  const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
  if (!by || !rows.length) return;
  e.preventDefault();
  picked = (picked + by + rows.length) % rows.length;
  rows.forEach((b, i) => b.classList.toggle('on', i === picked));
};

function openTopicBox() {
  $('topicForm').reset();
  $('topicOops').textContent = '';
  const { grader } = dock.world;
  $('topicHow').textContent = grader ? `${who()} plans the ideas and writes a lesson for each one. You can start after about half a minute, while the rest is written.`
    : noAi('so the topic stays empty until an AI plans it.');
  $('topicGo').textContent = grader ? 'Plan this topic' : 'Create topic';
  $('topicBox').showModal();
}
$('topicForm').onsubmit = async e => {
  e.preventDefault();
  try {
    const { topic } = await api('/api/topic/create', { title: $('topicTitle').value.trim(), goal: $('topicGoal').value.trim(), know: $('topicKnow').value.trim() });
    $('topicBox').close();
    await dock.load();
    dock.look(dock.topicView(dock.regions.get(topic)));
  } catch (err) { $('topicOops').textContent = `The topic was not created: ${err.message}`; }
};
// Folders, the AI and the search are settings: each has one dialog, opened from the menu
const pause = ms => new Promise(go => setTimeout(go, ms));
// A job the dock runs in the background, asked about until it is done
async function answered(path, id, every = 350) {
  let told = { done: false };
  while (!told.done) {
    await pause(every);
    told = await api(`${path}?id=${id}`);
  }
  return told;
}

// Choosing a folder: the window of the desktop, or a list in the page where there is none
async function chooseFolder(what, at, wait) {
  let opened = null;
  try { opened = await api('/api/pick', { what, at }); } catch {}
  if (!opened) return pickInPage(at);
  wait.textContent = 'Choose in the window that opened. It may be behind your browser.';
  try {
    const told = await answered('/api/pick', opened.id);
    if (told.failed) throw new Error(told.failed);
    return told.path || null;
  } finally { wait.textContent = ''; }
}
function pickInPage(at) {
  return new Promise(done => {
    let here = '';
    const show = async to => {
      try {
        const list = await api(`/api/folders?in=${encodeURIComponent(to)}`);
        here = list.at;
        $('pickAt').textContent = here;
        $('pickOops').textContent = '';
        const row = (label, path) => {
          const button = make('button', 'plain', label);
          button.onclick = () => show(path);
          const item = make('li');
          item.append(button);
          return item;
        };
        $('pickList').replaceChildren(...(list.parent === list.at ? [] : [row('Up one folder', list.parent)]),
          ...list.folders.map(name => row(name, `${list.at.replace(/\/$/, '')}/${name}`)),
          ...(list.folders.length ? [] : [make('li', 'hint', 'No folders inside this one.')]));
      } catch (err) {
        if (to) return show('');  // the folder is not there: start at the notes folder
        $('pickOops').textContent = err.message;
      }
    };
    $('pickGo').onclick = () => { $('pickBox').returnValue = here; $('pickBox').close(here); };
    $('pickBox').returnValue = '';
    $('pickBox').onclose = () => done($('pickBox').returnValue || null);
    $('pickBox').showModal();
    show(at);
  });
}

// Where notes and progress data are kept
let kept = null;
let wanted = null;  // what the dialog shows, and saves
const join = (...parts) => parts.filter(Boolean).join('/');
function showPlaces() {
  const { where } = dock.world;
  $('homeShow').textContent = join(wanted.notes, wanted.main, 'Mnemosyne');
  $('homeVault').textContent = wanted.vault ? `Obsidian vault: ${wanted.vault}` : 'Not inside an Obsidian vault. Any text editor can open the notes.';
  $('homeMoves').hidden = !kept.chosen || (wanted.notes === kept.notes && wanted.main === kept.main);
  const kind = $('homeData').value;
  $('homeAtPath').hidden = kind !== 'folder' && kind !== 'sqlite';
  $('homeAtShow').textContent = wanted.at[kind] || (kind === 'sqlite' ? 'No file chosen yet' : 'No folder chosen yet');
  $('homeAtChoose').textContent = kind === 'sqlite' ? 'Choose file…' : 'Choose folder…';
  $('homeAtRow').hidden = kind !== 'postgresql';
  $('homePrivate').replaceChildren(...wanted.private.map((name, i) => {
    const item = make('li', '', name.includes('/') ? name : `Every folder named ${name}`);
    const remove = make('button', 'plain', 'Remove');
    remove.disabled = where.fixed;
    remove.setAttribute('aria-label', `Remove ${name} from the private folders`);
    remove.onclick = () => { wanted.private.splice(i, 1); showPlaces(); };
    item.append(remove);
    return item;
  }));
}
async function openHomeBox() {
  const { where, home } = dock.world;
  const within = where.data_in_notes;
  const kind = within ? 'notes' : where.data_kind;
  const at = within ? '' : kind === 'sqlite' ? where.data.replace(/^sqlite:\/\//, '') : where.data;
  kept = { notes: where.notes, main: home.main, chosen: home.chosen, kind, at, private: [...where.private] };
  wanted = { notes: where.notes, main: home.main, vault: '', at: { [kind]: at }, private: [...where.private] };
  try { wanted.vault = (await api(`/api/place?folder=${encodeURIComponent(join(where.notes, home.main) || where.notes)}`)).vault; } catch {}
  for (const id of ['homeOops', 'homeWait', 'homeRebuilt']) $(id).textContent = '';
  if (where.fixed) $('homeOops').textContent = 'The notes folder was set when the dock was started, so only a folder inside it can be chosen.';
  $('homeData').value = kind;
  for (const id of ['homeData', 'homeAtChoose', 'homeAt', 'homeAddPrivate']) $(id).disabled = where.fixed;
  $('homeAt').value = kind === 'postgresql' ? at : '';
  $('homeNo').textContent = home.chosen ? 'Cancel' : 'Not now';
  $('homeMore').open = false;
  showPlaces();
  $('homeBox').showModal();
}
async function choosing(button, what, at, use) {
  button.disabled = true;
  $('homeOops').textContent = '';
  try {
    const path = await chooseFolder(what, at, $('homeWait'));
    if (path && $('homeBox').open) await use(path);
  } catch (err) { $('homeOops').textContent = err.message; }
  button.disabled = false;
}
$('homeChoose').onclick = () => choosing($('homeChoose'), 'inside', join(wanted.notes, wanted.main) || wanted.notes, async path => {
  const place = await api(`/api/place?folder=${encodeURIComponent(path)}`);
  Object.assign(wanted, { notes: place.notes, main: place.main, vault: place.vault });
  showPlaces();
});
$('homeData').onchange = showPlaces;
$('homeAtChoose').onclick = () => {
  const kind = $('homeData').value;
  const file = kind === 'sqlite';
  choosing($('homeAtChoose'), file ? 'database' : 'data', wanted.at[kind] || wanted.notes, path => {
    // The list in the page only chooses folders: the file goes inside
    wanted.at[kind] = file && !/\.(db|sqlite3?)$/.test(path) ? `${path.replace(/\/$/, '')}/mnemosyne.db` : path;
    showPlaces();
  });
};
$('homeAddPrivate').onclick = () => choosing($('homeAddPrivate'), 'private', wanted.notes, path => {
  const inside = path.startsWith(`${wanted.notes}/`) ? path.slice(wanted.notes.length + 1).replace(/\/$/, '') : '';
  if (!inside) throw new Error('Choose a folder inside your notes folder.');
  if (!wanted.private.includes(inside)) wanted.private.push(inside);
  showPlaces();
});
$('homeRebuild').onclick = async () => {
  $('homeRebuild').disabled = true;
  $('homeRebuilt').textContent = 'Rebuilding…';
  try {
    const done = await api('/api/sync', {});
    $('homeRebuilt').textContent = `Done. ${plural(done.compiled_notes_count || 0, 'note', 'notes')} written.`;
    await dock.load();
  } catch (err) { $('homeRebuilt').textContent = `Could not rebuild: ${err.message}`; }
  $('homeRebuild').disabled = false;
};
$('homeForm').onsubmit = async e => {
  e.preventDefault();
  const asked = {};
  const kind = $('homeData').value;
  const at = kind === 'postgresql' ? $('homeAt').value.trim() : (wanted.at[kind] || '');
  if (wanted.notes !== kept.notes) asked.notes = wanted.notes;
  if (kind !== kept.kind || (kind !== 'notes' && at !== kept.at)) {
    if (kind !== 'notes' && !at) { $('homeMore').open = true; $('homeOops').textContent = 'Say where the progress data should go.'; return; }
    asked.data = kind === 'notes' ? '' : kind === 'sqlite' ? `sqlite://${at}` : at;
  }
  if (wanted.private.join('\n') !== kept.private.join('\n')) asked.private = wanted.private;
  $('homeGo').disabled = true;
  $('homeOops').textContent = '';
  let told = {};
  try {
    if (Object.keys(asked).length) {
      if (asked.notes !== undefined || wanted.main !== kept.main) asked.main = wanted.main;
      told = await api('/api/where', asked);
    } else await api('/api/home', { main: wanted.main });
    $('homeBox').close();
    await dock.load();
    toast([`Your notes are in ${join(dock.world.where.notes, dock.world.where.folder)}.`, ...(told.done || [])].join(' '), 9000);
  } catch (err) { $('homeOops').textContent = `Not changed. ${err.message}`; }
  $('homeGo').disabled = false;
};
// A click beside a dialog closes it. A click on its empty space does not
document.querySelectorAll('[data-close]').forEach(b => { b.onclick = () => b.closest('dialog').close(); });
document.querySelectorAll('dialog').forEach(d => {
  d.onpointerdown = e => {
    const box = d.getBoundingClientRect();
    if (e.target === d && (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)) d.close();
  };
});

// The chosen AI, by the name it is called with
const who = () => dock.world?.ai?.name || 'The AI';
const noAi = then => (dock.world.ai ? `No AI is ready (choose one in the menu), ${then}` : `This dock runs without an AI, ${then}`);

// A list of models. The last choice opens a field, for a model that the list does not know
const OTHER = '__other__';
function modelChoices(select, otherRow, choices, chosen) {
  const all = choices.some(([id]) => id === chosen) || !chosen ? choices : [[chosen, chosen], ...choices];
  select.replaceChildren(...all.map(([id, name]) => new Option(name, id)), new Option('Another model…', OTHER));
  select.value = chosen || (all.length ? all[0][0] : OTHER);
  otherRow.hidden = select.value !== OTHER;
}
const modelChosen = (select, other) => (select.value === OTHER ? other.value.trim() : select.value);

let aiState = null;
let aiAsked = 0;  // only the newest list counts
const aiChoice = () => aiState.choices.find(c => c.id === $('aiPick').value);
async function aiModels(keep) {
  const c = aiChoice();
  const mine = ++aiAsked;
  const own = ['agy', 'codex'].includes(c.id) ? [['', 'The tool’s own setting']] : [];
  const chosen = keep ?? (c.model || c.model_default);
  modelChoices($('aiModel'), $('aiOtherRow'), own.length ? own : chosen ? [[chosen, chosen]] : [], chosen);
  $('aiList').textContent = 'Getting the list of models…';
  try {
    const { id } = await api('/api/models', { provider: c.id, url: $('aiUrl').value, key: $('aiKey').value });
    const told = await answered('/api/models', id);
    if (mine !== aiAsked) return;
    if (told.failed) throw new Error(told.failed);
    const list = told.models.map(m => [m.id, m.id === c.model_default && c.id === 'claude' ? `${m.name} (recommended)` : m.name]);
    const now = $('aiModel').value === OTHER ? '' : $('aiModel').value;
    const known = list.some(([id]) => id === now) || own.length || c.model;
    modelChoices($('aiModel'), $('aiOtherRow'), [...own, ...list], known ? now : (list.find(([id]) => id === c.model_default)?.[0] ?? ''));
    $('aiList').textContent = list.length ? '' : c.id === 'ollama' ? 'No model is downloaded yet. In a terminal: ollama pull, then the name of a model.' : 'The list is empty.';
  } catch (err) {
    if (mine === aiAsked) $('aiList').textContent = err.message;
  }
}
async function openAiBox() {
  aiState = await api('/api/ai');
  $('aiPick').replaceChildren(...aiState.choices.map(c => {
    const option = new Option(c.found ? c.title : `${c.title} (not installed)`, c.id);
    option.disabled = !c.found;
    return option;
  }));
  $('aiPick').value = aiState.current;
  $('aiGo').disabled = false;
  $('aiBox').showModal();
  $('aiPick').onchange();
  $('aiOops').textContent = aiState.why || '';
}
$('aiPick').onchange = () => {
  const c = aiChoice();
  $('aiGoes').textContent = `What you write is sent to ${c.goes_to}`;
  $('aiKeyRow').hidden = !c.needs_key;
  $('aiUrlRow').hidden = !(c.needs_url || c.own_url);
  $('aiUrlShow').hidden = !c.api || c.id === 'ollama' || !$('aiUrlRow').hidden;
  $('aiUrl').value = c.url;
  $('aiKey').value = '';
  $('aiKey').placeholder = c.has_key ? 'saved: leave empty to keep it' : 'saved on this computer only';
  $('aiOther').value = '';
  $('aiOops').textContent = '';
  aiModels();
};
$('aiModel').onchange = () => { $('aiOtherRow').hidden = $('aiModel').value !== OTHER; };
$('aiUrlShow').onclick = () => { $('aiUrlRow').hidden = false; $('aiUrlShow').hidden = true; };
$('aiUrl').onchange = $('aiKey').onchange = () => aiModels();
$('aiForm').onsubmit = async e => {
  e.preventDefault();
  const c = aiChoice();
  const model = modelChosen($('aiModel'), $('aiOther'));
  if ($('aiModel').value === OTHER && !model) { $('aiOops').textContent = 'Type the name of the model.'; return; }
  $('aiGo').disabled = true;
  $('aiOops').textContent = 'Sending a short test question…';
  try {
    const { id } = await api('/api/ai', { provider: c.id, model, url: c.id === 'ollama' ? '' : $('aiUrl').value, key: $('aiKey').value });
    const tried = await answered('/api/ai', id, 400);
    if (tried.failed) throw new Error(tried.failed);
    $('aiBox').close();
    await dock.load();
    toast(`${who()} teaches you now.`);
  } catch (err) { $('aiOops').textContent = `Not changed. ${err.message} You are still using ${aiState.title}.`; }
  $('aiGo').disabled = false;
};

// Use my notes in lessons (search by meaning): off until it is turned on here
let meaningState = null;
let meaningTimer = 0;
let meaningBusy = false;
const meaningKind = () => meaningState.kinds.find(k => k.id === $('meaningKind').value);
const localAddress = url => /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/.test(url);
const storeKind = store => (!store ? '' : store.startsWith('postgres') ? 'postgresql' : 'qdrant');
const full = name => (name.includes(':') ? name : `${name}:latest`);
const size = bytes => (bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`);
const meaningModel = () => modelChosen($('meaningModel'), $('meaningOther'));
const meaningFetch = () => api(`/api/meaning?url=${encodeURIComponent($('meaningKind').value === 'ollama' ? $('meaningUrl').value.trim() : '')}`);
// What is typed in Advanced and differs from what is saved
const meaningChanged = () => $('meaningKind').value !== meaningState.kind || $('meaningUrl').value.trim() !== meaningState.url
  || meaningModel() !== meaningState.model || !!$('meaningKey').value || !!$('meaningStoreKey').value
  || $('meaningStoreKind').value !== storeKind(meaningState.store) || (!!$('meaningStoreKind').value && $('meaningStore').value.trim() !== meaningState.store);
function meaningShow() {
  const s = meaningState;
  const local = $('meaningKind').value === 'ollama';
  const url = $('meaningUrl').value.trim() || meaningKind().url;
  const model = meaningModel() || meaningKind().model;
  const here = local && localAddress(url);
  const d = s.download;
  const have = s.local.models.some(m => full(m.name) === full(model));
  let text = '';
  let button = '';
  let ready = true;
  let progress = null;
  if (here && d?.running) {
    ready = false;
    text = d.total ? `Downloading ${d.model}: ${size(d.done)} of ${size(d.total)}. You can close this window.` : `Downloading ${d.model}…`;
    progress = d.total ? d.done / d.total : null;
    button = 'Stop download';
  } else if (here && d?.failed) {
    ready = false;
    text = `The download stopped: ${d.failed}`;
    button = 'Continue download';
  } else if (here && !s.local.running) {
    ready = false;
    text = s.local.installed ? 'Ollama is installed but not running. Start it, then check again.' : 'This needs the free program Ollama (ollama.com). Install it, then check again.';
    button = 'Check again';
  } else if (here && !have) {
    ready = false;
    text = `This needs a small model on your computer: ${model}${model === 'bge-m3' ? ', about 1.2 GB' : ''}.`;
    button = 'Download model';
  } else if (!s.on) {
    text = here ? `Model ready: ${model}. It is off.` : 'It is off.';
  } else if (s.working) {
    text = s.of ? `On. Reading your notes: ${s.read} of ${s.of}. You can keep studying.` : 'On. Reading your notes…';
    progress = s.of ? s.read / s.of : null;
  } else {
    text = `On. ${plural(s.notes, 'note', 'notes')} and ${plural(s.ideas, 'idea', 'ideas')} are ready.${s.left_out ? ` ${s.left_out} too large or unreadable.` : ''}`;
  }
  if ($('meaningReadyText').textContent !== text) $('meaningReadyText').textContent = text;
  $('meaningGet').hidden = !button;
  $('meaningGet').textContent = button;
  $('meaningProgress').hidden = progress === null;
  $('meaningProgress').value = progress || 0;
  const to = here ? `The model runs on this computer. Parts of your notes that fit a lesson or a plan are sent to ${who()}.`
    : `The text of your notes is sent to ${url}, and the parts that fit a lesson or a plan to ${who()}.`;
  $('meaningGoes').textContent = `Private and hidden folders are not read. ${to}`;
  const changed = s.on && meaningChanged();
  $('meaningOff').hidden = $('meaningOffNote').hidden = !s.on;
  $('meaningGo').hidden = s.on && !changed;
  $('meaningGo').textContent = s.on ? 'Save' : 'Turn on';
  $('meaningGo').disabled = meaningBusy || !ready;
  $('meaningOff').disabled = meaningBusy;
  if (s.problem) $('meaningOops').textContent = s.problem;
}
async function meaningWatch() {
  clearTimeout(meaningTimer);
  if (!$('meaningBox').open || meaningBusy || !(meaningState.working || meaningState.on || meaningState.download?.running)) return;
  meaningTimer = setTimeout(async () => {
    meaningState = await meaningFetch();
    meaningShow();
    meaningWatch();
  }, 800);
}
async function meaningModels(chosen) {
  const k = meaningKind();
  let list = [];
  if (k.id === 'ollama') list = [...new Set(['bge-m3', ...meaningState.local.models.map(m => m.name.replace(/:latest$/, ''))])]
    .map(name => [name, name === 'bge-m3' ? 'bge-m3 (recommended, many languages)' : name]);
  modelChoices($('meaningModel'), $('meaningOtherRow'), list.length ? list : [[chosen, chosen]], chosen);
  if (k.id !== 'openai') return;
  try {
    const { id } = await api('/api/models', { provider: 'openai-api', url: $('meaningUrl').value, key: $('meaningKey').value });
    const told = await answered('/api/models', id);
    const found = (told.models || []).filter(m => /embed/i.test(m.id)).map(m => [m.id, m.name]);
    if (found.length && $('meaningKind').value === 'openai') modelChoices($('meaningModel'), $('meaningOtherRow'), found, chosen);
  } catch {}
  meaningShow();
}
async function openMeaningBox() {
  meaningState = await api('/api/meaning');
  const s = meaningState;
  $('meaningKind').replaceChildren(...s.kinds.map(k => new Option(k.id === 'ollama' ? 'On this computer, with Ollama' : 'On a service (OpenAI format)', k.id)));
  $('meaningKind').value = s.kind;
  meaningBusy = false;
  $('meaningKind').onchange();
  $('meaningStoreKind').value = storeKind(s.store);
  $('meaningStoreKind').onchange();
  $('meaningOops').textContent = '';
  $('meaningMore').open = false;
  meaningShow();
  $('meaningBox').showModal();
  meaningWatch();
}
$('meaningKind').onchange = () => {
  const k = meaningKind();
  const same = k.id === meaningState.kind;
  $('meaningUrl').value = same ? meaningState.url : k.url;
  $('meaningKey').value = '';
  $('meaningKey').placeholder = same && meaningState.has_key ? 'saved: leave empty to keep it' : 'saved on this computer only';
  $('meaningKeyRow').hidden = k.id === 'ollama';
  $('meaningOther').value = '';
  meaningModels(same ? meaningState.model : k.model);
  meaningShow();
};
$('meaningModel').onchange = () => { $('meaningOtherRow').hidden = $('meaningModel').value !== OTHER; meaningShow(); };
$('meaningForm').oninput = () => meaningShow();
$('meaningUrl').onchange = async () => {
  meaningState = await meaningFetch();
  meaningModels(meaningModel());
  meaningShow();
};
$('meaningStoreKind').onchange = () => {
  const kind = $('meaningStoreKind').value;
  const same = kind === storeKind(meaningState.store);
  $('meaningStoreRow').hidden = !kind;
  $('meaningStoreKeyRow').hidden = kind !== 'qdrant';
  $('meaningStoreName').textContent = kind === 'qdrant' ? 'Address of Qdrant' : 'Database address';
  $('meaningStore').type = kind === 'postgresql' && !same ? 'password' : 'text';
  $('meaningStore').value = same ? meaningState.store : kind === 'qdrant' ? 'http://127.0.0.1:6333' : '';
  $('meaningStore').placeholder = kind === 'postgresql' ? 'postgresql://user:password@host/name' : '';
  $('meaningStoreKey').value = '';
  $('meaningStoreKey').placeholder = meaningState.has_store_key ? 'saved: leave empty to keep it' : '';
  meaningShow();
};
$('meaningGet').onclick = async () => {
  $('meaningOops').textContent = '';
  try {
    const running = meaningState.download?.running;
    if (running) await api('/api/pull', { stop: true });
    else if ($('meaningGet').textContent !== 'Check again') await api('/api/pull', { model: meaningModel() || 'bge-m3', url: $('meaningUrl').value });
    meaningState = await meaningFetch();
    meaningShow();
    meaningWatch();
  } catch (err) { $('meaningOops').textContent = err.message; }
};
async function meaningChange(asked, during) {
  meaningBusy = true;
  meaningShow();
  $('meaningOops').textContent = '';
  $('meaningReadyText').textContent = during;
  clearTimeout(meaningTimer);
  try {
    const { id } = await api('/api/meaning', asked);
    const tried = await answered('/api/meaning', id, 400);
    if (tried.failed) throw new Error(tried.failed);
    $('meaningBox').close();
    await dock.load();
    toast(asked.on ? 'Your notes are used in lessons now. They are being read.' : tried.kept || 'It is off, and the search index is deleted.', 9000);
    meaningBusy = false;
  } catch (err) {
    meaningState = await meaningFetch();
    meaningBusy = false;
    meaningShow();
    meaningWatch();
    $('meaningOops').textContent = `Not changed. ${err.message}`;
  }
}
$('meaningForm').onsubmit = e => {
  e.preventDefault();
  if ($('meaningGo').hidden || $('meaningGo').disabled) return;
  const store = $('meaningStoreKind').value ? $('meaningStore').value.trim() : '';
  if ($('meaningStoreKind').value && !store) { $('meaningMore').open = true; $('meaningOops').textContent = 'Say where the index should go.'; return; }
  meaningChange({ on: true, kind: $('meaningKind').value, url: $('meaningUrl').value, model: meaningModel(),
    key: $('meaningKey').value, store, store_key: $('meaningStoreKey').value }, 'Asking the model something small…');
};
$('meaningOff').onclick = () => meaningChange({ on: false }, 'Turning it off…');

const actions = {
  ai: openAiBox,
  meaning: openMeaningBox,
  find: openFind,
  topic: openTopicBox,
  home: openHomeBox,
  keys: () => $('keysBox').showModal(),
  async canvas() {
    const region = dock.level === 'world' ? null : dock.region();
    const { canvas_path: path } = await api('/api/canvas', { topic: region && region.slug });
    toast(`Canvas created: ${path}`, 9000);
  },
};
$('menu').onclick = async e => {
  const button = e.target.closest('[data-do]');
  if (!button) return;
  $('menu').hidePopover();
  try { await actions[button.dataset.do](); } catch (err) { toast(`That did not work: ${err.message}`, 9000); }
};

$('legend').append(...['known', 'due', 'ready', 'locked'].map(look => {
  const row = make('span');
  const sign = glyph(look);
  sign.style.color = { due: 'var(--due)', ready: 'var(--accent)' }[look] || '';
  row.append(sign, STATUS[look]);
  if (look === 'known') row.appendChild(Object.assign(bars(0.8), { style: 'display: flex' }));
  return row;
}));
// Titles are measured again when the fonts have arrived
document.fonts.ready.then(() => { dock.items.forEach(i => { i.lines = null; }); if (dock.started) dock.wake(); });

dock.listen();
dock.load().then(() => {
  if (!dock.world.home.chosen) openHomeBox();
  else if (dock.world.ai && !dock.world.grader) openAiBox();
}).catch(err => {
  const box = make('div', 'nothing');
  box.append(make('h1', '', 'Your graph could not be loaded'), make('p', '', err.message));
  dock.el.appendChild(box);
});
setInterval(() => dock.watch(), 4000);
setInterval(() => { if (dock.world.grading || dock.world.planning) dock.watch(); }, 700);
document.addEventListener('visibilitychange', () => dock.watch());
</script>
</body>
</html>"""


def lesson_request(node: Dict[str, Any], body: Dict[str, Any], last: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """What the teacher gets for one attempt of the learner in a lesson."""
    lesson = {k: v for k, v in (node.get("lesson") or {}).items() if k != "drawing"}
    request: Dict[str, Any] = {
        "step": str(body.get("step") or "guess"),
        "attempt": max(1, int(as_finite_float(body.get("attempt"), 1.0) or 1)),
        "learner": str(body.get("text") or "")[:PRODUCTION_MAX_CHARS],
        "title": node.get("title"),
        "lesson": lesson or {"idea": node.get("unconditional_truth") or node.get("claim"), "why": node.get("motivated_discovery")},
    }
    if request["step"] == "missed" and last:
        request["learner"] = last.get("production") or ""
        request["grade"] = {k: last.get(k) for k in ("probe", "rationale", "criteria_met")}
        place = Progress.find_transfer(node, last.get("probe"))
        request["grade"]["criteria"] = Progress.transfer_questions(node)[place]["rubric"] if place is not None else node.get("rubric")
    return request


def dock_rev(store: "StateStore", grader: Optional[Any] = None) -> str:
    """Cheap fingerprint of the learning state, so that an open Study Dock notices graded answers."""
    parts = [current_date().isoformat(), str(grader.tick if grader else None)]
    parts += store.stamp()
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _link_close_ideas(topics: List[Dict[str, Any]], queue: List[Dict[str, Any]], near: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """
    Tells each learned idea which learned ideas are easy to mix up with it, and puts their reviews next to
    each other, where the difference has to be seen. Returns the queue in that order.
    """
    views = {f"{t['slug']}/{n['id']}": (t, n) for t in topics for n in t["nodes"]}
    learned = {name for name, (_, n) in views.items() if n["status"] in ("due", "known", "learning")}
    close: Dict[str, List[str]] = {}
    for name, others in near.items():
        for other in others:
            if name in learned and other in learned:
                for a, b in ((name, other), (other, name)):
                    if b not in close.setdefault(a, []):
                        close[a].append(b)
    for name, others in close.items():
        views[name][1]["near"] = [
            {"topic": views[o][0]["slug"], "node": views[o][1]["id"], "title": views[o][1].get("title") or views[o][1]["id"]}
            for o in others
        ]
    due = {f"{q['topic']}/{q['node']}": q for q in queue if q["kind"] == "due"}
    ordered: List[Dict[str, Any]] = []
    for name in list(due):
        for pick in [name, *close.get(name, [])]:
            if pick in due:
                ordered.append(due.pop(pick))
    return ordered + [q for q in queue if q["kind"] != "due"]


def note_sources(store: "StateStore", paths: Any) -> List[Dict[str, Any]]:
    """The learner's own notes that a lesson was written with, by name."""
    return [{"title": Path(p).stem, "link": obsidian_link(store, p)} for p in paths or [] if isinstance(p, str)]


def build_dock_world(store: "StateStore", grader: Optional[Any] = None) -> Dict[str, Any]:
    """
    Everything the Study Dock canvas draws: all topics with their nodes, and the study queue.
    The graph is revealed by progress, and this function decides what the page may know:
      - a node whose prerequisites are not met has no title, probe or claim, only its place;
      - the claim answers the probe, so it is left out while the learner still owes an answer.
    """
    rev = dock_rev(store, grader)
    planner = grader.planner if grader else None
    today = current_date()
    stashed = {(r.get("topic"), r.get("node")): r for r in store.read_jsonl("stash.jsonl")}
    topics: List[Dict[str, Any]] = []
    due_queue: List[Dict[str, Any]] = []
    new_queue: List[Dict[str, Any]] = []

    for slug in store.list_topic_slugs():
        try:
            topic = store.load_topic(slug)
            todo = cmd_next(store, argparse.Namespace(topic=slug, frontier_of=None, due=False, interleave=False))
        except Exception as exc:
            topics.append({"slug": slug, "title": slug, "domain": "", "nodes": [], "error": str(exc)})
            continue
        asked = {q["node"]: q for q in todo["due"] + todo["unlocked_new"]}
        due_ids = {q["node"] for q in todo["due"]}
        due_queue.extend(q for q in todo["due"] if (slug, q["node"]) not in stashed)
        new_queue.extend(
            q for q in todo["unlocked_new"]
            if (slug, q["node"]) not in stashed and not (planner and planner.is_writing(slug, q["node"]))
        )

        last_receipt = {r.get("node"): r for r in store.read_jsonl("receipts", f"{slug}.jsonl")}
        nodes = []
        for nd in topic.get("nodes", []):
            if nd.get("archived"):
                continue
            nid = nd["id"]
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            credited = DAGEngine.is_node_credited(nd)
            waiting = stashed.get((slug, nid))
            if nid in due_ids:
                status = "due"
            elif credited:
                status = "known" if nd.get("state") in ("review", "mastered") and fsrs.reps > 0 else "learning"
            elif nid in asked:
                status = "ready"
            else:
                status = "locked"
            edges = nd.get("edges") or {}
            view: Dict[str, Any] = {
                "id": nid,
                "status": status,
                "waiting": waiting is not None,
                "passed": DAGEngine.is_node_passed(nd),
                "requires": edges.get("requires", []),
                "contrasts": edges.get("contrasts_with", []),
            }
            if nd.get("unwritten"):
                # A planned idea without its lesson: Claude writes it now or soon, or something stopped it
                view["unwritten"] = True
                view["writing"] = planner.is_writing(slug, nid) if planner else None
            if status != "locked" or waiting is not None:
                memory = None
                if fsrs.s and fsrs.last:
                    try:
                        days = (today - date.fromisoformat(str(fsrs.last)[:10])).days
                        memory = round(FSRSEngine.retrievability(days, fsrs.s), 3)
                    except ValueError:
                        memory = None
                ask = asked.get(nid, {})
                view.update({
                    "title": nd.get("title") or nid,
                    "probe": ask.get("probe") or nd.get("probe") or "Explain this concept in your own words.",
                    "action": ask.get("action"),
                    "due": fsrs.due,
                    "reps": fsrs.reps,
                    "memory": memory,
                })
                view["level"] = Progress.level_of(nd, view["probe"])
                view["levels"] = Progress.levels(nd)
                track = nd.get("transfer") or {}
                if track.get("asked"):
                    view["harder"] = {k: track.get(k) for k in ("asked", "passed")}
                note = (nd.get("obsidian") or {}).get("note_path")
                if note:
                    view["note"] = obsidian_link(store, str(note))
                if waiting is not None or (credited and fsrs.reps > 0 and status != "due"):
                    view["claim"] = nd.get("unconditional_truth") or nd.get("claim")
                    view["discovery"] = nd.get("motivated_discovery")
                    view["taught"] = bool(nd.get("lesson"))
                    words = str(nd.get("last_production") or "")
                    view["words"] = None if words.startswith("Credited via") else words
                    receipt = last_receipt.get(nid)
                    if waiting is None and receipt and receipt.get("source") == "blind-assessor":
                        view["graded"] = {
                            "score": receipt.get("score"),
                            "why": receipt.get("rationale"),
                            "probe": receipt.get("probe"),
                            "words": receipt.get("production"),
                            "harder": receipt.get("kind") == "transfer",
                            "level": Progress.level_of(nd, receipt.get("probe")),
                        }
                if waiting is not None:
                    view["probe"] = waiting.get("probe") or view["probe"]
                    view["level"] = Progress.level_of(nd, view["probe"])
                    view["words"] = waiting.get("production")
                    if grader:
                        view["grading"] = grader.is_grading(waiting.get("sid"))
                        view["failed"] = grader.failed.get(waiting.get("sid"))
            nodes.append(view)
        topics.append({
            "slug": slug,
            "title": topic.get("title") or slug,
            "domain": topic.get("domain") or "",
            "nodes": nodes,
            "planning": bool(planner and planner.is_planning(slug)),
            "problem": planner.failed.get(slug) if planner else None,
        })

    due_queue.sort(key=lambda q: (q["due"], q["stability"] or 0.0, q["topic"], q["node"]))
    search = getattr(grader, "meaning", None)
    queue = [
        {"topic": q["topic"], "node": q["node"], "kind": kind}
        for kind, items in (("due", due_queue), ("ready", new_queue))
        for q in items
    ]
    if search:
        queue = _link_close_ideas(topics, queue, search.near())
    return {
        "ok": True,
        "rev": rev,
        "topics": topics,
        "queue": queue,
        "meaning": {"on": search.on} if search else None,
        "waiting": len(stashed),
        "grader": grader is not None and getattr(grader, "ready", True),
        "ai": {"name": grader.ai.name, "title": grader.ai.title, "model": grader.ai.model} if getattr(grader, "ai", None) else None,
        "grading": sum(1 for t in topics for n in t["nodes"] if n.get("grading")),
        "home": cmd_home(store, argparse.Namespace(main=None)),
        "where": describe_places(store),
        "planning": any(t.get("planning") or any(n.get("writing") for n in t["nodes"]) for t in topics),
    }


class MnemosyneStudyDockHandler(http.server.BaseHTTPRequestHandler):
    """
    RFC-002: Air-gapped Loopback HTTP Study Dock Companion.
    Serves the zoomable study canvas at `/` and the few addresses under `/api/` that it uses.
    """
    store: Optional["StateStore"] = None
    # Set by scripts/dock.py, with the AI chosen in the page. The engine itself starts no other programs,
    # so without it answers wait for /review.
    grader: Optional[Any] = None

    def log_message(self, format: str, *args: Any) -> None:
        # Suppress noisy standard HTTP access logging to keep terminal clean
        pass

    def _send_json(self, data: Any, status: int = 200) -> None:
        raw = json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_font(self, name: str) -> None:
        """The dock's own fonts. Without them the page falls back to the system fonts."""
        font = DOCK_FONTS_DIR / name
        if not re.fullmatch(r"[a-z0-9-]+\.woff2", name) or not font.is_file():
            self.send_error(404)
            return
        data = font.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "font/woff2")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    def _send_html(self, html_str: str, status: int = 200) -> None:
        raw = html_str.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(raw)

    def _is_foreign(self, api: bool) -> bool:
        """
        True when a request does not come from the dock itself. Any website open in the browser can
        send requests to a loopback port, so being on 127.0.0.1 alone does not protect the learner.
        """
        host = self.headers.get("Host") or ""
        try:
            name = urllib.parse.urlsplit(f"//{host}").hostname
        except ValueError:
            return True
        # A website can point its own domain at 127.0.0.1 (DNS rebinding)
        if name not in ("127.0.0.1", "localhost", "::1"):
            return True
        if not api:
            return False
        origin = self.headers.get("Origin")
        if origin is not None and origin.lower() != f"http://{host}".lower():
            return True
        # Browsers say where a request comes from; command line tools send nothing
        return self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if self._is_foreign(api=path.startswith("/api/")):
            self._send_json({"error": "Only the Study Dock page may use this address"}, 403)
            return

        if path in ("/", "/index.html"):
            self._send_html(_generate_dock_canvas_html())
            return
        if not self.store:
            self._send_json({"error": "Store not bound"}, 500)
            return

        if path.startswith("/fonts/"):
            self._send_font(path[len("/fonts/"):])
            return
        if path == "/api/tutor":
            asked = str((urllib.parse.parse_qs(parsed.query).get("id") or [""])[0])
            if not self.grader or not asked.isdigit():
                self._send_json({"error": "No teacher here"}, 409)
                return
            self._send_json({"ok": True, **self.grader.teacher.reply(int(asked))})
            return
        if path == "/api/rev":
            self._send_json({"ok": True, "rev": dock_rev(self.store, self.grader)})
            return
        if path in ("/api/pick", "/api/models"):
            desk = getattr(self.grader, "picker" if path == "/api/pick" else "models", None)
            asked = str((query.get("id") or [""])[0])
            if not desk or not asked.isdigit():
                self._send_json({"error": "This dock runs without an AI"}, 409)
                return
            self._send_json({"ok": True, **(desk.chosen(int(asked)) if path == "/api/pick" else desk.found(int(asked)))})
            return
        if path == "/api/meaning":
            search = getattr(self.grader, "meaning", None)
            if not search:
                self._send_json({"error": "This dock runs without an AI"}, 409)
                return
            asked = str((query.get("id") or [""])[0])
            url = str((query.get("url") or [""])[0])
            self._send_json({"ok": True, **(search.tried(int(asked)) if asked.isdigit() else search.state(url))})
            return
        if path == "/api/ai":
            if not hasattr(self.grader, "ai_state"):
                self._send_json({"error": "This dock runs without an AI"}, 409)
                return
            asked = str((urllib.parse.parse_qs(parsed.query).get("id") or [""])[0])
            self._send_json({"ok": True, **(self.grader.tried_ai(int(asked)) if asked.isdigit() else self.grader.ai_state())})
            return

        if path == "/api/place":
            try:
                self._send_json(place_for(self.store, str((query.get("folder") or [""])[0])))
            except MnemosyneError as exc:
                self._send_json({"error": exc.message}, 400)
            return

        if path == "/api/folders":
            try:
                self._send_json(list_folders(self.store, str((query.get("in") or [""])[0])))
            except MnemosyneError as exc:
                self._send_json({"error": exc.message}, 400)
            return

        with self.store.lock():
            self.store.ensure_initialized()
            today_str = current_date().isoformat()

            if path == "/api/world":
                self._send_json(build_dock_world(self.store, self.grader))
                return

            if path == "/api/node":
                slugs = query.get("topic") or query.get("slug")
                node_ids = query.get("node") or query.get("id")
                if not slugs or not node_ids:
                    self._send_json({"error": "Missing topic or node parameter"}, 400)
                    return
                t_slug = slugs[0]
                n_id = node_ids[0]
                try:
                    t = self.store.load_topic(t_slug)
                    nodes = [n for n in t.get("nodes", []) if not n.get("archived")]
                    node_map = {n["id"]: n for n in nodes}
                    found = None
                    for n in nodes:
                        if n.get("id") == n_id:
                            nd = dict(n)
                            fsrs = FSRSState.from_dict(nd.get("fsrs"))
                            credited = DAGEngine.is_node_credited(nd)
                            nd["is_due"] = bool(credited and fsrs.due and fsrs.due <= today_str)
                            nd["is_unlocked"] = bool(not credited and DAGEngine.are_prerequisites_met(nd, node_map))
                            nd["is_mastered"] = bool(credited and nd.get("state") == "review" and fsrs.reps > 0)
                            nd["stability"] = fsrs.s
                            nd["due"] = fsrs.due
                            nd["reps"] = fsrs.reps
                            nd["sources"] = note_sources(self.store, nd.get("sources"))
                            nd["topic_slug"] = t_slug
                            nd["topic_title"] = t.get("title") or t_slug
                            nd["action"] = "review" if nd["is_due"] else ("encode" if nd["is_unlocked"] else "inspect")
                            found = nd
                            break
                    if found:
                        self._send_json({"ok": True, "node": found})
                    else:
                        self._send_json({"error": f"Node {n_id} not found in {t_slug}"}, 404)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 500)
                return

        self._send_json({"error": f"Not found: {path}"}, 404)

    def _choose_places(self, body: Any) -> None:
        """Changes where things are kept, and goes on there."""
        if getattr(self.grader, "busy", False):
            self._send_json({"error": "The AI is still working. Try again when it has finished."}, 409)
            return
        asked = {key: body.get(key) for key in ("notes", "data", "private", "main")}
        if not all(value is None or isinstance(value, str) for key, value in asked.items() if key != "private") or not (
            asked["private"] is None or isinstance(asked["private"], list)
        ):
            self._send_json({"error": "Folders are given as text"}, 400)
            return
        try:
            told = cmd_where(self.store, argparse.Namespace(**asked))
            if any(value is not None for value in asked.values()):
                gate = VaultGate(repo_root=self.store.gate.repo_root)
                MnemosyneStudyDockHandler.store = StateStore(gate, self.store.lock_timeout_s)
                if hasattr(self.grader, "moved"):
                    self.grader.moved()
        except MnemosyneError as exc:
            self._send_json({"error": exc.message}, 400)
            return
        except OSError as exc:
            self._send_json({"error": str(exc)}, 400)
            return
        self._send_json(told)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if not self.store:
            self._send_json({"error": "Store not bound"}, 500)
            return

        try:
            content_len = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_len) if content_len > 0 else b"{}"
            if self._is_foreign(api=True):
                self._send_json({"error": "Only the Study Dock page may use this address"}, 403)
                return
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON payload: {exc}"}, 400)
            return

        if path == "/api/where":
            self._choose_places(body)
            return
        if path in ("/api/pick", "/api/models", "/api/pull"):
            if not hasattr(self.grader, "picker") or not isinstance(body, dict):
                self._send_json({"error": "This dock runs without an AI"}, 409)
                return
            try:
                if path == "/api/pick":
                    out = self.grader.picker.open(str(body.get("what") or ""), str(body.get("at") or ""))
                elif path == "/api/models":
                    out = self.grader.models.ask(body)
                elif body.get("stop"):
                    self.grader.meaning.stop_pull()
                    out = {}
                else:
                    out = self.grader.meaning.pull(str(body.get("model") or ""), str(body.get("url") or ""))
                self._send_json({"ok": True, **out})
            except Exception as exc:  # the reason is what the page shows
                self._send_json({"error": str(exc)}, 400)
            return
        if path == "/api/meaning":
            search = getattr(self.grader, "meaning", None)
            if not search or not isinstance(body, dict):
                self._send_json({"error": "This dock runs without an AI"}, 409)
                return
            self._send_json({"ok": True, **search.change(body)})
            return

        with self.store.lock():
            self.store.ensure_initialized()
            if path == "/api/stash":
                try:
                    t_slug = body.get("topic")
                    n_id = body.get("node")
                    node_obj = None
                    if t_slug and self.store.has("topics", f"{t_slug}.json"):
                        t_data = self.store.load_topic(t_slug)
                        node_obj = next((n for n in t_data.get("nodes", []) if n.get("id") == n_id), None)
                    rec = StashEngine.create_record(body, node_lookup=node_obj)
                    stash_rows = self.store.read_jsonl("stash.jsonl")
                    rec_dict = rec.to_dict()
                    stash_rows.append(rec_dict)
                    self.store.write_jsonl(stash_rows, "stash.jsonl")
                    if self.grader:
                        self.grader.ask([rec_dict["sid"]])
                    self._send_json({
                        "ok": True,
                        "sid": rec_dict["sid"],
                        "stash_sha256": rec_dict["stash_sha256"],
                        "pending": len(stash_rows),
                        "record": rec_dict,
                    })
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/tutor":
                if not self.grader:
                    self._send_json({"error": "This dock runs without an AI, so nobody can reply"}, 409)
                    return
                try:
                    nodes = self.store.load_topic(str(body.get("topic"))).get("nodes", [])
                    node = next(n for n in nodes if n.get("id") == body.get("node"))
                except (StopIteration, MnemosyneError):
                    self._send_json({"error": "Unknown idea"}, 404)
                    return
                last = next((
                    r for r in reversed(self.store.read_jsonl("receipts", f"{body['topic']}.jsonl")) if r.get("node") == node["id"]
                ), None)
                number = self.grader.teacher.ask(lesson_request(node, body, last))
                self._send_json({"ok": True, "id": number})
                return

            if path == "/api/grade":
                if not self.grader:
                    self._send_json({"error": "This dock has no grader. Run /review in Claude Code."}, 409)
                    return
                wanted = [
                    r["sid"] for r in self.store.read_jsonl("stash.jsonl")
                    if body.get("topic") in (None, r.get("topic")) and body.get("node") in (None, r.get("node"))
                ]
                self.grader.ask(wanted)
                self._send_json({"ok": True, "asked": len(wanted)})
                return

            if path == "/api/canvas":
                t_slug = body.get("topic")
                try:
                    if t_slug:
                        t_data = self.store.load_topic(t_slug)
                        p = MDCompiler.compile_topic_canvas(self.store, t_data)
                    else:
                        p = MDCompiler.compile_world_model_canvas(self.store)
                    self._send_json({"ok": True, "canvas_path": str(p)})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 500)
                return

            if path == "/api/topic/create":
                title = str(body.get("title") or "").strip()
                if not title:
                    self._send_json({"error": "It needs a title"}, 400)
                    return
                slug = slug_of(title, "topic")
                try:
                    if self.store.has("topics", f"{slug}.json"):
                        self._send_json({"error": f"you already have the topic {slug!r}"}, 409)
                        return
                    # Its folder in the vault is chosen with the plan, so nothing is written there yet
                    self.store.save_topic({
                        "slug": slug,
                        "title": title,
                        "domain": "General",
                        "goal": str(body.get("goal") or "").strip(),
                        "know": str(body.get("know") or "").strip(),
                        "nodes": [],
                        "created_at": current_date().isoformat(),
                    })
                    if self.grader:
                        self.grader.planner.ask(self.store, slug)
                    self._send_json({"ok": True, "topic": slug})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 500)
                return

            if path == "/api/home":
                try:
                    self._send_json(cmd_home(self.store, argparse.Namespace(main=str(body.get("main") or ""))))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/ai":
                if not hasattr(self.grader, "try_ai"):
                    self._send_json({"error": "This dock runs without an AI"}, 409)
                    return
                try:
                    self._send_json({"ok": True, **self.grader.try_ai(body)})
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, 400)
                return

            if path == "/api/plan":
                # Plans an empty topic, or writes the lessons that a planned topic still lacks
                if not self.grader:
                    self._send_json({"error": "this dock runs without an AI"}, 409)
                    return
                try:
                    self.grader.planner.ask(self.store, str(body.get("topic") or ""))
                    self._send_json({"ok": True})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 404)
                return

            if path == "/api/sync":
                t_slug = body.get("topic")
                try:
                    report = cmd_synthesize(self.store, argparse.Namespace(topic=t_slug, all_nodes=False, dry_run=False, no_anki=True))
                    self._send_json(report)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, 500)
                return

        self._send_json({"error": f"Not found: {path}"}, 404)


class DockServer(http.server.HTTPServer):
    """The dock answers one request at a time, and looks after its grader in between."""

    def service_actions(self) -> None:
        handler = MnemosyneStudyDockHandler
        if handler.grader and handler.store:
            handler.grader.step(handler.store)


def cmd_ui(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    RFC-002: Launches air-gapped local loopback Study Dock companion (HTML/KaTeX/Audio).
    Strictly loopback-only (127.0.0.1).
    """
    host = getattr(args, "host", "127.0.0.1") or "127.0.0.1"
    port = int(getattr(args, "port", 7654) or 7654)
    no_browser = bool(getattr(args, "no_browser", False))

    VaultGate.validate_loopback_url(f"http://{host}:{port}/")

    MnemosyneStudyDockHandler.store = store
    server = DockServer((host, port), MnemosyneStudyDockHandler)
    url = f"http://{host}:{port}/"

    print(f"Mnemosyne Study Dock running at: {url}")
    print("Press Ctrl+C to stop.")

    if not no_browser and os.environ.get("MNEMOSYNE_NO_BROWSER", "0") != "1":
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        print("\nStopping Mnemosyne Study Dock.")
    finally:
        server.server_close()

    return {"ok": True, "url": url}


def cmd_doctor(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    RFC §4.4.2: Inspects state & vault health and, when --repair is passed,
    reconstructs topics/<slug>.json FSRS state deterministically by replaying
    the append-only receipts/<slug>.jsonl log from day 0.
    """
    repair = bool(getattr(args, "repair", False))
    issues: List[str] = []
    repaired_topics: List[str] = []

    with store.lock():
        store.ensure_initialized()
        model = store.load_learner_model(persist=False)
        weights = FSRSEngine.normalize_weights((model.get("memory") or {}).get("fsrs_params"))
        ret_req = as_finite_float((model.get("memory") or {}).get("desired_retention"), RETENTION_DEFAULT) or RETENTION_DEFAULT
        im = as_finite_float((model.get("memory") or {}).get("interval_multiplier"), 1.0) or 1.0
        relearn_on = (model.get("settings") or {}).get("relearning", "on") != "off"

        slugs = store.list_topic_slugs()
        for slug in slugs:
            try:
                topic = store.load_topic(slug)
                DAGEngine.validate_and_sort_dag(topic, strict_stem_mirror=False)
            except MnemosyneError as exc:
                issues.append(f"Topic {slug!r}: {exc.message}")
                continue

            if repair:
                receipts = store.read_jsonl("receipts", f"{slug}.jsonl")
                receipts_sorted = sorted(
                    receipts,
                    key=lambda r: (str(r.get("captured_at") or r.get("ts") or ""), str(r.get("id") or "")),
                )
                by_id = {nd["id"]: nd for nd in topic.get("nodes", [])}
                for nd in topic.get("nodes", []):
                    nd["fsrs"] = FSRSState().to_dict()
                    nd["state"] = "new"
                    nd["last_sid"] = None
                    nd.pop("recall", None)
                    nd.pop("transfer", None)

                for r in receipts_sorted:
                    nid = r.get("node")
                    if not isinstance(nid, str) or nid not in by_id:
                        continue
                    nd = by_id[nid]
                    g = int(r.get("score") or RATING_TO_G.get(str(r.get("rating") or "good"), 3))
                    dt = parse_iso_date(r.get("captured_at") or r.get("ts")) or current_date()
                    Progress.settle(
                        nd,
                        g,
                        dt,
                        kind=str(r.get("kind") or "review"),
                        probe=r.get("probe"),
                        captured_at=r.get("captured_at"),
                        error_class=r.get("error_class"),
                        w=weights,
                        desired_retention=ret_req,
                        interval_multiplier=im,
                        relearning_enabled=relearn_on,
                    )
                    nd["last_sid"] = r.get("sid")
                    if r.get("kind") != "transfer":
                        nd["last_production"] = r.get("production")

                store.save_topic(topic)
                repaired_topics.append(slug)

        return {
            "ok": len(issues) == 0,
            "issues_count": len(issues),
            "issues": issues,
            "repaired_topics": repaired_topics,
        }


def cmd_edit_node(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    topic_slug = getattr(args, "topic", None)
    node_id = getattr(args, "node", None)
    if not topic_slug or not node_id:
        raise ValidationError("edit-node requires --topic and --node.")
    updates = _read_payload_input(
        store,
        file_arg=getattr(args, "file", None),
        json_arg=getattr(args, "json", None),
    )
    if not isinstance(updates, dict):
        raise ValidationError("edit-node payload must be a JSON object.")

    with store.lock():
        topic = store.load_topic(topic_slug)
        node_obj = next((n for n in topic.get("nodes", []) if n.get("id") == node_id), None)
        if node_obj is None:
            raise ValidationError(f"Unknown node {node_id!r} in topic {topic_slug!r}.")
        updated_fields: List[str] = []
        for k, v in updates.items():
            if k not in ("id", "fsrs", "state", "last_sid", "recall", "transfer"):
                node_obj[k] = v
                updated_fields.append(k)
        validated = DAGEngine.validate_and_sort_dag(topic)
        store.save_topic(validated)
        return {"ok": True, "topic": topic_slug, "node": node_id, "updated_fields": sorted(updated_fields)}


def cmd_model(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.lock():
        store.ensure_initialized()
        model = store.load_learner_model(persist=False)
        assignments = getattr(args, "set", None) or []
        for assign in assignments:
            if "=" not in assign:
                raise ValidationError(f"--set expects key=value, got {assign!r}")
            k, _, raw_v = assign.partition("=")
            val: Any = raw_v
            if raw_v in ("true", "false"):
                val = raw_v == "true"
            elif raw_v in ("null", "none"):
                val = None
            else:
                num = as_finite_float(raw_v)
                if num is not None:
                    val = int(num) if "." not in raw_v else num
            parts = k.split(".")
            cur = model
            for p in parts[:-1]:
                cur = cur.setdefault(p, {})
            cur[parts[-1]] = val
        if assignments:
            store.write_json(model, "learner-model.json")
        return {"ok": True, "model": model}


def obsidian_link(store: StateStore, note: str) -> Optional[str]:
    """The address that opens a note in Obsidian, or None when the notes folder is in no Obsidian vault."""
    root = store.gate.vault_root
    vault = next((folder for folder in (root, *root.parents) if (folder / ".obsidian").is_dir()), None)
    if vault is None:
        return None
    file = (root / note).relative_to(vault).as_posix()
    return f"obsidian://open?vault={urllib.parse.quote(vault.name, safe='')}&file={urllib.parse.quote(file, safe='')}"


def describe_places(store: StateStore) -> Dict[str, Any]:
    """Where everything is kept, without the password of a database."""
    gate = store.gate
    if gate.database:
        import mnemosyne_storage

        scheme = gate.database.split(":", 1)[0].lower()
        kind, data = "postgresql" if scheme.startswith("postgres") else scheme, mnemosyne_storage.redact_url(gate.database)
    else:
        kind, data = "folder", str(store.state_dir)
    return {
        "notes": str(gate.vault_root),
        "folder": store.home(),
        "data": data,
        "data_kind": kind,
        "data_in_notes": not gate.database and store.state_dir.is_relative_to(gate.vault_root),
        "private": list(gate.private),
        "fixed": gate.given,  # folders that were given from outside cannot be changed from here
    }


def _repoint(store: StateStore, old: str, new: str) -> None:
    """Writes the new place of the Mnemosyne folder into the paths that topics hold."""
    for slug in store.list_topic_slugs():
        topic = store.load_topic(slug)
        for node in topic["nodes"]:
            for place, key in ((node.get("obsidian") or {}, "note_path"), (node.get("obsidian") or {}, "fleeting_path"), (node, "artifact")):
                if isinstance(place.get(key), str) and place[key].startswith(f"{old}/"):
                    place[key] = new + place[key][len(old):]
        store.save_topic(topic)


def _place_note(store: StateStore) -> Dict[str, Any]:
    """`lineage`: copies of the same data share it. `left`: what was there when the data was carried away."""
    note = store.read_json("place.json", quarantine=False)
    return note if isinstance(note, dict) else {}


def _digest(everything: Dict[str, Any]) -> str:
    data = {name: value for name, value in everything.items() if name != "place.json"}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _something_in(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


def cmd_where(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """
    Shows where notes and progress data are kept, or changes it. Progress data is copied to its new place,
    and the old copy stays. Going back to such a copy replaces it with the data of now. Other data that is
    found in the new place is used as it is.
    """
    notes, data, private, main = (getattr(args, key, None) for key in ("notes", "data", "private", "main"))
    if notes is None and data is None and private is None and main is None:
        return {"ok": True, **describe_places(store)}
    if store.gate.given:
        raise ValidationError("The folders of this run were given by --vault, --state-dir or MNEMOSYNE_ variables. Change them there.")

    config = dict(Places.read())
    old_root, old_home = store.gate.vault_root, store.home()
    root = old_root if not str(notes or "").strip() else Path(str(notes).strip()).expanduser()
    if not root.is_absolute() or not root.is_dir():
        raise ValidationError(f"There is no folder {str(notes)!r}. Give a full path to a folder that exists.")
    root = root.resolve()
    moving = root != old_root
    config["notes"] = str(root)
    if private is None:
        kept = list(store.gate.private)
        if (root / EARLIER_DATA / "learner-model.json").is_file():
            # The folder that is moved to relied on this. Only a list that is given here takes it away
            kept += [p for p in EARLIER_PRIVATE if p not in kept and (moving or "private" not in config)]
        if kept or "private" in config:  # an empty list is only saved when it was chosen
            config["private"] = kept
    else:
        config["private"] = [p for p in (str(x).strip().strip("/") for x in private) if p]
    if data is not None:
        config["data"] = data.strip() if Places.is_url(data) or not data.strip() else str(Path(data.strip()).expanduser().resolve())
    elif moving and not store.gate.database and store.state_dir.is_relative_to(old_root):
        config["data"] = ""  # data that travelled with the notes goes on doing so
    elif not config.get("data") and (
        store.gate.database or store.state_dir != old_root / (EARLIER_DATA if store.gate.earlier else DATA_IN_NOTES)
    ):
        config["data"] = store.gate.database or str(store.state_dir)
    if not config.get("data"):
        config.pop("data", None)

    gate = VaultGate(config=config, repo_root=store.gate.repo_root)
    new = StateStore(gate, store.lock_timeout_s)
    same = (gate.database, gate.state_dir) == (store.gate.database, store.gate.state_dir)
    if same and new.db:
        new.db = store.db  # one connection: two would wait for each other
    done: List[str] = []
    # A place that holds nothing is not written to, not even a lock
    with store.lock() if store.has("learner-model.json") else new.lock():
        used = new.has("learner-model.json")
        mine = {} if same else store.everything()
        there = new.everything() if used and not same else {}
        note = _place_note(new) if there else {}
        lineage = _place_note(store).get("lineage") or uuid.uuid4().hex
        # A copy that was left behind, and that nobody has used since, is not other data
        leftover = bool(there) and note.get("lineage") == lineage and note.get("left") == _digest(there)
        theirs = used and not same and not leftover
        everything = {} if theirs else mine
        # The notes are checked before anything is copied
        data_home = new.home() if theirs else old_home
        new_home = data_home
        if main is not None:
            main = "/".join(part.strip() for part in str(main).split("/") if part.strip())
            new_home = home_in(main)
            VaultGate._check_parts_for_sanctuary(Path(new_home))
            gate._check_private(Path(new_home))
            if any(part.startswith(".") for part in main.split("/")) or not (gate.vault_root / main).is_dir():
                raise ValidationError(f"There is no folder {main!r} in the notes folder.")
        source, target = old_root / old_home, gate.vault_root / new_home
        move = (moving or (main is not None and new_home != old_home)) and source != target and _something_in(source)
        if move and target.is_relative_to(source):
            raise ValidationError("The Mnemosyne folder cannot be inside itself.")
        if move and _something_in(target):
            raise ValidationError(f"There is already a folder {str(target)!r} with something in it.")
        if everything:
            with new.lock():
                new.forget(name for name in there if name not in everything)
                new.put(everything)
                new.write_json({"lineage": lineage}, "place.json")
            store.write_json({"lineage": lineage, "left": _digest(mine)}, "place.json")
            done.append("The progress data was copied. The old copy is still there.")
        elif theirs:
            done.append("There is other progress data there, so that is used. What you had stays where it was."
                        if store.list_topic_slugs() else "The progress data that is there is used.")
        model = new.ensure_initialized()
        if main is not None:
            model["settings"]["main_folder"] = main
            new.write_json(model, "learner-model.json")
            new.home()
        if move:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_dir():
                target.rmdir()
            try:
                source.rename(target)
                done.append("Your Mnemosyne folder was moved there.")
            except OSError:
                shutil.copytree(source, target)  # another disk
                done.append("Your Mnemosyne folder was copied there. The old one is still where it was.")
        if new_home != data_home:
            _repoint(new, data_home, new_home)
        Places.write(config)
    if new.list_topic_slugs():
        cmd_synthesize(new, argparse.Namespace(topic=None, all_nodes=False, no_anki=True))
    return {"ok": True, **describe_places(new), "done": done}


def list_folders(store: StateStore, at: str) -> Dict[str, Any]:
    """The folders inside a folder, for the page to choose one. Hidden and private ones are left out."""
    where = Path(at).expanduser() if at.strip() else store.gate.vault_root
    if not where.is_absolute() or not where.is_dir():
        raise ValidationError(f"There is no folder {at!r}.")
    where = where.resolve()
    VaultGate._check_parts_for_sanctuary(where)
    store.gate._check_private(where)
    try:
        names = sorted(
            (p.name for p in where.iterdir()
             if not p.name.startswith(".") and p.name != HOME_NAME and p.is_dir() and not store.gate.is_private(p)),
            key=str.lower,
        )
    except PermissionError:
        raise ValidationError(f"You may not look inside {str(where)!r}.") from None
    return {"ok": True, "at": str(where), "parent": str(where.parent), "folders": names}


def place_for(store: StateStore, chosen: str) -> Dict[str, Any]:
    """
    What choosing a folder for the Mnemosyne folder means: which folder holds the notes (the Obsidian
    vault around the choice, when there is one) and which folder inside it.
    """
    folder = Path(chosen).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise ValidationError(f"There is no folder {chosen!r}.")
    folder = folder.resolve()
    if folder.name == HOME_NAME:
        folder = folder.parent
    if store.gate.is_private(folder) or set(folder.parts) & _SANCTUARY_PARTS:
        raise ValidationError("Mnemosyne cannot use a private or hidden folder.")
    current = store.gate.vault_root
    vault = next((p for p in (folder, *folder.parents) if (p / ".obsidian").is_dir()), None)
    if store.gate.given:  # set from outside: only a folder inside it can be chosen
        if not folder.is_relative_to(current):
            raise ValidationError("The notes folder was set when the dock was started. Choose a folder inside it.")
        notes = current
    else:
        notes = vault or (current if folder.is_relative_to(current) else folder)
    main = folder.relative_to(notes).as_posix()
    main = "" if main == "." else main
    if any(part.startswith(".") for part in main.split("/")):
        raise ValidationError("A hidden folder cannot be used.")
    return {"ok": True, "notes": str(notes), "main": main, "vault": vault.name if vault else ""}


def cmd_home(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    """Shows the Mnemosyne folder, or puts it inside another main folder and takes everything along."""
    main = getattr(args, "main", None)
    root = store.gate.vault_root
    with store.lock():
        model = store.ensure_initialized()
        old = store.home()
        if isinstance(main, str):
            main = "/".join(part.strip() for part in main.split("/") if part.strip())
            new = home_in(main)
            VaultGate._check_parts_for_sanctuary(Path(new))
            store.gate._check_private(Path(new))
            if any(part.startswith(".") for part in main.split("/")) or not (root / main).is_dir():
                raise ValidationError(f"There is no folder {main!r} in the vault.")
            if f"{main}/".startswith(f"{old}/"):
                raise ValidationError("The Mnemosyne folder cannot be inside itself.")
            if new != old:
                source = store.gate.validate_path(root / old, mode="w", require_in_vault=True)
                store.gate.home = new
                target = store.gate.validate_path(root / new, mode="w", require_in_vault=True)
                if target.exists():
                    if any(target.iterdir()):
                        raise ValidationError(f"There is already a folder {new!r} with something in it.")
                    target.rmdir()
                if source.is_dir():
                    source.rename(target)
                # Saved at once, so that notes and setting still agree if something stops this
                model["settings"]["main_folder"] = main
                store.write_json(model, "learner-model.json")
                _repoint(store, old, new)
            model["settings"]["main_folder"] = main
            store.write_json(model, "learner-model.json")
            if store.list_topic_slugs():
                # Brings older notes in, and writes the links again
                cmd_synthesize(store, argparse.Namespace(topic=None, all_nodes=False, no_anki=True))
        chosen = model["settings"].get("main_folder")
        return {
            "ok": True,
            "folder": store.home(),
            "main": chosen if isinstance(chosen, str) else store.default_main(),
            "chosen": isinstance(chosen, str),
            "choices": sorted(
                p.name for p in root.iterdir()
                if p.is_dir() and not p.name.startswith(".") and p.name != HOME_NAME
                and not store.gate.is_private(p.name)
            ) if root.is_dir() else [],
        }


def cmd_misconception(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    action = getattr(args, "action", "list")
    with store.lock():
        store.ensure_initialized()
        rows = store.read_json("misconceptions.json") or []
        if action == "add":
            item = {
                "id": f"mc-{len(rows) + 1:04d}",
                "ts": current_date().isoformat(),
                "topic": VaultGate.validate_slug(getattr(args, "topic", "general"), "topic"),
                "node": VaultGate.validate_slug(getattr(args, "node", "general"), "node"),
                "description": str(getattr(args, "description", "") or "Logged misconception"),
                "resolved": False,
            }
            rows.append(item)
            store.write_json(rows, "misconceptions.json")
            return {"ok": True, "added": item, "total": len(rows)}
        return {"ok": True, "misconceptions": rows, "total": len(rows)}


def cmd_experiment(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    with store.lock():
        store.ensure_initialized()
        rows = store.read_json("experiments.json") or []
        if getattr(args, "name", None):
            exp = {
                "id": f"exp-{len(rows) + 1:03d}",
                "name": args.name,
                "created": current_date().isoformat(),
                "status": "active",
            }
            rows.append(exp)
            store.write_json(rows, "experiments.json")
        return {"ok": True, "experiments": rows}


def cmd_decay(store: StateStore, args: argparse.Namespace) -> Dict[str, Any]:
    days_ahead = max(0, int(as_finite_float(getattr(args, "days", 7), 7.0) or 7))
    target_dt = current_date() + timedelta(days=days_ahead)
    projections: List[Dict[str, Any]] = []
    for slug in store.list_topic_slugs():
        t = store.load_topic(slug)
        for nd in t.get("nodes", []):
            if nd.get("archived") or not DAGEngine.is_node_credited(nd):
                continue
            fsrs = FSRSState.from_dict(nd.get("fsrs"))
            last_dt = parse_iso_date(fsrs.last) or current_date()
            elapsed = max(0, (target_dt - last_dt).days)
            r_proj = FSRSEngine.retrievability(elapsed, fsrs.s or 1.0)
            projections.append({
                "topic": slug,
                "node": nd["id"],
                "stability": fsrs.s,
                "projected_retrievability": round(r_proj, 4),
            })
    return {"ok": True, "days_ahead": days_ahead, "target_date": target_dt.isoformat(), "nodes": projections}


# ==============================================================================
# COMPREHENSIVE SELFTEST SUITE (>= 350 DETERMINISTIC ASSERTIONS IN < 5s)
# ==============================================================================

def cmd_selftest(_store: StateStore, _args: argparse.Namespace) -> Dict[str, Any]:
    """
    NFR-08: Executes >= 350 deterministic assertions in < 5 seconds inside isolated
    TemporaryDirectory fixtures. NEVER creates or modifies files in the real Vault.
    """
    t_start = time.monotonic()
    assertions = 0
    categories: Dict[str, int] = {}

    def check(cond: bool, msg: str, cat: str = "core") -> None:
        nonlocal assertions
        if not cond:
            raise AssertionError(f"[SELFTEST FAILURE in {cat}] {msg}")
        assertions += 1
        categories[cat] = categories.get(cat, 0) + 1

    def check_raises(
        fn: Callable[[], Any],
        expected_exc: type,
        expected_code: int,
        msg: str,
        cat: str = "security",
    ) -> None:
        nonlocal assertions
        try:
            fn()
        except MnemosyneError as exc:
            check(isinstance(exc, expected_exc), f"{msg}: wrong exception type {type(exc).__name__}", cat)
            check(exc.exit_code == expected_code, f"{msg}: expected exit_code={expected_code}, got {exc.exit_code}", cat)
            return
        except Exception as exc:
            raise AssertionError(f"[SELFTEST FAILURE in {cat}] {msg}: unexpected {type(exc).__name__}: {exc}") from exc
        raise AssertionError(f"[SELFTEST FAILURE in {cat}] {msg}: did not raise {expected_exc.__name__}")

    # --------------------------------------------------------------------------
    # 1. AST Air-Gap & Import Allowlist Gate (NFR-02 / SEC-AIRGAP-01/02)
    # --------------------------------------------------------------------------
    src_path = Path(__file__).resolve()
    src_code = src_path.read_text(encoding="utf-8")
    src_tree = ast.parse(src_code, filename=str(src_path))
    check(isinstance(src_tree, ast.Module), "mnemosyne.py parses as valid Python AST", "airgap")

    imported_modules: Set[str] = set()
    for node in ast.walk(src_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                imported_modules.add(root_mod)
                check(
                    root_mod in ALLOWED_STDLIB_IMPORTS,
                    f"Import {root_mod!r} is in ALLOWED_STDLIB_IMPORTS",
                    "airgap",
                )
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root_mod = node.module.split(".")[0]
                imported_modules.add(root_mod)
                check(
                    root_mod in ALLOWED_STDLIB_IMPORTS,
                    f"From-import {root_mod!r} is in ALLOWED_STDLIB_IMPORTS",
                    "airgap",
                )
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                check(
                    node.func.id not in FORBIDDEN_AST_CALLS,
                    f"Direct call to {node.func.id!r} is forbidden",
                    "airgap",
                )
            elif isinstance(node.func, ast.Attribute):
                check(
                    node.func.attr not in ("system", "popen"),
                    f"Attribute call .{node.func.attr}() is forbidden",
                    "airgap",
                )

    for forbidden_mod in ("subprocess", "socket", "requests", "sympy", "numpy", "sqlite3"):
        check(forbidden_mod not in imported_modules, f"Forbidden module {forbidden_mod} not imported", "airgap")

    # --------------------------------------------------------------------------
    # All Filesystem & Engine Tests Run Strictly Inside Isolated TemporaryDirectory
    # --------------------------------------------------------------------------
    old_today = os.environ.get("MNEMOSYNE_TODAY")
    os.environ["MNEMOSYNE_TODAY"] = "2026-10-18"
    old_anki_auto = os.environ.get("MNEMOSYNE_ANKI_AUTO")
    os.environ["MNEMOSYNE_ANKI_AUTO"] = "0"  # never touch a live Anki during selftest
    try:
        with tempfile.TemporaryDirectory(prefix="mnemosyne_selftest_") as tmp_root_str:
            tmp_root = Path(tmp_root_str).resolve()
            test_vault = tmp_root / "TestVault"
            test_state = test_vault / "99 - Meta" / "mnemosyne-state"
            for d in (
                "00 - Maps of Content",
                "02 - Areas",
                "04 - Permanent",
                "05 - Fleeting",
                ".git",
                ".obsidian",
                "99 - Meta/attachments",
                "99 - Meta/mnemosyne-state",
                "99 - Meta/00 - Templates",
            ):
                (test_vault / d).mkdir(parents=True, exist_ok=True)
            # An installation from before `where`: its data in the vault is what says so
            (test_state / "learner-model.json").write_text("{}", encoding="utf-8")

            gate = VaultGate(vault_override=test_vault, state_override=test_state, repo_root=src_path.parent.parent, config={})
            store = StateStore(gate, lock_timeout_s=0.25)

            check(gate.vault_root == test_vault, "VaultGate resolves isolated test_vault", "vaultgate")
            check(gate.state_dir == test_state, "VaultGate resolves isolated test_state", "vaultgate")
            check(gate.private == ("05 - Fleeting",) and gate.old_roots == ("02 - Areas", "04 - Permanent"), "An earlier installation keeps its private folder and old topic folders", "vaultgate")

            # ------------------------------------------------------------------
            # 2. VaultGate Sanctuary & Traversal Guards (Exit Code 2)
            # ------------------------------------------------------------------
            sanctuary_targets = [
                test_vault / "05 - Fleeting" / "quicknotes" / "secret.md",
                test_vault / "05 - Fleeting" / "Aton" / "note.md",
                test_vault / "05 - Fleeting" / "secret.md",
                test_vault / "05 - fleeting" / "note.md",
                test_vault / "05 - fleeting" / "mnemosyne" / "spoof.md",
                test_vault / "05 - Fleeting." / "mnemosyne" / "note.md",
                test_vault / ".git" / "config",
                test_vault / ".obsidian" / "workspace.json",
                test_vault / "04 - Permanent" / ".." / "05 - Fleeting" / "quicknotes" / "leak.md",
                "05 - Fleeting/quicknotes/quick-thought.md",
                "05 - Fleeting/quick-thought.md",
                ".git/HEAD",
                ".obsidian/plugins.json",
                "../05 - Fleeting/escape.md",
                "04 - Permanent/../../etc/passwd",
                "04 - Permanent/bad\x00null.md",
            ]
            for st_path in sanctuary_targets:
                check_raises(
                    lambda p=st_path: gate.validate_path(p, mode="r", require_in_vault=True),
                    SanctuaryViolationError,
                    2,
                    f"Read blocked on sanctuary/traversal path {st_path}",
                    "vaultgate",
                )
                check_raises(
                    lambda p=st_path: gate.validate_path(p, mode="w", require_in_vault=True),
                    SanctuaryViolationError,
                    2,
                    f"Write blocked on sanctuary/traversal path {st_path}",
                    "vaultgate",
                )

            for private in ("05 - Fleeting/mnemosyne/inbox/idea.md", test_vault / "05 - Fleeting/mnemosyne/x.md"):
                for mode in ("r", "w"):
                    check_raises(lambda p=private, m=mode: gate.validate_path(p, mode=m, require_in_vault=True), SanctuaryViolationError, 2, "All of 05 - Fleeting is private", "vaultgate")

            # Write allowlist enforcement on non-allowlisted vault folders
            forbidden_write_dirs = [
                test_vault / "01 - Projects" / "proj.md",
                test_vault / "03 - Resources" / "res.md",
                test_vault / "07 - Archives" / "arch.md",
                test_vault / "99 - Meta" / "00 - Templates" / "tpl.md",
                test_vault / "root_note.md",
            ]
            for fw_path in forbidden_write_dirs:
                check_raises(
                    lambda p=fw_path: gate.validate_path(p, mode="w", require_in_vault=True),
                    SanctuaryViolationError,
                    2,
                    f"Write blocked outside vault write allowlist: {fw_path}",
                    "vaultgate",
                )

            # Templates are read-allowed but write-blocked
            tpl_ok = gate.validate_path(test_vault / "99 - Meta/00 - Templates/tpl.md", mode="r", require_in_vault=True)
            check(tpl_ok.name == "tpl.md", "Read allowed in 99 - Meta/00 - Templates", "vaultgate")

            # Symlink escape check
            outside_file = tmp_root / "outside_secret.txt"
            outside_file.write_text("secret", encoding="utf-8")
            symlink_in_vault = test_vault / "04 - Permanent" / "escape_link.md"
            symlink_in_vault.symlink_to(outside_file)
            check_raises(
                lambda: gate.validate_path(symlink_in_vault, mode="r", require_in_vault=True),
                SanctuaryViolationError,
                2,
                "Symlink escaping vault_root raises SanctuaryViolationError (Exit Code 2)",
                "vaultgate",
            )
            symlink_in_vault.unlink()

            # Symlink pointing to 05 - Fleeting/quicknotes
            (test_vault / "05 - Fleeting" / "quicknotes").mkdir(parents=True, exist_ok=True)
            fleeting_secret = test_vault / "05 - Fleeting" / "quicknotes" / "private.md"
            fleeting_secret.write_text("my private quicknote", encoding="utf-8")
            symlink_to_fleeting = test_vault / "04 - Permanent" / "fleeting_link.md"
            symlink_to_fleeting.symlink_to(fleeting_secret)
            check_raises(
                lambda: gate.validate_path(symlink_to_fleeting, mode="r", require_in_vault=True),
                SanctuaryViolationError,
                2,
                "Symlink into 05 - Fleeting/quicknotes raises SanctuaryViolationError (Exit Code 2)",
                "vaultgate",
            )
            symlink_to_fleeting.unlink()

            # Slug & Title Sanitization
            for valid_slug in ("consensus-raft", "node_1", "a.b-c_2", "BTree123"):
                check(VaultGate.validate_slug(valid_slug) == valid_slug, f"Valid slug {valid_slug}", "vaultgate")
            for bad_slug in ("", "-bad", "spaces here", "semi;colon", "$dollar"):
                check_raises(
                    lambda s=bad_slug: VaultGate.validate_slug(s),
                    ValidationError,
                    1,
                    f"Invalid slug {bad_slug!r} raises ValidationError (1)",
                    "vaultgate",
                )
            for sec_slug in ("../escape", ".git", ".obsidian", "a/b", "a\\b"):
                check_raises(
                    lambda s=sec_slug: VaultGate.validate_slug(s),
                    SanctuaryViolationError,
                    2,
                    f"Sanctuary/traversal slug {sec_slug!r} raises SanctuaryViolationError (2)",
                    "vaultgate",
                )
            san_t = VaultGate.sanitize_title('Split/Brain: "Quorum" <Intersection>?*')
            check("/" not in san_t and ":" not in san_t and "?" not in san_t, "Illegal filename chars stripped", "vaultgate")

            # ------------------------------------------------------------------
            # 3. LockMgr Re-Entrancy, ESRCH Stale Break & Timeout (Exit Code 3)
            # ------------------------------------------------------------------
            init_res = cmd_init(store, argparse.Namespace())
            check(init_res["ok"] is True, "cmd_init succeeds in temp vault", "lock_io")

            with store.lock() as lk1:
                check(LockMgr._depths[lk1.key] == 1, "Outer lock depth == 1", "lock_io")
                with store.lock() as lk2:
                    check(LockMgr._depths[lk2.key] == 2, "Re-entrant inner lock depth == 2", "lock_io")
                    with store.lock() as lk3:
                        check(LockMgr._depths[lk3.key] == 3, "Triple re-entrant lock depth == 3", "lock_io")
                check(LockMgr._depths[lk1.key] == 1, "Depth decremented back to 1", "lock_io")
            check(lk1.key not in LockMgr._depths, "Lock released completely when depth hits 0", "lock_io")
            check(not lk1.lock_path.exists(), "Lockfile unlinked on release", "lock_io")

            # Dead PID (ESRCH) stale lock auto-break
            lock_file = test_state / ".mnemosyne.lock"
            lock_file.write_text(f"99999999:{time.time():.3f}\n", encoding="utf-8")
            with store.lock():
                check(lock_file.exists(), "Stale dead-PID lock broken and re-acquired", "lock_io")
            check(not lock_file.exists(), "Re-acquired lock cleanly unlinked", "lock_io")

            # Live another-PID lock timeout -> Exit Code 3
            parent_pid = os.getppid()
            if parent_pid > 1 and parent_pid != os.getpid():
                lock_file.write_text(f"{parent_pid}:{time.time():.3f}\n", encoding="utf-8")
                short_lock = LockMgr(lock_file, timeout_s=0.06, stale_s=60.0)
                check_raises(
                    lambda: short_lock.acquire(),
                    ConcurrencyOrCorruptionError,
                    3,
                    "Contended live lock raises ConcurrencyOrCorruptionError (Exit Code 3)",
                    "lock_io",
                )
                lock_file.unlink(missing_ok=True)

            # Corrupt JSON quarantine check
            corrupt_p = test_state / "topics" / "broken.json"
            corrupt_p.write_text("{corrupt json", encoding="utf-8")
            val_c = store.read_json("topics", "broken.json")
            check(val_c is None, "read_json returns None on corrupt JSON", "lock_io")
            check(not corrupt_p.exists(), "Corrupt file moved out of active path", "lock_io")
            check(
                (test_state / "topics" / "broken.json.corrupt.2026-10-18").exists(),
                "Corrupt file quarantined with .corrupt.<date> suffix",
                "lock_io",
            )

            # ------------------------------------------------------------------
            # 4. DAGEngine: Kahn's Topo-Sort, Cycles, Schema & Frontier Probe
            # ------------------------------------------------------------------
            # Cycle detection
            cyclic_dag = {
                "slug": "cyclic-test",
                "nodes": [
                    {
                        "id": "n1",
                        "kind": "concept",
                        "unconditional_truth": "UT 1",
                        "motivated_discovery": "MD 1",
                        "claim": "Claim 1",
                        "probe": "Why does mechanism A hold?",
                        "rubric": ["States mechanism A clearly"],
                        "edges": {"requires": ["n2"]},
                    },
                    {
                        "id": "n2",
                        "kind": "concept",
                        "unconditional_truth": "UT 2",
                        "motivated_discovery": "MD 2",
                        "claim": "Claim 2",
                        "probe": "Why does mechanism B hold?",
                        "rubric": ["States mechanism B clearly"],
                        "edges": {"requires": ["n1"]},
                    },
                ],
            }
            check_raises(
                lambda: DAGEngine.validate_and_sort_dag(cyclic_dag),
                ValidationError,
                1,
                "2-node cycle rejected with ValidationError (Exit Code 1)",
                "dag",
            )

            # Missing unconditional_truth / motivated_discovery on concept & procedure
            for kd in ("concept", "procedure"):
                missing_ut = {
                    "slug": "missing-ut",
                    "nodes": [
                        {
                            "id": "n1",
                            "kind": kd,
                            "unconditional_truth": "",
                            "motivated_discovery": "Valid discovery",
                            "claim": "C",
                            "probe": "P?",
                            "rubric": ["R"],
                        }
                    ],
                }
                check_raises(
                    lambda d=missing_ut: DAGEngine.validate_and_sort_dag(d),
                    ValidationError,
                    1,
                    f"Missing unconditional_truth on {kd} node raises ValidationError (1)",
                    "dag",
                )
                missing_md = {
                    "slug": "missing-md",
                    "nodes": [
                        {
                            "id": "n1",
                            "kind": kd,
                            "unconditional_truth": "Valid truth",
                            "motivated_discovery": "   ",
                            "claim": "C",
                            "probe": "P?",
                            "rubric": ["R"],
                        }
                    ],
                }
                check_raises(
                    lambda d=missing_md: DAGEngine.validate_and_sort_dag(d),
                    ValidationError,
                    1,
                    f"Missing motivated_discovery on {kd} node raises ValidationError (1)",
                    "dag",
                )

            # Dangling prerequisite detection
            dangling_dag = {
                "slug": "dangling-test",
                "nodes": [
                    {
                        "id": "n1",
                        "kind": "concept",
                        "unconditional_truth": "UT",
                        "motivated_discovery": "MD",
                        "claim": "C",
                        "probe": "P?",
                        "rubric": ["R"],
                        "edges": {"requires": ["nonexistent-node"]},
                    }
                ],
            }
            check_raises(
                lambda: DAGEngine.validate_and_sort_dag(dangling_dag),
                ValidationError,
                1,
                "Dangling prerequisite raises ValidationError (Exit Code 1)",
                "dag",
            )

            # Lexical stem-mirroring rejection
            mirrored_dag = {
                "slug": "mirror-test",
                "nodes": [
                    {
                        "id": "n1",
                        "kind": "concept",
                        "unconditional_truth": "UT",
                        "motivated_discovery": "MD",
                        "claim": "C",
                        "probe": "A mutex serializes concurrent thread execution using atomic compare and swap operations. What is the throughput impact?",
                        "rubric": [
                            "States that a mutex serializes concurrent thread execution using atomic compare and swap operations."
                        ],
                    }
                ],
            }
            check_raises(
                lambda: DAGEngine.validate_and_sort_dag(mirrored_dag, strict_stem_mirror=True),
                ValidationError,
                1,
                "Stem-mirroring rubric criterion raises ValidationError (Exit Code 1)",
                "dag",
            )

            # Build a realistic 8-node chain topic to test Kahn's sort and OPT-02 binary-search frontier probe
            chain_nodes = []
            for i in range(1, 9):
                chain_nodes.append({
                    "id": f"step-{i}",
                    "title": f"Consensus Step {i}",
                    "kind": "procedure" if i == 4 else ("fact" if i == 2 else "concept"),
                    "threshold": (i == 5),
                    "unconditional_truth": f"Axiom {i}: Every finite quorum intersection at level {i} preserves safety.",
                    "motivated_discovery": f"To prevent split-brain at stage {i}, we derive invariant {i} from stage {i-1}.",
                    "claim": f"Invariant {i} guarantees monotonic log commitment across leader transitions.",
                    "probe": f"How does invariant {i} guarantee monotonic commitment when leader {i} crashes?",
                    "transfer_probe": f"In a {2*i+1}-node cluster with asymmetric links, how does invariant {i} behave?",
                    "rubric": [
                        f"Explains pigeonhole overlap for stage {i} majorities.",
                        f"Concludes leader {i} must witness committed entries from term {i-1}.",
                    ],
                    "edges": {
                        "requires": [f"step-{i-1}"] if i > 1 else [],
                        "contrasts_with": ["step-1"] if i > 1 else [],
                        "analogous_to": [],
                    },
                    "mermaid_block": f"flowchart LR\n  A{i}[\"Node {i}\"] --> B{i}[\"Quorum {i}\"]",
                })

            raft_dag_file = tmp_root / "raft-dag.json"
            raft_dag_file.write_text(
                json.dumps(
                    {
                        "slug": "consensus-raft",
                        "title": "Raft Distributed Consensus",
                        "domain": "Distributed Systems",
                        "goal": "Implement Raft consensus from first principles",
                        "nodes": list(reversed(chain_nodes)),  # Purposely reversed to test Kahn's sort!
                    }
                ),
                encoding="utf-8",
            )
            vd_res = cmd_validate_dag(store, argparse.Namespace(file=str(raft_dag_file), json=None, topic=None, allow_stem_overlap=False, dry_run=False, replace=False, extend=False))
            check(vd_res["ok"] is True, "validate-dag succeeds on valid 8-node DAG", "dag")
            check(
                vd_res["topological_order"] == [f"step-{i}" for i in range(1, 9)],
                "Kahn's O(V+E) topological sort orders step-1..step-8 accurately from reversed input",
                "dag",
            )

            # OPT-02 Binary-Search Frontier Probe on 8-node chain (max_probes <= ceil(log2 8) + 2 = 5)
            fp1 = cmd_next(store, argparse.Namespace(topic="consensus-raft", frontier_of="step-8", due=False, interleave=False))
            check(fp1["status"] == "probing", "Initial frontier probe status is 'probing'", "dag")
            check(fp1["probe_bounds"] == [0, 7], "Initial probe_bounds == [0, 7]", "dag")
            check(fp1["candidate_node"]["id"] == "step-4", "Midpoint of [0..7] is index 3 (step-4)", "dag")

            # Pass step-4 -> credits step-1..step-4, bounds become [4, 7], next candidate step-6 (index 5)
            pr1 = cmd_probe(store, argparse.Namespace(topic="consensus-raft", node="step-4", result="pass", target="step-8"))
            check(set(pr1["credited_nodes"]) == {"step-1", "step-2", "step-3", "step-4"}, "Passing step-4 credits step-1..step-4", "dag")
            check(pr1["probe_bounds"] == [4, 7], "Bounds narrow to [4, 7]", "dag")
            check(pr1["candidate_node"]["id"] == "step-6", "Next midpoint is step-6", "dag")

            # Fail step-6 -> bounds become [4, 4], next candidate step-5 (index 4)
            pr2 = cmd_probe(store, argparse.Namespace(topic="consensus-raft", node="step-6", result="fail", target="step-8"))
            check(pr2["probe_bounds"] == [4, 4], "Bounds narrow to [4, 4]", "dag")
            check(pr2["candidate_node"]["id"] == "step-5", "Next midpoint is step-5", "dag")

            # Fail step-5 -> bounds become [4, 3] (low > high -> bracketed! floor=step-4, ceiling=step-5)
            pr3 = cmd_probe(store, argparse.Namespace(topic="consensus-raft", node="step-5", result="fail", target="step-8"))
            check(pr3["bracketed"] is True, "Frontier is bracketed after 3 probes (<= ceil(log2 8)+2)", "dag")
            check(pr3["status"] == "frontier_found", "Frontier status == 'frontier_found'", "dag")
            check(pr3["floor_node"] == "step-4", "Floor node is step-4", "dag")
            check(pr3["ceiling_node"] == "step-5", "Ceiling node is step-5", "dag")
            check(pr3["teach_from"] == "step-5", "Teach plan anchored at step-5", "dag")
            check(pr3["probes_taken"] == 3 and pr3["probes_taken"] <= pr3["max_probes"], "Probe count within logarithmic bound", "dag")

            # Verify prerequisite propagation (weight=0.5) occurred on step-1..step-3
            t_loaded = store.load_topic("consensus-raft")
            by_id_loaded = {n["id"]: n for n in t_loaded["nodes"]}
            check(by_id_loaded["step-3"].get("implicit_credit") == 0.5, "Prerequisite propagation recorded weight=0.5 on step-3", "dag")

            # ------------------------------------------------------------------
            # 5. FSRS-4.5 Analytical Equations, Slip Floor & Dose Caps
            # ------------------------------------------------------------------
            for g_idx, expected_s0 in enumerate(DEFAULT_W[:4], start=1):
                s0_calc = FSRSEngine.init_stability(g_idx)
                check(abs(s0_calc - expected_s0) < 1e-6, f"S0({g_idx}) == {expected_s0}", "fsrs")
                d0_calc = FSRSEngine.init_difficulty(g_idx)
                expected_d0 = clamp_num(DEFAULT_W[4] - (g_idx - 3) * DEFAULT_W[5], 1.0, 10.0)
                check(abs(d0_calc - expected_d0) < 1e-6, f"D0({g_idx}) == {expected_d0:.4f}", "fsrs")

            # Power-law retrievability R(t=S, S) == 0.90 exactly because FACTOR = 19/81 and DECAY = -0.5
            for s_test in (1.0, 3.7145, 10.0, 45.0, 120.0):
                r_at_s = FSRSEngine.retrievability(s_test, s_test)
                check(abs(r_at_s - 0.90) < 1e-9, f"R(t=S={s_test}, S) == 0.90 exactly", "fsrs")
                r_at_0 = FSRSEngine.retrievability(0.0, s_test)
                check(abs(r_at_0 - 1.0) < 1e-9, f"R(0, {s_test}) == 1.0", "fsrs")

            # Optimal interval at R_req = 0.90 and multiplier = 1.0 equals round(S)
            for s_ivl in (2.4, 3.7145, 13.8206, 30.0, 100.0):
                ivl_calc = FSRSEngine.optimal_interval(s_ivl, 0.90, 1.0)
                check(ivl_calc == round(s_ivl), f"optimal_interval({s_ivl}, 0.90) == {round(s_ivl)}", "fsrs")

            # Stability transitions: Recall (G=2,3,4) increases S; Lapse (G=1) decreases or caps S
            st_init, _, _ = FSRSEngine.apply_rating(FSRSState(), 3, date(2026, 10, 18))
            check(st_init.s == 3.7145 and st_init.d == 5.1618 and st_init.interval == 4, "Initial Good encode state", "fsrs")

            st_hard, _, _ = FSRSEngine.apply_rating(st_init, 2, date(2026, 10, 22))
            st_good, _, _ = FSRSEngine.apply_rating(st_init, 3, date(2026, 10, 22))
            st_easy, _, _ = FSRSEngine.apply_rating(st_init, 4, date(2026, 10, 22))
            check(st_init.s < st_hard.s < st_good.s < st_easy.s, "Recall stability strictly monotonic in rating G (2 < 3 < 4)", "fsrs")
            check(st_hard.d > st_good.d > st_easy.d, "Next difficulty strictly monotonic inverse in rating G", "fsrs")

            # Lapse & Post-Lapse Relearning Dose Caps (c1=2d, c2=6d)
            st_lapsed, trans_l, _ = FSRSEngine.apply_rating(st_good, 1, date(2026, 11, 2), is_threshold=False)
            check(st_lapsed.s <= st_good.s, "Lapse never increases stability", "fsrs")
            check(st_lapsed.lapses == 1, "Lapse increments lapses counter", "fsrs")
            check(st_lapsed.relearn_step == 2, "Lapse sets relearn_step=2 on standard node", "fsrs")
            check(st_lapsed.interval == 1, "Lapse interval capped at 1 day", "fsrs")

            # First post-lapse recall -> interval capped at c1 = 2 days
            st_rel1, trans_r1, _ = FSRSEngine.apply_rating(st_lapsed, 4, date(2026, 11, 3))
            check(st_rel1.interval <= 2 and trans_r1["dose_capped"] is True, "First post-lapse recall interval capped at c1=2 days", "fsrs")
            check(st_rel1.relearn_step == 1, "relearn_step decremented to 1", "fsrs")

            # Second post-lapse recall -> interval capped at c2 = 6 days
            st_rel2, trans_r2, _ = FSRSEngine.apply_rating(st_rel1, 4, date(2026, 11, 5))
            check(st_rel2.interval <= 6 and trans_r2["dose_capped"] is True, "Second post-lapse recall interval capped at c2=6 days", "fsrs")
            check(st_rel2.relearn_step == 0, "relearn_step decremented to 0 after second post-lapse recall", "fsrs")

            # Procedure node execution slip floor: G=1 with error_class="slip" on procedure node -> floored to G=2!
            st_slip, _, eff_g_slip = FSRSEngine.apply_rating(
                st_good, 1, date(2026, 11, 2), node_kind="procedure", error_class="slip"
            )
            check(eff_g_slip == 2, "Procedure node with error_class='slip' floors G=1 to G=2 (hard/partial)", "fsrs")
            check(st_slip.lapses == st_good.lapses, "Procedure slip does not increment memory lapses", "fsrs")

            # ------------------------------------------------------------------
            # 6. StashEngine, Claim-Check SHA-256 & Receipt Validation
            # ------------------------------------------------------------------
            stash_res = cmd_stash(
                store,
                argparse.Namespace(
                    action="add",
                    file=None,
                    json=json.dumps({
                        "topic": "consensus-raft",
                        "node": "step-5",
                        "production": "Pigeonhole overlap guarantees stage 5 majorities intersect so leader 5 sees term 4 commits.",
                        "confidence": 4,
                        "kind": "encode",
                    }),
                ),
            )
            check(stash_res["ok"] is True and stash_res["pending"] == 1, "stash add persists record", "stash_receipt")
            sid_5 = stash_res["sid"]
            sha_5 = stash_res["stash_sha256"]

            # Zero-context export-assessor check
            env_5 = cmd_stash(store, argparse.Namespace(action="export-assessor", sid=sid_5, out=None))
            expected_env_keys = {
                "sid", "stash_sha256", "topic", "node", "kind", "event_kind",
                "node_kind", "claim", "probe", "rubric", "production",
                "produced", "production_clipped", "confidence", "thinking",
            }
            check(set(env_5.keys()) == expected_env_keys, "export-assessor emits exact zero-context key whitelist", "stash_receipt")
            for forbidden_k in ("fsrs", "s", "d", "due", "unconditional_truth", "motivated_discovery", "gold_grade"):
                check(forbidden_k not in env_5, f"export-assessor strips {forbidden_k}", "stash_receipt")

            # RFC-002: Think-Out-Loud protocol verification
            stash_thinking_res = cmd_stash(
                store,
                argparse.Namespace(
                    action="add",
                    file=None,
                    json=json.dumps({
                        "topic": "consensus-raft",
                        "node": "step-1",
                        "production": "Nodes form quorums of size > N/2.",
                        "thinking": "Because two strict majorities must intersect at least at one node by the pigeonhole principle.",
                        "confidence": 4,
                        "kind": "encode",
                        "produced": True,
                    }),
                ),
            )
            check(stash_thinking_res["ok"] is True, "stash add with thinking succeeds", "stash_receipt")
            sid_th = stash_thinking_res["sid"]
            env_th = cmd_stash(store, argparse.Namespace(action="export-assessor", sid=sid_th, out=None))
            check(env_th.get("thinking") == "Because two strict majorities must intersect at least at one node by the pigeonhole principle.", "Thinking field preserved in export-assessor envelope", "stash_receipt")
            cmd_stash(store, argparse.Namespace(action="pop", sid=sid_th))

            # Tampered stash_sha256 in receipt -> Exit Code 1 & stash untouched
            check_raises(
                lambda: cmd_receipt(
                    store,
                    argparse.Namespace(
                        file=None,
                        json=json.dumps({
                            "sid": sid_5,
                            "stash_sha256": "0" * 64,
                            "grade": "recalled",
                            "rating": "good",
                            "score": 3,
                        }),
                    ),
                ),
                ValidationError,
                1,
                "Forged/mismatched stash_sha256 rejected with ValidationError (Exit Code 1)",
                "stash_receipt",
            )
            check(len(store.read_jsonl("stash.jsonl")) == 1, "Stash untouched after rejected receipt", "stash_receipt")

            # produced: false with score >= 3 -> Exit Code 1
            for bad_score, bad_rating in ((3, "good"), (4, "easy")):
                check_raises(
                    lambda sc=bad_score, rt=bad_rating: cmd_receipt(
                        store,
                        argparse.Namespace(
                            file=None,
                            json=json.dumps({
                                "sid": sid_5,
                                "stash_sha256": sha_5,
                                "produced": False,
                                "score": sc,
                                "rating": rt,
                                "grade": "recalled",
                            }),
                        ),
                    ),
                    ValidationError,
                    1,
                    f"produced: false with score={bad_score} ({bad_rating}) rejected with ValidationError (Exit Code 1)",
                    "stash_receipt",
                )

            # Valid receipt settlement & idempotent duplicate retry
            rec_ok = cmd_receipt(
                store,
                argparse.Namespace(
                    file=None,
                    json=json.dumps({
                        "sid": sid_5,
                        "stash_sha256": sha_5,
                        "grade": "recalled",
                        "rating": "good",
                        "score": 3,
                        "criteria_met": [True, True],
                        "rationale": "Both rubric criteria satisfied.",
                    }),
                ),
            )
            check(rec_ok["ok"] is True and rec_ok["results"][0]["applied"] is True, "Valid receipt settles cleanly", "stash_receipt")
            check(len(store.read_jsonl("stash.jsonl")) == 0, "Settled sid drained from stash.jsonl", "stash_receipt")

            # Idempotent retry of same sid
            rec_dup = cmd_receipt(
                store,
                argparse.Namespace(
                    file=None,
                    json=json.dumps({
                        "sid": sid_5,
                        "stash_sha256": sha_5,
                        "grade": "recalled",
                        "rating": "good",
                        "score": 3,
                    }),
                ),
            )
            check(
                rec_dup["ok"] is True and rec_dup["results"][0]["idempotent_noop"] is True,
                "Duplicate sid receipt retry is an idempotent no-op (Exit Code 0)",
                "stash_receipt",
            )

            # Test stash pop & clear
            s_tmp = cmd_stash(
                store,
                argparse.Namespace(
                    action="add",
                    file=None,
                    json=json.dumps({"topic": "consensus-raft", "node": "step-6", "production": "Draft answer"}),
                ),
            )
            pop_res = cmd_stash(store, argparse.Namespace(action="pop", sid=s_tmp["sid"]))
            check(pop_res["ok"] is True and pop_res["pending"] == 0, "stash pop removes entry", "stash_receipt")

            # ------------------------------------------------------------------
            # 7. ASTEval (`verify-expr`, OPT-03 Cached Vector & 5-Slip Detection)
            # ------------------------------------------------------------------
            equiv_pairs = [
                (r"\frac{n(n-1)}{2}", "0.5 * n * (n - 1)", "n"),
                (r"\sqrt{x^2 + y^2}", "(x**2 + y**2)**0.5", "x,y"),
                (r"2\sin(x)\cos(x)", "sin(2*x)", "x"),
                (r"\ln(e^{2x})", "2*x", "x"),
                ("comb(n, 2)", "n*(n-1)/2", "n"),
                ("perm(n, 2)", "n*(n-1)", "n"),
                ("factorial(5)", "120", None),
                ("gcd(48, 18)", "6", None),
                ("(x + 1)(x - 1)", "x^2 - 1", "x"),
            ]
            for exp_e, act_e, v_str in equiv_pairs:
                rep = cmd_verify_expr(store, argparse.Namespace(expected=exp_e, actual=act_e, vars=v_str))
                check(rep["equivalent"] is True, f"verify-expr equivalence: {exp_e} == {act_e}", "asteval")
                check(rep["slip_candidate"] is False, f"Equivalent expr has slip_candidate=False: {exp_e}", "asteval")

            # 5 Structural Slips Detection
            slip_cases = [
                ("n*(n-1)/2", "n*(n-1)/2 + 1", "off_by_one_plus"),
                ("n*(n-1)/2", "n*(n-1)/2 - 1", "off_by_one_minus"),
                ("2*x + 4", "x + 2", "missing_factor_2"),
                ("x^2 + 3*x", "2*(x^2 + 3*x)", "extra_factor_2"),
                ("x^2 - 5*x", "5*x - x^2", "sign_flip"),
            ]
            for exp_s, act_s, expected_slip_kind in slip_cases:
                rep_s = cmd_verify_expr(store, argparse.Namespace(expected=exp_s, actual=act_s, vars=None))
                check(rep_s["equivalent"] is False, f"Slip {expected_slip_kind} is not equivalent", "asteval")
                check(rep_s["slip_candidate"] is True, f"Slip {expected_slip_kind} sets slip_candidate=True", "asteval")
                check(rep_s["slip_kind"] == expected_slip_kind, f"Diagnosed slip_kind == {expected_slip_kind}", "asteval")
                check(rep_s["error_class_hint"] == "slip", f"Slip error_class_hint == 'slip' for {expected_slip_kind}", "asteval")

            # Conceptual non-slip mismatch
            rep_conc = cmd_verify_expr(store, argparse.Namespace(expected="n*(n-1)/2", actual="n^3 + 7", vars="n"))
            check(rep_conc["equivalent"] is False and rep_conc["slip_candidate"] is False, "Conceptual wrong formula is not a slip", "asteval")
            check(rep_conc["error_class_hint"] == "conceptual", "Conceptual wrong formula hints 'conceptual'", "asteval")

            # DoS & Domain Guards on verify-expr (OPT-03)
            dos_expressions = [
                "2**10000",
                "10**7**20",
                "factorial(171)",
                "factorial(-1)",
                "comb(200, 5)",
                "perm(180, 2)",
                "exp(710)",
                "gcd(10**19, 5)",
                "__import__('os').system('echo pwn')",
                "(lambda x: x)(1)",
                "[x for x in range(10)]",
                "x.__class__",
                "+".join(["x"] * 260),  # > 256 AST nodes
                "(" * 30 + "x" + ")" * 30,
            ]
            # Wait: parentheses don't add AST nodes in Python, nested unary/binary ops do:
            deep_expr = " + ".join(["1"] * 30)
            for bad_expr in dos_expressions[:-1] + [deep_expr]:
                check_raises(
                    lambda b=bad_expr: cmd_verify_expr(store, argparse.Namespace(expected="x", actual=b, vars="x")),
                    ValidationError,
                    1,
                    f"ASTEval rejects unsafe/DoS expression {bad_expr[:32]!r} with ValidationError (1)",
                    "asteval",
                )

            # ------------------------------------------------------------------
            # 8. MDCompiler (`synthesize`), SEC-YAML-01, OCC & `sync-sr` Bridge
            # ------------------------------------------------------------------
            synth_res = cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            check(synth_res["ok"] is True, "cmd_synthesize succeeds", "md_sync")
            check(build_arg_parser().parse_args(["synthesize", "--all"]).all_nodes is False, "synthesize --all means all topics, not notes about ideas that were not learned", "md_sync")
            check(synth_res["compiled_notes_count"] == 5, "5 credited nodes (step-1..step-5) compiled to Markdown", "md_sync")
            check({n["status"] for n in synth_res["compiled_notes"]} == {"fleeting"}, "One right answer does not make a permanent note", "md_sync")
            raft_home = test_vault / topic_folder(store.home(), store.load_topic("consensus-raft"))
            check("✅ Remembered" not in (raft_home / "Raft Distributed Consensus MoC.md").read_text(encoding="utf-8"), "The MoC gives no ✅ to a fleeting note", "md_sync")
            # The checks below are about permanent notes: remember these five on a later day
            topic_later = store.load_topic("consensus-raft")
            for nd in topic_later["nodes"][:5]:
                nd["recall"]["later"] = "2026-10-19"
            store.save_topic(topic_later)
            synth_res = cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            check({n["status"] for n in synth_res["compiled_notes"]} == {"permanent"}, "Remembered on a later day: the notes become permanent", "md_sync")

            moc_file = raft_home / "Raft Distributed Consensus MoC.md"
            check(moc_file.is_file(), "The map is in the folder of the topic", "md_sync")
            moc_text = moc_file.read_text(encoding="utf-8")
            check("flowchart TD" in moc_text and "✅" in moc_text and "🔒" in moc_text, "MoC contains Mermaid DAG and mastery badges", "md_sync")

            # RFC-002: Native Obsidian Canvas verification
            canvas_file = raft_home / "Raft Distributed Consensus.canvas"
            check(canvas_file.is_file(), "The canvas is in the folder of the topic", "md_sync")
            canvas_data = json.loads(canvas_file.read_text(encoding="utf-8"))
            check("nodes" in canvas_data and "edges" in canvas_data, "Canvas has nodes and edges", "md_sync")
            check(any(n.get("type") == "group" for n in canvas_data["nodes"]), "Canvas contains cluster group", "md_sync")
            check(any("Consensus Step 5" in n.get("text", "") for n in canvas_data["nodes"]), "Canvas contains node text card", "md_sync")
            check(len(canvas_data["edges"]) >= 4, "Canvas contains prerequisite edges", "md_sync")

            # RFC-002: World Model Canvas verification
            cv_res = cmd_canvas(store, argparse.Namespace(topic=None, global_model=True, all=True))
            check(cv_res["ok"] is True, "cmd_canvas succeeds", "md_sync")
            wm_file = test_vault / store.home() / "Mnemosyne World Model.canvas"
            check(wm_file.is_file(), "The canvas of all topics is at the top of the Mnemosyne folder", "md_sync")
            wm_data = json.loads(wm_file.read_text(encoding="utf-8"))
            check(len(wm_data["nodes"]) > 0, "World model canvas has nodes", "md_sync")

            # TASK-11: the canvas dock reveals the graph by progress and never shows an answer early
            canvas_html = _generate_dock_canvas_html()
            check("Mnemosyne — Study Dock" in canvas_html and 'id="stage"' in canvas_html, "Canvas dock HTML has its stage", "md_sync")
            check("Think Out Loud" in canvas_html and "toggleDictation(" in canvas_html, "Canvas dock keeps Think Out Loud and dictation", "md_sync")
            check("https://" not in canvas_html, "Canvas dock loads nothing from outside", "md_sync")
            dock_fonts = re.findall(r"/fonts/([a-z0-9-]+\.woff2)", canvas_html)
            check(len(dock_fonts) == 5 and all((DOCK_FONTS_DIR / f).is_file() for f in dock_fonts), "Every font of the canvas dock is in assets/fonts", "md_sync")
            dock_day = current_date()
            def dock_node(nid: str, requires: List[str], due_in: Optional[int]) -> Dict[str, Any]:
                fsrs = {"s": 5.0, "d": 5.0, "due": (dock_day + timedelta(days=due_in)).isoformat(),
                        "last": (dock_day - timedelta(days=5)).isoformat(), "reps": 2} if due_in is not None else None
                return {"id": nid, "title": f"TITLE-{nid}", "claim": f"CLAIM-{nid}", "probe": f"PROBE-{nid}", "rubric": ["r"],
                        "edges": {"requires": requires}, "state": "review" if fsrs else "new", "fsrs": fsrs}
            store.save_topic({"slug": "dock-check", "title": "Dock check", "domain": "Test", "nodes": [
                dock_node("fresh", [], 9), dock_node("late", [], -1), dock_node("open", ["fresh"], None), dock_node("far", ["open"], None),
            ]})
            def dock_nodes() -> Dict[str, Dict[str, Any]]:
                world = build_dock_world(store)
                return {n["id"]: n for t in world["topics"] if t["slug"] == "dock-check" for n in t["nodes"]}
            seen = dock_nodes()
            check([seen[k]["status"] for k in ("fresh", "late", "open", "far")] == ["known", "due", "ready", "locked"], "Canvas dock states follow progress", "md_sync")
            check("CLAIM-fresh" in json.dumps(seen["fresh"]) and abs(seen["fresh"]["memory"] - 0.9) < 0.001, "A remembered node shows its claim and its recall chance", "md_sync")
            check(not any(f"CLAIM-{k}" in json.dumps(seen[k]) for k in ("late", "open", "far")), "No claim is sent while an answer is owed", "md_sync")
            check("TITLE" not in json.dumps(seen["far"]) and "PROBE" not in json.dumps(seen["far"]), "A node that is not reached yet has no title or probe", "md_sync")
            rev_before = dock_rev(store)
            stash_before = store.read_jsonl("stash.jsonl")
            store.write_jsonl(stash_before + [{"topic": "dock-check", "node": "late", "production": "mine"}], "stash.jsonl")
            seen = dock_nodes()
            check(seen["late"]["waiting"] and seen["late"]["claim"] == "CLAIM-late" and seen["late"]["words"] == "mine", "The claim is sent once the answer is committed", "md_sync")
            check(not any(q["node"] == "late" for q in build_dock_world(store)["queue"]), "An answer that waits for grading leaves the study queue", "md_sync")
            check(dock_rev(store) != rev_before, "The dock notices a changed state", "md_sync")
            class Desk:
                """Stands in for the grader of scripts/dock.py."""
                tick, failed, busy = 1, {}, True
                planner: Any = None
                def is_grading(self, _sid: Any) -> bool:
                    return self.busy
            desk = Desk()
            world = build_dock_world(store, desk)
            check(world["grader"] is True and world["grading"] == 1, "The dock knows how many answers are being graded", "md_sync")
            rev_busy = dock_rev(store, desk)
            desk.tick = 2
            check(dock_rev(store, desk) != rev_busy, "The dock notices progress of the grader", "md_sync")
            check(slug_of("  C++ / Go! ", "x") == "c-go" and slug_of("学中文", "topic") == "topic", "Every title gives a usable slug", "md_sync")
            check(build_dock_world(store)["grader"] is False, "Without a grader the dock says so", "md_sync")
            lesson = {"problem": "P", "guess": "G?", "idea": "I", "examples": [{"show": "a", "say": "b"}], "exercise": {"ask": "Q", "answer": "A"}, "drawing": "<svg/>"}
            check(DAGEngine.lesson_problems(None) == [] and DAGEngine.lesson_problems(lesson) == [], "A lesson is optional", "md_sync")
            for broken in ({"problem": ""}, {"idea": None}, {"examples": ["a"]}, {"exercise": {"ask": "Q"}}, {"drawing": "<img src=x>"}, {"hint": 3}):
                check(len(DAGEngine.lesson_problems({**lesson, **broken})) == 1, f"A lesson with a wrong {next(iter(broken))} is rejected", "md_sync")
            told = lesson_request({"id": "n", "title": "T", "rubric": ["r"], "lesson": lesson}, {"step": "missed", "attempt": "2"}, {"probe": "Q?", "production": "mine", "rationale": "why"})
            check(told["learner"] == "mine" and told["attempt"] == 2 and "drawing" not in told["lesson"] and told["grade"]["criteria"] == ["r"], "The teacher gets the lesson and the graded answer", "md_sync")
            check("lesson" not in json.dumps(build_dock_world(store)["topics"][0]["nodes"]), "A lesson is only sent when its card is opened", "md_sync")
            check([seen[k]["passed"] for k in ("fresh", "open")] == [True, False], "The page knows which ideas were answered right", "md_sync")
            store.write_jsonl(stash_before, "stash.jsonl")
            store.state_path("topics", "dock-check.json").unlink()

            # Another website open in the browser must not read or change anything through the dock
            bound_before = MnemosyneStudyDockHandler.store
            MnemosyneStudyDockHandler.store = store
            dock_port = 7654
            class DockVisitor:
                """One request, handed to the dock without opening a port."""
                def __init__(self, raw: bytes) -> None:
                    self.raw, self.reply = raw, b""
                def makefile(self, *_args: Any) -> Any:
                    f = tempfile.TemporaryFile()
                    f.write(self.raw)
                    f.seek(0)
                    return f
                def sendall(self, data: bytes) -> None:
                    self.reply += bytes(data)
            def dock_ask(method: str, path: str, headers: Dict[str, str], body: Optional[str] = None) -> Tuple[int, Dict[str, str]]:
                data = (body or "").encode("utf-8")
                sent = {"Host": f"127.0.0.1:{dock_port}", "Content-Length": str(len(data)), **headers}
                visitor = DockVisitor(f"{method} {path} HTTP/1.0\r\n".encode() + "".join(f"{k}: {v}\r\n" for k, v in sent.items()).encode() + b"\r\n" + data)
                MnemosyneStudyDockHandler(visitor, ("127.0.0.1", 0), None)
                lines = visitor.reply.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
                return int(lines[0].split()[1]), {k.lower(): v for k, v in (line.split(": ", 1) for line in lines[1:])}
            try:
                own = f"http://127.0.0.1:{dock_port}"
                answer = json.dumps({"topic": "x", "node": "x", "production": "x"})
                status, headers = dock_ask("GET", "/api/rev", {"Sec-Fetch-Site": "same-origin"})
                check(status == 200 and "access-control-allow-origin" not in headers, "The dock page reads its data, and no other site is invited to", "md_sync")
                check(dock_ask("GET", "/api/rev", {})[0] == 200, "Command line tools can still read the dock API", "md_sync")
                check(dock_ask("POST", "/api/tutor", {"Origin": own}, "{}")[0] == 409 and dock_ask("GET", "/api/tutor?id=1", {})[0] == 409, "Without Claude the dock says that it has no teacher", "md_sync")
                check(dock_ask("POST", "/api/stash", {"Origin": own}, "not json")[0] == 400, "The dock page may post", "md_sync")
                check(dock_ask("POST", "/api/plan", {"Origin": own}, "{}")[0] == 409, "Without Claude the dock plans nothing", "md_sync")
                check(dock_ask("POST", "/api/topic/create", {"Origin": own}, json.dumps({"title": "Tea & Écologie", "goal": "g"}))[0] == 200, "The dock creates a topic", "md_sync")
                check(store.load_topic("tea-ecologie")["nodes"] == [] and not any(test_vault.rglob("Tea*")), "An empty topic writes nothing into the vault", "md_sync")
                check(dock_ask("POST", "/api/topic/create", {"Origin": own}, json.dumps({"title": "Tea, écologie"}))[0] == 409, "A topic is not created twice", "md_sync")
                store.state_path("topics", "tea-ecologie.json").unlink()
                check(dock_ask("GET", "/classic", {})[0] == 404, "The classic dock is gone", "md_sync")
                stash_was = store.read_jsonl("stash.jsonl")
                for label, method, path, sent in (
                    ("reads the API", "GET", "/api/world", {"Sec-Fetch-Site": "cross-site"}),
                    ("posts an answer", "POST", "/api/stash", {"Origin": "https://evil.example", "Content-Type": "text/plain"}),
                    ("posts from a sandboxed frame", "POST", "/api/stash", {"Origin": "null"}),
                    ("posts from another local port", "POST", "/api/stash", {"Origin": "http://127.0.0.1:1"}),
                    ("points its domain at this computer", "GET", "/api/world", {"Host": f"evil.example:{dock_port}"}),
                    ("does the same to post", "POST", "/api/stash", {"Host": f"evil.example:{dock_port}", "Origin": f"http://evil.example:{dock_port}"}),
                ):
                    check(dock_ask(method, path, sent, answer if method == "POST" else None)[0] == 403, f"The dock refuses a website that {label}", "md_sync")
                check(store.read_jsonl("stash.jsonl") == stash_was, "Refused requests leave the stash as it was", "md_sync")
                check(dock_ask("GET", "/", {})[1].get("x-frame-options") == "DENY", "No website can show the dock inside its own page", "md_sync")
            finally:
                MnemosyneStudyDockHandler.store = bound_before


            note5_file = raft_home / "Consensus Step 5.md"
            check(note5_file.is_file(), "The note is in the folder of the topic", "md_sync")
            note5_text = note5_file.read_text(encoding="utf-8")

            # Verify all 5 epistemological blocks & unquoted sr-due
            for req_block in (
                "> [!important] Unconditional Truth",
                "## Motivated Discovery",
                "> [!quote] Learner's Own Words",
                "## Visual Model",
                "> [!warning] Misconceptions & Traps Overcome",
                "sr-due: 2026-10-22",
                "sr-interval: 4",
                "sr-ease: 221",
            ):
                check(req_block in note5_text, f"Compiled note contains {req_block!r}", "md_sync")

            # SEC-YAML-01: Add custom user YAML keys (including block scalar and wikilink) and custom outer prose
            sp_orig, pr_orig, rb_orig = MDCompiler.parse_frontmatter_spans(note5_text)
            custom_yaml_inject = (
                '---\n'
                'up: "[[Distributed Systems MoC]]"\n'
                'cssclasses:\n'
                '  - zettel-permanent\n'
                '  - math-heavy\n'
                'custom_block: |\n'
                '  line one of user block\n'
                '  line two of user block\n'
                + note5_text[4:].replace("tags:\n", "tags:\n  - user/custom-tag\n", 1)
            )
            custom_full = custom_yaml_inject + "\nMy custom personal Zettelkasten note at the bottom!\n"
            note5_file.write_text(custom_full, encoding="utf-8")

            # Re-synthesize and verify byte-for-byte preservation of user YAML spans, merged tags, and outer prose
            cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            re_text = note5_file.read_text(encoding="utf-8")
            check('up: "[[Distributed Systems MoC]]"' in re_text, "Custom user wikilink key preserved verbatim", "md_sync")
            check("  - zettel-permanent\n  - math-heavy" in re_text, "Custom user list span preserved verbatim", "md_sync")
            check("  line one of user block\n  line two of user block" in re_text, "Custom user block scalar preserved verbatim", "md_sync")
            check("  - user/custom-tag" in re_text and "  - review" in re_text, "User tags and Mnemosyne tags additively merged", "md_sync")
            check("My custom personal Zettelkasten note at the bottom!" in re_text, "Outer prose outside managed markers preserved", "md_sync")

            # OPT-01 Fast-Path: Unchanged notes are skipped in O(1) via os.stat()
            sr_fast = cmd_sync_sr(store, argparse.Namespace(topic="consensus-raft"))
            check(sr_fast["fast_skipped"] == 5 and sr_fast["reconciled_count"] == 0, "OPT-01 stat() fast-path skips all 5 unchanged notes", "md_sync")

            # Reverse sync-sr: Simulate an external review in Obsidian SR plugin (sr-due changed, sr-ease increased by +10 -> Easy G=4)
            mod_sr_text = re_text.replace("sr-due: 2026-10-22", "sr-due: 2026-10-30").replace("sr-interval: 4", "sr-interval: 12").replace("sr-ease: 221", "sr-ease: 231")
            note5_file.write_text(mod_sr_text, encoding="utf-8")

            sr_reconcile = cmd_sync_sr(store, argparse.Namespace(topic="consensus-raft"))
            check(sr_reconcile["reconciled_count"] == 1, "sync-sr detects and reconciles external Obsidian SR review", "md_sync")
            rec_item = sr_reconcile["reconciled"][0]
            check(rec_item["node"] == "step-5" and rec_item["inferred_score"] == 4 and rec_item["inferred_rating"] == "easy", "Reverse SR math infers G=4 (easy) from delta_ease=+10", "md_sync")

            # Verify receipt was logged with source="obsidian-sr" and excluded from blind retention/refit
            ret_check = cmd_retention(store, argparse.Namespace(topic="consensus-raft"))
            check(ret_check["obsidian_sr_reviews_excluded"] == 1, "obsidian-sr receipt excluded from blind retention metrics", "md_sync")

            # OCC Conflict Snapshot: User manually edits INSIDE <!-- mnemosyne:start --> ... <!-- mnemosyne:end -->
            curr_note5 = note5_file.read_text(encoding="utf-8")
            tampered_inner = curr_note5.replace("## Motivated Discovery", "## Motivated Discovery\nUSER MANUAL INNER EDIT!")
            note5_file.write_text(tampered_inner, encoding="utf-8")
            synth_occ = cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            check(len(synth_occ["conflicts"]) == 1, "OCC detects inner managed-block edit and creates conflict snapshot", "md_sync")
            conflict_rel = synth_occ["conflicts"][0]
            conflict_abs = test_vault / conflict_rel
            check(conflict_abs.is_file() and "USER MANUAL INNER EDIT!" in conflict_abs.read_text(encoding="utf-8"), "Conflict snapshot preserves user's manual inner edit", "md_sync")

            # Corrupted markers / malformed frontmatter on existing file -> Exit Code 3 without clobbering
            broken_marker_text = note5_file.read_text(encoding="utf-8").replace(_MANAGED_END, "<!-- broken marker -->")
            note5_file.write_text(broken_marker_text, encoding="utf-8")
            check_raises(
                lambda: cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False)),
                ConcurrencyOrCorruptionError,
                3,
                "Missing <!-- mnemosyne:end --> marker raises ConcurrencyOrCorruptionError (Exit Code 3)",
                "md_sync",
            )
            check(
                note5_file.read_text(encoding="utf-8") == broken_marker_text,
                "Corrupted file is never clobbered on Exit Code 3",
                "md_sync",
            )
            # Restore valid note
            note5_file.unlink()
            cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))

            # Full Zettelkasten Graduation: Fleeting (score <= 2) -> Permanent (score >= 3) with user prose migration
            st6_res = cmd_stash(
                store,
                argparse.Namespace(
                    action="add",
                    file=None,
                    json=json.dumps({
                        "topic": "consensus-raft",
                        "node": "step-6",
                        "production": "Partial attempt at step 6 mechanism without full invariant.",
                        "confidence": 2,
                        "kind": "encode",
                    }),
                ),
            )
            sid6_fl = st6_res["sid"]
            sha6_fl = st6_res["stash_sha256"]
            cmd_receipt(
                store,
                argparse.Namespace(
                    positional_file=None,
                    file=None,
                    json=json.dumps({
                        "sid": sid6_fl,
                        "stash_sha256": sha6_fl,
                        "topic": "consensus-raft",
                        "node": "step-6",
                        "grade": "partial",
                        "rating": "hard",
                        "score": 2,
                        "produced": True,
                        "confidence": 2,
                        "production": "Partial attempt at step 6 mechanism without full invariant.",
                        "rationale": "Partial recall (score 2) -> stays in learning/fleeting stage.",
                    }),
                ),
            )
            synth_fl = cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            note6_file = raft_home / "Consensus Step 6.md"
            check(note6_file.is_file(), "An idea that is still being learned has its note in the same folder", "md_sync")
            fl6_text = note6_file.read_text(encoding="utf-8")
            check('status: "fleeting"' in fl6_text, "Fleeting note has status: 'fleeting' in YAML frontmatter", "md_sync")
            moc_fl_text = moc_file.read_text(encoding="utf-8")
            check("| [[Consensus Step 6]] | 🔄" in moc_fl_text, "The map links the note of an idea that is being learned", "md_sync")

            # User writes custom YAML and personal prose in the fleeting draft before graduation
            fl6_customized = (
                '---\n'
                'fleeting_origin: "study-session-oct-18"\n'
                + fl6_text[4:]
                + "\nUser fleeting margin note that MUST survive graduation to Permanent!\n"
            )
            note6_file.write_text(fl6_customized, encoding="utf-8")

            # Now learner masters step-6 (score = 3, rating = good), and remembers it on the next day
            def answer(topic: str, node: str, score: int, day: str, **extra: Any) -> Dict[str, Any]:
                """One answer from stash to receipt, the way the dock and the skills do it."""
                item = {"topic": topic, "node": node, "production": f"Answer of {day}, worth {score}.",
                        "confidence": 3, "kind": "review", "captured_at": f"{day}T12:00:00Z", **extra}
                put = cmd_stash(store, argparse.Namespace(action="add", file=None, json=json.dumps(item)))
                env = cmd_stash(store, argparse.Namespace(action="export-assessor", sid=put["sid"], out=None))
                verdict = {"sid": put["sid"], "stash_sha256": put["stash_sha256"], "score": score, "produced": True}
                done = cmd_receipt(store, argparse.Namespace(positional_file=None, file=None, json=json.dumps(verdict)))
                return {**done["results"][0], "envelope": env}

            answer("consensus-raft", "step-6", 3, "2026-10-18", production="Complete derivation of step 6, first time.")
            cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            check('status: "fleeting"' in note6_file.read_text(encoding="utf-8"), "A right answer on the first day keeps the note fleeting", "md_sync")
            answer("consensus-raft", "step-6", 3, "2026-10-19", production="Complete derivation of step 6, from memory.")
            cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            perm6_text = note6_file.read_text(encoding="utf-8")
            check('status: "permanent"' in perm6_text and "  - fleeting" not in perm6_text, "Graduated note has status: 'permanent'", "md_sync")
            check('fleeting_origin: "study-session-oct-18"' in perm6_text, "Custom YAML property survives graduation", "md_sync")
            check("User fleeting margin note that MUST survive graduation to Permanent!" in perm6_text, "User prose outside markers survives graduation", "md_sync")

            # One folder per topic: default, own folder, and what happens to a note when it gets a new name or place
            check(topic_folder("H", {"slug": "s", "title": "Raft: A/B", "domain": "Systems"}) == f"H/Systems/{VaultGate.sanitize_title('Raft: A/B')}", "The default folder is subject, then title", "md_sync")
            for old in ("02 - Areas/Design/Color", "04 - Permanent/Design/Color", "02 - Areas/Mnemosyne/Design/Color", "Design/Color"):
                check(topic_folder("H", {"slug": "s", "folder": old}) == "H/Design/Color", "A folder from before is a place inside the Mnemosyne folder", "md_sync")
            check(raft_home.parent.parent == test_vault / "02 - Areas" / "Mnemosyne", "A topic lives in the Mnemosyne folder", "md_sync")
            for wrong in ("02 - Areas", "02 - Areas/../x", "/02 - Areas/x", "02 - Areas//x", "a/.git", 3):
                check_raises(lambda w=wrong: DAGEngine.validate_and_sort_dag({"slug": "f", "folder": w, "nodes": [{"id": "a", "unconditional_truth": "U", "motivated_discovery": "M", "claim": "C", "probe": "Q?", "rubric": ["r"]}]}), ValidationError, 1, f"The folder {wrong!r} is rejected", "md_sync")
            old_place = test_vault / "04 - Permanent" / "Consensus Step 6.md"
            old_place.parent.mkdir(parents=True, exist_ok=True)
            note6_file.rename(old_place)
            moved = store.load_topic("consensus-raft")
            node6 = next(n for n in moved["nodes"] if n["id"] == "step-6")
            node6["obsidian"]["note_path"] = "04 - Permanent/Consensus Step 6.md"
            node6["title"] = "6 The last step"
            node6["lesson"] = {"problem": "SECRET-problem", "guess": "G?", "idea": "Two lines\nof idea.", "why": "Because.", "drawing": "<svg viewBox='0 0 1 1'><g/></svg>",
                               "examples": [{"show": "a | b", "say": "[[x]]"}], "exercise": {"ask": "Do it", "answer": "Done"}}
            store.save_topic(moved)
            cmd_synthesize(store, argparse.Namespace(topic="consensus-raft", all_nodes=False))
            named_file = raft_home / "6 The last step.md"
            named = named_file.read_text(encoding="utf-8")
            check(not old_place.exists() and not note6_file.exists(), "A renamed note leaves no copy in the old place", "md_sync")
            check("User fleeting margin note" in named and 'fleeting_origin: "study-session-oct-18"' in named and "# 6 The last step\n" in named, "The user's own text moves with the note", "md_sync")
            check("> [!abstract] The idea\n> Two lines\n> of idea." in named and "| a \\| b |" in named and "[!success]- Answer" in named, "The note shows the lesson", "md_sync")
            check("Unconditional Truth" not in named and "SECRET-problem" not in named, "A lesson note has no academic blocks", "md_sync")
            drawn = raft_home / "drawings" / "6 The last step.svg"
            check(drawn.is_file() and "<rect" in drawn.read_text(encoding="utf-8") and "drawings/6 The last step.svg]]" in named, "The drawing is a file next to the note", "md_sync")
            unseen = MDCompiler.canvas_text({"id": "new", "title": "New", "claim": "SECRET-idea", "state": "new"}, "🔒")
            check(unseen == "### New\n🔒", "The canvas does not tell an idea before its lesson", "md_sync")

            # One Mnemosyne folder: notes from before come in, and another main folder takes everything along
            home_vault = tmp_root / "HomeVault"
            for d in ("02 - Areas/Design/Color", "03 - Resources", "04 - Permanent", "05 - Fleeting"):
                (home_vault / d).mkdir(parents=True)
            (home_vault / "99 - Meta/mnemosyne-state").mkdir(parents=True)
            (home_vault / "99 - Meta/mnemosyne-state/learner-model.json").write_text("{}", encoding="utf-8")
            hs = StateStore(VaultGate(vault_override=home_vault, state_override=tmp_root / "home_state", repo_root=src_path.parent.parent, config={}), lock_timeout_s=0.25)
            hs.ensure_initialized()
            check(sorted(p.name for p in home_vault.iterdir()) == ["02 - Areas", "03 - Resources", "04 - Permanent", "05 - Fleeting", "99 - Meta"], "Starting makes no folders in the vault", "md_sync")
            hs.save_topic({"slug": "hue", "title": "Hue", "folder": "02 - Areas/Design/Color/Hue", "nodes": [
                {"id": "a", "title": "1 Red", "claim": "C", "probe": "Q?", "rubric": ["r"], "edges": {"requires": []}, "state": "learning", "implicit_credit": True,
                 "lesson": {"idea": "I", "drawing": "<svg/>"}, "obsidian": {"note_path": "02 - Areas/Design/Color/Hue/1 Red.md"}}]})
            hs.save_topic({"slug": "bare", "title": "Bare", "nodes": []})
            before_home = home_vault / "02 - Areas/Design/Color/Hue"
            (before_home / "drawings").mkdir(parents=True)
            (before_home / "drawings" / "1 Red.svg").write_text("<svg/>", encoding="utf-8")
            (before_home / "Hue.canvas").write_text("{}", encoding="utf-8")
            (before_home / "Hue MoC.md").write_text(f"---\ntitle: \"Hue MoC\"\n---\n\nMY MAP TEXT\n\n{_MANAGED_START}\nold\n{_MANAGED_END}\n", encoding="utf-8")
            (before_home / "1 Red.md").write_text(f"---\ntitle: \"1 Red\"\n---\n\n# 1 Red\n\n{_MANAGED_START}\nold\n{_MANAGED_END}\n\nMY NOTE TEXT\n", encoding="utf-8")
            (before_home.parent / "mine.md").write_text("mine", encoding="utf-8")
            shown = cmd_home(hs, argparse.Namespace(main=None))
            check(shown["chosen"] is False and shown["folder"] == "02 - Areas/Mnemosyne" and shown["choices"] == ["02 - Areas", "03 - Resources", "04 - Permanent", "99 - Meta"], "The dock can offer the main folders", "md_sync")
            check(cmd_home(hs, argparse.Namespace(main="02 - Areas"))["chosen"] is True, "The main folder is chosen", "md_sync")
            now_home = home_vault / "02 - Areas/Mnemosyne/Design/Color/Hue"
            found = sorted(p.relative_to(now_home).as_posix() for p in now_home.rglob("*") if p.is_file())
            check(found == ["1 Red.md", "Hue MoC.md", "Hue.canvas", "drawings/1 Red.svg"], "Everything about a topic comes into the Mnemosyne folder", "md_sync")
            check("MY NOTE TEXT" in (now_home / "1 Red.md").read_text(encoding="utf-8") and "MY MAP TEXT" in (now_home / "Hue MoC.md").read_text(encoding="utf-8"), "The learner's own text comes along", "md_sync")
            check(not before_home.exists() and (before_home.parent / "mine.md").is_file(), "Empty folders go, and other notes stay", "md_sync")
            check(not any(home_vault.rglob("Bare*")), "A topic without a plan has no files", "md_sync")
            (now_home / "extra.md").write_text("extra", encoding="utf-8")
            for main, place in (("03 - Resources", "03 - Resources/Mnemosyne"), ("", "Mnemosyne")):
                check(cmd_home(hs, argparse.Namespace(main=main))["folder"] == place, "Another main folder can be chosen", "md_sync")
                note_now = hs.load_topic("hue")["nodes"][0]["obsidian"]["note_path"]
                check(note_now == f"{place}/Design/Color/Hue/1 Red.md" and f"![[{place}/Design" in (home_vault / note_now).read_text(encoding="utf-8"), "The notes and their links move with it", "md_sync")
                check((home_vault / place / "Design/Color/Hue/extra.md").is_file(), "Files that were added to the folder move too", "md_sync")
            check(len(list(home_vault.rglob("Mnemosyne"))) == 1 and not list((tmp_root / "home_state" / "conflicts").iterdir()), "There is one Mnemosyne folder", "md_sync")
            (home_vault / "04 - Permanent/Mnemosyne").mkdir()
            (home_vault / "04 - Permanent/Mnemosyne/x.md").write_text("x", encoding="utf-8")
            for main in ("04 - Permanent", "../x", ".trash", "missing", "Mnemosyne", "02 - Areas/../.."):
                check_raises(lambda m=main: cmd_home(hs, argparse.Namespace(main=m)), ValidationError, 1, f"{main!r} cannot be the main folder", "md_sync")
            for main in ("05 - Fleeting", ".obsidian"):
                check_raises(lambda m=main: cmd_home(hs, argparse.Namespace(main=m)), SanctuaryViolationError, 2, "A private folder cannot be the main folder", "vaultgate")
            check(hs.home() == "Mnemosyne", "A folder that was refused changes nothing", "md_sync")

            # ------------------------------------------------------------------
            # A new installation, data in a database, and moving things
            # ------------------------------------------------------------------
            folders = ("MNEMOSYNE_CONFIG_DIR", "MNEMOSYNE_VAULT_PATH", "MNEMOSYNE_STATE_DIR", "MNEMOSYNE_DATABASE_URL")
            saved_folders = {k: os.environ.pop(k, None) for k in folders}
            os.environ["MNEMOSYNE_CONFIG_DIR"] = str(tmp_root / "config")
            try:
                first = tmp_root / "Notes"
                for d in ("05 - Fleeting", "Secret", "Area/Secret", "Area/Open"):
                    (first / d).mkdir(parents=True)
                def now() -> StateStore:
                    return StateStore(VaultGate(repo_root=src_path.parent.parent), lock_timeout_s=0.25)
                def where(st: StateStore, **change: Any) -> Dict[str, Any]:
                    return cmd_where(st, argparse.Namespace(**{"notes": None, "data": None, "private": None, **change}))
                Places.write({"notes": str(first)})
                fs = now()
                check(fs.state_dir == first / ".mnemosyne" and fs.home() == "Mnemosyne", "A new installation keeps everything in its notes folder", "vaultgate")
                check(fs.gate.private == () and fs.gate.old_roots == (), "A new installation knows no folder names", "vaultgate")
                fs.ensure_initialized()
                check(fs.gate.validate_path(first / "05 - Fleeting/x.md", mode="r", require_in_vault=True).name == "x.md", "No folder is private until it is said to be", "vaultgate")
                for other in ("Area/Open/x.md", "x.md"):
                    check_raises(lambda p=other: fs.gate.validate_path(first / p, mode="w", require_in_vault=True), SanctuaryViolationError, 2, "Only the Mnemosyne folder is written", "vaultgate")
                check(where(fs)["data_in_notes"] is True and where(fs)["data_kind"] == "folder", "'where' tells what is where", "cli_extras")

                told = where(fs, private=["Secret", "/Area/Open/", ""])
                check(told["private"] == ["Secret", "Area/Open"], "Private folders are chosen", "vaultgate")
                fs = now()
                for kept in ("Secret/x.md", "Area/Secret/x.md", "Area/secret./x.md", "Area/Open/x.md", "Mnemosyne/Secret/x.md"):
                    for mode in ("r", "w"):
                        check_raises(lambda p=kept, m=mode: fs.gate.validate_path(first / p, mode=m, require_in_vault=True), SanctuaryViolationError, 2, f"A private folder is not opened: {kept}", "vaultgate")
                check(fs.gate.validate_path(first / "Other/Area/Open.md", mode="r", require_in_vault=True).name == "Open.md", "A place with two names is private only where it is", "vaultgate")
                check(fs.state_dir == first / ".mnemosyne", "Choosing private folders moves nothing", "vaultgate")

                note = "Mnemosyne/Art/Hue/1 Red.md"
                (first / note).parent.mkdir(parents=True)
                (first / note).write_text("red", encoding="utf-8")
                fs.save_topic({"slug": "hue", "title": "Hue", "folder": "Art/Hue", "nodes": [
                    {"id": "red", "title": "1 Red", "claim": "C", "probe": "Q?", "rubric": ["r"], "edges": {"requires": []}, "state": "new"}]})
                fs.append_jsonl({"sid": "r1"}, "receipts", "hue.jsonl")
                fs.write_jsonl([{"sid": "s1"}], "stash.jsonl")

                url = f"sqlite:///{tmp_root}/data.db"
                told = where(fs, data=url)
                check(told["data_kind"] == "sqlite" and told["done"] and told["data_in_notes"] is False, "The data goes to a database", "lock_io")
                db = now()
                check(db.db is not None and db.list_topic_slugs() == ["hue"] and db.load_topic("hue")["title"] == "Hue", "Topics are read from the database", "lock_io")
                check(db.read_jsonl("receipts", "hue.jsonl") == [{"sid": "r1"}] and db.read_jsonl("stash.jsonl") == [{"sid": "s1"}], "Logs are read from the database", "lock_io")
                check(db.names("receipts", ".jsonl") == ["hue"] and db.has("topics", "hue.json") and not db.has("topics", "no.json"), "The database lists and finds its entries", "lock_io")
                check((first / ".mnemosyne/topics/hue.json").is_file(), "The old copy stays", "lock_io")
                if os.name == "posix":
                    check(Places.file().stat().st_mode & 0o777 == 0o600 and (tmp_root / "data.db").stat().st_mode & 0o777 == 0o600, "Config and database are the owner's only", "lock_io")
                before = db.stamp()
                with db.lock():
                    with db.lock():
                        db.save_topic({**db.load_topic("hue"), "goal": "g"})
                check(db.stamp() != before, "A changed topic changes the stamp", "lock_io")
                try:
                    with db.lock():
                        db.write_json({"changed": True}, "misconceptions.json")
                        raise KeyError("stop")
                except KeyError:
                    pass
                check(db.read_json("misconceptions.json") == [], "What fails inside a lock is not saved", "lock_io")
                clash = db.snapshot_conflict("hue", "red", "mine")
                check(clash.startswith("Mnemosyne/Conflicts/") and (first / clash).read_text(encoding="utf-8") == "mine", "A conflict copy is a file in the notes", "lock_io")
                check(where(db, data=url)["done"] == [], "The same place again changes nothing", "lock_io")

                plain = tmp_root / "PlainData"
                told = where(db, data=str(plain))
                fs = now()
                check(fs.db is None and fs.state_dir == plain and fs.load_topic("hue")["goal"] == "g", "The data comes back to a folder", "lock_io")
                check(fs.read_jsonl("receipts", "hue.jsonl") == [{"sid": "r1"}], "with its logs", "lock_io")

                second = tmp_root / "Elsewhere"
                second.mkdir()
                for bad in (str(tmp_root / "missing"), "relative/folder"):
                    check_raises(lambda b=bad: where(fs, notes=b), ValidationError, 1, "A wrong notes folder is refused", "vaultgate")
                told = where(fs, notes=str(second))
                fs = now()
                check(fs.gate.vault_root == second and (second / note).read_text(encoding="utf-8") == "red" and not (first / "Mnemosyne").exists(), "The Mnemosyne folder moves with the notes", "md_sync")
                check(fs.state_dir == plain and fs.gate.private == ("Secret", "Area/Open"), "The data and the private folders stay", "md_sync")

                told = where(fs, data="")
                fs = now()
                check(fs.state_dir == second / ".mnemosyne" and fs.list_topic_slugs() == ["hue"], "The data goes back into the notes folder", "lock_io")
                url2 = f"sqlite:///{tmp_root}/again.db"
                where(fs, data=url2)
                db2 = now()
                db2.save_topic({**db2.load_topic("hue"), "goal": "newer"})
                db2.write_jsonl([], "stash.jsonl")
                told = where(db2, data="")
                fs = now()
                check(fs.load_topic("hue")["goal"] == "newer" and fs.read_jsonl("stash.jsonl") == [] and "copied" in told["done"][0], "Going back to a left copy brings the data of now", "lock_io")
                where(fs, data=url2)
                check(now().load_topic("hue")["goal"] == "newer", "and so does a database that was left", "lock_io")
                where(now(), data="")
                fs = now()
                others = tmp_root / "OtherData"
                other = StateStore(VaultGate(vault_override=second, state_override=others, repo_root=src_path.parent.parent, config={}))
                other.ensure_initialized()
                other.save_topic({"slug": "theirs", "title": "Theirs", "nodes": []})
                told = where(fs, data=str(others))
                check(now().list_topic_slugs() == ["theirs"] and "other progress data" in told["done"][0], "Data that was there before is used as it is", "lock_io")
                where(now(), data="")
                fs = now()
                check(fs.list_topic_slugs() == ["hue"] and fs.load_topic("hue")["goal"] == "newer", "and what was left for it comes back", "lock_io")
                left = tmp_root / "again.db"
                used_since = StateStore(VaultGate(vault_override=second, config={"notes": str(second), "data": url2}, repo_root=src_path.parent.parent))
                used_since.save_topic({**used_since.load_topic("hue"), "goal": "used elsewhere"})
                where(fs, data=url2)
                check(left.is_file() and now().load_topic("hue")["goal"] == "used elsewhere", "A copy that was used since is not written over", "lock_io")
                where(now(), data="")
                fs = now()

                third = tmp_root / "Third"
                third.mkdir()
                where(fs, notes=str(third))
                fs = now()
                check(fs.state_dir == third / ".mnemosyne" and fs.list_topic_slugs() == ["hue"] and (third / note).is_file(), "Data in the notes travels with them", "lock_io")

                fourth = tmp_root / "Fourth"
                (fourth / "Study").mkdir(parents=True)
                told = where(fs, notes=str(fourth), main="Study")
                fs = now()
                check(told["folder"] == "Study/Mnemosyne" and (fourth / "Study/Mnemosyne/Art/Hue/1 Red.md").is_file(), "The main folder can be chosen with the notes folder", "md_sync")
                for bad in ("missing", "../Notes", "Study/Mnemosyne", "Secret"):
                    check_raises(lambda b=bad: where(fs, main=b), (ValidationError, SanctuaryViolationError)[bad == "Secret"], 1 + (bad == "Secret"), f"A wrong main folder is refused: {bad}", "vaultgate")
                real_rename = Path.rename
                def other_disk(self: Path, target: Any) -> Path:
                    raise OSError("another disk")
                Path.rename = other_disk  # type: ignore[method-assign]
                try:
                    told = where(fs, notes=str(third), main="")
                finally:
                    Path.rename = real_rename  # type: ignore[method-assign]
                fs = now()
                check((third / note).is_file() and (fourth / "Study/Mnemosyne/Art/Hue/1 Red.md").is_file() and "copied" in told["done"][-1], "To another disk the folder is copied, and the old one stays", "md_sync")
                check([f for f in list_folders(fs, str(third))["folders"]] == [] and list_folders(fs, str(first))["folders"] == ["05 - Fleeting", "Area"], "The page lists folders, without the private and hidden ones", "vaultgate")
                check_raises(lambda: list_folders(fs, str(first / "Secret")), SanctuaryViolationError, 2, "A private folder is not listed", "vaultgate")

                (first / "Mnemosyne").mkdir()
                (first / "Mnemosyne/own.md").write_text("own", encoding="utf-8")
                kept_bytes = (third / ".mnemosyne/topics/hue.json").read_bytes()
                check_raises(lambda: where(fs, notes=str(first), data=str(tmp_root / "new_data")), ValidationError, 1, "A Mnemosyne folder is never merged into another", "md_sync")
                check(not (tmp_root / "new_data/learner-model.json").exists() and now().gate.vault_root == third and (third / ".mnemosyne/topics/hue.json").read_bytes() == kept_bytes, "and nothing was changed", "md_sync")

                # Pointing a new setup at the folder of an earlier one must not open what was private there
                earlier = tmp_root / "EarlierNotes"
                (earlier / "05 - Fleeting").mkdir(parents=True)
                (earlier / "99 - Meta/mnemosyne-state").mkdir(parents=True)
                (earlier / "99 - Meta/mnemosyne-state/learner-model.json").write_text("{}", encoding="utf-8")
                for name, start in (("none yet", {}), ("an empty list", {"notes": str(tmp_root / "Blank"), "private": []}), ("another folder", {"notes": str(tmp_root / "Blank")})):
                    (tmp_root / "Blank").mkdir(exist_ok=True)
                    keep = Places.file().read_text(encoding="utf-8")
                    Places.write(start)
                    home_before = os.environ.get("HOME")
                    os.environ["HOME"] = str(tmp_root / "Blank")  # where a setup without a config starts
                    try:
                        told = where(now(), notes=str(earlier))
                    finally:
                        if home_before is None:
                            os.environ.pop("HOME")
                        else:
                            os.environ["HOME"] = home_before
                    check(told["private"] == ["05 - Fleeting"] and now().gate.is_private(earlier / "05 - Fleeting/a.md"), f"An earlier setup stays private, coming from {name}", "vaultgate")
                    check(not (tmp_root / "Blank/.mnemosyne").exists(), "and nothing is left where there was nothing", "lock_io")
                    Places.file().write_text(keep, encoding="utf-8")
                check(where(now(), private=[])["private"] == [], "A list that is given is what counts", "vaultgate")

                outside = StateStore(VaultGate(vault_override=third, repo_root=src_path.parent.parent))
                check_raises(lambda: where(outside, data=str(plain)), ValidationError, 1, "Folders that were given from outside are not changed", "cli_extras")
                check_raises(lambda: StateStore(VaultGate(config={"notes": str(third), "data": "mysql://x/y"}, repo_root=src_path.parent.parent)), StorageError, 1, "An unknown database is refused", "lock_io")
                check(VaultGate(vault_override=first, config={"notes": str(third), "data": url}, repo_root=src_path.parent.parent).database is None, "Another notes folder does not use this database", "lock_io")
                Places.file().write_text("{", encoding="utf-8")
                check_raises(lambda: now(), ValidationError, 1, "A config that cannot be read stops the engine", "vaultgate")
            finally:
                for k in folders:
                    os.environ.pop(k, None)
                    if saved_folders[k] is not None:
                        os.environ[k] = saved_folders[k]

            # ------------------------------------------------------------------
            # Learning rules: what a wrong answer, one right answer and a harder question may change
            # ------------------------------------------------------------------
            def rule_node(nid: str, requires: List[str], **extra: Any) -> Dict[str, Any]:
                return {"id": nid, "unconditional_truth": "UT", "motivated_discovery": "MD", "claim": f"Claim {nid}.",
                        "probe": f"Plain question about {nid}?", "rubric": [f"plain criterion {nid}"],
                        "edges": {"requires": requires}, **extra}
            harder_two = [{"probe": f"Harder question {i}?", "rubric": [f"harder criterion {i}"]} for i in (1, 2)]
            rules_dag = {"slug": "rules", "nodes": [
                rule_node("base", [], transfer_probes=harder_two), rule_node("next", ["base"]),
                rule_node("single", [], transfer_probe="The only harder question?"),
            ]}
            def add_rules(dag: Dict[str, Any]) -> Dict[str, Any]:
                return cmd_validate_dag(store, argparse.Namespace(file=None, json=json.dumps(dag), topic=None, allow_stem_overlap=False, dry_run=False, replace=True, extend=False))
            add_rules(rules_dag)
            def rule_state(nid: str) -> Dict[str, Any]:
                return next(n for n in store.load_topic("rules")["nodes"] if n["id"] == nid)
            def opened() -> bool:
                todo = cmd_next(store, argparse.Namespace(topic="rules", frontier_of=None, due=False, interleave=False))
                return "next" in [q["node"] for q in todo["unlocked_new"]]
            def asks(nid: str) -> Tuple[str, str]:
                q = Progress.next_question(rule_state(nid))
                return q["action"], q["probe"]
            plain, first_q, second_q = ("review", "Plain question about base?"), ("transfer", "Harder question 1?"), ("transfer", "Harder question 2?")

            for bad_list, why in (
                ([{"probe": "Q?"}], "without criteria"), (["Q?"], "that is only a text"),
                ([harder_two[0], harder_two[0]], "that is repeated"), ("Q?", "outside a list"),
            ):
                check_raises(
                    lambda b=bad_list: DAGEngine.validate_and_sort_dag({"slug": "bad", "nodes": [rule_node("base", [], transfer_probes=b)]}),
                    ValidationError, 1, f"A harder question {why} is rejected", "learning_rules",
                )

            check(not opened(), "The next idea starts closed", "learning_rules")
            answer("rules", "base", 1, "2026-10-01", kind="encode")
            check(not opened(), "A wrong answer keeps the next idea closed", "learning_rules")
            check_raises(
                lambda: cmd_unlock(store, argparse.Namespace(topic="rules", node="next", force=False)),
                ValidationError, 1, "unlock refuses an idea whose prerequisite was only tried", "learning_rules",
            )
            answer("rules", "base", 2, "2026-10-01", kind="relearn")
            check(rule_state("base")["state"] == "learning" and not opened(), "A partly right answer keeps it closed too", "learning_rules")
            answer("rules", "base", 3, "2026-10-01", kind="relearn")
            check(opened(), "The first right answer opens the next idea", "learning_rules")
            check(not MDCompiler.is_node_graduated(rule_state("base")), "Right on the first day only: not permanent yet", "learning_rules")
            answer("rules", "base", 4, "2026-10-01", kind="relearn")
            check(not MDCompiler.is_node_graduated(rule_state("base")), "Twice on one day is still one day", "learning_rules")
            answer("rules", "base", 1, "2026-10-04")
            check(opened(), "Forgetting an idea later does not close what it opened", "learning_rules")
            answer("rules", "base", 3, "2026-10-05")
            check(MDCompiler.is_node_graduated(rule_state("base")), "Remembered on a later day: permanent", "learning_rules")
            check(asks("base") == plain, "No harder question while the memory is young", "learning_rules")

            grown = store.load_topic("rules")
            for nd in grown["nodes"]:
                if nd["id"] != "next":
                    nd.update(state="review", recall={"first": "2026-01-01", "later": "2026-02-01"})
                    nd["fsrs"] = {"s": 100.0, "d": 5.0, "due": "2026-06-01", "last": "2026-02-21", "interval": 100, "reps": 6, "lapses": 1}
            store.save_topic(grown)
            check(asks("base") == first_q, "A strong memory gets the first harder question", "learning_rules")
            words_before = rule_state("base")["last_production"]
            missed = answer("rules", "base", 1, "2026-06-01", probe=first_q[1], kind="transfer")
            check(missed["envelope"]["rubric"] == ["harder criterion 1"], "The assessor gets the criteria of the question that was asked", "learning_rules")
            held = rule_state("base")
            check({k: held["fsrs"][k] for k in ("s", "d", "last", "reps", "lapses")} == {"s": 100.0, "d": 5.0, "last": "2026-02-21", "reps": 6, "lapses": 1}, "A missed harder question keeps the memory of the idea", "learning_rules")
            check(held["fsrs"]["due"] == "2026-06-02" and held["state"] == "review", "The idea itself is asked on the next day", "learning_rules")
            check(held["transfer"]["asked"] == 1 and held["transfer"]["passed"] == 0, "The miss is kept with the harder questions", "learning_rules")
            check(held["last_production"] == words_before, "The note keeps the words about the idea itself", "learning_rules")
            check(asks("base") == plain, "After a miss the plain question comes first", "learning_rules")
            check(answer("rules", "base", 3, "2026-06-02")["fsrs"]["s"] > 100.0, "Remembering the idea strengthens it as usual", "learning_rules")
            check(asks("base") == second_q, "The next harder question is another one", "learning_rules")
            borrowed = answer("rules", "base", 4, "2026-10-01", probe=second_q[1], rubric=["plain criterion base"])
            check(borrowed["envelope"]["rubric"] == ["harder criterion 2"] and borrowed["envelope"]["kind"] == "transfer", "A harder question sent as a plain review still gets its own criteria", "learning_rules")
            check(asks("base") == plain, "The plain question closes the round", "learning_rules")
            answer("rules", "base", 3, "2027-06-01")
            again = Progress.next_question(rule_state("base"))
            check(again["probe"] == first_q[1] and again["seen_before"] is True, "The second round says that the question was seen before", "learning_rules")
            check(answer("rules", "base", 1, "2028-06-01")["fsrs"]["s"] < 100.0, "Forgetting the idea itself still weakens it", "learning_rules")

            only = ("transfer", "The only harder question?")
            check(asks("single") == only, "The older single harder question still works", "learning_rules")
            check(answer("rules", "single", 3, "2026-06-01", probe=only[1], kind="transfer")["envelope"]["rubric"] == list(TRANSFER_RUBRIC), "Without criteria of its own it gets the general ones", "learning_rules")
            check(asks("single")[0] == "review", "With one harder question the plain one takes turns with it", "learning_rules")
            made_up = answer("rules", "single", 3, "2026-09-01", probe="Written by the tutor?", kind="transfer", rubric=["tutor criterion"])
            check(made_up["envelope"]["rubric"] == ["tutor criterion"], "A new question from the tutor keeps the tutor's criteria", "learning_rules")

            tracks = {n["id"]: (n.get("recall"), n.get("transfer")) for n in store.load_topic("rules")["nodes"]}
            add_rules(rules_dag)
            check({n["id"]: (n.get("recall"), n.get("transfer")) for n in store.load_topic("rules")["nodes"]} == tracks, "Importing the topic again keeps the progress", "learning_rules")
            rates = cmd_retention(store, argparse.Namespace(topic="rules"))
            check(rates["transfer"]["total"] == 4 and rates["transfer"]["recalled"] == 3, "Harder questions are counted apart from retention", "learning_rules")
            check(rates["blind_reviews_count"] == 5, "Retention counts only the plain questions", "learning_rules")

            # Levels: explain it, then use it, then judge with it, one step per review
            stairs = [{"level": lv, "probe": f"{lv} {i}?", "rubric": [f"criterion {lv} {i}"]} for lv, i in (("judge", 1), ("use", 1), ("use", 2))]
            check_raises(
                lambda: DAGEngine.validate_and_sort_dag({"slug": "bad", "nodes": [rule_node("base", [], transfer_probes=[{**stairs[0], "level": "guess"}])]}),
                ValidationError, 1, "An unknown level is rejected", "learning_rules",
            )
            add_rules({"slug": "stairs", "nodes": [rule_node("base", [], transfer_probes=stairs)]})
            def step() -> Tuple[str, Optional[str], Dict[str, bool]]:
                nd = store.load_topic("stairs")["nodes"][0]
                q = Progress.next_question(nd)
                return q["probe"], q.get("level"), Progress.levels(nd)
            def climb(score: int, day: str) -> Dict[str, Any]:
                asked = Progress.next_question(store.load_topic("stairs")["nodes"][0])
                return answer("stairs", "base", score, day, probe=asked["probe"], kind=asked["action"])
            plain_q = "Plain question about base?"
            climb(2, "2026-01-01")
            check(step() == (plain_q, None, {"explain": False, "use": False, "judge": False}), "An idea that is not explained right yet stays on the first step", "learning_rules")
            climb(3, "2026-01-02")
            check(step() == ("use 1?", "use", {"explain": True, "use": False, "judge": False}), "After explaining it right the next review asks to use it", "learning_rules")
            sent = climb(1, "2026-01-05")
            check(sent["envelope"]["rubric"] == ["criterion use 1"] and step()[0] == plain_q, "A miss brings back the plain question first", "learning_rules")
            climb(3, "2026-01-06")
            check(step()[0] == "use 2?", "Then another question of the same level", "learning_rules")
            climb(2, "2026-01-10")
            check(step()[:2] == ("use 1?", "use"), "Partly right keeps the level, and the questions take turns", "learning_rules")
            climb(3, "2026-01-15")
            check(step() == ("judge 1?", "judge", {"explain": True, "use": True, "judge": False}), "Using it right leads to judging", "learning_rules")
            view = next(t for t in build_dock_world(store)["topics"] if t["slug"] == "stairs")["nodes"][0]
            check(view["level"] in ("judge", "explain") and view["levels"] == {"explain": True, "use": True, "judge": False}, "The dock knows the steps", "learning_rules")
            answer("stairs", "base", 1, "2026-02-01")
            check(step()[0] == plain_q, "A forgotten idea is explained again before going on", "learning_rules")
            climb(3, "2026-02-02")
            climb(4, "2026-02-20")
            check(step()[2] == {"explain": True, "use": True, "judge": True}, "The last step is kept", "learning_rules")
            check(Progress.levels(rule_node("x", [], transfer_probes=harder_two)) == {}, "An idea without levels has no steps", "learning_rules")
            strong = {**rule_node("x", [], transfer_probes=stairs), "state": "review", "recall": {"first": "2026-01-01"},
                      "fsrs": {"s": 60.0, "d": 5.0, "due": "2026-03-01", "last": "2026-01-01", "interval": 60, "reps": 4, "lapses": 0}}
            Progress.settle(strong, 3, date(2026, 3, 1), kind="transfer", probe="use 1?")
            check(strong["fsrs"]["due"] == "2026-03-08" and strong["fsrs"]["s"] > 60.0, "With a step left the next review comes within a week, and the memory keeps its strength", "learning_rules")
            Progress.settle(strong, 3, date(2026, 3, 8), kind="transfer", probe="judge 1?")
            check(strong["fsrs"]["interval"] > 60, "After the last step the memory alone sets the date", "learning_rules")
            narrow = {**rule_node("x", [], transfer_probes=stairs[:2]), "state": "review", "recall": {"first": "2026-01-01"},
                      "fsrs": {"s": 5.0, "d": 5.0, "due": "2026-01-05", "last": "2026-01-01", "interval": 4, "reps": 1, "lapses": 0}}
            narrow_asked = []
            for narrow_day, narrow_score in ((5, 2), (9, 3), (13, 3), (17, 2), (21, 2), (25, 3)):
                narrow_q = Progress.next_question(narrow)
                narrow_asked.append(narrow_q["probe"])
                Progress.settle(narrow, narrow_score, date(2026, 1, narrow_day), kind=narrow_q["action"], probe=narrow_q["probe"])
            check(narrow_asked == ["use 1?", "Plain question about x?", "use 1?", "judge 1?", "Plain question about x?", "judge 1?"],
                  "The only question of a level takes turns with the plain one until it is right", "learning_rules")
            stairs_lived = store.load_topic("stairs")["nodes"][0]
            cmd_doctor(store, argparse.Namespace(repair=True))
            stairs_rebuilt = store.load_topic("stairs")["nodes"][0]
            check(all(stairs_rebuilt.get(p) == stairs_lived.get(p) for p in ("fsrs", "state", "recall", "transfer")), "doctor --repair rebuilds the steps", "learning_rules")

            # doctor rebuilds the same state from the receipts, because it applies the same rules
            add_rules({"slug": "replay", "nodes": [rule_node("base", [], transfer_probes=harder_two)]})
            for score, day, q in ((1, "2026-01-01", None), (3, "2026-01-02", None), (4, "2026-01-04", None), (4, "2026-01-10", None),
                                  (4, "2026-02-10", None), (1, "2026-05-01", first_q[1]), (3, "2026-05-02", None), (4, "2026-08-01", second_q[1])):
                answer("replay", "base", score, day, **({"probe": q, "kind": "transfer"} if q else {}))
            lived = store.load_topic("replay")["nodes"][0]
            cmd_doctor(store, argparse.Namespace(repair=True))
            rebuilt = store.load_topic("replay")["nodes"][0]
            for part in ("fsrs", "state", "recall", "transfer", "last_production"):
                check(rebuilt.get(part) == lived.get(part), f"doctor --repair rebuilds {part}", "learning_rules")
            for extra_slug in ("rules", "replay", "stairs"):
                store.state_path("topics", f"{extra_slug}.json").unlink()
                store.state_path("receipts", f"{extra_slug}.jsonl").unlink()

            # ------------------------------------------------------------------
            # TASK-10: AnkiBridge (loopback guard, offline fallback, mock round-trip)
            # ------------------------------------------------------------------
            for bad_url in (
                "https://ankiweb.net",
                "http://192.168.1.10:8765",
                "http://127.0.0.1@evil.com:8765",
                "http://example.com:8765",
                "file:///etc/passwd",
            ):
                check_raises(
                    lambda u=bad_url: VaultGate.validate_loopback_url(u),
                    SanctuaryViolationError, 2, f"Non-loopback AnkiConnect URL {bad_url!r} rejected", "anki_sync",
                )
            for good_url in ("http://127.0.0.1:8765", "http://localhost:8765", "http://[::1]:8765"):
                check(VaultGate.validate_loopback_url(good_url).startswith("http://"), f"Loopback URL {good_url!r} accepted", "anki_sync")

            def _offline_transport(_u: str, _p: Dict[str, Any]) -> Any:
                raise urllib.error.URLError("connection refused")

            off_res = AnkiBridge(rpc_transport=_offline_transport).sync(store, topic_filter="consensus-raft")
            check(off_res.get("ok") is True and off_res.get("anki_online") is False, "Offline Anki degrades gracefully (anki_online: false)", "anki_sync")
            check_raises(
                lambda: AnkiBridge(rpc_transport=_offline_transport).sync(store, topic_filter="consensus-raft", strict=True),
                ValidationError, 1, "Offline Anki with --strict raises ValidationError (exit 1)", "anki_sync",
            )

            anki_svg_src = tmp_root / "anki-viz-output.svg"
            anki_svg_src.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"></svg>', encoding="utf-8")
            cmd_artifact(store, argparse.Namespace(action="set", topic="consensus-raft", node="step-6", file=str(anki_svg_src), path=None))
            mock_calls: List[Tuple[str, Dict[str, Any]]] = []
            mock_notes: Dict[int, Dict[str, Any]] = {}
            mock_reviews: Dict[str, List[Dict[str, Any]]] = {}

            def _mock_transport(_u: str, payload: Dict[str, Any]) -> Any:
                act = payload["action"]
                prm = payload.get("params") or {}
                mock_calls.append((act, prm))
                if act == "version":
                    return {"result": 6, "error": None}
                if act == "modelNames":
                    return {"result": [], "error": None}
                if act == "findNotes":
                    return {"result": [], "error": None}
                if act == "addNote":
                    nid_new = 1000 + len(mock_notes)
                    mock_notes[nid_new] = prm["note"]
                    return {"result": nid_new, "error": None}
                if act == "findCards":
                    q = str(prm.get("query", ""))
                    n_id = int(q.split(":", 1)[1]) if q.startswith("nid:") else 0
                    return {"result": [n_id + 5000] if n_id else [], "error": None}
                if act == "getReviewsOfCards":
                    return {"result": mock_reviews, "error": None}
                return {"result": None, "error": None}

            push_res = AnkiBridge(rpc_transport=_mock_transport).sync(store, topic_filter="consensus-raft")
            check(push_res.get("anki_online") is True, "Mock AnkiConnect reported online", "anki_sync")
            added_nodeids = {str(n["fields"].get("NodeID")) for n in mock_notes.values()}
            check("consensus-raft:step-6" in added_nodeids, "Graduated permanent node pushed via addNote", "anki_sync")
            topic_after = store.load_topic("consensus-raft")
            fleeting_ids = [
                nd["id"] for nd in topic_after.get("nodes", [])
                if (nd.get("obsidian") or {}).get("status") == "fleeting" and not (nd.get("obsidian") or {}).get("anki_card_id")
            ]
            check(all(f"consensus-raft:{fid}" not in added_nodeids for fid in fleeting_ids), "Fleeting drafts never pushed to Anki", "anki_sync")
            check(any(a == "storeMediaFile" for a, _ in mock_calls), "SVG attachment uploaded via storeMediaFile", "anki_sync")
            check(any(a == "createDeck" and str(p.get("deck", "")).startswith("Mnemosyne::") for a, p in mock_calls), "Deck Mnemosyne::<...> created", "anki_sync")
            check(any("obsidian://open?vault=" in str(n["fields"].get("ObsidianURI", "")) for n in mock_notes.values()), "Card carries obsidian://open deep link", "anki_sync")
            step6 = next(nd for nd in topic_after["nodes"] if nd["id"] == "step-6")
            card6 = int((step6.get("obsidian") or {}).get("anki_card_id") or 0)
            check(card6 > 0, "anki_card_id persisted in topic ledger", "anki_sync")
            perm6_after = named_file.read_text(encoding="utf-8")
            check(f"anki_card_id: {card6}" in perm6_after, "anki_card_id dual-written to Obsidian YAML frontmatter", "anki_sync")

            # Simulate a mobile Anki review (ease=3 'Good') and pull it back
            rev_ms = int(datetime(2026, 10, 18, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
            mock_reviews[str(card6)] = [{"id": rev_ms, "ease": 3, "ivl": 20, "type": 1}]
            pull_res = AnkiBridge(rpc_transport=_mock_transport).sync(store, topic_filter="consensus-raft")
            check(len(pull_res.get("pulled") or []) == 1, "One new Anki review pulled", "anki_sync")
            anki_recs = [r for r in store.read_jsonl("receipts", "consensus-raft.jsonl") if r.get("source") == "anki"]
            check(len(anki_recs) == 1, "Anki review logged as source: 'anki' receipt", "anki_sync")
            step6_pulled = next(nd for nd in store.load_topic("consensus-raft")["nodes"] if nd["id"] == "step-6")
            check(int((step6_pulled.get("obsidian") or {}).get("last_anki_revlog_id") or 0) == rev_ms, "last_anki_revlog_id cursor advanced", "anki_sync")
            check(f"sr-due: {step6_pulled['fsrs']['due']}" in named_file.read_text(encoding="utf-8"), "Obsidian sr-due updated from Anki review (3-way sync)", "anki_sync")
            pull_again = AnkiBridge(rpc_transport=_mock_transport).sync(store, topic_filter="consensus-raft")
            check(len(pull_again.get("pulled") or []) == 0, "Re-sync is idempotent (no duplicate Anki receipts)", "anki_sync")

            # Inbox CLI (inbox add / inbox list) & status.inbox_count
            inb_add = cmd_inbox(
                store,
                argparse.Namespace(
                    action="add",
                    title="Raft Joint Consensus Edge Case",
                    text="Investigate why C_old,new is needed during membership changes.",
                ),
            )
            check(inb_add["ok"] is True and inb_add["path"] == f"{store.home()}/Inbox/Raft Joint Consensus Edge Case.md", "inbox add creates a note in the Inbox", "cli_extras")
            inb_list = cmd_inbox(store, argparse.Namespace(action="list", title=None, text=None))
            check(inb_list["ok"] is True and inb_list["count"] == 1 and inb_list["items"][0]["title"] == "Raft Joint Consensus Edge Case", "inbox list returns created fleeting inbox note", "cli_extras")
            st_with_inbox = cmd_status(store, argparse.Namespace(topic=None))
            check(st_with_inbox.get("inbox_count") == 1, "cmd_status reports inbox_count == 1", "cli_extras")

            # ------------------------------------------------------------------
            # 9. Coordinate-Search `refit`, `doctor --repair`, `artifact`, `report`
            # ------------------------------------------------------------------
            # Refit with < 30 blind reviews fails cleanly without --force
            refit_under = cmd_refit(store, argparse.Namespace(force=False))
            check(refit_under["ok"] is False and refit_under["required_min"] == 30, "refit rejects < 30 blind reviews without --force", "refit_doctor")

            # Generate 32 synthetic blind review receipts across days and run coordinate-search refit
            synth_receipts = store.read_jsonl("receipts", "consensus-raft.jsonl")
            for k in range(32):
                r_day = (date(2026, 10, 20) + timedelta(days=k)).isoformat()
                synth_receipts.append({
                    "id": f"rc-bench-{k:03d}",
                    "sid": f"st-bench-{k:03d}",
                    "stash_sha256": "a" * 64,
                    "ts": r_day,
                    "captured_at": f"{r_day}T12:00:00Z",
                    "settled_at": f"{r_day}T12:05:00Z",
                    "source": "blind-assessor",
                    "topic": "consensus-raft",
                    "node": f"step-{(k % 5) + 1}",
                    "kind": "review",
                    "node_kind": "concept",
                    "grade": "recalled" if (k % 7 != 0) else "lapsed",
                    "rating": "good" if (k % 7 != 0) else "again",
                    "score": 3 if (k % 7 != 0) else 1,
                    "produced": True,
                    "confidence": 3,
                    "fsrs_transition": {
                        "s_before": 4.0 + (k % 5),
                        "s_after": 8.0 + (k % 5),
                        "d_before": 5.0,
                        "d_after": 5.0,
                        "retrievability": 0.88,
                        "interval_days": 5,
                        "dose_capped": False,
                    },
                })
            store.write_jsonl(synth_receipts, "receipts", "consensus-raft.jsonl")

            refit_ok = cmd_refit(store, argparse.Namespace(force=False))
            check(refit_ok["ok"] is True and refit_ok["n_blind_reviews"] >= 32, "refit succeeds with >= 30 blind reviews", "refit_doctor")
            check(len(refit_ok["fsrs_params"]) == 17, "refit outputs 17 FSRS-4.5 weights", "refit_doctor")
            check(refit_ok["loss_after"] <= refit_ok["loss_before"], "refit coordinate search never degrades BCE loss", "refit_doctor")

            # Doctor --repair reconstructs topic FSRS state from append-only receipt log
            doc_res = cmd_doctor(store, argparse.Namespace(repair=True))
            check(doc_res["ok"] is True and "consensus-raft" in doc_res["repaired_topics"], "doctor --repair replays receipts deterministically", "refit_doctor")

            # Artifact registration with CSP enforcement
            bad_html = tmp_root / "bad.html"
            bad_html.write_text("<html><script src='https://cdn.evil.com/x.js'></script></html>", encoding="utf-8")
            check_raises(
                lambda: cmd_artifact(store, argparse.Namespace(action="set", topic="consensus-raft", node="step-1", file=str(bad_html), path=None)),
                ValidationError,
                1,
                "HTML artifact without offline CSP or with external CDN script is rejected",
                "artifact_report",
            )

            good_svg = tmp_root / "quorum.svg"
            good_svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="40"/></svg>', encoding="utf-8")
            art_set = cmd_artifact(store, argparse.Namespace(action="set", topic="consensus-raft", node="step-1", file=str(good_svg), path=None))
            check(art_set["ok"] is True and art_set["artifact"].startswith(f"{store.home()}/attachments/viz-step-1-"), "Valid SVG artifact registered in the Mnemosyne folder", "artifact_report")

            rep_res = cmd_report(store, argparse.Namespace(topic=None, out=None))
            check(rep_res["ok"] is True and Path(rep_res["report_path"]).is_file(), "HTML dashboard report generated with valid offline CSP", "artifact_report")

            # Additional CLI coverage: model, misconception, experiment, decay, edit-node
            mod_res = cmd_model(store, argparse.Namespace(set=["desired_retention=0.90"]))
            check(mod_res["ok"] is True and abs(mod_res["model"]["desired_retention"] - 0.90) < 1e-6, "cmd_model updates desired_retention", "cli_extras")
            misc_res = cmd_misconception(store, argparse.Namespace(action="add", topic="consensus-raft", node="step-1", description="Confused split vote with leader crash"))
            check(misc_res["ok"] is True and misc_res["total"] >= 1, "cmd_misconception logs misconception", "cli_extras")
            exp_res = cmd_experiment(store, argparse.Namespace(name="interleaved-vs-blocked"))
            check(exp_res["ok"] is True and len(exp_res["experiments"]) == 1, "cmd_experiment registers n-of-1 study", "cli_extras")
            dec_res = cmd_decay(store, argparse.Namespace(days=14))
            check(dec_res["ok"] is True and dec_res["days_ahead"] == 14, "cmd_decay projects retrievability", "cli_extras")
            en_res = cmd_edit_node(store, argparse.Namespace(topic="consensus-raft", node="step-1", file=None, json=json.dumps({"elaboration_question": "Why does split vote require randomized timeouts?"})))
            check(en_res["ok"] is True and "elaboration_question" in en_res["updated_fields"], "cmd_edit_node updates non-schedule fields", "cli_extras")

            # ------------------------------------------------------------------
            # 10. Gold Calibration Set & Latency Gate (< 150ms per command)
            # ------------------------------------------------------------------
            gold_file = gate.repo_root / "gold" / "assessor-gold.jsonl"
            if gold_file.is_file():
                t_cal0 = time.monotonic()
                cal_res = cmd_calibrate(store, argparse.Namespace(gold=str(gold_file), file=None, json=None))
                cal_ms = (time.monotonic() - t_cal0) * 1000.0
                check(cal_res["ok"] is True, "calibrate passes on bundled gold/assessor-gold.jsonl", "calibrate")
                check(cal_res["gold_total"] >= 258, f"Gold set has >= 258 items ({cal_res['gold_total']})", "calibrate")
                check(cal_res["qwk"] >= 0.85, f"Gold self-calibration QWK {cal_res['qwk']} >= 0.85", "calibrate")
                check(cal_res["krippendorff_alpha"] >= 0.80, f"Gold Krippendorff alpha {cal_res['krippendorff_alpha']} >= 0.80", "calibrate")
                check(cal_res["zero_criteria_inflations"] == 0, "0 upward inflations on zero-criteria items", "calibrate")
                check(cal_res["produced_false_violations"] == 0, "0 produced: false violations", "calibrate")
                check(cal_ms < 150.0, f"calibrate executed in {cal_ms:.1f}ms (< 150ms gate)", "latency")

                # Verify per-item structural and pedagogical invariants across all gold items
                raw_gold_lines = [ln.strip() for ln in gold_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
                for idx_g, raw_ln in enumerate(raw_gold_lines):
                    g_obj = json.loads(raw_ln)
                    g_id = g_obj.get("sid") or g_obj.get("id")
                    g_score = g_obj.get("gold_score") or g_obj.get("expected_score") or g_obj.get("score")
                    g_rating = g_obj.get("gold_rating") or g_obj.get("expected_rating") or g_obj.get("rating")
                    g_crit = g_obj.get("criteria_met") if "criteria_met" in g_obj else g_obj.get("criteria_locks")
                    check(
                        bool(g_id)
                        and g_obj.get("node_kind") in ("concept", "procedure", "fact")
                        and g_score in (1, 2, 3, 4)
                        and g_rating in ("again", "hard", "good", "easy")
                        and isinstance(g_crit, list)
                        and len(g_crit) >= 1
                        and (g_obj.get("produced") is True or g_score == 1),
                        f"Gold item #{idx_g + 1} ({g_id}) satisfies schema & rubric invariants",
                        "calibrate_items",
                    )

            # Benchmark p99 CLI operation latency (< 150ms)
            t_op0 = time.monotonic()
            cmd_status(store, argparse.Namespace(topic=None))
            cmd_next(store, argparse.Namespace(topic="consensus-raft", frontier_of=None, due=False, interleave=True))
            cmd_sync_sr(store, argparse.Namespace(topic="consensus-raft"))
            op_ms = (time.monotonic() - t_op0) * 1000.0
            check(op_ms < 150.0, f"Core CLI status+next+sync-sr latency {op_ms:.2f}ms < 150ms", "latency")

    finally:
        if old_today is None:
            os.environ.pop("MNEMOSYNE_TODAY", None)
        else:
            os.environ["MNEMOSYNE_TODAY"] = old_today
        if old_anki_auto is None:
            os.environ.pop("MNEMOSYNE_ANKI_AUTO", None)
        else:
            os.environ["MNEMOSYNE_ANKI_AUTO"] = old_anki_auto

    elapsed_s = time.monotonic() - t_start
    check(elapsed_s < 5.0, f"Entire selftest completed in {elapsed_s:.3f}s (< 5.0s gate)", "latency")
    check(assertions >= 350, f"Total assertions {assertions} >= 350 minimum gate", "core")

    return {
        "ok": True,
        "assertions_passed": assertions,
        "elapsed_ms": round(elapsed_s * 1000.0, 2),
        "categories": categories,
        "engine_version": ENGINE_VERSION,
    }


# ==============================================================================
# CLI ARGUMENT PARSER & TOP-LEVEL EXCEPTION-TO-EXIT-CODE MAPPER
# ==============================================================================

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mnemosyne.py",
        description="Mnemosyne Deterministic CLI-First FSRS-4.5 & Zettelkasten Study Engine",
    )
    parser.add_argument("--vault", dest="vault", default=None, help="Notes folder for this run (see 'where')")
    parser.add_argument("--state-dir", dest="state_dir", default=None, help="Progress data folder for this run (see 'where')")

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    sub.add_parser("init", help="Initialize Vault directories and state ledger")

    # validate-dag / add-topic
    for cmd_name in ("validate-dag", "add-topic"):
        p_vd = sub.add_parser(cmd_name, help="Validate and register a curriculum topic DAG JSON")
        p_vd.add_argument("positional_file", nargs="?", default=None, help="Path to topic DAG JSON file")
        p_vd.add_argument("--file", "-f", default=None, help="Path to topic DAG JSON file ('-' for stdin)")
        p_vd.add_argument("--json", "-j", default=None, help="Inline JSON payload")
        p_vd.add_argument("--topic", "-t", default=None, help="Validate existing topic slug")
        p_vd.add_argument("--replace", action="store_true", help="Replace topic while preserving FSRS states and soft-archiving removed nodes")
        p_vd.add_argument("--extend", action="store_true", help="Extend topic while preserving existing FSRS states")
        p_vd.add_argument("--dry-run", action="store_true", help="Validate without saving to state")
        p_vd.add_argument("--allow-stem-overlap", action="store_true", help="Skip strict lexical stem-mirroring check")

    # status / stats / topic-status
    for cmd_name in ("status", "stats", "topic-status"):
        p_st = sub.add_parser(cmd_name, help="Show learner model, topic progress, and due counts")
        p_st.add_argument("--topic", "-t", default=None, help="Filter by topic slug")

    # next / due
    for cmd_name in ("next", "due"):
        p_nx = sub.add_parser(cmd_name, help="Get next due review, unlocked encoding node, or binary-search frontier probe")
        p_nx.add_argument("--topic", "-t", default=None, help="Topic slug")
        p_nx.add_argument("--frontier-of", dest="frontier_of", default=None, help="Target node ID for OPT-02 binary-search frontier probe")
        p_nx.add_argument("--due", action="store_true", default=(cmd_name == "due"), help="Return due review queue only")
        p_nx.add_argument("--interleave", action="store_true", help="Interleave due nodes across topics")

    # probe
    p_pr = sub.add_parser("probe", help="Record binary-search prerequisite frontier probe result (pass|fail)")
    p_pr.add_argument("pos_topic", nargs="?", default=None, help="Topic slug")
    p_pr.add_argument("pos_node", nargs="?", default=None, help="Probed node ID")
    p_pr.add_argument("pos_result", nargs="?", default=None, help="Probe result: pass or fail")
    p_pr.add_argument("--topic", "-t", default=None, help="Topic slug")
    p_pr.add_argument("--node", "-n", default=None, help="Probed node ID")
    p_pr.add_argument("--result", "-r", default=None, help="Probe result: pass or fail")
    p_pr.add_argument("--target", default=None, help="Target node ID being bracketed")

    # unlock
    p_un = sub.add_parser("unlock", help="Unlock eligible nodes whose prerequisites are satisfied")
    p_un.add_argument("pos_topic", nargs="?", default=None, help="Topic slug")
    p_un.add_argument("pos_node", nargs="?", default=None, help="Node ID")
    p_un.add_argument("--topic", "-t", default=None, help="Topic slug")
    p_un.add_argument("--node", "-n", default=None, help="Node ID")
    p_un.add_argument("--force", action="store_true", help="Force unlock even if prerequisites are uncredited")

    # stash
    p_sh = sub.add_parser("stash", help="Manage ungraded learner production stash and zero-context assessor exports")
    p_sh.add_argument("action", nargs="?", default="list", choices=("add", "pop", "list", "clear", "count", "export-assessor"))
    p_sh.add_argument("--file", "-f", default=None, help="Input JSON file ('-' for stdin)")
    p_sh.add_argument("--json", "-j", default=None, help="Inline JSON payload")
    p_sh.add_argument("--sid", default=None, help="Stash transaction ID (sid)")
    p_sh.add_argument("--out", "-o", default=None, help="Output file path for export-assessor")
    p_sh.add_argument("--topic", "-t", default=None, help="Topic slug")
    p_sh.add_argument("--node", "-n", default=None, help="Node ID")
    p_sh.add_argument("--production", default=None, help="Learner production text")
    p_sh.add_argument("--thinking", default=None, help="Learner think-out-loud reasoning text")
    p_sh.add_argument("--probe", default=None, help="Probe question")
    p_sh.add_argument("--claim", default=None, help="Core claim")
    p_sh.add_argument("--confidence", type=int, default=None, help="Pre-feedback confidence (1..4)")
    p_sh.add_argument("--kind", default="encode", help="Event kind (encode|review|pretest|transfer)")

    # receipt / batch / rate
    for cmd_name in ("receipt", "batch", "rate"):
        p_rc = sub.add_parser(cmd_name, help="Validate and settle blind-assessor receipt(s) atomically")
        p_rc.add_argument("positional_file", nargs="?", default=None, help="Path to receipt JSON file")
        p_rc.add_argument("--file", "-f", default=None, help="Path to receipt JSON file ('-' for stdin)")
        p_rc.add_argument("--json", "-j", default=None, help="Inline JSON payload")
        p_rc.add_argument("--sid", default=None, help="Stash transaction ID")
        p_rc.add_argument("--stash-sha256", dest="stash_sha256", default=None, help="Claim-check SHA-256")
        p_rc.add_argument("--topic", "-t", default=None, help="Topic slug")
        p_rc.add_argument("--node", "-n", default=None, help="Node ID")
        p_rc.add_argument("--rating", default=None, help="FSRS rating (again|hard|good|easy)")
        p_rc.add_argument("--grade", default=None, help="Assessor grade (lapsed|partial|recalled)")
        p_rc.add_argument("--score", type=int, default=None, help="Numeric score (1..4)")
        p_rc.add_argument("--production", default=None, help="Verbatim production")
        p_rc.add_argument("--error-class", dest="error_class", default=None, help="Error class (slip|conceptual)")
        p_rc.add_argument("--confidence", type=int, default=None, help="Pre-feedback confidence (1..4)")
        p_rc.add_argument("--rationale", default=None, help="Grading rationale")

    # sync-sr
    p_sr = sub.add_parser("sync-sr", help="Reconcile external obsidian-spaced-repetition reviews via OPT-01 stat() fast-path")
    p_sr.add_argument("--topic", "-t", default=None, help="Filter by topic slug")

    # sync-anki
    p_anki = sub.add_parser("sync-anki", help="Bi-directional loopback AnkiConnect FSRS-4.5 sync (pull reviews, push graduated notes)")
    p_anki.add_argument("--topic", "-t", default=None, help="Filter by topic slug")
    p_anki.add_argument("--anki-url", dest="anki_url", default=None, help="AnkiConnect URL (loopback only; default http://127.0.0.1:8765)")
    p_anki.add_argument("--strict", action="store_true", help="Fail (exit 1) if Anki is offline")
    p_anki.add_argument("--dry-run", dest="dry_run", action="store_true", help="Report actions without writing")

    # synthesize
    p_sy = sub.add_parser("synthesize", help="Compile verified Zettelkasten notes and Topic MoCs with OCC")
    p_sy.add_argument("--topic", "-t", default=None, help="Filter by topic slug")
    p_sy.add_argument("--no-anki", dest="no_anki", action="store_true", help="Skip the automatic sync-anki post-pass")
    p_sy.add_argument("--all", action="store_true", help="All topics, which is also the default without --topic")
    p_sy.add_argument("--all-nodes", dest="all_nodes", action="store_true", help="Compile all nodes including uncredited ones")

    # inbox
    p_ib = sub.add_parser("inbox", help="List or add study ideas in the Inbox of the Mnemosyne folder")
    p_ib.add_argument("action", nargs="?", default="list", choices=("list", "add"))
    p_ib.add_argument("--title", default=None, help="Note title for inbox add")
    p_ib.add_argument("--text", default=None, help="Note body text for inbox add")

    # artifact
    p_ar = sub.add_parser("artifact", help="Register, list, or clear visual artifacts in the Mnemosyne folder")
    p_ar.add_argument("action", nargs="?", default="list", choices=("set", "list", "clear"))
    p_ar.add_argument("--topic", "-t", default=None, help="Topic slug")
    p_ar.add_argument("--node", "-n", default=None, help="Node ID")
    p_ar.add_argument("--file", "-f", default=None, help="Source artifact file path")
    p_ar.add_argument("--path", "-p", default=None, help="Source artifact file path")

    # verify-expr
    p_ve = sub.add_parser("verify-expr", help="Verify mathematical/algebraic equivalence and diagnose slips via restricted AST")
    p_ve.add_argument("--expected", "-e", required=True, help="Expected expression (LaTeX or Python math)")
    p_ve.add_argument("--actual", "-a", required=True, help="Learner's actual expression")
    p_ve.add_argument("--vars", "-v", default=None, help="Comma-separated variable names (e.g. x,y)")

    # retention / adherence
    for cmd_name in ("retention", "adherence"):
        p_rt = sub.add_parser(cmd_name, help="Compute blind-graded retention metrics across interval horizons")
        p_rt.add_argument("--topic", "-t", default=None, help="Filter by topic slug")

    # refit
    p_rf = sub.add_parser("refit", help="Fit FSRS-4.5 parameters via coordinate search on >= 30 blind reviews")
    p_rf.add_argument("--force", action="store_true", help="Force refit below 30 reviews")

    # calibrate / assessor-audit / gold
    for cmd_name in ("calibrate", "assessor-audit", "gold"):
        p_ca = sub.add_parser(cmd_name, help="Validate gold/assessor-gold.jsonl and audit grader QWK, alpha, and leniency bounds")
        p_ca.add_argument("--gold", default=None, help="Path to assessor-gold.jsonl")
        p_ca.add_argument("--file", "-f", default=None, help="Path to assessor verdicts JSON")
        p_ca.add_argument("--json", "-j", default=None, help="Inline assessor verdicts JSON")

    # report
    p_rp = sub.add_parser("report", help="Generate offline CSP-protected HTML analytics dashboard")
    p_rp.add_argument("--topic", "-t", default=None, help="Filter by topic slug")
    p_rp.add_argument("--out", "-o", default=None, help="Custom output HTML file path")

    # canvas
    p_cv = sub.add_parser("canvas", help="Compile Obsidian-native .canvas knowledge graph files")
    p_cv.add_argument("--topic", "-t", default=None, help="Filter by topic slug")
    p_cv.add_argument("--dest", default=None, help="Another vault folder (default: the folder of the topic)")
    p_cv.add_argument("--global", dest="global_model", action="store_true", help="Compile unified World Model canvas")
    p_cv.add_argument("--all", action="store_true", help="Compile all topic canvases and World Model canvas")

    # ui / dock
    for ui_cmd in ("ui", "dock"):
        p_ui = sub.add_parser(ui_cmd, help="Launch air-gapped local loopback Study Dock companion (HTML/KaTeX/Audio)")
        p_ui.add_argument("--port", "-p", type=int, default=7654, help="Port to bind (default 7654)")
        p_ui.add_argument("--host", default="127.0.0.1", help="Loopback host to bind (default 127.0.0.1)")
        p_ui.add_argument("--topic", "-t", default=None, help="Initial topic slug")
        p_ui.add_argument("--no-browser", dest="no_browser", action="store_true", help="Do not automatically open default browser")

    # doctor
    p_dc = sub.add_parser("doctor", help="Audit ledger integrity and optionally replay receipts (--repair)")
    p_dc.add_argument("--repair", action="store_true", help="Reconstruct topic FSRS states from append-only receipt logs")

    # edit-node, model, misconception, experiment, decay
    p_en = sub.add_parser("edit-node", help="Update non-schedule fields on an existing DAG node")
    p_en.add_argument("--topic", "-t", required=True)
    p_en.add_argument("--node", "-n", required=True)
    p_en.add_argument("--file", "-f", default=None)
    p_en.add_argument("--json", "-j", default=None)

    p_md = sub.add_parser("model", help="Inspect or update learner-model.json settings")
    p_md.add_argument("--set", action="append", default=None, help="key=value setting assignment")

    p_wh = sub.add_parser("where", help="Show or choose where notes and progress data are kept")
    p_wh.add_argument("--notes", default=None, help="Folder for your notes: any folder, an Obsidian vault too")
    p_wh.add_argument("--data", default=None, help="Folder or database for progress data: a path, sqlite:///path.db or postgresql://...; empty for inside the notes folder")
    p_wh.add_argument("--main", default=None, help="Folder inside the notes folder that holds the Mnemosyne folder; empty for the top")
    p_wh.add_argument("--private", nargs="*", default=None, help="Folders in the notes folder that are never opened (replaces the list)")

    p_ho = sub.add_parser("home", help="Show the Mnemosyne folder of the vault, or put it in another main folder")
    p_ho.add_argument("--main", default=None, help="The main folder, like '02 - Areas'; an empty text is the top of the vault")

    p_mc = sub.add_parser("misconception", help="List or log learner misconceptions")
    p_mc.add_argument("action", nargs="?", default="list", choices=("list", "add"))
    p_mc.add_argument("--topic", "-t", default=None)
    p_mc.add_argument("--node", "-n", default=None)
    p_mc.add_argument("--description", "-d", default=None)

    p_ex = sub.add_parser("experiment", help="List or register n-of-1 pedagogical experiments")
    p_ex.add_argument("--name", default=None)

    p_dy = sub.add_parser("decay", help="Project memory retrievability decay ahead by N days")
    p_dy.add_argument("--days", type=int, default=7)

    # selftest
    sub.add_parser("selftest", help="Run >= 350 isolated self-test assertions in TemporaryDirectory")

    return parser


COMMAND_DISPATCH: Dict[str, Callable[[StateStore, argparse.Namespace], Any]] = {
    "init": cmd_init,
    "validate-dag": cmd_validate_dag,
    "add-topic": cmd_validate_dag,
    "status": cmd_status,
    "stats": cmd_status,
    "topic-status": cmd_status,
    "next": cmd_next,
    "due": cmd_next,
    "probe": cmd_probe,
    "unlock": cmd_unlock,
    "stash": cmd_stash,
    "receipt": cmd_receipt,
    "batch": cmd_receipt,
    "rate": cmd_receipt,
    "sync-sr": cmd_sync_sr,
    "sync-anki": cmd_sync_anki,
    "synthesize": cmd_synthesize,
    "inbox": cmd_inbox,
    "home": cmd_home,
    "where": cmd_where,
    "artifact": cmd_artifact,
    "verify-expr": cmd_verify_expr,
    "retention": cmd_retention,
    "adherence": cmd_retention,
    "refit": cmd_refit,
    "calibrate": cmd_calibrate,
    "assessor-audit": cmd_calibrate,
    "gold": cmd_calibrate,
    "report": cmd_report,
    "canvas": cmd_canvas,
    "ui": cmd_ui,
    "dock": cmd_ui,
    "doctor": cmd_doctor,
    "edit-node": cmd_edit_node,
    "model": cmd_model,
    "misconception": cmd_misconception,
    "experiment": cmd_experiment,
    "decay": cmd_decay,
    "selftest": cmd_selftest,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        return 0 if code == 0 else int(ExitCode.VALIDATION_ERROR)

    try:
        if args.command == "selftest":
            # Never touch real Vault during selftest; pass a dummy tempdir gate
            with tempfile.TemporaryDirectory(prefix="mnemosyne_boot_") as boot_tmp:
                boot_gate = VaultGate(vault_override=boot_tmp, state_override=boot_tmp)
                boot_store = StateStore(boot_gate)
                res = cmd_selftest(boot_store, args)
            print(json.dumps(res, indent=2, ensure_ascii=False))
            return int(ExitCode.OK)

        gate = VaultGate(vault_override=args.vault, state_override=args.state_dir)
        gate.given = gate.given or bool(args.vault or args.state_dir)
        store = StateStore(gate)
        handler = COMMAND_DISPATCH.get(args.command)
        if handler is None:
            raise ValidationError(f"Unknown command {args.command!r}.")
        result = handler(store, args)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return int(ExitCode.OK)

    except MnemosyneError as exc:
        err_payload = exc.to_dict()
        print(json.dumps(err_payload, indent=2, ensure_ascii=False), file=sys.stderr)
        return int(exc.exit_code)
    except Exception as exc:
        err_payload = {
            "ok": False,
            "error": type(exc).__name__,
            "exit_code": int(ExitCode.VALIDATION_ERROR),
            "message": str(exc),
        }
        print(json.dumps(err_payload, indent=2, ensure_ascii=False), file=sys.stderr)
        return int(ExitCode.VALIDATION_ERROR)


if __name__ == "__main__":
    sys.exit(main())
