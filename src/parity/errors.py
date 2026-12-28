"""Exception types. Each one names who is at fault, so callers can react precisely."""


class ParityError(Exception):
    """Base class for every error this tool raises on purpose."""


class ConfigError(ParityError):
    """The configuration files, or the credentials they point at, are wrong."""


class EnvError(ParityError):
    """The test environment (server, browser, device) is not in a usable state."""


class AppCrashed(EnvError):
    """The app under test is gone from the screen because it crashed: a finding about the app, not a fault of the environment.

    `crash` is the device's crash log, `steps` what the run had done until then."""

    def __init__(self, crash: str, steps: list) -> None:
        super().__init__("the app under test crashed")
        self.crash = crash
        self.steps = steps


class ActionError(ParityError):
    """One UI action could not be carried out. The journey can continue."""


class PolicyError(ParityError):
    """The policy (LLM or script) could not produce a valid decision."""
