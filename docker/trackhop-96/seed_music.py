"""Build the six MP3 fixtures from the same iTunes source that both clients receive."""
import plistlib
from pathlib import Path

from music_tags import FRAME, SECONDS, id3

with Path("/fixtures/Library.xml").open("rb") as source:
    tracks = plistlib.load(source)["Tracks"]
audio = FRAME * (SECONDS * 44100 // 1152)
for track in tracks.values():
    name = track["Name"]
    file = Path("/music") / (name + ".mp3")
    file.write_bytes(id3(name, track["Album"], track["Track Number"]) + audio)
