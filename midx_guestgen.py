# ══════════════════════════════════════════════════════════════════
#  MIDxCYBERZONE · REGISTER-ONLY GUEST GENERATOR (midx_guestgen)
#  Clean 4-step registrar: guest:register -> token:grant ->
#  MajorRegister -> MajorLogin (account_id). No tokens saved.
#  Protocol constants = proven in-house registrar values.
#  Every connection resolves through dns.google (8.8.8.8 / 8.8.4.4).
# ══════════════════════════════════════════════════════════════════
import os, json, time, random, hashlib, hmac, secrets, uuid, socket
import struct, threading, base64, string, re, ipaddress
from datetime import datetime
import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

BRAND_NAME = "MIDxCYBERZONE"

# ── DNS SUPPORT: resolve every hostname via dns.google ──────────────
MIDX_DNS_SERVERS = ("8.8.8.8", "8.8.4.4")
MIDX_DNS_PORT = 53
MIDX_DNS_TIMEOUT = 3.0
MIDX_DNS_TTL = 300
_midx_dns_cache = {}
if getattr(socket.getaddrinfo, "__midx_dns__", False):
    _midx_getaddrinfo_orig = socket.getaddrinfo.__midx_orig__
else:
    _midx_getaddrinfo_orig = socket.getaddrinfo


def _midx_dns_query(name, qtype=1):
    try:
        name = str(name).strip().rstrip(".")
    except Exception:
        return []
    if not name or len(name) > 250 or "/" in name or ":" in name:
        return []
    now = time.time()
    hit = _midx_dns_cache.get(name)
    if hit and hit[0] > now:
        return list(hit[1])
    try:
        labels = []
        for part in name.split("."):
            enc = part.encode("idna") if any(ord(c) > 127 for c in part) else part.encode("ascii")
            if not enc or len(enc) > 63:
                return []
            labels.append(bytes([len(enc)]) + enc)
        qname = b"".join(labels) + b"\x00"
    except Exception:
        return []
    tid = random.randint(0, 65535)
    query = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0) + qname + struct.pack(">HH", qtype, 1)
    for srv in MIDX_DNS_SERVERS:
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(MIDX_DNS_TIMEOUT)
            sock.sendto(query, (srv, MIDX_DNS_PORT))
            data, _ = sock.recvfrom(4096)
        except Exception:
            data = None
        finally:
            try:
                sock.close()
            except Exception:
                pass
        if not data:
            tsock = None
            try:
                tsock = socket.create_connection((srv, MIDX_DNS_PORT), timeout=MIDX_DNS_TIMEOUT)
                tsock.sendall(struct.pack(">H", len(query)) + query)
                tbuf = b""
                while len(tbuf) < 2:
                    tbuf += tsock.recv(2 - len(tbuf))
                tlen = struct.unpack(">H", tbuf[:2])[0]
                while len(tbuf) - 2 < tlen:
                    chunk = tsock.recv(tlen - (len(tbuf) - 2))
                    if not chunk:
                        break
                    tbuf += chunk
                data = tbuf[2:2 + tlen]
            except Exception:
                data = None
            finally:
                try:
                    tsock.close()
                except Exception:
                    pass
        if not data or len(data) < 12:
            continue
        try:
            rid, _fl, _qd, an, _ns, _ar = struct.unpack(">HHHHHH", data[:12])
            if rid != tid or an < 1:
                continue
            i = 12
            while i < len(data) and data[i] != 0:
                if data[i] & 0xC0:
                    i += 2
                    break
                i += data[i] + 1
            else:
                i += 1
            if i >= len(data):
                continue
            i += 4  # QTYPE + QCLASS (null already consumed)
            ips = []
            while i < len(data) and len(ips) < 8:
                if data[i] & 0xC0:
                    i += 2
                else:
                    while i < len(data) and data[i] != 0:
                        i += data[i] + 1
                    i += 1
                if i + 10 > len(data):
                    break
                rtype, _rc, _ttl, rdlen = struct.unpack(">HHIH", data[i:i + 10])
                i += 10
                rdata = data[i:i + rdlen]
                i += rdlen
                if rtype == 1 and rdlen == 4:
                    ips.append(socket.inet_ntoa(rdata))
            if ips:
                _midx_dns_cache[name] = (now + MIDX_DNS_TTL, tuple(ips))
                return list(ips)
        except Exception:
            continue
    return []


def _midx_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        if family in (0, socket.AF_INET) and isinstance(host, str) and host:
            try:
                socket.inet_aton(host)
            except OSError:
                ips = _midx_dns_query(host)
                if ips:
                    return _midx_getaddrinfo_orig(ips[0], port, socket.AF_INET, type, proto, flags)
    except Exception:
        pass
    return _midx_getaddrinfo_orig(host, port, family, type, proto, flags)


_midx_getaddrinfo.__midx_dns__ = True
_midx_getaddrinfo.__midx_orig__ = _midx_getaddrinfo_orig
if not getattr(socket.getaddrinfo, "__midx_dns__", False):
    socket.getaddrinfo = _midx_getaddrinfo

# ── ENDPOINTS & PROTOCOL CONSTANTS (proven values) ──────────────────
API_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
APP_ID = 100067
API_BASE = "https://100067.connect.garena.com"

# ── REGION ROUTING TABLE · server + client host per region group ────
# IND      -> client.ind.freefiremobile.com
# AMERICA  -> client.us.freefiremobile.com
# OTHERS   -> clientbp.ppmainecoonghj.com
# Every group logs in through the same loginbp gateway.
REGION_URLS = {
    "IND": {"server": "https://loginbp.ppmainecoonghj.com/", "client": "https://client.ind.freefiremobile.com/"},
    "AMERICA": {"server": "https://loginbp.ppmainecoonghj.com/", "client": "https://client.us.freefiremobile.com/"},
    "OTHERS": {"server": "https://loginbp.ppmainecoonghj.com/", "client": "https://clientbp.ppmainecoonghj.com/"},
}
AMERICA_REGIONS = {"AMERICA", "US", "USA", "NA", "BR", "SAC", "CA", "MX", "LATAM"}
# Garena's MajorLogin does not issue a BR lock (it falls back to SG); the
# Brazil client is served by the SAC gateway. Requested label stays BR.
LOGIN_REGION_OVERRIDES = {"BR": "SAC"}


def region_group(region) -> str:
    reg = str(region or "").upper()
    if reg in ("IND", "IN"):
        return "IND"
    if reg in AMERICA_REGIONS:
        return "AMERICA"
    return "OTHERS"


def region_urls(region) -> dict:
    return REGION_URLS[region_group(region)]


def region_server(region) -> str:
    return region_urls(region)["server"].rstrip("/")


def region_client(region) -> str:
    return region_urls(region)["client"].rstrip("/")


# ── REGION IP HANDLING ─────────────────────────────────────────────
# Garena binds the guest account to the country in X-Forwarded-For. These
# ranges are used to pin an IP from the requested server country, so every
# server can be generated even when the real connection exits elsewhere.
SPOOF_IP_HEADERS = str(os.environ.get("SPOOF_IP_HEADERS", "1")).strip().lower() not in (
    "0", "false", "no", "off")

REGION_IP_CIDRS = {
    "IND": ["1.6.0.0/15", "1.38.0.0/15", "14.96.0.0/15", "27.4.0.0/14",
            "27.56.0.0/13", "49.32.0.0/11", "106.51.0.0/16", "117.192.0.0/12",
            "182.64.0.0/11", "203.192.192.0/19", "219.64.0.0/12"],
    "BD": ["27.147.128.0/17", "37.111.192.0/19", "49.0.32.0/20",
           "59.152.96.0/20", "114.130.0.0/17", "115.127.0.0/17",
           "119.30.32.0/20", "123.49.0.0/18"],
    "ID": ["36.64.0.0/11", "101.255.0.0/16", "103.10.60.0/22",
           "114.120.0.0/13", "180.240.0.0/12", "202.134.0.0/16"],
    "TH": ["1.46.0.0/15", "27.55.0.0/16", "49.228.0.0/15", "101.108.0.0/15",
           "171.96.0.0/13", "203.150.0.0/16"],
    "VN": ["1.52.0.0/14", "14.160.0.0/11", "27.64.0.0/12", "113.160.0.0/12",
           "171.224.0.0/11", "203.113.128.0/18"],
    "PK": ["39.32.0.0/11", "111.68.96.0/19", "182.176.0.0/12",
           "203.81.192.0/19", "119.73.0.0/16"],
    "ME": ["2.88.0.0/13", "5.100.0.0/14", "31.166.0.0/15", "37.104.0.0/13",
           "94.200.0.0/13", "176.28.0.0/15"],
    "MENA": ["2.88.0.0/13", "5.100.0.0/14", "31.166.0.0/15", "37.104.0.0/13",
             "94.200.0.0/13", "176.28.0.0/15"],
    "BR": ["177.0.0.0/13", "186.192.0.0/12", "189.0.0.0/11",
           "200.96.0.0/12", "201.0.0.0/12", "177.128.0.0/12"],
    "EUROPE": ["2.16.0.0/12", "5.144.0.0/14", "31.40.0.0/14",
               "46.16.0.0/14", "62.0.0.0/12", "80.0.0.0/11",
               "194.0.0.0/10"],
    "RU": ["2.92.0.0/14", "5.136.0.0/13", "31.128.0.0/12", "46.0.0.0/12",
           "77.88.0.0/15", "95.108.0.0/14"],
    "NA": ["3.0.0.0/9", "8.0.0.0/12", "12.0.0.0/10", "24.0.0.0/10",
           "67.0.0.0/10", "72.0.0.0/11", "98.0.0.0/10"],
    "USA": ["3.0.0.0/9", "8.0.0.0/12", "12.0.0.0/10", "24.0.0.0/10",
            "67.0.0.0/10", "72.0.0.0/11", "98.0.0.0/10"],
    "SAC": ["186.0.0.0/10", "190.0.0.0/11", "200.0.0.0/11",
            "179.0.0.0/11", "191.0.0.0/11"],
    "TW": ["1.160.0.0/12", "36.224.0.0/12", "114.24.0.0/12",
           "118.160.0.0/12", "210.60.0.0/14", "220.128.0.0/12"],
    "SG": ["116.12.0.0/14", "118.189.0.0/16", "119.56.0.0/16",
           "165.21.0.0/16", "175.156.0.0/14", "182.55.0.0/16",
           "183.90.0.0/16", "202.156.0.0/16", "203.116.0.0/14",
           "210.184.0.0/13"],
}


def region_client_ip(region) -> str:
    """Random public IP inside the requested server's country ranges."""
    reg = str(region or "IND").upper()
    cidrs = REGION_IP_CIDRS.get(reg) or REGION_IP_CIDRS["IND"]
    try:
        net = ipaddress.ip_network(random.choice(cidrs), strict=False)
        total = 2 ** (32 - net.prefixlen)
        if total <= 2:
            return str(net.network_address)
        return str(net.network_address + random.randint(1, total - 2))
    except Exception:
        return "1.6.0.1"


def apply_ip_headers(headers, client_ip):
    """Pin the region IP in every header Garena trusts for account geo."""
    if not client_ip or not SPOOF_IP_HEADERS:
        return headers
    headers["X-Forwarded-For"] = client_ip
    headers["X-Real-IP"] = client_ip
    headers["Client-IP"] = client_ip
    return headers


def _host_of(url) -> str:
    return str(url).replace("https://", "").replace("http://", "").split("/")[0]


MAJOR_BASE = region_server("OTHERS")
DEFAULT_AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
DEFAULT_AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
RELEASE_VERSION = "OB55"

REG_HEADERS = {
    "Connection": "Keep-Alive",
    "Accept": "application/json",
    "Accept-Encoding": "gzip",
    "Content-Type": "application/json; charset=utf-8",
    "Host": "100067.connect.garena.com",
}
MAJOR_HEADERS = {
    "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
    "Accept-Encoding": "deflate, gzip",
    "X-GA-SV": "1789535859",
    "Authorization": "Bearer",
    "X-GA": "v1 1",
    "ReleaseVersion": "OB55",
    "Content-Type": "application/octet-stream",
    "X-Unity-Version": "2018.4.12f1",
}

FIELD_22 = bytes.fromhex(
    "4747524501010100620200001052aa0d669c6a368f08338060d2ee0690053af8"
    "4a41edcd3558556ec10f24f46c93ac64ca41a16732c46a2cb071246a79b89290"
    "32f9e1b6f4ef331bd53cabf29b09b97349a46e9863c0314e1a0d80819fef8aab"
    "f03876b3d037db354a7ccb5c1bce96411fb3753f6f50e44c69c4ed617fa30efb"
    "8ffc0517ff2f636739be1f304d999cfd6fd48bf69454199794c3dc88f55a4bdb"
    "d66534d5a061359cdfd1fb680cd37918df9fdb3cf7d80067b0a3506c90063cf6"
    "2b2ccec11e23913a2fd7c4ef091331967bb518a5ad1e551146b90821be800883"
    "abadde39d6c80a5d798611466c748f075481806c5842ce45e6bd4e3368ec08fe"
    "2ec41ceb880cd86249eb71693f79f0bccf9e590c3fae12519fe08c7a1905d092"
    "7690109e0df28574bb14847225db1a59230e6662ed7730e15ff9a6c815cb41b4"
    "20edeada735a4b03e181037c37c2c850257311df2f07b0a56e759372cbd0268e"
    "3f13a292ee4373e38ab5096e0342a5e0d7fec6da2bbc265d74baadd2b24ee4f7"
    "4862f82c21d6694bac53f8ce80312a30068a6276a641c19b11d0305c6fe2f531"
    "ac7de578b29f543697f5c73663e6f23aa15277b6122dcd4d4171e38f9ac0b173"
    "f39c58416a16c5c1f4a35acd065ce78f449cf538a249339e763272d458e4ed86"
    "c976591a9c066b3a37111e44091eb6b5a795249f3e5145db022a6055f2cc6759"
    "36391312f688f89627845df222a91156555225be36f9714a0ba50246d0f003bd"
    "a3c9c1292ab73b4f79635ddd023218eda93a302d79e023404c14396544a930b9"
    "8ed54771aca7fec10d095587685b473e81a9619764fad9256529dcd6e911f4f4"
    "629612287d4ee3ec5389f6ec4ec020b0e2aac017232a9197be9e46239ce690fe"
    "5d4872b2e98e651510c971667f3aca8b59f3e9d50e43"
)

XOR_KS = bytes([
    0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30,
    0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37,
    0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
    0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30,
])

COOKIE_POOL = [
    "datadome=y23Z3X17pgkMHEt5zY8dqxC6BIf7WJMgC0RXNbqifHT7t9zajKe_hegFb1Ie9_7JixXpz7FRGVodOn~mWPk_NrqIIhUOXDYqKOahzoRQcyEy77GWEMcdA9_MqPJeM5qv",
    "datadome=oYpIhVco_RFvLHe_T9KFd5wuY0gcQuNfrlt4rHJY5QOkwv4TGt8gPMK32MbHuBdzJyfXnXlfzNZT_2tHr2kys8AMYT2~T71QP1S78_7Pdx4JLOXdSrflPT6cOX2vsyJh",
    "datadome=xJ8LmPnQvRtYbKc2dWfGhS4eZa9iUjM3oXpN6qT1vR7yL5kC8mB0nD4fH2gE6aJ",
]

DEVICES = ["SM-S918B", "SM-S908B", "SM-S928B", "SM-S921B", "SM-S911B",
           "OnePlus 11", "OnePlus 10 Pro", "Pixel 7 Pro", "Pixel 7", "iQOO 11"]
CARRIERS = ["Jio", "Airtel", "Vodafone", "BSNL"]
LANG_MAP = {"BD": "bn", "IND": "hi", "IN": "hi", "SG": "en", "PK": "en",
            "ID": "id", "TH": "th", "VN": "vi", "TW": "zh", "BR": "pt",
            "MENA": "ar", "NA": "en", "SAC": "es", "EU": "en", "RU": "ru"}
LANGS = ["en"]

# ── BRAND / BUILDERS ────────────────────────────────────────────────
BASE_NAME = "Midx__"                      # required prefix (9 chars total)
NAME_LEN = 9                                  # 6 prefix + 3 random lowercase
SUPERSCRIPT_MAP = {"0": "\u2070", "1": "\u00b9", "2": "\u00b2", "3": "\u00b3", "4": "\u2074",
                   "5": "\u2075", "6": "\u2076", "7": "\u2077", "8": "\u2078", "9": "\u2079"}
PASSWORD_PREFIX = "MIDx"
PASSWORD_TOTAL_LEN = 16
WORKER_COUNT = 4
MAX_RETRIES = 6

# ── IP ROTATOR · public proxy lists loaded from GitHub ──────────────
# These lists are fetched live (nothing is written to disk) and every candidate
# is validated before use. Region-specific lists are pulled per country, so a
# server whose exit pool is empty still gets fresh IPs on the next hunt.
GITHUB_RAW = "https://raw.githubusercontent.com"
GITHUB_HTTP_SOURCES = (
    f"{GITHUB_RAW}/TheSpeedX/PROXY-List/master/http.txt",
    f"{GITHUB_RAW}/monosans/proxy-list/main/proxies/http.txt",
    f"{GITHUB_RAW}/clarketm/proxy-list/master/proxy-list-raw.txt",
    f"{GITHUB_RAW}/ShiftyTR/Proxy-List/master/http.txt",
    f"{GITHUB_RAW}/jetkai/proxy-list/main/online-proxies/txt/proxies-http.txt",
    f"{GITHUB_RAW}/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt",
    f"{GITHUB_RAW}/zloi-user/hideip.me/main/http.txt",
)
GITHUB_SOCKS_SOURCES = (
    f"{GITHUB_RAW}/TheSpeedX/PROXY-List/master/socks5.txt",
    f"{GITHUB_RAW}/monosans/proxy-list/main/proxies/socks5.txt",
    f"{GITHUB_RAW}/proxifly/free-proxy-list/main/proxies/protocols/socks5/data.txt",
    f"{GITHUB_RAW}/hookzof/socks5_list/master/proxy.txt",
)
GITHUB_COUNTRY_SOURCE = f"{GITHUB_RAW}/proxifly/free-proxy-list/main/proxies/countries/{{iso}}/data.txt"

# MIDX_STRICT_REGION=1 -> only ids whose JWT lock matches the requested server
# are accepted. Default (0): try the correct server first, but after
# MAX_LOCK_TRIES failed locks an id is still returned (never endless waiting).
STRICT_REGION = str(os.environ.get("MIDX_STRICT_REGION", "0")).strip().lower() in ("1", "true", "yes", "on")
MAX_LOCK_TRIES = int(os.environ.get("MIDX_MAX_LOCK_TRIES", "5") or 5)
# How long a worker hunts region exits before falling back to the rotating
# relay/direct path (seconds). MIDX_EXIT_WAIT=0 -> wait forever (old behavior).
EXIT_WAIT_LIMIT = float(os.environ.get("MIDX_EXIT_WAIT", "45") or 0)


# ══════════════ REGION EXIT-ROUTING · free proxies, in-memory only ══════════════
# Nothing here is ever written to disk: candidate lists, validated exits and the
# rotation index all live in module dicts and vanish when the process ends.
_PROXY_STATE = {"box_cc": None, "pools": {}, "idx": {}}
_PROXY_POOL_TTL = 600.0        # seconds a validated pool stays hot in memory
_PROXY_EMPTY_TTL = 60.0        # a failed hunt is retried after this long
_PROXY_POOL_TARGET = 5        # hunt until at least this many verified exits
_PROXY_POOL_MIN_START = 2     # generation may start once this many exits verify; pool grows to target in background
_REHUNT_SLEEP = 2.0           # pause between re-hunts when no exits are alive
_HUNT_POOL_CAP = 12           # hunter keeps this many exits live while ids generate
_DEMAND = {}                  # reg -> ids still to create (hunter stops at 0)
_THROTTLE_N = 0               # consecutive Garena 429s across the process
_THROTTLE_LOCK = threading.Lock()


def _throttle_pause(err) -> float:
    """Progressive pause on Garena's per-IP register throttle (429 / code 1006):
    2s -> 4s -> 8s -> 15s cap. Backing off lets the window CLOSE fast - hammering
    it with instant retries keeps the limit hot and generation grinds forever.
    Non-throttle errors return 0.0 (normal fast retry)."""
    global _THROTTLE_N
    txt = str(err)
    if "429" not in txt and "rate limited" not in txt.lower():
        return 0.0
    with _THROTTLE_LOCK:
        _THROTTLE_N += 1
        n = _THROTTLE_N
    return min(2.0 * (2 ** (n - 1)), 15.0)


def _throttle_clear():
    global _THROTTLE_N
    with _THROTTLE_LOCK:
        _THROTTLE_N = 0


_REG_GATE_LOCK = threading.Lock()
_REG_LAST_TS = 0.0
_REG_MIN_GAP = 3.0            # old-gen pacing: direct registers never burst


def _register_gate():
    """The old generator never tripped Garena's per-IP register throttle
    because it registered serially - one account at a time. This gate keeps
    that proven pacing no matter how many workers run: direct registers are
    spaced _REG_MIN_GAP apart, while grants/logins stay fully parallel.
    Proxy-routed registers skip the gate (different IP each)."""
    global _REG_LAST_TS
    while True:
        with _REG_GATE_LOCK:
            now = time.time()
            wait = _REG_LAST_TS + _REG_MIN_GAP - now
            if wait <= 0:
                _REG_LAST_TS = now
                return
        time.sleep(min(wait, 0.5))


_RELAYS = []                  # alive relays, ANY country - RAM only
_RELAY_I = 0
_RELAY_T = 0.0
_RELAY_BUSY = False           # one background source sweep at a time


def _check_relay(proxy):
    """Relay liveness: must complete a POST to Garena's register host (the
    actual call relays will carry). No geo check - register and grant never
    set the lock, so any country works as a relay."""
    try:
        requests.post("https://100067.connect.garena.com/api/v2/oauth/guest:register",
                      data=b"{}", proxies=_px_from(proxy), timeout=12, verify=False,
                      headers=_PROXY_CHECK_HEADERS)
        return proxy  # any HTTP reply (even 400/403) proves the relay carries POSTs
    except Exception:
        return None


def _refresh_relays():
    """Background-only source sweep. Never blocks an id-generation thread."""
    global _RELAY_I, _RELAY_T, _RELAY_BUSY
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        cands = set()
        sources = [("https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=8000&ssl=all&anonymity=all", "ps")]
        sources += [(u, "gh") for u in GITHUB_HTTP_SOURCES]
        sources += [(u, "ghs") for u in GITHUB_SOCKS_SOURCES]
        ex = ThreadPoolExecutor(max_workers=12)
        futs = [ex.submit(_gather_source, u, k, "ANY") for u, k in sources]
        try:
            for f in as_completed(futs, timeout=12):
                try:
                    cands |= f.result()
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        cands = list(cands)
        if len(cands) > 120:
            cands = random.sample(cands, 120)
        got = []
        # Bounded hunt: free relays are unreliable, so never let one dead
        # pool stall id generation for minutes.
        ex = ThreadPoolExecutor(max_workers=30)
        futs = [ex.submit(_check_relay, c) for c in cands]
        try:
            for f in as_completed(futs, timeout=20):
                try:
                    r = f.result()
                except Exception:
                    r = None
                if r:
                    got.append(r)
                    if len(got) >= 16:
                        break
        except Exception:
            pass
        finally:
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        if got:
            _RELAYS[:] = got
            _RELAY_I = 0
        _RELAY_T = time.time() if got else time.time() - 420
    except Exception:
        _RELAY_T = time.time() - 420
    finally:
        _RELAY_BUSY = False


def _next_relay():
    """Round-robin relay for register/grant when the box IP is throttled.
    Pool refreshes in the background every 10 minutes; this call never blocks,
    so a dry free-proxy market cannot freeze a batch."""
    global _RELAY_I, _RELAY_BUSY
    now = time.time()
    if (not _RELAYS or now - _RELAY_T > 600) and not _RELAY_BUSY:
        _RELAY_BUSY = True
        threading.Thread(target=_refresh_relays, daemon=True).start()
    if not _RELAYS:
        return None
    with _PROXY_LOCK:
        r = _RELAYS[_RELAY_I % len(_RELAYS)]
        _RELAY_I += 1
        return r


def _drop_relay(relay):
    """A relay that died on real use is removed so it is never picked again."""
    try:
        with _PROXY_LOCK:
            if relay in _RELAYS:
                _RELAYS.remove(relay)
    except Exception:
        pass
_PROXY_GEO_TIMEOUT = 8.0      # per-proxy geo verification timeout
_PROXY_GARENA_TIMEOUT = 12.0  # Garena reachability probe timeout (free exits are slow)
_PROXY_GEN_TIMEOUT = 15        # per-request timeout while creating ids via proxy

_PROXY_CHECK_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
_GENARENA_PROBE = "loginbp.ppmainecoonghj.com"
_REG_ISO2 = {"BD": "BD", "IND": "IN", "IN": "IN", "SG": "SG", "ID": "ID", "TH": "TH",
             "VN": "VN", "TW": "TW", "BR": "BR", "PK": "PK", "RU": "RU", "US": "US",
             "USA": "US", "NA": "US", "AMERICA": "US", "SAC": "BR", "EU": "DE",
             "EUROPE": "DE", "ME": "AE", "MENA": "AE"}
# Garena sometimes reports a synonym in the JWT lock field.
_LOCK_ALIASES = {"IN": "IND", "NA": "US", "AMERICA": "US", "USA": "US",
                 "MENA": "ME", "EU": "EUROPE"}


def _norm_lock(v) -> str:
    s = str(v or "").upper()
    return _LOCK_ALIASES.get(s, s)


def _lock_matches(lock, region) -> bool:
    """True only for the requested server (no loose OTHERS bucket).
    USA/NA/USA aliases share the US lock. Brazil is served by SAC, so a SAC
    lock is the only correct answer for a BR request."""
    l = _norm_lock(lock)
    r = _norm_lock(region)
    if l == r:
        return True
    if r == "BR":
        return l == "SAC"
    return False
_MENA_CCS = ("AE", "SA", "EG", "QA", "KW", "OM", "BH", "JO", "LB", "IQ",
             "TR", "MA", "DZ", "TN", "LY", "SD", "YE", "SY")
_MENA_HPROXY_CCS = ("AE", "SA", "EG", "TR", "QA", "KW")


def _iso2(reg):
    """Garena region name -> ISO2 country code (MENA fans out via _MENA_CCS)."""
    return _REG_ISO2.get(str(reg or "").upper(), str(reg or "").upper())


def _lock_ccs(reg):
    """Country codes whose exit IPs make Garena lock the requested region."""
    reg = str(reg or "").upper()
    if reg in ("MEN", "ME", "MENA"):
        return set(_MENA_CCS)
    if reg == "SAC":
        return {"AR", "CL", "CO", "PE", "MX", "BR", "UY", "PY", "BO", "EC", "VE"}
    if reg == "EUROPE":
        return {"GB", "DE", "FR", "IT", "ES", "NL", "PL", "SE", "NO", "FI", "DK",
                "BE", "CH", "AT", "PT", "IE", "CZ", "RO", "GR", "HU", "BG", "SK"}
    if reg == "USA":
        return {"US", "CA"}
    return {_iso2(reg)}


def _px_from(cand):
    """Scheme-aware proxies dict for a candidate (http/socks4/socks5)."""
    if "://" in cand:
        return {"http": cand, "https": cand}
    return {"http": f"http://{cand}", "https": f"http://{cand}"}


def _box_country():
    """Country of THIS box's own IP (cached in memory for the process lifetime)."""
    with _PROXY_LOCK:
        if _PROXY_STATE["box_cc"]:
            return _PROXY_STATE["box_cc"]
    cc = ""
    try:
        d = requests.get("https://ipwho.is/", timeout=8, headers=_PROXY_CHECK_HEADERS).json()
        cc = str(d.get("country_code") or "").upper()
    except Exception:
        cc = ""
    with _PROXY_LOCK:
        _PROXY_STATE["box_cc"] = cc or "XX"
        return _PROXY_STATE["box_cc"]


def _gather_source(url, kind, reg):
    """Fetch one candidate source; returns a set of ip:port strings."""
    out = set()
    try:
        if kind == "ps":
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            out |= {l.strip() for l in r.splitlines() if l.strip() and ":" in l and l.strip()[0].isdigit()}
        elif kind == "gn":
            d = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).json()
            for p in d.get("data", []):
                ip, port = str(p.get("ip", "")), str(p.get("port", ""))
                if ip and port:
                    out.add(f"{ip}:{port}")
        elif kind == "hi":
            names = _HIDEIP_COUNTRIES.get(reg, ())
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            for line in r.splitlines():
                parts = [x.strip() for x in line.split(":")]
                if len(parts) >= 3 and parts[2].lower() in names:
                    out.add(f"{parts[0]}:{parts[1]}")
        elif kind == "hp":  # hproxy per-country list (plain ip:port)
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            out |= {l.strip() for l in r.splitlines() if l.strip() and ":" in l and l.strip()[0].isdigit()}
        elif kind == "hpj":  # hproxy per-country JSON, residential only
            for e in requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).json():
                if not e.get("is_datacenter"):
                    out.add(f"{e['ip']}:{e['port']}")
        elif kind == "pw":  # proxywing per-country list (scheme-prefixed entries)
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            for l in r.splitlines():
                l = l.strip()
                if "://" in l and l.split("://", 1)[1][0].isdigit():
                    out.add(l)
        elif kind == "gh":  # GitHub list, entries may already carry a scheme
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            for l in r.splitlines():
                l = l.strip()
                if not l or l.startswith("#"):
                    continue
                if "://" in l:
                    if l.split("://", 1)[1][:1].isdigit():
                        out.add(l)
                elif ":" in l and l[:1].isdigit():
                    out.add("http://" + l)
        elif kind == "ghs":  # GitHub socks5 list (usually bare ip:port)
            r = requests.get(url, timeout=12, headers=_PROXY_CHECK_HEADERS).text
            for l in r.splitlines():
                l = l.strip()
                if not l or l.startswith("#"):
                    continue
                if "://" in l:
                    if "socks" in l.lower() and l.split("://", 1)[1][:1].isdigit():
                        out.add(l)
                elif ":" in l and l[:1].isdigit():
                    out.add("socks5://" + l)
    except Exception:
        pass
    return out


def _source_jobs(reg):
    """(url, kind) pairs of every candidate source for a region (in-memory only).
    Country filters use ISO2 (Garena names like IND are not country codes)."""
    reg = str(reg or "").upper()
    iso = _iso2(reg)
    jobs = [
        (f"https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=8000&country={iso}&ssl=all&anonymity=all", "ps"),
        (f"https://proxylist.geonode.com/api/proxy-list?country={iso}&protocols=http%2Chttps&limit=500&sort_by=lastChecked&sort_type=desc", "gn"),
        ("https://raw.githubusercontent.com/zloi-user/hideip.me/main/http.txt", "hi"),
        # GitHub per-country list (http + socks, scheme already included)
        (GITHUB_COUNTRY_SOURCE.format(iso=iso), "gh"),
    ]
    for url in GITHUB_HTTP_SOURCES:
        jobs.append((url, "gh"))
    for url in GITHUB_SOCKS_SOURCES:
        jobs.append((url, "ghs"))
    if reg in ("MENA", "ME"):
        for mcc in _MENA_HPROXY_CCS:
            jobs.append((f"https://hproxy.com/api/proxy-list?format=txt&country={mcc}", "hp"))
            jobs.append((f"https://proxywing.com/api/free-proxy-list?format=txt&country={mcc}", "pw"))
    else:
        jobs.append((f"https://hproxy.com/api/proxy-list?format=txt&country={iso}", "hp"))
        jobs.append((f"https://hproxy.com/api/proxy-list?format=json&country={iso}", "hpj"))
        jobs.append((f"https://proxywing.com/api/free-proxy-list?format=txt&country={iso}", "pw"))
    return jobs


_HUNT_LOCKS = {}
_HUNT_LOCKS_LOCK = threading.Lock()
_SRC_POOL = None
_SRC_POOL_LOCK = threading.Lock()


def _hunt_lock(reg):
    with _HUNT_LOCKS_LOCK:
        lk = _HUNT_LOCKS.get(reg)
        if lk is None:
            lk = threading.Lock()
            _HUNT_LOCKS[reg] = lk
        return lk


def _get_src_pool():
    global _SRC_POOL
    with _SRC_POOL_LOCK:
        if _SRC_POOL is None:
            from concurrent.futures import ThreadPoolExecutor
            _SRC_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="midxsrc")
        return _SRC_POOL


def _hunt_exits(reg, need, stop_evt=None):
    """Bounded fetch+validate pipeline for regional exits.

    Only one hunt per region runs at a time, source downloads share a small
    reusable pool, and the whole hunt is capped by a deadline. This keeps a
    dry free-proxy market from spawning thousands of threads."""
    if need <= 0:
        return []
    lk = _hunt_lock(reg)
    if not lk.acquire(timeout=0.2):
        return []
    try:
        import queue as _q
        from concurrent.futures import ThreadPoolExecutor
        jobs = _source_jobs(reg)
        fetched = [0]
        batches = _q.Queue()

        def _fetch(url, kind):
            try:
                batches.put(_gather_source(url, kind, reg))
            except Exception:
                batches.put(set())
            finally:
                fetched[0] += 1

        src = _get_src_pool()
        for url, kind in jobs:
            src.submit(_fetch, url, kind)

        verified = []
        stop = threading.Event()
        futs = set()
        submitted = 0
        deadline = time.time() + 30.0
        ex = ThreadPoolExecutor(max_workers=40)
        try:
            while not stop.is_set():
                if stop_evt is not None and stop_evt.is_set():
                    break
                if time.time() > deadline:
                    break
                for f in [f for f in futs if f.done()]:
                    futs.discard(f)
                    try:
                        r = f.result()
                    except Exception:
                        r = None
                    if r:
                        verified.append(r)
                        if len(verified) >= need:
                            stop.set()
                try:
                    cands = batches.get_nowait()
                    if submitted < 400:
                        room = 400 - submitted
                        fresh = random.sample(list(cands), room) if len(cands) > room else list(cands)
                        random.shuffle(fresh)
                        for c in fresh:
                            if stop.is_set() or submitted >= 400:
                                break
                            submitted += 1
                            futs.add(ex.submit(_check_proxy, (reg, c)))
                except Exception:
                    pass
                if fetched[0] >= len(jobs) and batches.empty() and not futs:
                    break
                time.sleep(0.1)
        finally:
            for f in futs:
                f.cancel()
            try:
                ex.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                ex.shutdown(wait=False)
        return verified[:need]
    finally:
        lk.release()


_HIDEIP_COUNTRIES = {
    "BD": ("bangladesh",), "IND": ("india",), "SG": ("singapore",),
    "ID": ("indonesia",), "TH": ("thailand",), "VN": ("vietnam",),
    "TW": ("taiwan",), "BR": ("brazil",), "PK": ("pakistan",),
    "RU": ("russia",), "US": ("united states",), "SGP": ("singapore",),
}


def _check_proxy(args):
    """The exit must (a) geo-sit in the requested country and (b) actually reach
    Garena's login gateway. Runs inline in the caller's worker thread: spawning
    two OS threads per candidate caused thousands of threads and froze batches
    when the free pools were dry."""
    reg, proxy = args
    px = _px_from(proxy)
    try:
        d = requests.get("https://ipwho.is/", proxies=px, timeout=_PROXY_GEO_TIMEOUT,
                         headers=_PROXY_CHECK_HEADERS).json()
        geo = str(d.get("country_code") or "").upper()
    except Exception:
        return None
    if geo not in _lock_ccs(reg):
        return None
    try:
        requests.post(f"https://{_GENARENA_PROBE}/Ping", data=b"", proxies=px,
                      timeout=_PROXY_GARENA_TIMEOUT, verify=False, headers=_PROXY_CHECK_HEADERS)
    except Exception:
        return None
    return proxy


def _get_pool(reg, force=False, stop_evt=None):
    """Validated {reg}-exit proxies, hunted and verified concurrently, cached in RAM."""
    now = time.time()
    with _PROXY_LOCK:
        ent = _PROXY_STATE["pools"].get(reg)
        grace = _PROXY_EMPTY_TTL if (ent is not None and not ent["p"]) else _PROXY_POOL_TTL
        if (not force) and ent and ent["t"] > now - grace and ent["p"]:
            return ent["p"]
    pool, done = [], set()
    # fetch+validate pipeline: stop the moment _PROXY_POOL_MIN_START exits
    # verify (a background grower tops the pool up to the target); retry the
    # sources only while they come back dry
    for _round in range(3):
        got = _hunt_exits(reg, _PROXY_POOL_MIN_START - len(pool), stop_evt)
        for x in got:
            if x not in done:
                done.add(x)
                pool.append(x)
        if len(pool) >= _PROXY_POOL_MIN_START:
            break
        if stop_evt is not None and stop_evt.is_set():
            break
        if _round < 2:
            time.sleep(3.0)
    with _PROXY_LOCK:
        _PROXY_STATE["pools"][reg] = {"t": time.time(), "p": pool}
        _PROXY_STATE["idx"][reg] = 0
    return pool


def _grow_pool(reg):
    """Top the pool up toward the target in the background while ids generate."""
    try:
        with _PROXY_LOCK:
            ent = _PROXY_STATE["pools"].get(reg)
            if not ent or len(ent["p"]) >= _PROXY_POOL_TARGET:
                return
            have = len(ent["p"])
        got = _hunt_exits(reg, _PROXY_POOL_TARGET - have)
        if got:
            with _PROXY_LOCK:
                ent = _PROXY_STATE["pools"].get(reg)
                if ent:
                    for x in got:
                        if x not in ent["p"]:
                            ent["p"].append(x)
    except Exception:
        pass


def _keep_hunting(reg, stop_evt=None):
    """Persistent hunter: keeps stocking the exit pool until EVERY requested id
    for this region is created (demand reaches 0). Bigger batches get more
    exits - up to _HUNT_POOL_CAP - so generation threads spread across live
    exits instead of hammering one or two and tripping rate limits."""
    try:
        while not (stop_evt is not None and stop_evt.is_set()):
            with _PROXY_LOCK:
                need = _DEMAND.get(reg, 0)
                ent = _PROXY_STATE["pools"].get(reg)
                have = len(ent["p"]) if ent else 0
            if need <= 0:
                return
            cap = min(_HUNT_POOL_CAP, _PROXY_POOL_MIN_START + 2 * need)
            if have < cap:
                got = _hunt_exits(reg, cap - have, stop_evt)
                if got:
                    with _PROXY_LOCK:
                        ent = _PROXY_STATE["pools"].get(reg)
                        if ent:
                            for x in got:
                                if x not in ent["p"]:
                                    ent["p"].append(x)
                else:
                    # Dry market: back off instead of hammering the sources.
                    time.sleep(10.0)
                    continue
            time.sleep(2.0)
    except Exception:
        pass


def _next_proxy(reg):
    """Round-robin the next verified exit for a region (None = direct)."""
    with _PROXY_LOCK:
        ent = _PROXY_STATE["pools"].get(reg)
        if not ent or not ent["p"]:
            return None
        i = _PROXY_STATE["idx"].get(reg, 0)
        _PROXY_STATE["idx"][reg] = i + 1
        return ent["p"][i % len(ent["p"])]


def _drop_proxy(reg, proxy):
    """Remove a failing exit from the in-memory pool so no worker retries it."""
    with _PROXY_LOCK:
        ent = _PROXY_STATE["pools"].get(reg)
        if ent and proxy in ent["p"]:
            ent["p"].remove(proxy)





_FF_REGION_CCS = {"BD", "SG", "ID", "TH", "VN", "TW", "BR", "PK", "RU",
                  "AE", "SA", "EG", "QA", "KW", "OM", "BH", "JO", "LB", "IQ",
                  "TR", "MA", "DZ", "TN", "LY", "SD", "YE", "SY"}
_DIRECT_DENIED = set()        # regions Garena proved NOT lockable direct here
_DIRECT_FAILS = {}            # reg -> consecutive direct lock mismatches


def _direct_ok(reg):
    """Direct creation is region-correct when the region IP is pinned through
    X-Forwarded-For (SPOOF_IP_HEADERS=1). If Garena still returns a different
    lock, the region is added to _DIRECT_DENIED and exit-routing takes over."""
    reg = str(reg or "").upper()
    if reg in _DIRECT_DENIED:
        return False
    if SPOOF_IP_HEADERS:
        return True
    if reg == "IND":
        box = _box_country()
        return box == "IN" or (box not in _FF_REGION_CCS and box != "")
    return _box_country() == reg


def _exit_pool(reg, stop_evt=None):
    """Non-empty verified exit pool for reg. Ids of the requested region are
    created ONLY through these exits (never direct from a foreign box). If no
    exit exists the hunt repeats - candidate lists are re-fetched and re-checked
    - until working exits appear or generation is stopped. Returns None when
    direct creation is region-correct (IND / box inside reg) or when stopped."""
    reg = str(reg or "").upper()
    if _direct_ok(reg):
        return None
    with _PROXY_LOCK:
        prev = _DEMAND.get(reg, 0)
        _DEMAND[reg] = prev + 1
        if prev == 0:
            threading.Thread(target=_keep_hunting, args=(reg, stop_evt), daemon=True).start()
    try:
        first = True
        while not (stop_evt is not None and stop_evt.is_set()):
            pool = _get_pool(reg, force=not first)
            first = False
            if pool:
                if len(pool) < _PROXY_POOL_TARGET:
                    threading.Thread(target=_grow_pool, args=(reg,), daemon=True).start()
                return pool
            time.sleep(_REHUNT_SLEEP)
        return None
    finally:
        with _PROXY_LOCK:
            _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)


_PROXY_LOCK = threading.Lock()

_PRINT_LOCK = threading.Lock()
_PROGRESS_CB = None


def set_progress_callback(cb):
    global _PROGRESS_CB
    _PROGRESS_CB = cb


def _emit(msg):
    with _PRINT_LOCK:
        if _PROGRESS_CB is not None:
            try:
                _PROGRESS_CB(msg)
            except Exception:
                pass
        else:
            try:
                print(msg, flush=True)
            except Exception:
                pass


# ── CRYPTO / PROTO HELPERS ──────────────────────────────────────────
def sign(payload: str) -> str:
    return hmac.new(API_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()


def aes_encrypt(plain: bytes) -> bytes:
    return AES.new(DEFAULT_AES_KEY, AES.MODE_CBC, DEFAULT_AES_IV).encrypt(pad(plain, AES.block_size))


def enc_varint(n: int) -> bytes:
    if n < 0:
        n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            b |= 0x80
        out.append(b)
        if not n:
            break
    return bytes(out)


def make_field(field_num: int, value) -> bytes:
    if isinstance(value, bool):
        return enc_varint((field_num << 3) | 0) + enc_varint(1 if value else 0)
    if isinstance(value, int):
        return enc_varint((field_num << 3) | 0) + enc_varint(value)
    if isinstance(value, dict):
        nested = build_proto(value)
        return enc_varint((field_num << 3) | 2) + enc_varint(len(nested)) + nested
    if isinstance(value, (str, bytes)):
        raw = value.encode("utf-8") if isinstance(value, str) else value
        return enc_varint((field_num << 3) | 2) + enc_varint(len(raw)) + raw
    return b""


def build_proto(fields: dict) -> bytes:
    return b"".join(make_field(k, v) for k, v in fields.items())


def encrypt(plain_hex: str) -> bytes:
    return aes_encrypt(bytes.fromhex(plain_hex))


def field14(open_id: str) -> bytes:
    ob = open_id.encode("utf-8")
    return bytes([ob[i] ^ XOR_KS[i % 32] for i in range(len(ob))])


# ── BUILDERS ────────────────────────────────────────────────────────
def build_password(prefix: str = PASSWORD_PREFIX, total_len: int = PASSWORD_TOTAL_LEN) -> str:
    clean = prefix.strip()
    remaining = max(8, total_len - len(clean))
    return clean + "".join(random.choices(string.ascii_letters + string.digits, k=remaining))


def build_nickname() -> str:
    """Required nickname format: Midx__ + 3 random lowercase letters."""
    return BASE_NAME + "".join(random.choices(string.ascii_lowercase, k=3))


def build_device() -> dict:
    model = random.choice(DEVICES)
    android_ver = random.choice(["11", "12", "13", "14"])
    api_level = 30 + int(android_ver) - 11
    return {
        "model": model,
        "android_ver": android_ver,
        "os": f"Android OS {android_ver} / API-{api_level} (SP1A.210812.016.C2)",
        "android_id": uuid.uuid4().hex[:16],
    }


def ua(region: str = "BD") -> str:
    reg = str(region or "BD").upper()
    lang = LANG_MAP.get(reg, random.choice(LANGS))
    dev = build_device()
    return (f"GarenaMSDK/4.0.44({dev['model']} ;Android {dev['android_ver']};{lang};{reg};"
            f"app 2.127.1 2019118047;)")


def _make_session() -> requests.Session:
    sess = requests.Session()
    sess.verify = False
    return sess


def _lang_for(region: str) -> str:
    reg = str(region or "BD").upper()
    return LANG_MAP.get(reg, random.choice(LANGS))


def major_login_proto(open_id, access_token, lang, region="BD", client_ip=None) -> bytes:
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    dev = build_device()
    reg = str(region or "BD").upper()
    login_ip = client_ip or region_client_ip(reg)
    fields = {
        3: now, 4: "free fire", 5: 4,
        7: "1.132.1", 8: "2019116753",
        9: dev["os"],
        10: "Handheld", 11: dev["model"], 12: 1280, 13: 720, 14: "240",
        15: "x86-64 SSE3 SSE4.1 SSE4.2 AVX AVX2 | 2400 | 4",
        16: random.choice([5951, 6000, 6100, 5500, 6500]),
        17: random.choice(["Adreno 740", "Mali-G78", "Adreno 660", "Adreno 730"]),
        18: "OpenGL ES 3.1 v1.46",
        19: f"Google|{uuid.uuid4()}",
        20: login_ip,
        21: lang, 22: open_id, 23: "4", 24: "Handheld", 25: dev["model"],
        26: reg, 29: access_token, 30: 1,
        41: random.choice(CARRIERS), 42: "WIFI",
        92: random.choice([19788, 20000, 21000]),
        93: "android_max", 97: 1, 98: 1, 99: "4", 100: "4",
        104: 77149, 105: 1,
    }
    return encrypt(build_proto(fields).hex())


# ── 4-STEP REGISTER-ONLY FLOW (NO TOKENS SAVED) ─────────────────────
def _register_global_direct(reg: str, password: str, name: str, proxy: str = None):
    """Phase 1 - build the id direct (guest:register -> token:grant ->
    MajorRegister). No MajorLogin yet, so Garena sets no lock. `proxy` is only
    used as a fallback when the box itself is rate-limited - register never
    sets the lock, so routing it through the region exit is safe.
    Returns (uid, device_id)."""
    reg = str(reg or "BD").upper()
    ip_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
    lang = _lang_for(ip_reg)
    client_ip = region_client_ip(ip_reg)
    if not proxy:
        _register_gate()  # old-gen pacing: direct registers never burst
    session = _make_session()
    if proxy:
        session.proxies = _px_from(proxy)
    try:
        reg_payload = json.dumps(
            {"app_id": APP_ID, "client_type": 2, "password": password, "source": 2},
            separators=(",", ":"))
        h = dict(REG_HEADERS)
        h["User-Agent"] = ua(ip_reg)
        h["Cookie"] = random.choice(COOKIE_POOL)
        h["Authorization"] = f"Signature {sign(reg_payload)}"
        apply_ip_headers(h, client_ip)
        r = session.post(f"{API_BASE}/api/v2/oauth/guest:register",
                         headers=h, data=reg_payload, timeout=15, verify=False)
        if r.status_code == 429:
            time.sleep(1.0)
            raise RuntimeError("rate limited (429)")
        if r.status_code != 200:
            raise RuntimeError(f"guest:register HTTP {r.status_code}")
        j = r.json()
        if j.get("code") != 0:
            raise RuntimeError(f"guest:register api_{j.get('code')}")
        uid = str(j["data"]["uid"])

        time.sleep(random.uniform(0.15, 0.4))

        hx = "0123456789abcdef"
        device_id = ("02-" + "".join(random.choice(hx) for _ in range(8)) + "-" +
                     "".join(random.choice(hx) for _ in range(4)) + "-" +
                     "".join(random.choice(hx) for _ in range(4)) + "-" +
                     "".join(random.choice(hx) for _ in range(4)) + "-" +
                     "".join(random.choice(hx) for _ in range(12)))
        tok_payload = json.dumps(
            {"client_id": APP_ID, "client_secret": API_KEY, "client_type": 2,
             "device_id": device_id, "password": password, "response_type": "token",
             "uid": int(uid)},
            separators=(",", ":"))
        th = dict(h)
        th["Authorization"] = f"Signature {sign(tok_payload)}"
        th["Cookie"] = random.choice(COOKIE_POOL)
        apply_ip_headers(th, client_ip)
        r = session.post(f"{API_BASE}/api/v2/oauth/guest/token:grant",
                         headers=th, data=tok_payload, timeout=15, verify=False)
        if r.status_code != 200:
            raise RuntimeError(f"token:grant HTTP {r.status_code}")
        j = r.json()
        if j.get("code") != 0:
            raise RuntimeError(f"token:grant api_{j.get('code')}")
        access_token = j["data"]["access_token"]
        open_id = j["data"]["open_id"]

        time.sleep(random.uniform(0.15, 0.4))

        proto = build_proto({
            1: name, 2: access_token, 3: open_id,
            5: 102000007, 6: 4, 7: 1, 13: 1,
            14: field14(open_id), 15: lang, 16: 1, 22: FIELD_22,
        })
        mh = dict(MAJOR_HEADERS)
        mh["Host"] = "loginbp.ppmainecoonghj.com"
        mh["User-Agent"] = ua(ip_reg)
        mh["Content-Type"] = "application/octet-stream"
        mh["Authorization"] = f"Bearer {access_token}"
        apply_ip_headers(mh, client_ip)
        r = session.post(f"{MAJOR_BASE}/MajorRegister",
                         headers=mh, data=encrypt(proto.hex()), timeout=15, verify=False)
        if r.status_code != 200:
            body_text = (r.text or "")[:300]
            if "dirty" in body_text.lower():
                raise RuntimeError("dirty nickname rejected")
            raise RuntimeError(f"MajorRegister HTTP {r.status_code}")
        return uid, device_id
    finally:
        try:
            session.close()
        except Exception:
            pass


def _grant_direct(uid: str, password: str, device_id: str, proxy: str = None,
                  region: str = "IND"):
    """Fresh token:grant - new MajorLogin credentials. Direct unless the box is
    rate-limited, in which case it rides the region exit (grant never locks)."""
    client_ip = region_client_ip(LOGIN_REGION_OVERRIDES.get(str(region or "").upper(), region))
    session = _make_session()
    if proxy:
        session.proxies = _px_from(proxy)
    try:
        tok_payload = json.dumps(
            {"client_id": APP_ID, "client_secret": API_KEY, "client_type": 2,
             "device_id": device_id, "password": password, "response_type": "token",
             "uid": int(uid)},
            separators=(",", ":"))
        th = dict(REG_HEADERS)
        th["Cookie"] = random.choice(COOKIE_POOL)
        th["Authorization"] = f"Signature {sign(tok_payload)}"
        apply_ip_headers(th, client_ip)
        r = session.post(f"{API_BASE}/api/v2/oauth/guest/token:grant",
                         headers=th, data=tok_payload, timeout=15, verify=False)
        if r.status_code != 200:
            raise RuntimeError(f"token:grant HTTP {r.status_code}")
        j = r.json()
        if j.get("code") != 0:
            raise RuntimeError(f"token:grant api_{j.get('code')}")
        return j["data"]["access_token"], j["data"]["open_id"]
    finally:
        try:
            session.close()
        except Exception:
            pass


_CHOOSE_ALIASES = {"USA": "US", "NA": "US", "EUROPE": "EU", "CIS": "RU"}


def _read_varint(data, pos):
    result = 0
    shift = 0
    while pos < len(data):
        bv = data[pos]
        pos += 1
        result |= (bv & 0x7F) << shift
        if not (bv & 0x80):
            break
        shift += 7
    return result, pos


def _parse_proto_try(raw):
    if not raw:
        return None
    out = {}
    pos = 0
    seen = 0
    try:
        while pos < len(raw):
            tag, pos = _read_varint(raw, pos)
            if tag == 0:
                return None
            fn, wt = tag >> 3, tag & 7
            if fn == 0 or fn > 536870911:
                return None
            if wt == 0:
                v, pos = _read_varint(raw, pos)
                out[fn] = v
            elif wt == 2:
                ln, pos = _read_varint(raw, pos)
                if pos + ln > len(raw):
                    return None
                val = raw[pos:pos + ln]
                pos += ln
                nested = _parse_proto_try(val)
                if nested:
                    out[fn] = nested
                else:
                    try:
                        out[fn] = val.decode("utf-8")
                    except Exception:
                        out[fn] = val.hex()
            elif wt == 5:
                if pos + 4 > len(raw):
                    return None
                out[fn] = raw[pos:pos + 4].hex()
                pos += 4
            elif wt == 1:
                if pos + 8 > len(raw):
                    return None
                out[fn] = raw[pos:pos + 8].hex()
                pos += 8
            else:
                return None
            seen += 1
        return out if seen else None
    except Exception:
        return None


def _aes_decrypt(d):
    if not d or len(d) % 16 != 0:
        return d
    try:
        raw = AES.new(DEFAULT_AES_KEY, AES.MODE_CBC, DEFAULT_AES_IV).decrypt(d)
        try:
            return unpad(raw, AES.block_size)
        except ValueError:
            return raw
    except Exception:
        return d


def _jwt_info(body):
    if not body or len(body) < 20:
        raise RuntimeError("MajorLogin empty body")
    token = None
    buffers = [_aes_decrypt(body)]
    if len(body) > 64:
        buffers.append(body[64:])
    buffers.append(body)
    for buf in buffers:
        if not buf:
            continue
        p = _parse_proto_try(buf)
        if isinstance(p, dict):
            cand = p.get(8)
            if isinstance(cand, str) and cand.startswith("eyJ") and cand.count(".") == 2:
                token = cand
                break
    if not token:
        m = re.search(rb"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", body)
        if not m:
            raise RuntimeError("MajorLogin: no JWT in response")
        token = m.group(0).decode("utf-8", errors="ignore")
    try:
        pb = token.split(".")[1]
        pad_ = "=" * (4 - len(pb) % 4)
        dj = json.loads(base64.urlsafe_b64decode(pb + pad_))
    except Exception:
        raise RuntimeError("JWT decode failed")
    acc_id = dj.get("account_id") or dj.get("external_id") or dj.get("uid")
    if not acc_id:
        raise RuntimeError("MajorLogin: no account_id")
    lock = str(dj.get("lock_region") or dj.get("noti_region") or "")
    return str(acc_id), lock, token


def _post_majorlogin(session, access_token, open_id, lang, reg, client_ip, proxy):
    login_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
    login_lang = _lang_for(login_reg) if login_reg != reg else lang
    mh = dict(MAJOR_HEADERS)
    mh["User-Agent"] = ua(login_reg)
    mh["Content-Type"] = "application/octet-stream"
    mh["Authorization"] = f"Bearer {access_token}"
    apply_ip_headers(mh, client_ip)
    mbase = region_server(reg) if reg else MAJOR_BASE
    r = session.post(f"{mbase}/MajorLogin",
                     headers=mh,
                     data=major_login_proto(open_id, access_token, login_lang, login_reg, client_ip),
                     timeout=_PROXY_GEN_TIMEOUT if proxy else 15, verify=False)
    if r.status_code != 200:
        raise RuntimeError(f"MajorLogin HTTP {r.status_code}: {(r.text or '')[:160]}")
    return _jwt_info(r.content)


def _post_choose_region(session, jwt, region, client_ip, proxy=None):
    region = str(region or "ID").upper()
    reg = _CHOOSE_ALIASES.get(region, region)
    body = encrypt(build_proto({1: reg}).hex())
    h = {
        "Host": "loginbp.ppmainecoonghj.com",
        "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 12; M2101K7AG Build/SKQ1.210908.001)",
        "Connection": "Keep-Alive",
        "Accept-Encoding": "gzip",
        "Content-Type": "application/x-www-form-urlencoded",
        "Expect": "100-continue",
        "Authorization": f"Bearer {jwt}",
        "X-Unity-Version": "1.123.1",
        "X-GA": "v1 1",
        "ReleaseVersion": RELEASE_VERSION,
    }
    apply_ip_headers(h, client_ip)
    r = session.post(f"{MAJOR_BASE}/ChooseRegion", data=body, headers=h,
                     timeout=_PROXY_GEN_TIMEOUT if proxy else 15, verify=False)
    if r.status_code != 200:
        raise RuntimeError(f"ChooseRegion HTTP {r.status_code}: {(r.text or '')[:120]}")
    return True


def choose_region(jwt: str, region: str, client_ip: str = None,
                  proxy: str = None) -> bool:
    """Bind a guest to the requested region on a standalone session."""
    session = _make_session()
    if proxy:
        session.proxies = _px_from(proxy)
    try:
        return _post_choose_region(session, jwt, region, client_ip, proxy)
    finally:
        try:
            session.close()
        except Exception:
            pass


def _majorlogin_lock(access_token: str, open_id: str, lang: str, reg: str,
                     proxy: str = None, client_ip: str = None,
                     bind_region: str = None):
    """Phase 2 - the lock-setting MajorLogin through `proxy` (or direct).

    When `bind_region` is set and the first JWT locks elsewhere (ID/VN/TW/SG
    commonly come back locked to SG), ChooseRegion runs on the SAME session
    and MajorLogin is repeated, yielding a JWT locked to the requested server.
    Returns (account_id, lock_region, jwt, client_ip)."""
    session = _make_session()
    if proxy:
        session.proxies = _px_from(proxy)
    try:
        login_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
        client_ip = client_ip or region_client_ip(login_reg)
        acc_id, lock, token = _post_majorlogin(
            session, access_token, open_id, lang, reg, client_ip, proxy)
        if bind_region and not _lock_matches(lock, bind_region):
            try:
                _post_choose_region(session, token, bind_region, client_ip, proxy)
                acc_id, lock, token = _post_majorlogin(
                    session, access_token, open_id, lang, reg, client_ip, proxy)
            except Exception as e:
                _emit(f"[REGION] ChooseRegion {bind_region} failed: {str(e)[:120]}")
        return acc_id, lock, token, client_ip
    finally:
        try:
            session.close()
        except Exception:
            pass


def create_guest_account(region: str = "BD", name_prefix: str = None,
                         password_prefix: str = None, extra_symbols=None,
                         proxy: str = None) -> dict:
    """Two-phase guest creation:
    Phase 1 builds the id fully direct (guest:register -> token:grant ->
    MajorRegister) - fast, no proxy, no lock set yet. Phase 2 performs the
    single MajorLogin - the lock-setting call - through a verified exit of the
    requested region (or direct when the box itself qualifies). The response
    JWT must carry the requested region as its lock; any other lock means the
    exit lied about its geo, so the id is discarded, the exit dropped and a
    fresh id built. Returns {uid, password, account_id, nickname, region,
    provider, created_at}."""
    reg = str(region or "BD").upper()
    lang = _lang_for(reg)
    password = build_password(prefix=password_prefix or PASSWORD_PREFIX)
    name = name_prefix or build_nickname()
    throttled = lambda e: "429" in str(e) or "rate limited" in str(e).lower()
    uid = device_id = None
    last_reg_err = None
    for _ra in range(3):
        try:
            uid, device_id = _register_global_direct(reg, password, name)
            last_reg_err = None
            break
        except Exception as e:
            last_reg_err = e
            if not throttled(e):
                raise
            if proxy:
                uid, device_id = _register_global_direct(reg, password, name, proxy=proxy)
                last_reg_err = None
                break
            # Throttled on the box IP: hop onto a relay immediately instead of
            # burning 6s+12s on direct retries while the 429 window is open.
            if _RELAYS:
                done = False
                for _rt in range(2):
                    relay = _next_relay()
                    if not relay:
                        break
                    try:
                        uid, device_id = _register_global_direct(reg, password, name, proxy=relay)
                        done = True
                        break
                    except Exception:
                        continue
                if done:
                    last_reg_err = None
                    break
                time.sleep(1.0)
            if _ra < 2 and not _RELAYS:
                # Let Garena's short per-IP register window close, then retry
                # direct before touching the unreliable free-relay pool.
                time.sleep(6.0 * (2 ** _ra))
    if last_reg_err is not None:
        if proxy:
            raise last_reg_err
        done = False
        for _rt in range(2):
            relay = _next_relay()
            if not relay:
                break
            try:
                uid, device_id = _register_global_direct(reg, password, name, proxy=relay)
                done = True
                break
            except Exception as re_:
                if not throttled(re_) and "429" not in str(re_):
                    _drop_relay(relay)  # dead relay - try the next one
                    continue
                raise
        if not done:
            raise last_reg_err
    last_err = None
    for _try in range(3):
        try:
            access_token, open_id = _grant_direct(uid, password, device_id, region=reg)
        except Exception as e:
            if not throttled(e):
                raise
            if not (proxy or _RELAYS):
                raise
            gdone = False
            for _rt in range(3):
                relay = _next_relay()
                if not relay:
                    break
                try:
                    access_token, open_id = _grant_direct(uid, password, device_id, proxy=relay, region=reg)
                    gdone = True
                    break
                except Exception as ge_:
                    if not throttled(ge_) and "429" not in str(ge_):
                        _drop_relay(relay)
                        continue
                    raise
            if not gdone:
                if proxy:
                    access_token, open_id = _grant_direct(uid, password, device_id, proxy=proxy, region=reg)
                else:
                    raise
        acc_id, lock, mjwt, mip = _majorlogin_lock(
            access_token, open_id, lang, reg, proxy, bind_region=reg)
        if _lock_matches(lock, reg):
            with _PROXY_LOCK:
                _DIRECT_FAILS.pop(reg, None)
            return {
                "provider": BRAND_NAME,
                "uid": str(uid),
                "password": password,
                "account_id": str(acc_id),
                "nickname": name,
                "region": reg,
                "lock_region": lock,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        if lock and not _lock_matches(lock, reg):
            if proxy:
                _drop_proxy(reg, proxy)
                raise RuntimeError(f"exit geo-lied: locked {_norm_lock(lock)}, not {_norm_lock(reg)}")
            # A fresh registration sometimes locks correctly on the next try;
            # only fall back to exit-routing after 3 direct mismatches.
            with _PROXY_LOCK:
                n = _DIRECT_FAILS.get(reg, 0) + 1
                _DIRECT_FAILS[reg] = n
                if n >= 3:
                    _DIRECT_DENIED.add(reg)
            raise RuntimeError(f"direct lock mismatch {n}/3: locked {_norm_lock(lock)}, not {_norm_lock(reg)}")
        last_err = "MajorLogin: empty lock"
        time.sleep(0.5)
    raise RuntimeError(f"lock not confirmed: {last_err}")



def create_one(region: str = "BD", stop_evt=None) -> dict:
    """Single requested-region id via the two-phase flow. Persists until the id
    exists or generation is stopped - the exit hunter keeps feeding the pool the
    whole time. Never creates a wrong-region id, never goes direct from a
    foreign box."""
    reg = str(region or "BD").upper()
    direct = _direct_ok(reg)
    if not direct:
        # exits needed: register demand so the persistent hunter feeds the pool
        with _PROXY_LOCK:
            prev = _DEMAND.get(reg, 0)
            _DEMAND[reg] = prev + 1
            if prev == 0:
                threading.Thread(target=_keep_hunting, args=(reg, stop_evt), daemon=True).start()
    try:
        while not (stop_evt is not None and stop_evt.is_set()):
            if direct:
                proxy = None  # region-correct box: no exits, no hunting
            else:
                pool = _exit_pool(reg, stop_evt)
                if pool is None:
                    return None
                proxy = _next_proxy(reg)
                if not proxy:
                    time.sleep(1.0)
                    continue
            try:
                acc = create_guest_account(region=reg, proxy=proxy)
                _throttle_clear()
                return acc
            except Exception as e:
                if proxy:
                    _drop_proxy(reg, proxy)
                time.sleep(_throttle_pause(e) or 0.4)
        return None
    finally:
        if not direct:
            with _PROXY_LOCK:
                _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)


ALL_SERVERS = ["IND", "BR", "USA", "ID", "TH", "VN", "ME", "SG", "PK", "BD",
               "EUROPE", "RU", "NA", "SAC", "TW"]


def generate_batch(count: int, region: str = "BD", workers: int = WORKER_COUNT,
                   stop_evt=None) -> list:
    """Threaded batch generator. Ids are created ONLY for the requested region.

    ALL mode uses a queue with exactly one token per server, so a 15-id batch
    covers all 15 servers (no duplicates, no missing region). A failed attempt
    puts its token back; a successful id consumes it. Wrong-region ids are
    never returned."""
    results = []
    lock = threading.Lock()
    all_mode = str(region or "").strip().upper() == "ALL"
    # Warm the relay pool now so the first 429 does not pay the full sweep.
    if not _RELAYS:
        _next_relay()
    base = list(ALL_SERVERS) if all_mode else [str(region or "BD").upper()]
    queue = [base[i % len(base)] for i in range(max(0, int(count)))]
    involved = list(ALL_SERVERS) if all_mode else [str(region or "BD").upper()]
    eff_workers = 10 if any(not _direct_ok(r) for r in involved) else workers
    strikes = {}
    strike_lock = threading.Lock()

    def worker():
        while True:
            if stop_evt is not None and stop_evt.is_set():
                return
            with lock:
                if not queue or len(results) >= count:
                    return
                reg = str(queue.pop(0)).upper()
            with _PROXY_LOCK:
                prev = _DEMAND.get(reg, 0)
                _DEMAND[reg] = prev + 1
                if prev == 0:
                    threading.Thread(target=_keep_hunting, args=(reg, stop_evt), daemon=True).start()
            # requested-region guarantee: direct when the pinned IP is allowed,
            # otherwise the region's verified exit pool.
            pool = _exit_pool(reg, stop_evt)
            if pool is None:
                if not _direct_ok(reg):
                    with _PROXY_LOCK:
                        _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)
                    if stop_evt is not None and stop_evt.is_set():
                        return
                    with lock:
                        if len(results) < count:
                            queue.append(reg)
                    time.sleep(1.0)
                    continue
                proxy = None
            else:
                proxy = _next_proxy(reg)
                if not proxy:
                    with _PROXY_LOCK:
                        _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)
                    if stop_evt is not None and stop_evt.is_set():
                        return
                    with lock:
                        if len(results) < count:
                            queue.append(reg)
                    time.sleep(1.0)
                    continue
            try:
                acc = create_guest_account(region=reg, proxy=proxy)
                _throttle_clear()
            except Exception as e:
                if proxy:
                    with strike_lock:
                        c = strikes.get(proxy, 0) + 1
                        strikes[proxy] = c
                    if c >= 2:
                        _drop_proxy(reg, proxy)
                acc = None
                time.sleep(_throttle_pause(e) or 0.3)
            if acc:
                with lock:
                    if len(results) < count:
                        results.append(acc)
                        with _PROXY_LOCK:
                            _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)
                        _emit(f"[\u2713 {len(results)}/{count}] {acc['region']} | UID: {acc['uid']} | ID: {acc['account_id']} | {acc['nickname']}")
            else:
                with _PROXY_LOCK:
                    _DEMAND[reg] = max(0, _DEMAND.get(reg, 0) - 1)
                if stop_evt is not None and stop_evt.is_set():
                    return
                with lock:
                    if len(results) < count:
                        queue.append(reg)
                time.sleep(0.3)

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, min(eff_workers, max(count, 1))))]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        with _PROXY_LOCK:
            for r in set(ALL_SERVERS):
                _DEMAND[r] = 0
    return results[:count]
