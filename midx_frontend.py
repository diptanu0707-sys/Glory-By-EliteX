"""MIDx CYBERZONE - BR Rank Console (frontend)."""
import asyncio
import os
import sys
import subprocess
from pathlib import Path

# Make sure local modules are importable
ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ui_style import (
    C, paint, width, clear, type_line, pause,
    ok, err, warn, info, step, section, menu_box, banner_big,
    vlen, ljust_vis, center_vis, pixel_word,
)
from shared_accounts import load_accounts, write_accounts, _clean, _norm_region
import nggl_core as nggl
from acc_gen import generate_flow
from guild_join import join_guild_flow
from match_core import start_matches, split_squads

VERSION = "7.0"


def _safe(v):
    return "".join(ch if ch.isprintable() else " " for ch in str(v))


def _load_accs():
    try:
        return load_accounts(str(ROOT / "accs.txt"))
    except Exception:
        return []


def banner():
    """Main banner (centered)."""
    clear()
    print()
    tw = width()

    # Big banner: MIDx CYBERZONE (pixel art, centered)
    midx_lines = pixel_word("MIDx")
    cyber_lines = [
        " ████ █   █ ████  █████ ████  █████  ███  █   █ █████ ",
        "█      █ █  █   █ █     █   █    █  █   █ ██  █ █     ",
        "█       █   ████  ████  ████    █   █   █ █ █ █ ████  ",
        "█       █   █   █ █     █  █   █    █   █ █  ██ █     ",
        " ████   █   ████  █████ █   █ █████  ███  █   █ █████ ",
    ]

    midx_w = max((len(r) for r in midx_lines), default=0)
    cyber_w = max((len(r) for r in cyber_lines), default=0)
    block_w = max(midx_w, cyber_w)

    grad_top = [C.MINT, C.TEAL, C.WHITE, C.AMBER, C.GOLD]
    grad_big = [C.LIME, C.MINT, C.WHITE, C.AMBER, C.GOLD]

    if tw >= block_w + 2:
        # Centered pixel banner
        # MIDx
        for i, row in enumerate(midx_lines):
            pad = max(0, (tw - len(row)) // 2)
            print(" " * pad + paint(row, grad_top[i % len(grad_top)], C.B))
        print()
        # CYBERZONE
        for i, row in enumerate(cyber_lines):
            pad = max(0, (tw - len(row)) // 2)
            print(" " * pad + paint(row, grad_big[i % len(grad_big)], C.B))
    elif tw >= midx_w + 2:
        # Medium: pixel MIDx, text CYBERZONE
        for i, row in enumerate(midx_lines):
            pad = max(0, (tw - len(row)) // 2)
            print(" " * pad + paint(row, grad_top[i % len(grad_top)], C.B))
        print()
        text = "CYBERZONE"
        pad = max(0, (tw - len(text)) // 2)
        print(" " * pad + paint(text, C.LIME, C.B))
    else:
        # Compact centered fallback for narrow screens
        for line_text, color in [("MIDx", C.MINT), ("CYBERZONE", C.LIME)]:
            pad = max(0, (tw - len(line_text)) // 2)
            print(" " * pad + paint(line_text, color, C.B))

    print()

    # Subtitle (exact style requested)
    sub = "BR RANK CONSOLE MIDX GLORY NEON EDITION"
    line_w = min(tw, 62)
    line_w = max(line_w, min(tw, len(sub) + 4))
    pad_l = max(0, (tw - line_w) // 2)
    left = " " * pad_l
    print(left + paint("─" * line_w, C.GRAY))
    print(left + paint(center_vis(f"▌ {sub}", line_w), C.WHITE, C.B))
    print(left + paint(center_vis("system online  ·  ready to play", line_w), C.SLATE))
    print(left + paint(center_vis(f"Developer:- @def_rusherexe", line_w), C.AMBER))
    print(left + paint("─" * line_w, C.GRAY))
    print()


def _show_accounts(accounts, selectable=False):
    tw = min(width(), 70)
    inner = max(36, tw - 4)
    print()
    print(f"  {paint('╔' + '═' * inner + '╗', C.TEAL)}")
    title = f"MY ACCOUNTS  ({len(accounts)} saved)"
    print(f"  {paint('║', C.TEAL)}{paint(center_vis(title, inner), C.AMBER, C.B)}{paint('║', C.TEAL)}")
    print(f"  {paint('╠' + '═' * inner + '╣', C.TEAL)}")

    if not accounts:
        msg = "No accounts saved yet."
        print(f"  {paint('║', C.TEAL)}{paint(center_vis(msg, inner), C.SLATE)}{paint('║', C.TEAL)}")
    else:
        head = "  #    UID                  SERVER"
        print(f"  {paint('║', C.TEAL)}{paint(ljust_vis(head[:inner], inner), C.SLATE, C.B)}{paint('║', C.TEAL)}")
        print(f"  {paint('║', C.TEAL)}{paint('─' * inner, C.GRAY)}{paint('║', C.TEAL)}")
        for i, a in enumerate(accounts, 1):
            uid = _safe(a.get("uid") or "?")
            if len(uid) > 20:
                uid = uid[:19] + "…"
            server = _safe(a.get("region") or a.get("server") or "IND").upper()
            line = f"  {str(i).ljust(5)}{uid.ljust(21)}{server}"
            line = line[:inner]
            print(f"  {paint('║', C.TEAL)}{paint(ljust_vis(line, inner), C.WHITE)}{paint('║', C.TEAL)}")

    print(f"  {paint('╚' + '═' * inner + '╝', C.TEAL)}")
    print(f"  {paint('Format: uid|pass|server  (saved in accs.txt)', C.SLATE)}")
    if selectable and accounts:
        print(f"  {paint('Tip: type numbers like 1,2,3 or type all', C.SLATE)}")
    print()


def _delete_accounts():
    accounts = _load_accs()
    _show_accounts(accounts, selectable=False)
    if not accounts:
        return

    try:
        raw = input(paint("  Which to delete? (number / 1,2,3 / all / Enter=cancel) > ", C.GOLD, C.B)).strip().lower()
    except EOFError:
        return
    if not raw:
        info("Cancelled.")
        return

    if raw == "all":
        idxs = list(range(len(accounts)))
    else:
        try:
            idxs = []
            for part in raw.replace(" ", "").split(","):
                if not part:
                    continue
                n = int(part)
                if n < 1 or n > len(accounts):
                    raise ValueError
                idxs.append(n - 1)
            # unique keep order
            seen = set()
            uniq = []
            for i in idxs:
                if i not in seen:
                    uniq.append(i)
                    seen.add(i)
            idxs = uniq
        except Exception:
            err("Invalid selection.")
            return

    if not idxs:
        info("Cancelled.")
        return

    to_delete = [accounts[i] for i in idxs]
    names = ", ".join(_safe(a.get("uid") or "?") for a in to_delete[:5])
    if len(to_delete) > 5:
        names += f" (+{len(to_delete)-5} more)"

    try:
        confirm = input(paint(f"  Delete {len(to_delete)} account(s)? [{names}]  type Y to confirm > ", C.RED, C.B)).strip().lower()
    except EOFError:
        return
    if confirm not in ("y", "yes"):
        info("Cancelled.")
        return

    delete_uids = {str(a.get("uid")) for a in to_delete}
    remaining = [a for a in accounts if str(a.get("uid")) not in delete_uids]

    # write back in clean format
    try:
        write_accounts(remaining, str(ROOT / "accs.txt"))
        ok(f"Deleted {len(to_delete)} account(s). {len(remaining)} left.")
    except Exception as e:
        err(f"Could not delete: {e}")


async def main():
    loop = asyncio.get_running_loop()
    try:
        while True:
            accounts = _load_accs()
            n = len(accounts)
            # rough squad count (groups of 4, min 2)
            squads = len([s for s in split_squads(accounts) if len(s) >= 2]) if n else 0

            banner()
            menu_box([
                ("1", ">", "Make New Accounts", "create new ids"),
                ("2", ">", "Join A Guild", "send ids to a guild"),
                ("3", ">", "Start BR Rank", f"{n} ids ready" if n else "no ids yet"),
                ("4", ">", "See My Accounts", f"{n} saved"),
                ("5", ">", "Delete Accounts", "remove ids"),
                ("0", ">", "Exit", "close app"),
            ], title="MAIN MENU")

            try:
                choice = (await loop.run_in_executor(
                    None, input, f"  {paint('Choose an option', C.AMBER, C.B)} {paint('▸', C.MINT)} "
                )).strip()
            except EOFError:
                break

            if choice == "0":
                print()
                print(f"  {paint('─' * 50, C.GRAY)}")
                type_line(f"  {paint('Goodbye! See you next time.', C.MINT, C.B)}")
                print(f"  {paint('─' * 50, C.GRAY)}")
                print()
                break

            elif choice == "1":
                try:
                    await generate_flow()
                except Exception as e:
                    err(f"Generator error: {e}")
                pause()

            elif choice == "2":
                try:
                    await join_guild_flow()
                except Exception as e:
                    err(f"Guild join error: {e}")
                pause()

            elif choice == "3":
                try:
                    await start_matches()
                except Exception as e:
                    err(f"Match error: {e}")
                pause()

            elif choice == "4":
                _show_accounts(_load_accs(), selectable=False)
                pause()

            elif choice == "5":
                try:
                    _delete_accounts()
                except Exception as e:
                    err(f"Delete error: {e}")
                pause()

            else:
                warn("Please choose 0, 1, 2, 3, 4, or 5.")
                await asyncio.sleep(1)

    finally:
        try:
            await nggl.client.aclose()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n  Stopped.")
