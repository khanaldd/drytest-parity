"""The image's own settings, and the view of the nutrition diary for the probes (parity_diary.py)."""
from settings import *  # noqa: F401,F403
from settings import MIDDLEWARE as _OWN

MIDDLEWARE = ("parity_diary.DiaryTimes", *_OWN)
