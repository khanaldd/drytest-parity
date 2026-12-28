"""Reads the words drawn in pictures with Tesseract, where the text recognition of Windows (read_words.ps1) is not there.

Input: one picture path per line. Output: "ready", then for each picture one JSON line:
{"lines": [["text", left, top, right, bottom], ...]}. Used by android_look.ScreenWords."""
import json
import subprocess
import sys

LEAST = 40  # how sure Tesseract is of a word, out of 100; edges and icons read as letters stay below


def lines_of(table: str) -> list[list]:
    """The lines of Tesseract's table (tsv): their words, and the box around them."""
    found: dict[tuple, list] = {}
    for row in table.splitlines()[1:]:
        cell = row.split("\t")
        if len(cell) < 12 or cell[0] != "5" or not cell[11].strip() or float(cell[10]) < LEAST:
            continue
        left, top, width, height = map(int, cell[6:10])
        line = found.setdefault(tuple(cell[1:5]), [[], left, top, 0, 0])
        line[0].append(cell[11].strip())
        line[1:] = [min(line[1], left), min(line[2], top), max(line[3], left + width), max(line[4], top + height)]
    return [[" ".join(line[0]), *line[1:]] for line in found.values()]


def main() -> None:
    print("ready", flush=True)
    for path in sys.stdin:
        try:
            read = subprocess.run(["tesseract", path.strip(), "-", "--psm", "11", "tsv"], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=7)
            lines = lines_of(read.stdout)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            lines = []
        print(json.dumps({"lines": lines}), flush=True)


if __name__ == "__main__":
    main()
