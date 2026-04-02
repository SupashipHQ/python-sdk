from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


def sleep_ms(ms: float) -> None:
    time.sleep(ms / 1000.0)


def retry_sync(
    fn: Callable[[], T],
    max_attempts: int = 3,
    backoff_ms: float = 1000,
    on_retry: Callable[[int, BaseException, bool], None] | None = None,
) -> T:
    last_error: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except BaseException as err:
            last_error = err
            will_retry = attempt < max_attempts
            if on_retry is not None:
                on_retry(attempt, err, will_retry)
            if not will_retry:
                break
            sleep_ms(backoff_ms * (2 ** (attempt - 1)))
    assert last_error is not None
    raise last_error
