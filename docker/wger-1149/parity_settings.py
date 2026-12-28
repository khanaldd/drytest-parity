"""The image's own settings, and the list of refused workout logs (parity_refused.py)."""
from settings.main import *  # noqa: F401,F403
from settings.main import MIDDLEWARE as _OWN

MIDDLEWARE = ("parity_refused.RefusedLogs", *_OWN)
