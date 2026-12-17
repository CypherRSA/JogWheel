"""Ed25519 signatures (RFC 8032) in plain Python, so updates can be verified with no extra libraries.

Verifying one signature takes a fraction of a second, which is all the updater needs.
The private key never goes in this repo: tools/make_keys.py creates it on the maintainer's
own computer, and tools/build_release.py uses it to sign each release zip.
"""
import hashlib
import os

_P = 2 ** 255 - 19
_Q = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def _sha512(data):
    return hashlib.sha512(data).digest()


def _inv(x):
    return pow(x, _P - 2, _P)


def _add(P, Q):
    a = (P[1] - P[0]) * (Q[1] - Q[0]) % _P
    b = (P[1] + P[0]) * (Q[1] + Q[0]) % _P
    c = 2 * P[3] * Q[3] * _D % _P
    d = 2 * P[2] * Q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(s, P):
    Q = (0, 1, 1, 0)
    while s > 0:
        if s & 1:
            Q = _add(Q, P)
        P = _add(P, P)
        s >>= 1
    return Q


def _equal(P, Q):
    return ((P[0] * Q[2] - Q[0] * P[2]) % _P == 0) and ((P[1] * Q[2] - Q[1] * P[2]) % _P == 0)


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * _inv(_D * y * y + 1)
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GY = 4 * _inv(5) % _P
_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)


def _compress(P):
    zinv = _inv(P[2])
    x, y = P[0] * zinv % _P, P[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _expand(seed):
    h = _sha512(seed)
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def _h(data):
    return int.from_bytes(_sha512(data), "little") % _Q


def public_key(seed):
    """32-byte public key for a 32-byte private seed."""
    return _compress(_mul(_expand(seed)[0], _G))


def sign(seed, message):
    a, prefix = _expand(seed)
    A = _compress(_mul(a, _G))
    r = _h(prefix + message)
    Rs = _compress(_mul(r, _G))
    s = (r + _h(Rs + A + message) * a) % _Q
    return Rs + int.to_bytes(s, 32, "little")


def verify(public, message, signature):
    """True only if `signature` is a valid signature of `message` by `public`."""
    try:
        if len(public) != 32 or len(signature) != 64:
            return False
        A = _decompress(public)
        R = _decompress(signature[:32])
        if A is None or R is None:
            return False
        s = int.from_bytes(signature[32:], "little")
        if s >= _Q:
            return False
        h = _h(signature[:32] + public + message)
        return _equal(_mul(s, _G), _add(R, _mul(h, A)))
    except Exception:
        return False


def generate_keypair():
    """(private seed, public key), both 32 bytes."""
    seed = os.urandom(32)
    return seed, public_key(seed)


def verify_hex(public_hex, message, signature_text):
    """Same as verify(), taking the key and signature as hex text (how they are stored)."""
    try:
        pub = bytes.fromhex(str(public_hex).strip())
        sig = bytes.fromhex(str(signature_text).strip().split()[0])
    except (ValueError, IndexError):
        return False
    return verify(pub, message, sig)
