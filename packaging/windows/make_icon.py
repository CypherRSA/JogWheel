#!/usr/bin/env python3
"""Generate packaging/windows/jogwheel.ico using only the Python standard library."""
import math
import struct
import zlib
from pathlib import Path


def _render_rgba(size):
    buf = bytearray(size * size * 4)
    cx = cy = (size - 1) / 2.0
    r_outer = size * 0.47
    r_ring1 = size * 0.37
    r_ring2 = size * 0.25
    r_spindle = size * 0.11

    for y in range(size):
        for x in range(size):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)
            idx = (y * size + x) * 4
            if d > r_outer:
                continue
            alpha = max(0, min(255, int((r_outer - d) * 255)))
            r, g, b = (19, 50, 70) if d > r_outer - max(1.2, size * 0.04) else (8, 22, 32)
            if abs(d - r_ring1) < max(0.8, size * 0.025) or abs(d - r_ring2) < max(0.8, size * 0.022):
                r, g, b = 245, 182, 58
            ang = math.atan2(dy, dx)
            if r_spindle * 1.3 < d < r_outer * 0.92 and abs(ang + math.pi / 4) < 0.14:
                r, g, b = 245, 182, 58
            if d <= r_spindle:
                r, g, b = (8, 22, 32) if d < r_spindle * 0.42 else (245, 182, 58)
            buf[idx:idx + 4] = bytes((r, g, b, alpha))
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
    sizes = [16, 32, 48, 256]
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
