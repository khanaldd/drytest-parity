"""A crash of the app that is only seen when the next screen cannot be read is a crash, not an environment error."""

import pytest

from parity.errors import AppCrashed, EnvError
from parity.loop import _observe_or_crash


class Phone:
    def __init__(self, crash):
        self.crash = crash

    def observe(self):
        raise EnvError("unknown or external foreground (launcher)")

    def crash_report(self):
        return self.crash


def test_the_steps_and_the_crash_log_are_kept():
    with pytest.raises(AppCrashed) as caught:
        _observe_or_crash(Phone(">>> app.under.test <<<"), ["step 1", "step 2"])
    assert caught.value.crash == ">>> app.under.test <<<" and caught.value.steps == ["step 1", "step 2"]


def test_without_a_crash_it_stays_an_environment_error():
    with pytest.raises(EnvError) as caught:
        _observe_or_crash(Phone(None), [])
    assert not isinstance(caught.value, AppCrashed)
