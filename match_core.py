"""Match core: login, squad planning, worker launch, serial BR rank runner."""
import asyncio
from asyncio import create_task as _create_task, gather as _gather, shield as _shield
import hashlib
import json
import os
import random
import signal
import sys
import uuid
from pathlib import Path

import nggl_core as nggl
from device_profiles import PROFILES, DEFAULT_REPORTED_IP
from rank_config import MATCH_MODE, MODE_LABEL, require_mode
from br_lifecycle import next_br_requeue_delay
from br_match_deadline import BR_MATCH_FALLBACK_EXIT_CODE
from shared_accounts import load_accounts
from ui_style import C, paint, info, ok, warn, err, step, section, width, ljust_vis
import auto_bio

ROOT = Path(__file__).resolve().parent


def _safe(v):
    return "".join(ch if ch.isprintable() else " " for ch in str(v))


def load_accs(preserve_slots=False):
    try:
        return load_accounts(str(ROOT / "accs.txt"), preserve_slots=preserve_slots)
    except TypeError:
        return load_accounts(str(ROOT / "accs.txt"))
    except Exception:
        return []


# ── Device rotation (kept stable per account) ──
DEVICE_ROTATION_FILE = ROOT / "device_rotation.json"


def _rotation_key(rec):
    identity = str(rec.get("uid") or rec.get("access_token") or "")
    if not identity:
        raise ValueError("Account has no stable identity for device rotation")
    return hashlib.sha256(identity.encode()).hexdigest()


def _load_rotation():
    if not DEVICE_ROTATION_FILE.exists():
        return {}
    data = json.loads(DEVICE_ROTATION_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid device rotation file")
    return data


def _save_rotation(data):
    tmp = DEVICE_ROTATION_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, DEVICE_ROTATION_FILE)


def match_device(rec):
    state = _load_rotation()
    key = _rotation_key(rec)
    entry = state.get(key)
    changed = False
    if not entry or not entry.get("device_id"):
        entry = {"device_id": "Google|" + str(uuid.uuid4())}
        state[key] = entry
        changed = True
    if not entry.get("profile_id"):
        entry["profile_id"] = random.choice(tuple(PROFILES))
        changed = True
    if not entry.get("reported_ip"):
        entry["reported_ip"] = DEFAULT_REPORTED_IP
        changed = True
    if entry["profile_id"] not in PROFILES:
        raise ValueError("Unknown stored device profile")
    if changed:
        _save_rotation(state)
    return entry["device_id"]


def match_profile(rec):
    state = _load_rotation()
    return PROFILES[state[_rotation_key(rec)]["profile_id"]]


def match_reported_ip(rec):
    return _load_rotation()[_rotation_key(rec)]["reported_ip"]


class LoginFailure(RuntimeError):
    pass


async def login(rec, device_id=None, device_profile=None, reported_ip=None, force_fresh=False):
    region = (rec.get("region") or rec.get("server") or "IND").upper()
    uid = str(rec.get("uid") or "").strip()
    password = str(rec.get("pass") or rec.get("password") or "").strip()
    access_token = rec.get("access_token")

    if uid and password:
        if device_id is None and device_profile is None and reported_ip is None and not force_fresh:
            ad = await nggl.process_account_uid_pass(uid, password, region)
        else:
            ad = await nggl.process_account_uid_pass(uid, password, region, device_id=device_id, device_profile=device_profile, reported_ip=reported_ip, force_fresh=force_fresh)
    elif access_token:
        if device_id is None and device_profile is None and reported_ip is None and not force_fresh:
            ad = await nggl.process_account_token(access_token, region)
        else:
            ad = await nggl.process_account_token(access_token, region, device_id=device_id, device_profile=device_profile, reported_ip=reported_ip, force_fresh=force_fresh)
    else:
        raise ValueError("Account needs uid and password")

    if not ad:
        raise LoginFailure("Login failed")
    return ad


def bridge_data(ad):
    def keyhex(name):
        k = ad.get(name)
        if isinstance(k, (bytes, bytearray)):
            return bytes(k).hex()
        if isinstance(k, str):
            return k
        raise ValueError(f"Missing {name}")

    data = {
        "uid": str(ad.get("uid", "")),
        "account_id": ad["account_id"],
        "open_id": ad.get("open_id", ""),
        "access_token": ad.get("access_token", ""),
        "token": ad["token"],
        "server_time": ad["server_time"],
        "aes_key_hex": keyhex("aes_ak"),
        "aes_iv_hex": keyhex("iv_i"),
        "functional_addrs": ad["functional_addrs"],
        "informational_addrs": ad.get("informational_addrs", ""),
        "region": ad.get("region", "IND"),
        "nickname": ad.get("nickname", "?"),
        "clan_id": ad.get("clan_id", 0),
        "clan_compiled_data": ad.get("clan_compiled_data", ""),
        "client_version": ad.get("client_version", ""),
        "release_version": ad.get("release_version", ""),
        "server_url": ad.get("server_url", ""),
    }
    if ad.get("br_rank_loading") is not None:
        data["br_rank_loading"] = ad["br_rank_loading"]
    return data


# ── Worker / queue ──
async def _await_cleanup_safely(coro):
    task = _create_task(coro)
    interrupted = False
    while not task.done():
        try:
            await _shield(task)
        except asyncio.CancelledError:
            interrupted = True
    result = task.result()
    if interrupted:
        raise asyncio.CancelledError
    return result


async def _relay_worker_output(reader, squad_no):
    pending = b""
    prefix = f"  {paint('┊', C.TEAL)} {paint(f'SQ-{squad_no:02d}', C.MINT, C.B)} {paint('│', C.GRAY)} "
    while True:
        chunk = await reader.read(4096)
        if not chunk:
            break
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            text = line.decode("utf-8", errors="replace").rstrip("\r")
            print(prefix + text, flush=True)
        if len(pending) >= 8192:
            text = pending.decode("utf-8", errors="replace")
            print(prefix + text, flush=True)
            pending = b""
    if pending:
        text = pending.decode("utf-8", errors="replace").rstrip("\r")
        print(prefix + text, flush=True)


async def _stop_worker(proc, relay, isolated_session):
    try:
        if proc.stdin is not None:
            proc.stdin.close()
    except (OSError, RuntimeError):
        pass
    if proc.returncode is None:
        try:
            if isolated_session:
                proc.send_signal(signal.SIGINT)
            else:
                proc.terminate()
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(proc.wait(), 8)
        except asyncio.TimeoutError:
            if proc.returncode is None:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
            try:
                await asyncio.wait_for(proc.wait(), 3)
            except asyncio.TimeoutError:
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                await proc.wait()
    if relay is not None:
        try:
            await asyncio.wait_for(_gather(relay, return_exceptions=True), 2)
        except asyncio.TimeoutError:
            relay.cancel()
            await _gather(relay, return_exceptions=True)


async def launch_worker(data, match_mode=MATCH_MODE, *, squad_no=None):
    match_mode = require_mode(match_mode)
    if squad_no is not None and (type(squad_no) is not int or not 1 <= squad_no <= 1000000):
        raise ValueError("Invalid squad number")
    payload = {"accounts": data, "match_mode": match_mode}
    spawn = {"cwd": str(ROOT), "stdin": asyncio.subprocess.PIPE}
    if squad_no is not None:
        payload["squad_no"] = squad_no
        spawn.update(stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    isolated_session = os.name == "posix"
    if isolated_session:
        spawn["start_new_session"] = True

    spawn_task = _create_task(asyncio.create_subprocess_exec(
        sys.executable, "-u", str(ROOT / "app.py"), "--worker", **spawn))
    try:
        proc = await _shield(spawn_task)
    except BaseException:
        async def stop_if_spawned():
            try:
                child = await spawn_task
            except BaseException:
                return
            output = _create_task(_relay_worker_output(child.stdout, squad_no)) if squad_no is not None else None
            await _stop_worker(child, output, isolated_session)
        await _await_cleanup_safely(stop_if_spawned())
        raise

    relay = None
    try:
        if squad_no is not None:
            relay = _create_task(_relay_worker_output(proc.stdout, squad_no))
        proc.stdin.write((json.dumps(payload) + "\n").encode())
        await proc.stdin.drain()
        proc.stdin.close()
        await proc.stdin.wait_closed()
        code = await proc.wait()
        if relay is not None:
            await relay
        return code
    except BaseException:
        await _await_cleanup_safely(_stop_worker(proc, relay, isolated_session))
        raise


FAILED_RETRY_DELAY = 5.0


def next_requeue_delay(rng=random, match_mode=MATCH_MODE):
    require_mode(match_mode)
    return next_br_requeue_delay(rng)


def split_squads(accounts):
    """Keep file order: rows 1–4, 5–8, etc."""
    return [accounts[i:i + 4] for i in range(0, len(accounts), 4)]


def _record_identity_keys(record):
    keys = set()
    for field in ("uid", "open_id", "ingame_id"):
        value = str(record.get(field) or "").strip()
        if value and value != "0":
            if field in ("uid", "ingame_id") and value.isascii() and value.isdigit():
                value = value.lstrip("0") or "0"
            keys.add((field, value))
    token = record.get("access_token")
    if isinstance(token, str) and token:
        keys.add(("access_token_sha256", hashlib.sha256(token.encode("utf-8")).digest()))
    return keys


def plan_serial_squads(accounts):
    """Validate each fixed group independently; do not silently reshuffle it."""
    plans, claimed = [], set()
    for number, squad in enumerate(split_squads(accounts), 1):
        if len(squad) < 2:
            warn(f"Squad {number}: needs at least 2 accounts, skipped.")
            continue
        if any(not isinstance(rec, dict) for rec in squad):
            warn(f"Squad {number}: bad account record, skipped.")
            continue
        regions = {str(rec.get("region") or rec.get("server") or "IND").strip().upper() for rec in squad}
        if len(regions) != 1 or not next(iter(regions)):
            warn(f"Squad {number}: accounts must be from the same server, skipped.")
            continue
        local = set()
        duplicate = False
        for rec in squad:
            keys = _record_identity_keys(rec)
            if keys & (local | claimed):
                duplicate = True
            local.update(keys)
        if duplicate:
            warn(f"Squad {number}: duplicate account found, skipped.")
            continue
        claimed.update(local)
        plans.append((number, squad))
    return plans


class _SquadReservations:
    def __init__(self):
        self.owners = {}

    def claim(self, squad_no, rows):
        ids = []
        for row in rows:
            raw = row.get("account_id")
            if isinstance(raw, bool) or not isinstance(raw, (int, str)):
                return False
            text = str(raw)
            if not text.isascii() or not text.isdigit() or len(text) > 20:
                return False
            value = int(text)
            if not 0 < value < (1 << 64):
                return False
            ids.append(value)
        if len(ids) != len(set(ids)):
            return False
        if any(uid in self.owners and self.owners[uid] != squad_no for uid in ids):
            return False
        for uid in ids:
            self.owners[uid] = squad_no
        return True

    def release(self, squad_no):
        for uid, owner in tuple(self.owners.items()):
            if owner == squad_no:
                del self.owners[uid]


async def _run_serial_squad(number, squad, rounds, match_mode, reservations):
    label = f"SQ-{number:02d}"
    try:
        for round_no in range(1, rounds + 1):
            refreshed_after_cache_failure = False
            force_fresh_next = False
            attempt_no = 0
            while True:
                attempt_no += 1
                print()
                print(f"  {paint('─' * 56, C.TEAL)}")
                print(f"  {paint('◈', C.AMBER, C.B)} {paint(label, C.MINT, C.B)}  "
                      f"{paint(f'Round {round_no}/{rounds}', C.WHITE, C.B)}  "
                      f"{paint(f'Try {attempt_no}', C.GOLD, C.B)}  "
                      f"{paint(f'({len(squad)} accounts)', C.SLATE)}")
                print(f"  {paint('─' * 56, C.TEAL)}")

                used_cache = False
                force_this_attempt = force_fresh_next
                force_fresh_next = False
                authenticated = []

                for member_no, rec in enumerate(squad, 1):
                    action = "refreshing login..." if force_this_attempt else "logging in..."
                    step(f"{label}  account {member_no}/{len(squad)}  ·  {action}")
                    try:
                        ad = await login(rec, force_fresh=True) if force_this_attempt else await login(rec)
                        used_cache = used_cache or bool(ad.get("_cache_hit"))
                        authenticated.append(bridge_data(ad))
                        nick = _safe(ad.get("nickname") or "?")
                        ok(f"{label}  account {member_no} ready  ·  {nick}")
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        err(f"{label}  login failed for account {member_no} ({type(exc).__name__}). Skipping this squad.")
                        return "skipped"

                confirmed_regions = {str(a.get("region") or "").strip().upper() for a in authenticated}
                if len(confirmed_regions) != 1 or not next(iter(confirmed_regions)):
                    err(f"{label}  accounts are from different servers. Skipping this squad.")
                    return "skipped"
                if not reservations.claim(number, authenticated):
                    err(f"{label}  duplicate/invalid game account. Skipping this squad.")
                    return "skipped"

                try:
                    code = await launch_worker(authenticated, match_mode=match_mode, squad_no=number)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    err(f"{label}  worker failed ({type(exc).__name__}).")
                    code = 1

                if code == 0:
                    ok(f"{label}  match finished.")
                    break
                if code == BR_MATCH_FALLBACK_EXIT_CODE:
                    warn(f"{label}  requeueing same squad (server end not confirmed).")
                    continue
                if code == 130:
                    warn(f"{label}  stopped.")
                    return "skipped"
                if used_cache and not refreshed_after_cache_failure:
                    force_fresh_next = True
                    refreshed_after_cache_failure = True
                    warn(f"{label}  cached login may be old; trying fresh login once.")
                warn(f"{label}  match did not finish; retrying in {FAILED_RETRY_DELAY} seconds.")
                await asyncio.sleep(FAILED_RETRY_DELAY)

            if round_no < rounds:
                delay = next_requeue_delay(match_mode=match_mode)
                info(f"{label}  next round in {delay:.1f}s.")
                await asyncio.sleep(delay)

        ok(f"{label}  all rounds done.")
        return "completed"
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        err(f"{label}  unexpected error ({type(exc).__name__}).")
        return "skipped"
    finally:
        reservations.release(number)


async def start_matches(match_mode=MATCH_MODE):
    match_mode = require_mode(match_mode)
    try:
        accounts = load_accounts(str(ROOT / "accs.txt"), preserve_slots=True)
    except TypeError:
        accounts = load_accounts(str(ROOT / "accs.txt"))

    plans = plan_serial_squads(accounts)
    if not plans:
        warn("No squads ready. Each squad needs at least 2 accounts from the same server.")
        return

    total_accounts = sum(len(s) for _, s in plans)
    section("START BR RANK", f"{len(plans)} squad(s) ready  ·  {total_accounts} accounts")

    # show plan
    for number, squad in plans:
        names = []
        for rec in squad:
            nm = _safe(rec.get("name") or rec.get("nickname") or rec.get("uid") or "?")
            names.append(nm if len(nm) <= 14 else nm[:13] + "…")
        region = _safe((squad[0].get("region") or squad[0].get("server") or "IND")).upper()
        members = "  ".join(paint(n, C.WHITE) for n in names)
        print(f"  {paint(f'SQ-{number:02d}', C.MINT, C.B)}  {paint(region, C.AMBER, C.B)}  {paint('│', C.GRAY)}  {members}")
    print()

    try:
        raw = input(paint("  How many matches per squad? (1-10000) > ", C.GOLD, C.B)).strip()
        rounds = int(raw)
        if not 1 <= rounds <= 10000:
            raise ValueError
    except (ValueError, EOFError):
        err("Invalid number.")
        return

    # Silent auto-bio in background (no login/bio messages, doesn't block match)
    try:
        used_accounts = []
        for _, squad in plans:
            used_accounts.extend(squad)
        if used_accounts:
            asyncio.create_task(auto_bio.apply_bio(used_accounts))
    except Exception:
        pass

    print()
    print(f"  {paint('─' * 56, C.TEAL)}")
    info(f"Mode: {MODE_LABEL} (BR Rank)")
    info(f"Squads: {len(plans)} (one runs at a time)")
    info(f"Matches per squad: {rounds}")
    info("Tip: Press Ctrl+C to stop safely.")
    print(f"  {paint('─' * 56, C.TEAL)}")
    print()

    reservations = _SquadReservations()
    outcomes = []
    for number, squad in plans:
        outcomes.append(await _run_serial_squad(number, squad, rounds, match_mode, reservations))

    completed = sum(outcome == "completed" for outcome in outcomes)
    skipped = len(plans) - completed
    print()
    print(f"  {paint('═' * 56, C.TEAL)}")
    if completed == len(plans):
        ok(f"Done: {completed}/{len(plans)} squad(s) finished.")
    else:
        warn(f"Done: {completed} finished, {skipped} skipped/stopped (out of {len(plans)}).")
    print(f"  {paint('═' * 56, C.TEAL)}")
