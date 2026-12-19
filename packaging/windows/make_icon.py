#!/usr/bin/env python3
"""Generate a crisp multi-size packaging/windows/jogwheel.ico using only stdlib."""
import math
import struct
import zlib
from pathlib import Path


def _sample(x, y, size):
    cx = cy = size / 2.0
    dx, dy = x - cx, y - cy
    d = math.hypot(dx, dy)
    r_outer = size * 0.48
    if d > r_outer + 1.0:
        return (0.0, 0.0, 0.0, 0.0)

    # Smooth outer circular mask
    alpha = max(0.0, min(1.0, r_outer + 0.5 - d))

    # Deep navy chassis with subtle brushed vinyl grooves
    r, g, b = 10.0, 26.0, 38.0
    if d > size * 0.43:
        # Outer metallic rim
        r, g, b = 28.0, 68.0, 92.0
    elif size * 0.24 < d < size * 0.42:
        groove = 0.5 + 0.5 * math.sin(d * 1.15)
        r += groove * 6.0
        g += groove * 9.0
        b += groove * 12.0

    # Gold outer jog ring and inner platter ring
    ring_w = max(0.9, size * 0.032)
    if abs(d - size * 0.39) < ring_w or abs(d - size * 0.22) < ring_w * 0.85:
        r, g, b = 245.0, 182.0, 58.0

    # High-contrast lagoon position arc (upper-left to top)
    ang = math.atan2(dy, dx)
    if abs(d - size * 0.31) < max(0.8, size * 0.022) and -2.35 <= ang <= -0.75:
        r, g, b = 45.0, 212.0, 191.0

    # Crisp radial jog marker line at 1:30 position
    marker_ang = -math.pi / 4.0
    da = abs((ang - marker_ang + math.pi) % (2 * math.pi) - math.pi)
    if size * 0.14 < d < size * 0.39 and da * d < max(0.9, size * 0.032):
        r, g, b = 245.0, 182.0, 58.0

    # Center spindle hub
    if d <= size * 0.115:
        if d < size * 0.048:
            r, g, b = 8.0, 22.0, 32.0
        else:
            r, g, b = 245.0, 182.0, 58.0

    return (r, g, b, alpha * 255.0)


def _render_rgba(size):
    """2x supersampled RGBA buffer for sharp edges at small taskbar/desktop sizes."""
    buf = bytearray(size * size * 4)
    offsets = (0.25, 0.75)
    for y in range(size):
        for x in range(size):
            ar = ag = ab = aa = 0.0
            for oy in offsets:
                for ox in offsets:
                    sr, sg, sb, sa = _sample(x + ox, y + oy, size)
                    ar += sr * (sa / 255.0)
                    ag += sg * (sa / 255.0)
                    ab += sb * (sa / 255.0)
                    aa += sa
            aa /= 4.0
            idx = (y * size + x) * 4
            if aa > 0.5:
                denom = aa * 4.0 / 255.0
                buf[idx] = max(0, min(255, int(round(ar / denom))))
                buf[idx + 1] = max(0, min(255, int(round(ag / denom))))
                buf[idx + 2] = max(0, min(255, int(round(ab / denom))))
                buf[idx + 3] = max(0, min(255, int(round(aa))))
    return bytes(buf)


def _png_bytes(size, rgba):
    raw = bytearray()
    stride = size * 4
    for y in range(size):
        raw.append(0)
        raw.extend(rgba[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b"")


def build_ico(out_path):
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [_png_bytes(s, _render_rgba(s)) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = bytearray()
    for s, img in zip(sizes, images):
        w_byte = 0 if s >= 256 else s
        entries.extend(struct.pack("<BBBBHHII", w_byte, w_byte, 0, 0, 1, 32, len(img), offset))
        offset += len(img)
    Path(out_path).write_bytes(header + bytes(entries) + b"".join(images))


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "jogwheel.ico"
    build_ico(out)
    print(f"Generated {out}")
