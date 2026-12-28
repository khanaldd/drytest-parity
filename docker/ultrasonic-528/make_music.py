"""The site's music library: one artist, two albums of four songs, as short silent MP3 files with ID3v2.3 tags (title,
artist, album artist, album, track number, year). Written into /music before Navidrome's first scan; a file that
exists already is kept."""

from pathlib import Path

ARTIST = "Parity Artist"
ALBUMS = {"First Album": ["Song One", "Song Two", "Song Three", "Song Four"],
          "Second Album": ["Song Five", "Song Six", "Song Seven", "Song Eight"]}
# One MPEG-1 Layer III frame, 128 kbit/s, 44.1 kHz, no padding: 417 bytes; zero side information decodes as silence.
FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
SECONDS = 20


def text_frame(frame_id: str, value: str) -> bytes:
    data = b"\x00" + value.encode("latin-1")
    return frame_id.encode("ascii") + len(data).to_bytes(4, "big") + b"\x00\x00" + data


def id3(title: str, album: str, track: int) -> bytes:
    frames = b"".join(text_frame(fid, value) for fid, value in (
        ("TIT2", title), ("TPE1", ARTIST), ("TPE2", ARTIST), ("TALB", album), ("TRCK", str(track)), ("TYER", "2021")))
    size = len(frames)
    syncsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
    return b"ID3\x03\x00\x00" + syncsafe + frames


def main() -> None:
    frames = FRAME * (SECONDS * 44100 // 1152)
    for album, titles in ALBUMS.items():
        folder = Path("/music") / ARTIST / album
        folder.mkdir(parents=True, exist_ok=True)
        for track, title in enumerate(titles, start=1):
            path = folder / f"{track:02d} {title}.mp3"
            if not path.exists():
                path.write_bytes(id3(title, album, track) + frames)
    print("music ready:", sorted(str(p) for p in Path("/music").rglob("*.mp3")))


if __name__ == "__main__":
    main()
