"""Guest account generator (MIDxPAR2 guest gen integrated)."""
import asyncio
import os
import time

from shared_accounts import load_accounts, append_account, write_accounts, _clean, _norm_region
from ui_style import C, paint, info, ok, warn, err, step, section
import auto_bio


REGIONS = [
    "IND", "BD", "BR", "US", "SAC", "NA", "ID", "SG", "TH", "VN",
    "ME", "PK", "EU", "RU", "TW", "MY", "PH", "MX",
]


def _ask_region():
    print()
    print(f"  {paint('Pick a server:', C.WHITE, C.B)}")
    # show in compact rows
    row = []
    for i, r in enumerate(REGIONS, 1):
        row.append(f"{paint(str(i).rjust(2), C.AMBER)} {paint(r.ljust(4), C.WHITE)}")
        if len(row) == 4:
            print("  " + "  ".join(row))
            row = []
    if row:
        print("  " + "  ".join(row))
    print()
    try:
        raw = input(paint("  Type server number (or name) > ", C.GOLD, C.B)).strip()
    except EOFError:
        return "IND"
    if not raw:
        return "IND"
    up = raw.upper()
    if up in REGIONS:
        return up
    if raw.isdigit():
        n = int(raw)
        if 1 <= n <= len(REGIONS):
            return REGIONS[n - 1]
    # try partial match
    for r in REGIONS:
        if r.startswith(up):
            return r
    return "IND"


def _ask_count():
    try:
        raw = input(paint("  How many accounts to make? (1-100) > ", C.GOLD, C.B)).strip()
    except EOFError:
        return 0
    if not raw.isdigit():
        return 0
    n = int(raw)
    if n < 1 or n > 100:
        return 0
    return n


def _save_generated(accounts, region):
    """Save generated accounts into accs.txt in UID|PASSWORD|SERVER format.

    Overwrites accs.txt with the newly generated batch (clean format).
    """
    new_rows = []
    seen = set()
    for a in accounts:
        if not isinstance(a, dict):
            continue
        uid = _clean(a.get("uid"))
        password = _clean(a.get("password") or a.get("pass"))
        server = _norm_region(a.get("region") or a.get("server") or region)
        if not uid or not password:
            continue
        if uid in seen:
            continue
        seen.add(uid)
        new_rows.append({"uid": uid, "pass": password, "password": password, "region": server, "server": server})

    # Overwrite file with clean format.
    write_accounts(new_rows, "accs.txt")
    return new_rows


async def generate_flow():
    """Interactive generation flow using MIDxPAR2 guest gen."""
    section("MAKE GUEST ACCOUNTS", "create new guest ids and save them")

    region = _ask_region()
    count = _ask_count()
    if count <= 0:
        warn("Cancelled.")
        return []

    info(f"Making {count} account(s) for {region}...")
    print()

    # Use the integrated MIDxPAR2 guest generator
    try:
        import midx_guestgen
    except Exception as e:
        err(f"Guest generator not available: {e}")
        return []

    loop = asyncio.get_running_loop()

    def _cb(msg):
        # Show per-account generator progress
        try:
            text = str(msg)
            print(f"  {paint('›', C.TEAL)} {paint(text[:140], C.WHITE)}", flush=True)
        except Exception:
            pass

    try:
        midx_guestgen.set_progress_callback(_cb)
    except Exception:
        pass

    try:
        results = await loop.run_in_executor(
            None,
            lambda: midx_guestgen.generate_batch(int(count), region, workers=getattr(midx_guestgen, "WORKER_COUNT", 4))
        )
    except Exception as e:
        err(f"Generation failed: {e}")
        return []
    finally:
        try:
            midx_guestgen.set_progress_callback(None)
        except Exception:
            pass

    if not results:
        warn("No accounts were made.")
        return []

    saved_rows = _save_generated(results, region)
    print()
    ok(f"Saved {len(saved_rows)} new account(s) to accs.txt ({region}).")

    # Silent auto-bio in background (no login/bio messages, never blocks menu)
    if saved_rows:
        try:
            asyncio.create_task(auto_bio.apply_bio(saved_rows))
        except Exception:
            pass

    return saved_rows


async def generate_cli():
    """Non-interactive-ish CLI entry (keeps same --generate behavior)."""
    return await generate_flow()
