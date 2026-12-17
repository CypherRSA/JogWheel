import os, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from jogwheel import signing

# RFC 8032 section 7.1 test vectors
VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
]


class Signing(unittest.TestCase):
    def test_rfc_vectors(self):
        for sk, pk, msg, sig in VECTORS:
            sk, pk, msg, sig = map(bytes.fromhex, (sk, pk, msg, sig))
            self.assertEqual(signing.public_key(sk), pk)
            self.assertEqual(signing.sign(sk, msg), sig)
            self.assertTrue(signing.verify(pk, msg, sig))

    def test_rejects_tampering(self):
        seed, pub = signing.generate_keypair()
        sig = signing.sign(seed, b"release bytes")
        self.assertTrue(signing.verify(pub, b"release bytes", sig))
        self.assertFalse(signing.verify(pub, b"release bytez", sig))
        bad = bytearray(sig); bad[10] ^= 1
        self.assertFalse(signing.verify(pub, b"release bytes", bytes(bad)))
        other_seed, other_pub = signing.generate_keypair()
        self.assertFalse(signing.verify(other_pub, b"release bytes", sig))

    def test_garbage_never_crashes_or_passes(self):
        _, pub = signing.generate_keypair()
        for sig in (b"", b"x" * 63, b"x" * 64, os.urandom(64), b"\xff" * 64):
            self.assertFalse(signing.verify(pub, b"m", sig))
        self.assertFalse(signing.verify(b"short", b"m", b"x" * 64))

    def test_hex_helper(self):
        seed, pub = signing.generate_keypair()
        sig = signing.sign(seed, b"data")
        self.assertTrue(signing.verify_hex(pub.hex(), b"data", sig.hex() + "\n"))
        self.assertFalse(signing.verify_hex(pub.hex(), b"data", "nothex"))
        self.assertFalse(signing.verify_hex("", b"data", sig.hex()))
        self.assertFalse(signing.verify_hex(pub.hex(), b"data", ""))

    def test_matches_independent_library_if_present(self):
        try:
            from cryptography.hazmat.primitives import serialization as ser
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        except ImportError:
            self.skipTest("cryptography not installed")
        k = Ed25519PrivateKey.generate()
        seed = k.private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption())
        msg = os.urandom(5000)
        self.assertEqual(signing.sign(seed, msg), k.sign(msg))


if __name__ == "__main__":
    unittest.main()
