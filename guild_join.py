"""Guild join flow (works with uid|pass|server accs.txt)."""
import asyncio

import nggl_core as nggl
from shared_accounts import load_accounts
from ui_style import C, paint, info, ok, warn, err, step, section


def _safe(v):
    return "".join(ch if ch.isprintable() else " " for ch in str(v))


def _pick_accounts(accounts):
    if not accounts:
        warn("No saved accounts found. Make accounts first.")
        return []
    from ui_style import width, ljust_vis, vlen, center_vis
    tw = min(width(), 70)
    inner = max(36, tw - 4)
    print()
    print(f"  {paint('╔' + '═' * inner + '╗', C.TEAL)}")
    print(f"  {paint('║', C.TEAL)}{paint(center_vis('SAVED ACCOUNTS', inner), C.AMBER, C.B)}{paint('║', C.TEAL)}")
    print(f"  {paint('╠' + '═' * inner + '╣', C.TEAL)}")
    for i, a in enumerate(accounts, 1):
        uid = _safe(a.get('uid') or '?')
        server = _safe(a.get('region') or a.get('server') or 'IND').upper()
        line = f"  [{i}]  {uid}   ({server})"
        line = line[:inner]
        print(f"  {paint('║', C.TEAL)}{paint(ljust_vis(line, inner), C.WHITE)}{paint('║', C.TEAL)}")
    print(f"  {paint('╚' + '═' * inner + '╝', C.TEAL)}")
    print()
    try:
        raw = input(paint("  Pick accounts (1,2,3 or all) > ", C.GOLD, C.B)).strip().lower()
    except EOFError:
        return []
    if raw == "all":
        return accounts
    try:
        idxs = [int(x.strip()) for x in raw.split(",") if x.strip()]
        if not idxs or any(i < 1 or i > len(accounts) for i in idxs):
            raise ValueError
        # keep order, no dupes
        out = []
        seen = set()
        for i in idxs:
            if i not in seen:
                out.append(accounts[i - 1])
                seen.add(i)
        return out
    except Exception:
        err("Invalid selection.")
        return []


async def _login_one(rec):
    region = (rec.get('region') or rec.get('server') or 'IND').upper()
    uid = str(rec.get('uid') or '').strip()
    password = str(rec.get('pass') or rec.get('password') or '').strip()
    token = rec.get('access_token')
    if uid and password:
        return await nggl.process_account_uid_pass(uid, password, region)
    if token:
        return await nggl.process_account_token(token, region)
    raise ValueError("account needs uid+pass")


async def join_guild_flow():
    accounts = load_accounts("accs.txt")
    section("JOIN A GUILD", "send your accounts to a guild")
    selected = _pick_accounts(accounts)
    if not selected:
        return

    try:
        guild = input(paint("  Enter Guild ID > ", C.GOLD, C.B)).strip()
    except EOFError:
        return
    if not guild.isdigit():
        err("Guild ID must be numbers only.")
        return

    info(f"Sending {len(selected)} account(s) to guild {guild}...")
    print()

    for rec in selected:
        uid = _safe(rec.get("uid") or "?")
        try:
            ad = await _login_one(rec)
            if not isinstance(ad, dict) or not ad.get("token"):
                err(f"{uid}  ->  login failed")
                continue
            res = await nggl.join_clan(ad["token"], guild)
            if res:
                ok(f"{uid}  ->  join request sent")
            else:
                warn(f"{uid}  ->  could not confirm join")
        except Exception as e:
            err(f"{uid}  ->  failed ({type(e).__name__})")
    print()
