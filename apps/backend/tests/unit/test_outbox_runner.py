"""Laço periódico do despachante da outbox."""

import threading
import time

import pytest

from verity.shared.infrastructure.outbox_runner import OutboxRunner


class CountingDispatcher:
    def __init__(self, fail_first: bool = False) -> None:
        self.calls = 0
        self.fail_first = fail_first
        self.called = threading.Event()

    def dispatch_pending(self, limit: int = 100) -> object:
        self.calls += 1
        self.called.set()
        if self.fail_first and self.calls == 1:
            raise RuntimeError("cycle failed")
        return None


def test_the_interval_must_be_positive() -> None:
    with pytest.raises(ValueError, match="interval"):
        OutboxRunner(CountingDispatcher(), 0)


def test_runs_a_cycle_right_after_start_and_stops_cleanly() -> None:
    dispatcher = CountingDispatcher()
    runner = OutboxRunner(dispatcher, 3600)

    runner.start()
    assert dispatcher.called.wait(5)
    assert runner.running
    runner.stop()

    assert not runner.running
    assert dispatcher.calls == 1  # o intervalo longo impede um segundo ciclo


def test_a_failing_cycle_does_not_kill_the_loop() -> None:
    dispatcher = CountingDispatcher(fail_first=True)
    runner = OutboxRunner(dispatcher, 0.01)

    runner.start()
    give_up = time.monotonic() + 5
    while dispatcher.calls < 3 and time.monotonic() < give_up:
        time.sleep(0.01)
    runner.stop()

    assert dispatcher.calls >= 3  # o primeiro ciclo falhou e o laço seguiu


def test_start_is_idempotent_and_stop_without_start_is_safe() -> None:
    runner = OutboxRunner(CountingDispatcher(), 3600)
    runner.stop()

    runner.start()
    thread_before = runner._thread  # a segunda chamada não pode criar outra thread
    runner.start()

    assert runner._thread is thread_before
    runner.stop()
