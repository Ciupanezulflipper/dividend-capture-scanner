"""Offline-first, opt-in research orchestration; no live provider adapters."""
from __future__ import annotations

import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MONTHLY_LIMIT = 10
INVESTIGATION_LIMIT = 2
FREE_ALLOCATION = 100
SCHEMA_VERSION = 1


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("An aware datetime is required")
    return value.astimezone(timezone.utc)


def _month(value: datetime) -> str:
    return _utc(value).astimezone(ZoneInfo("Europe/Bucharest")).strftime("%Y-%m")


@dataclass(frozen=True)
class Signal:
    symbol: str
    cik: str
    alerted_at: datetime

    def __post_init__(self):
        symbol = self.symbol.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,14}", symbol):
            raise ValueError("Invalid symbol")
        if not re.fullmatch(r"[0-9]{1,10}", self.cik) or int(self.cik) == 0:
            raise ValueError("Invalid CIK")
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "cik", str(int(self.cik)))
        object.__setattr__(self, "alerted_at", _utc(self.alerted_at))

    @property
    def key(self) -> str:
        return f"{self.symbol}|{self.cik}|{self.alerted_at.isoformat()}"


@dataclass(frozen=True)
class Quota:
    """Caller-reconciled free-account snapshot; outside excludes ledger attempts."""

    month: str
    remaining: int
    outside_attempts: int

    def valid_for(self, month: str) -> bool:
        return (self.month == month
                and type(self.remaining) is int and 0 <= self.remaining <= FREE_ALLOCATION
                and type(self.outside_attempts) is int and 0 <= self.outside_attempts <= FREE_ALLOCATION)


@dataclass(frozen=True)
class Evidence:
    """An original SEC finding, independently verified by the trusted SEC adapter."""

    cik: str
    accession: str
    accepted_at: datetime
    url: str
    risk: str
    finding: str


@dataclass(frozen=True)
class Result:
    status: str
    attempts: int = 0
    evidence: Evidence | None = None


class Ledger:
    """One persistent local SQLite database per free account; never auto-created."""

    def __init__(self, path: Path, clock):
        self.path = Path(path).resolve()
        self.clock = clock

    def _connect(self):
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=10)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA synchronous = FULL")
        except BaseException:
            db.close()
            raise
        return db

    @classmethod
    def initialize(cls, path, clock, quota):
        """Explicit bootstrap only, after reconciling the real free-account usage."""
        ledger = cls(path, clock)
        month = _month(clock())
        if not isinstance(quota, Quota) or not quota.valid_for(month):
            raise ValueError("A reconciled current-month free quota is required")
        fd = os.open(ledger.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        # If bootstrap fails, leave the file unusable; never silently replace it.
        db = ledger._connect()
        try:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE policy (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
                    remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 100)
                );
                CREATE TABLE monthly_floor (
                    month TEXT PRIMARY KEY,
                    outside_attempts INTEGER NOT NULL CHECK(outside_attempts BETWEEN 0 AND 100)
                );
                CREATE TABLE investigations (
                    event_key TEXT PRIMARY KEY,
                    claimed_at TEXT NOT NULL
                );
                CREATE TABLE attempts (
                    id INTEGER PRIMARY KEY,
                    event_key TEXT NOT NULL REFERENCES investigations(event_key),
                    month TEXT NOT NULL,
                    reserved_at TEXT NOT NULL,
                    purpose TEXT NOT NULL CHECK(purpose IN ('material_events', 'follow_up')),
                    outcome TEXT NOT NULL CHECK(outcome IN ('reserved', 'returned', 'error')),
                    UNIQUE(event_key, purpose)
                );
                CREATE INDEX attempts_month ON attempts(month);
            """)
            db.execute("INSERT INTO policy VALUES (1, 0, ?)", (quota.remaining,))
            db.execute("INSERT INTO monthly_floor VALUES (?, ?)", (month, quota.outside_attempts))
            db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            db.commit()
        finally:
            db.close()
        return ledger

    @contextmanager
    def _transaction(self):
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise sqlite3.DatabaseError("Unrecognized research ledger")
            row = db.execute("SELECT enabled, remaining FROM policy WHERE id = 1").fetchone()
            if row is None or row[0] not in (0, 1) or type(row[1]) is not int or not 0 <= row[1] <= FREE_ALLOCATION:
                raise sqlite3.DatabaseError("Invalid research ledger policy")
            yield db, row
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def set_enabled(self, enabled: bool):
        if type(enabled) is not bool:
            raise ValueError("Enabled must be a boolean")
        with self._transaction() as (db, _):
            db.execute("UPDATE policy SET enabled = ? WHERE id = 1", (int(enabled),))

    def claim(self, signal: Signal) -> str:
        with self._transaction() as (db, (enabled, _)):
            if not enabled:
                return "DISABLED"
            now = _utc(self.clock())
            if signal.alerted_at > now:
                return "INVALID_SIGNAL"
            row = db.execute("INSERT OR IGNORE INTO investigations VALUES (?, ?)",
                             (signal.key, now.isoformat()))
            return "CLAIMED" if row.rowcount == 1 else "DUPLICATE"

    def reserve(self, signal: Signal, quota: Quota | None, purpose: str) -> int | None:
        if purpose not in ("material_events", "follow_up"):
            raise ValueError("Invalid research purpose")
        with self._transaction() as (db, (enabled, remaining)):
            now = _utc(self.clock())
            month = _month(now)
            if not enabled or not isinstance(quota, Quota) or not quota.valid_for(month):
                return None
            if db.execute("SELECT 1 FROM investigations WHERE event_key = ?", (signal.key,)).fetchone() is None:
                return None
            # A stale quota cannot restore previously consumed credits or lower the
            # known count of outside attempts for this month.
            remaining = min(remaining, quota.remaining)
            db.execute("UPDATE policy SET remaining = ? WHERE id = 1", (remaining,))
            db.execute("INSERT INTO monthly_floor VALUES (?, ?) ON CONFLICT(month) DO UPDATE "
                       "SET outside_attempts = max(outside_attempts, excluded.outside_attempts)",
                       (month, quota.outside_attempts))
            outside = db.execute("SELECT outside_attempts FROM monthly_floor WHERE month = ?", (month,)).fetchone()[0]
            monthly = db.execute("SELECT count(*) FROM attempts WHERE month = ?", (month,)).fetchone()[0]
            attempts = dict(db.execute("SELECT purpose, outcome FROM attempts WHERE event_key = ?", (signal.key,)))
            if (remaining == 0 or monthly + outside >= MONTHLY_LIMIT
                    or len(attempts) >= INVESTIGATION_LIMIT or purpose in attempts):
                return None
            if purpose == "follow_up" and attempts.get("material_events") != "returned":
                return None
            row = db.execute("INSERT INTO attempts(event_key, month, reserved_at, purpose, outcome) "
                             "VALUES (?, ?, ?, ?, 'reserved')", (signal.key, month, now.isoformat(), purpose))
            db.execute("UPDATE policy SET remaining = remaining - 1 WHERE id = 1")
            return row.lastrowid

    def finish(self, reservation: int, outcome: str):
        if outcome not in ("returned", "error"):
            raise ValueError("Invalid attempt outcome")
        with self._transaction() as (db, _):
            row = db.execute("UPDATE attempts SET outcome = ? WHERE id = ? AND outcome = 'reserved'",
                             (outcome, reservation))
            if row.rowcount != 1:
                raise sqlite3.DatabaseError("Invalid research reservation")


def _verified_evidence(signal: Signal, evidence) -> Evidence | None:
    if not isinstance(evidence, Evidence):
        return None
    try:
        if (not re.fullmatch(r"[0-9]{1,10}", evidence.cik)
                or str(int(evidence.cik)) != signal.cik
                or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", evidence.accession)
                or _utc(evidence.accepted_at) > signal.alerted_at
                or evidence.risk not in ("LOW", "MEDIUM", "HIGH")
                or not isinstance(evidence.finding, str) or not evidence.finding.strip()):
            return None
        url = urlsplit(evidence.url)
        prefix = f"/Archives/edgar/data/{signal.cik}/{evidence.accession.replace('-', '')}/"
        if (url.scheme != "https" or url.netloc not in ("www.sec.gov", "sec.gov")
                or not url.path.startswith(prefix) or len(url.path) <= len(prefix)
                or any(part in (".", "..") for part in url.path.split("/")) or "%" in url.path):
            return None
    except (TypeError, ValueError, AttributeError):
        return None
    return evidence


def _sec_result(sec, signal, hints):
    try:
        # Only this adapter can provide evidence; vendor hints are not findings.
        return _verified_evidence(signal, sec(signal, hints))
    except Exception:
        return None


_LEDGER_ERRORS = (sqlite3.Error, OSError, ValueError, ZoneInfoNotFoundError)


def investigate(ledger, signal, sec, quantis, quota=None, *, follow_up=False):
    """Run a single preselected investigation with injected, synchronous adapters.

    sec(signal, hints) verifies original SEC evidence or returns None.
    quantis(signal, purpose) must attempt exactly one vendor request, no retries.
    Quota is a reconciled free-account snapshot, not an estimate. No provider,
    credentials, network transport, scheduler or production integration is supplied.
    """
    try:
        claim = ledger.claim(signal)
    except _LEDGER_ERRORS:
        return Result("LEDGER_UNAVAILABLE")
    if claim != "CLAIMED":
        return Result(claim)
    hints = ()
    evidence = _sec_result(sec, signal, hints)
    if evidence is not None:
        return Result("VERIFIED", 0, evidence)
    attempts = 0
    purposes = ("material_events", "follow_up") if follow_up is True else ("material_events",)
    for purpose in purposes:
        try:
            reservation = ledger.reserve(signal, quota, purpose)
        except _LEDGER_ERRORS:
            return Result("LEDGER_UNAVAILABLE", attempts)
        if reservation is None:
            break
        attempts += 1
        try:
            hint = quantis(signal, purpose)
        except Exception:
            try:
                ledger.finish(reservation, "error")
            except _LEDGER_ERRORS:
                return Result("LEDGER_UNAVAILABLE", attempts)
            break  # Never retry a failed vendor call.
        try:
            ledger.finish(reservation, "returned")
        except _LEDGER_ERRORS:
            return Result("LEDGER_UNAVAILABLE", attempts)
        hints += (hint,)
        evidence = _sec_result(sec, signal, hints)
        if evidence is not None:
            return Result("VERIFIED", attempts, evidence)
    return Result("UNKNOWN", attempts)
