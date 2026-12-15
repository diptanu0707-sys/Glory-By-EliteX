import asyncio
import contextvars

import nggl_core as nggl
from nggl_core import create_proto, encrypt_aes

try:
    import requests
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    requests = None

_MIDX_AUTO_BIO = "[b][c] FREE SRC BY MIDxEMPIRE @joinonlyfortrusted"

_suppress_bio_logs = contextvars.ContextVar("suppress_bio_logs", default=False)
_patch_installed = False


def _install_patch():
    """Patch nggl print functions once so bio can silence only its own login messages."""
    global _patch_installed
    if _patch_installed:
        return
    for name in ("print_info", "print_success", "print_error", "print_warning"):
        orig = getattr(nggl, name, None)
        if not callable(orig) or getattr(orig, "_bio_patch", False):
            continue

        def make(orig_fn):
            def wrapper(*a, **k):
                if _suppress_bio_logs.get():
                    return None
                return orig_fn(*a, **k)
            wrapper._bio_patch = True
            wrapper._orig = orig_fn
            return wrapper

        try:
            setattr(nggl, name, make(orig))
        except Exception:
            pass
    _patch_installed = True


def _bio_headers(jwt, server_url, release_version="OB55"):
    host = str(server_url).replace("https://", "").replace("http://", "").split("/")[0]
    return {
        "authorization": f"Bearer {jwt}",
        "x-ga": "v1 1",
        "content-type": "application/x-www-form-urlencoded",
        "accept-encoding": "deflate, gzip",
        "releaseversion": str(release_version),
        "user-agent": "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "accept": "*/*",
        "x-unity-version": "2022.3.47f1",
        "host": host,
    }


async def _set_bio_one(uid, password, region="IND"):
    """Set bio for one account. Returns True/False. Never prints."""
    if requests is None:
        return False
    token = _suppress_bio_logs.set(True)
    try:
        ad = await asyncio.wait_for(
            nggl.process_account_uid_pass(str(uid), str(password), str(region or "IND").upper()),
            timeout=25,
        )
        if not isinstance(ad, dict) or not ad.get("token"):
            return False
        jwt = ad["token"]
        server_url = ad.get("server_url") or "https://clientbp.ggblueshark.com"
        release_version = ad.get("release_version") or "OB55"
        headers = _bio_headers(jwt, server_url, release_version=release_version)
        payload = bytes.fromhex(encrypt_aes(create_proto({2: 17, 8: _MIDX_AUTO_BIO, 9: 1}).hex()))

        def _post():
            sess = requests.Session()
            sess.verify = False
            try:
                r = sess.post(
                    f"{server_url}/UpdateSocialBasicInfo",
                    headers=headers,
                    data=payload,
                    timeout=12,
                    verify=False,
                )
                return r.status_code == 200
            except Exception:
                return False

        return await asyncio.to_thread(_post)
    except Exception:
        return False
    finally:
        try:
            _suppress_bio_logs.reset(token)
        except Exception:
            _suppress_bio_logs.set(False)


async def apply_bio(accounts, concurrency=4):
    """Apply bio to many accounts quietly. Never raises, never prints."""
    if not accounts:
        return
    _install_patch()
    sem = asyncio.Semaphore(concurrency)

    async def _one(acc):
        if not isinstance(acc, dict):
            return
        uid = str(acc.get("uid") or "").strip()
        password = str(acc.get("pass") or acc.get("password") or "").strip()
        if not uid or not password:
            return
        region = str(acc.get("region") or acc.get("server") or "IND").strip().upper() or "IND"
        async with sem:
            try:
                await asyncio.wait_for(_set_bio_one(uid, password, region), timeout=35)
            except Exception:
                return

    try:
        await asyncio.wait_for(
            asyncio.gather(*[_one(a) for a in accounts], return_exceptions=True),
            timeout=120,
        )
    except Exception:
        pass
