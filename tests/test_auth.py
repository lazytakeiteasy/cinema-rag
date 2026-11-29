import unittest

from app import auth, booking


class PasswordTests(unittest.TestCase):
    def test_roundtrip(self):
        stored = auth.hash_password("matkhau-123", iterations=2_000)
        self.assertTrue(auth.verify_password("matkhau-123", stored))
        self.assertFalse(auth.verify_password("sai-mat-khau", stored))
        self.assertNotIn("matkhau-123", stored)

    def test_salt_differs(self):
        self.assertNotEqual(auth.hash_password("a-b-c-d", 2_000), auth.hash_password("a-b-c-d", 2_000))

    def test_rejects_garbage_and_unset_passwords(self):
        for stored in ("!", "", None, "abc", "pbkdf2_sha256$x$y$z", "md5$1000$aa$bb",
                       "pbkdf2_sha256$999999999$aa$bb"):   # số vòng quá lớn không được tin
            self.assertFalse(auth.verify_password("bat-ky", stored), stored)


class TokenTests(unittest.TestCase):
    SECRET = b"k" * 32

    def test_valid_token(self):
        token = auth.make_token(42, self.SECRET, ttl=60, now=1000)
        self.assertEqual(auth.read_token(token, self.SECRET, now=1030), 42)

    def test_expired(self):
        token = auth.make_token(42, self.SECRET, ttl=60, now=1000)
        self.assertIsNone(auth.read_token(token, self.SECRET, now=1061))

    def test_wrong_secret_and_tampering(self):
        token = auth.make_token(42, self.SECRET, ttl=60, now=1000)
        self.assertIsNone(auth.read_token(token, b"x" * 32, now=1010))
        body, sig = token.split(".")
        forged = auth.make_token(1, self.SECRET, ttl=60, now=1000).split(".")[0] + "." + sig
        self.assertIsNone(auth.read_token(forged, self.SECRET, now=1010))   # đổi nội dung, giữ chữ ký cũ

    def test_garbage(self):
        for t in (None, "", "abc", "a.b", "a.b.c", "....", "%%%.%%%"):
            self.assertIsNone(auth.read_token(t, self.SECRET), t)


class LimiterTests(unittest.TestCase):
    def test_blocks_after_failures_then_recovers(self):
        lim = auth.LoginLimiter(max_failures=3, window_seconds=100)
        key = ("user1", "1.2.3.4")
        for _ in range(3):
            self.assertFalse(lim.blocked(key, now=10))
            lim.fail(key, now=10)
        self.assertTrue(lim.blocked(key, now=20))
        self.assertFalse(lim.blocked(("user1", "9.9.9.9"), now=20))   # IP khác không bị ảnh hưởng
        self.assertFalse(lim.blocked(key, now=200))                   # hết cửa sổ thì được thử lại

    def test_reset_on_success(self):
        lim = auth.LoginLimiter(max_failures=2, window_seconds=100)
        key = ("a", "b")
        lim.fail(key, now=1); lim.fail(key, now=2)
        lim.reset(key)
        self.assertFalse(lim.blocked(key, now=3))


class SeatValidationTests(unittest.TestCase):
    def test_dedupes_and_sorts(self):
        self.assertEqual(booking.validate_seat_ids([5, 3, 5, "4"]), [3, 4, 5])

    def test_rejects_empty_too_many_and_garbage(self):
        for bad in ([], list(range(booking.MAX_SEATS + 1)), ["x"], [None]):
            with self.assertRaises(booking.BookingError):
                booking.validate_seat_ids(bad)

    def test_unique_violation_detection(self):
        self.assertTrue(booking._is_unique_violation(Exception("23000", "dup")))
        self.assertFalse(booking._is_unique_violation(Exception("42000", "other")))
        self.assertFalse(booking._is_unique_violation(Exception()))


if __name__ == "__main__":
    unittest.main()
