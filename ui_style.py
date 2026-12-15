"""UI theme for MIDx CYBERZONE BR console (emerald/amber neon)."""
import os
import shutil
import sys
import time


class C:
    R = '\x1b[0m'
    B = '\x1b[1m'
    DIM = '\x1b[2m'

    # Emerald / amber palette (distinct from par2 pink/violet)
    GREEN = '\x1b[38;5;46m'
    MINT = '\x1b[38;5;49m'
    TEAL = '\x1b[38;5;43m'
    LIME = '\x1b[38;5;118m'
    AMBER = '\x1b[38;5;214m'
    GOLD = '\x1b[38;5;220m'
    ORANGE = '\x1b[38;5;208m'
    WHITE = '\x1b[38;5;255m'
    SLATE = '\x1b[38;5;246m'
    GRAY = '\x1b[38;5;240m'
    RED = '\x1b[38;5;203m'
    SOFT = '\x1b[38;5;252m'


def _use_color():
    return not os.environ.get('NO_COLOR') and os.environ.get('TERM') != 'dumb'


def paint(text, *styles):
    if not _use_color():
        return str(text)
    return ''.join(styles) + str(text) + C.R


def width():
    try:
        w = shutil.get_terminal_size(fallback=(80, 24)).columns
    except Exception:
        w = 80
    return max(44, min(100, w - 2))


def vlen(s):
    n = 0
    for ch in str(s):
        o = ord(ch)
        # zero-width / combining / variation selectors
        if o in (0x200D, 0xFE0F, 0xFE0E) or (0x0300 <= o <= 0x036F) or (0x20D0 <= o <= 0x20FF):
            continue
        # emoji / wide symbols (common on mobile terminals)
        if (o >= 0x1F000 or
            0x2600 <= o <= 0x27BF or
            0x2300 <= o <= 0x23FF or
            0x2B00 <= o <= 0x2BFF or
            0x2E80 <= o <= 0x9FFF or
            0xAC00 <= o <= 0xD7A3 or
            0xFF01 <= o <= 0xFF60):
            n += 2
        elif o < 32:
            continue
        else:
            n += 1
    return n


def ljust_vis(s, w):
    s = str(s)
    return s + ' ' * max(0, w - vlen(s))


def center_vis(s, w):
    s = str(s)
    pad = max(0, w - vlen(s))
    left = pad // 2
    right = pad - left
    return (' ' * left) + s + (' ' * right)


def clear():
    if sys.stdout.isatty() and os.environ.get('TERM') != 'dumb':
        os.system('clear' if os.name == 'posix' else 'cls')
    else:
        print()


def type_line(msg, delay=0.003):
    if not _use_color():
        print(msg, flush=True)
        return
    try:
        for ch in msg:
            print(ch, end='', flush=True)
            time.sleep(delay)
        print(flush=True)
    except Exception:
        print(msg, flush=True)


def pause():
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            input(paint('\n  Press Enter to go back...', C.SLATE))
        except EOFError:
            pass


def _ts():
    return time.strftime('%H:%M:%S')


def tag(glyph, label, color, text):
    badge = f'▐ {glyph} {label:<4}▌'
    print(f"{paint(_ts(), C.GRAY)} {paint(badge, color, C.B)} {paint(text, C.WHITE)}", flush=True)


def ok(t):
    tag('✓', 'OK', C.LIME, t)


def err(t):
    tag('✗', 'ERR', C.RED, t)


def warn(t):
    tag('!', 'WARN', C.AMBER, t)


def info(t):
    tag('i', 'INFO', C.MINT, t)


def step(t):
    tag('›', 'RUN', C.TEAL, t)


# ── Pixel font ──
_PIXEL = {
    "M": ["█   █", "██ ██", "█ █ █", "█   █", "█   █"],
    "I": ["█████", "  █  ", "  █  ", "  █  ", "█████"],
    "D": ["████ ", "█   █", "█   █", "█   █", "████ "],
    "X": ["█   █", " █ █ ", "  █  ", " █ █ ", "█   █"],
    "C": [" ████", "█    ", "█    ", "█    ", " ████"],
    "Y": ["█   █", " █ █ ", "  █  ", "  █  ", "  █  "],
    "B": ["████ ", "█   █", "████ ", "█   █", "████ "],
    "E": ["█████", "█    ", "████ ", "█    ", "█████"],
    "R": ["████ ", "█   █", "████ ", "█  █ ", "█   █"],
    "Z": ["█████", "   █ ", "  █  ", " █   ", "█████"],
    "O": [" ███ ", "█   █", "█   █", "█   █", " ███ "],
    "N": ["█   █", "██  █", "█ █ █", "█  ██", "█   █"],
    "G": [" ████", "█    ", "█  ██", "█   █", " ███ "],
    "L": ["█    ", "█    ", "█    ", "█    ", "█████"],
    "A": [" ███ ", "█   █", "█████", "█   █", "█   █"],
    "K": ["█   █", "█  █ ", "███  ", "█  █ ", "█   █"],
    " ": ["  ", "  ", "  ", "  ", "  "],
}

# Gradient for the big banner (green -> mint -> white -> amber -> gold)
_GRAD = (C.LIME, C.MINT, C.WHITE, C.AMBER, C.GOLD)


def pixel_word(word):
    rows = ["", "", "", "", ""]
    for ch in str(word).upper():
        g = _PIXEL.get(ch)
        if g is None:
            g = ["     ", "     ", "     ", "     ", "     "]
        for i in range(5):
            rows[i] += g[i] + " "
    w = max((len(r) for r in rows), default=0)
    return [r.rstrip().ljust(w) for r in rows]


def banner_big(text="CYBERZONE"):
    """Print a centered pixel banner with gradient."""
    lines = pixel_word(text)
    # center based on terminal width
    tw = width()
    block_w = max((len(r) for r in lines), default=0)
    pad = max(0, (tw - block_w) // 2)
    out = []
    for i, r in enumerate(lines):
        color = _GRAD[i % len(_GRAD)]
        out.append(" " * pad + paint(r, color, C.B))
    return "\n".join(out)


def section(title, subtitle=''):
    tw = min(width(), 70)
    inner = max(36, tw - 4)
    print()
    print('  ' + paint('╔' + '═' * inner + '╗', C.TEAL))
    print('  ' + paint('║', C.TEAL) + paint(center_vis(title, inner), C.AMBER, C.B) + paint('║', C.TEAL))
    if subtitle:
        print('  ' + paint('║', C.TEAL) + paint(center_vis(subtitle, inner), C.SLATE) + paint('║', C.TEAL))
    print('  ' + paint('╚' + '═' * inner + '╝', C.TEAL))
    print()


def menu_box(items, title='MAIN MENU'):
    tw = min(width(), 70)
    inner = max(36, tw - 4)  # account for "  " indent + 2 border chars
    print()
    print(f"  {paint('╔' + '═' * inner + '╗', C.TEAL)}")
    print(f"  {paint('║', C.TEAL)}{paint(center_vis(title, inner), C.AMBER, C.B)}{paint('║', C.TEAL)}")
    print(f"  {paint('╠' + '═' * inner + '╣', C.TEAL)}")
    for item in items:
        key, glyph, label, hint = item[0], item[1], item[2], item[3]
        left = f" [{key}] {glyph}  {label}"
        hint_txt = f"  {hint}" if hint else ""
        vis = vlen(left) + vlen(hint_txt)
        pad = max(1, inner - vis)
        line = f"{paint(left, C.WHITE, C.B)}{paint(hint_txt, C.SLATE)}{' ' * pad}"
        print(f"  {paint('║', C.TEAL)}{line}{paint('║', C.TEAL)}")
    print(f"  {paint('╚' + '═' * inner + '╝', C.TEAL)}")
    print()
