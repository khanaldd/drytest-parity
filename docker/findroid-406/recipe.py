"""Account recipe for the findroid-406 server (Jellyfin 10.8.10): the account and a library with one film of an hour.

As in the crawl repository's proof (harness/jellyfin_common.py) the first-run questions are answered over the API and the film is a test
picture with a silent sound track, one hour long: the server ends a playback that nobody ended after some minutes and stores where it
stood, and only in a long film is that place neither the beginning nor the end. The probes read with the token of a sign-in of their own."""

import time
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

FILM = "Parity Movie"
CLIENT = 'MediaBrowser Client="probes", Device="probes", DeviceId="probes", Version="1"'
MAKE_FILM = ("/usr/lib/jellyfin-ffmpeg/ffmpeg", "-nostdin", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1:duration=3600", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo:d=3600",
             "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "35", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-shortest", f"/media/{FILM}.mp4")


def _first_run(ctx: SiteContext, base: str) -> None:
    deadline = time.monotonic() + 120
    ctx.http("POST", base + "/Startup/Configuration", None, {"UICulture": "en-US", "MetadataCountryCode": "US", "PreferredMetadataLanguage": "en"})
    while time.monotonic() < deadline:
        ctx.http("GET", base + "/Startup/User")  # the server makes its first user when it is asked for it
        status, _ = ctx.http("POST", base + "/Startup/User", None, {"Name": ctx.username, "Password": ctx.password})
        if status in (200, 204):
            break
        time.sleep(3)
    else:
        raise EnvError(f"Jellyfin did not take its first user (HTTP {status})")
    ctx.http("POST", base + "/Startup/RemoteAccess", None, {"EnableRemoteAccess": True, "EnableAutomaticPortMapping": False})
    ctx.http("POST", base + "/Startup/Complete", None, {})


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/")
    ctx.log("  making the film (an hour of a test picture)")
    ctx.run("jellyfin", *MAKE_FILM)
    _first_run(ctx, base)
    status, signed_in = ctx.http("POST", base + "/Users/AuthenticateByName", {"X-Emby-Authorization": CLIENT},
                                 {"Username": ctx.username, "Pw": ctx.password})
    if status != 200 or not isinstance(signed_in, dict) or not signed_in.get("AccessToken"):
        raise EnvError(f"Jellyfin did not make the account '{ctx.username}' (HTTP {status})")
    token, user = str(signed_in["AccessToken"]), signed_in["User"]["Id"]
    auth = {"X-Emby-Token": token}
    status, answer = ctx.http("POST", base + "/Library/VirtualFolders?name=Movies&collectionType=movies&refreshLibrary=true", auth,
                              {"LibraryOptions": {"PathInfos": [{"Path": "/media"}]}})
    if status not in (200, 204):
        raise EnvError(f"Jellyfin did not make the library (HTTP {status}: {str(answer)[:200]})")
    found: Any = None
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        status, answer = ctx.http("GET", base + f"/Users/{user}/Items?Recursive=true&IncludeItemTypes=Movie", auth)
        found = answer.get("Items") if status == 200 and isinstance(answer, dict) else None
        if found and found[0].get("RunTimeTicks"):  # the length is there when the file has been read
            break
        time.sleep(3)
    else:
        raise EnvError(f"Jellyfin did not find the film (HTTP {status}: {str(found)[:200]})")
    if [film["Name"] for film in found] != [FILM] or found[0]["UserData"]["Played"] or found[0]["UserData"]["PlaybackPositionTicks"]:
        raise EnvError("Jellyfin does not start with one film that nobody has watched")
    ctx.log(f"  made the account '{ctx.username}' and the library Movies with '{FILM}' ({found[0]['RunTimeTicks'] // 600000000} minutes)")
    return token


SITES["findroid-406"] = DockerSite(
    name="findroid-406", ready_path="/System/Info/Public", first_start_s=240, make_account=make_account,
    sign_in="the server http://10.0.2.2:16130, the user name 'tester' and the password",
)
