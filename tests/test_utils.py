import unittest

from supaship.utils import retry_sync


class TestRetry(unittest.TestCase):
    def test_retry_succeeds_first_attempt(self) -> None:
        calls = {"n": 0}

        def fn():
            calls["n"] += 1
            return "ok"

        self.assertEqual(retry_sync(fn, max_attempts=3, backoff_ms=1), "ok")
        self.assertEqual(calls["n"], 1)

    def test_retry_recovers_after_failure(self) -> None:
        calls = {"n": 0}

        def fn():
            calls["n"] += 1
            if calls["n"] < 2:
                raise ValueError("fail")
            return "ok"

        self.assertEqual(retry_sync(fn, max_attempts=3, backoff_ms=1), "ok")
        self.assertEqual(calls["n"], 2)

    def test_retry_exhausted(self) -> None:
        def fn():
            raise RuntimeError("always")

        with self.assertRaises(RuntimeError):
            retry_sync(fn, max_attempts=2, backoff_ms=1)


if __name__ == "__main__":
    unittest.main()
