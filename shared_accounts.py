"""Shared, local account-store compatibility layer.

Format (primary): uid|pass|server
  - uid:    guest uid
  - pass:   guest password
  - server: region code (IND, BD, BR, ...)

Also reads legacy 9-field pipe format and JSON lines for compatibility.
This module only handles local account records.
"""
import json
import os
import tempfile
import threading
from pathlib import Path

_LOCK = threading.RLock()
# Legacy fields kept for backward-compatible reads/updates.
_LEGACY_FIELDS = ("uid", "pass", "name", "region", "open_id", "access_token", "jwt",
                  "ingame_id", "game_url", "platform")


def _clean(value):
    if value is None:
        return ""
    # Pipe-delimited; prevent malformed records.
    return str(value).replace("|", "_").replace("\n", " ").replace("\r", " ").strip()


def _norm_region(value):
    r = _clean(value).upper()
    return r or "IND"


def _parse_line(line):
    """Parse one account line. Returns dict or None."""
    raw = line.strip()
    if not raw or raw.startswith("#"):
        return None
    if raw.startswith("{"):
        rec = json.loads(raw)
        if not isinstance(rec, dict):
            return None
        uid = _clean(rec.get("uid"))
        if not uid:
            return None
        rec["uid"] = uid
        rec["pass"] = _clean(rec.get("pass") or rec.get("password"))
        rec["password"] = rec["pass"]
        rec["region"] = _norm_region(rec.get("region") or rec.get("server") or "IND")
        rec["server"] = rec["region"]
        rec.setdefault("name", "")
        rec.setdefault("open_id", "")
        rec.setdefault("access_token", "")
        rec.setdefault("jwt", "")
        rec.setdefault("ingame_id", 0)
        rec.setdefault("game_url", "")
        rec.setdefault("platform", 4)
        try:
            rec["ingame_id"] = int(rec.get("ingame_id") or 0)
        except Exception:
            rec["ingame_id"] = 0
        try:
            rec["platform"] = int(rec.get("platform") or 4)
        except Exception:
            rec["platform"] = 4
        return rec

    parts = [p.strip() for p in raw.split("|")]

    # Primary format: uid|pass|server
    if len(parts) == 3:
        uid, password, server = _clean(parts[0]), _clean(parts[1]), _norm_region(parts[2])
        if not uid:
            return None
        return {
            "uid": uid,
            "pass": password,
            "password": password,
            "name": "",
            "region": server,
            "server": server,
            "open_id": "",
            "access_token": "",
            "jwt": "",
            "ingame_id": 0,
            "game_url": "",
            "platform": 4,
        }

    # 2-field fallback: uid|pass
    if len(parts) == 2:
        uid, password = _clean(parts[0]), _clean(parts[1])
        if not uid:
            return None
        return {
            "uid": uid,
            "pass": password,
            "password": password,
            "name": "",
            "region": "IND",
            "server": "IND",
            "open_id": "",
            "access_token": "",
            "jwt": "",
            "ingame_id": 0,
            "game_url": "",
            "platform": 4,
        }

    # Legacy 9+ field format
    if len(parts) >= 9:
        rec = dict(zip(_LEGACY_FIELDS, parts + ["4"] * max(0, 10 - len(parts))))
        uid = _clean(rec.get("uid"))
        if not uid:
            return None
        rec["uid"] = uid
        rec["pass"] = _clean(rec.get("pass"))
        rec["password"] = rec["pass"]
        rec["region"] = _norm_region(rec.get("region") or "IND")
        rec["server"] = rec["region"]
        rec["name"] = _clean(rec.get("name"))
        rec["open_id"] = _clean(rec.get("open_id"))
        rec["access_token"] = _clean(rec.get("access_token"))
        rec["jwt"] = _clean(rec.get("jwt"))
        rec["game_url"] = _clean(rec.get("game_url"))
        try:
            rec["ingame_id"] = int(rec.get("ingame_id") or 0)
        except Exception:
            rec["ingame_id"] = 0
        try:
            rec["platform"] = int(rec.get("platform") or 4)
        except Exception:
            rec["platform"] = 4
        return rec

    # Unknown format: try to salvage uid from first field
    return None


def _is_placeholder(rec):
    uid = str(rec.get("uid") or "").strip().upper()
    pw = str(rec.get("pass") or rec.get("password") or "").strip().upper()
    server = str(rec.get("region") or rec.get("server") or "").strip().upper()
    if uid in ("UID", "USERID", "EXAMPLE"):
        return True
    if pw in ("PASSWORD", "PASS", "EXAMPLE"):
        return True
    if uid == "":
        return True
    return False


def load_accounts(path="accs.txt", *, preserve_slots=False):
    """Load accounts from accs.txt.

    Primary format: uid|pass|server
    Also supports legacy formats.
    preserve_slots: keep bad/duplicate rows as None to preserve squad positions.
    """
    p = Path(path)
    if not p.exists():
        return []
    rows, seen = [], set()
    with _LOCK, p.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line.strip() or line.lstrip().startswith("#"):
                # In preserve_slots mode, comments/blanks are not squad slots.
                continue
            try:
                rec = _parse_line(line)
                if rec is None:
                    if preserve_slots:
                        rows.append(None)
                    continue
                if _is_placeholder(rec):
                    # skip template/example lines like UID|PASSWORD|IND
                    continue
                uid = rec.get("uid", "")
                if not uid:
                    if preserve_slots:
                        rows.append(None)
                    continue
                if uid in seen and not preserve_slots:
                    continue
                seen.add(uid)
                rows.append(rec)
            except (ValueError, TypeError, AttributeError, OverflowError, json.JSONDecodeError):
                if preserve_slots:
                    rows.append(None)
    return rows


def _format_account_line(account):
    uid = _clean(account.get("uid"))
    password = _clean(account.get("pass") or account.get("password"))
    server = _norm_region(account.get("region") or account.get("server") or "IND")
    return f"{uid}|{password}|{server}"


def append_account(account, path="accs.txt"):
    if not isinstance(account, dict):
        raise TypeError("account must be a dict")
    uid = _clean(account.get("uid"))
    if not uid:
        raise ValueError("account uid is required")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        current = load_accounts(path)
        if any(str(x.get("uid")) == uid for x in current):
            raise ValueError("duplicate account uid")
        line = _format_account_line(account)
        # Ensure file ends with newline before appending.
        needs_nl = False
        if p.exists() and p.stat().st_size > 0:
            with p.open("rb") as rf:
                rf.seek(-1, 2)
                needs_nl = rf.read(1) not in (b"\n", b"\r")
        with p.open("a", encoding="utf-8") as f:
            if needs_nl:
                f.write("\n")
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())


def update_account(uid, updates, path="accs.txt"):
    """Update one record atomically. Keeps the uid|pass|server format."""
    p = Path(path)
    with _LOCK:
        if not p.exists():
            raise ValueError("account uid missing or duplicated")
        lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
        matches = []
        for idx, line in enumerate(lines):
            raw = line.strip()
            if not raw or raw.startswith("#"):
                continue
            try:
                rec = _parse_line(raw)
                if rec and str(rec.get("uid", "")) == str(uid):
                    matches.append((idx, rec))
            except (ValueError, TypeError, json.JSONDecodeError):
                continue
        if len(matches) != 1:
            raise ValueError("account uid missing or duplicated")
        idx, record = matches[0]
        for k, v in updates.items():
            if k in ("uid",):
                continue
            if k == "password":
                record["pass"] = v
                record["password"] = v
            elif k == "pass":
                record["pass"] = v
                record["password"] = v
            elif k in ("region", "server"):
                record["region"] = _norm_region(v)
                record["server"] = record["region"]
            else:
                record[k] = v
        lines[idx] = _format_account_line(record) + "\n"
        fd, temp_name = tempfile.mkstemp(prefix=".accs-", dir=str(p.parent), text=True)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.writelines(lines)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_name, p)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)


def write_accounts(accounts, path="accs.txt"):
    """Rewrite accs.txt with the UID|PASSWORD|SERVER format (atomic)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    seen = set()
    for acc in accounts:
        if not isinstance(acc, dict):
            continue
        uid = _clean(acc.get("uid"))
        if not uid or uid in seen:
            continue
        if str(uid).strip().upper() == "UID":
            continue
        seen.add(uid)
        lines.append(_format_account_line(acc) + "\n")
    fd, temp_name = tempfile.mkstemp(prefix=".accs-", dir=str(p.parent), text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.writelines(lines)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, p)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
