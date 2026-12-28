"""Puts the photos of /photos into the account whose API key is in IMMICH_KEY. Run once by the recipe, inside the adapter's container."""
import json
import os
import urllib.request
import uuid
from pathlib import Path

DAYS = {"harbour.jpg": "2026-03-11", "pier.jpg": "2026-03-12", "boats.jpg": "2026-03-13"}
for name, day in DAYS.items():
    edge, taken = uuid.uuid4().hex, f"{day}T10:00:00.000Z"
    fields = {"deviceAssetId": name, "deviceId": "parity", "isFavorite": "false", "fileCreatedAt": taken, "fileModifiedAt": taken}
    body = b"".join(f'--{edge}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode() for key, value in fields.items())
    body += (f'--{edge}\r\nContent-Disposition: form-data; name="assetData"; filename="{name}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
             + Path("/photos", name).read_bytes() + f"\r\n--{edge}--\r\n".encode())
    request = urllib.request.Request(os.environ["IMMICH_URL"].rstrip("/") + "/api/asset/upload", body, {
        "x-api-key": os.environ["IMMICH_KEY"], "Content-Type": f"multipart/form-data; boundary={edge}", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        print(name, reply.status, "duplicate" if json.load(reply).get("duplicate") else "new")
