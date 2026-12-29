"""Runs once in a container of its own before openHAB starts: the add-ons file and the settings go into openHAB's volumes.

The file is checked against the checksum that Maven Central names for it. openHAB's own start gives the files to its user."""

import hashlib
import os
import shutil
import time
import urllib.request

KAR = "/addons/openhab-addons-2.4.0.kar"
URL = "https://repo1.maven.org/maven2/org/openhab/distro/openhab-addons/2.4.0/openhab-addons-2.4.0.kar"
SHA1 = "f3197129c605fd4ff359d0294f18bb4827c8fe78"


def fetch():
    sha1 = hashlib.sha1()  # noqa: S324 - the only checksum beside MD5 that is published for this file
    with urllib.request.urlopen(URL, timeout=120) as reply, open(KAR + ".part", "wb") as kept:
        while part := reply.read(1 << 20):
            sha1.update(part)
            kept.write(part)
    if sha1.hexdigest() != SHA1:
        raise ValueError(f"the add-ons file has the checksum {sha1.hexdigest()}, not {SHA1}")
    os.replace(KAR + ".part", KAR)


shutil.copytree("/seed", "/conf", dirs_exist_ok=True)
for turn in range(4):
    if os.path.exists(KAR):
        break
    try:
        fetch()
    except (OSError, ValueError) as exc:
        print(f"try {turn + 1}: {exc}", flush=True)
        time.sleep(10)
else:
    raise SystemExit("the add-ons file of openHAB 2.4.0 could not be fetched")
print("the add-ons and the settings are in place", flush=True)
