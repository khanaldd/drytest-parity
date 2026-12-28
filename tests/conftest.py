"""Every test starts from the same environment, whatever the shell or run.sh exported."""

import pytest

_HOST_SETTINGS = (
    "PARITY_STATE", "PARITY_RESULTS", "PARITY_SHOW_BROWSER", "PARITY_CONFIG", "PARITY_MEMORY",
    "PARITY_GITHUB_TOKEN", "PARITY_GITHUB_PASSWORD",
    "PARITY_MAIL_HOST", "PARITY_MAIL_PORT", "PARITY_MAIL_SECURITY", "PARITY_MAIL_USER", "PARITY_MAIL_PASSWORD",
    "PARITY_MAIL_FOLDER",
)


@pytest.fixture(autouse=True)
def _isolated_from_host_settings(monkeypatch):
    for name in _HOST_SETTINGS:
        monkeypatch.delenv(name, raising=False)
