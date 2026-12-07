"""Render a candlestick chart PNG for the AI to look at (vision models read images)."""
import io

from PIL import Image, ImageDraw

from .smc import C, H, L, O

BG, GRID, TXT = (12, 12, 15), (32, 32, 38), (170, 170, 180)
UP, DOWN = (34, 197, 94), (239, 68, 68)
SUP, RES, NOW, DAY = (34, 197, 94), (239, 68, 68), (245, 245, 245), (96, 165, 250)


def _panel(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], bars: list, title: str,
           lines: list[tuple[float, tuple, str]], digits: int) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, outline=GRID)
    draw.text((x0 + 8, y0 + 6), title, fill=TXT)
    if not bars:
        return
    hi = max(max(b[H] for b in bars), *(p for p, _, _ in lines)) if lines else max(b[H] for b in bars)
    lo = min(min(b[L] for b in bars), *(p for p, _, _ in lines)) if lines else min(b[L] for b in bars)
    pad = (hi - lo) * 0.05 or 1
    hi, lo = hi + pad, lo - pad
    top, bottom, right = y0 + 24, y1 - 8, x1 - 70
    y = lambda p: bottom - (p - lo) / (hi - lo) * (bottom - top)  # noqa: E731
    for i in range(5):  # grid + price labels
        p = lo + (hi - lo) * i / 4
        draw.line([(x0, y(p)), (right, y(p))], fill=GRID)
        draw.text((right + 6, y(p) - 6), f"{p:.{digits}f}", fill=TXT)
    for price, color, label in lines:
        yy = y(price)
        for xs in range(x0, right, 10):
            draw.line([(xs, yy), (min(xs + 5, right), yy)], fill=color)
        draw.text((x0 + 8, yy - 12), label, fill=color)
    step = (right - x0 - 10) / len(bars)
    w = max(1, int(step * 0.6))
    for i, b in enumerate(bars):
        cx = x0 + 5 + step * i + step / 2
        col = UP if b[C] >= b[O] else DOWN
        draw.line([(cx, y(b[H])), (cx, y(b[L]))], fill=col)
        top_b, bot_b = y(max(b[O], b[C])), y(min(b[O], b[C]))
        draw.rectangle([cx - w / 2, top_b, cx + w / 2, max(bot_b, top_b + 1)], fill=col)


def render(symbol: str, entry: list, entry_label: str, confirm: list, confirm_label: str | None,
           ctx: dict, digits: int) -> bytes:
    """Two stacked panels: the user's entry timeframe (with levels) and the leg timeframe of the bias."""
    w, h = 1100, 760 if confirm_label else 520
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    lines = [(ctx["today"]["high"], DAY, "today high"), (ctx["today"]["low"], DAY, "today low"),
             (ctx["price"], NOW, "now")]
    lines += [(p, SUP, "support") for p in ctx["supports"][:2]]
    lines += [(p, RES, "resistance") for p in ctx["resistances"][:2]]
    _panel(d, (10, 10, w - 10, 510), entry[-120:], f"{symbol}  {entry_label}  (last {len(entry[-120:])} candles)", lines, digits)
    if confirm_label:
        _panel(d, (10, 520, w - 10, h - 10), confirm[-80:], f"{symbol}  {confirm_label} (leg timeframe: pullback / continuation)", [], digits)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
