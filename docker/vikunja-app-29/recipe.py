"""Account recipe for the vikunja-app-29 server (Vikunja 2.9.1): the test's account, with the one project every new account gets.

As in the crawl repository's proof (harness/vicu_common.py) the account is registered over the API. The probes read the tasks with
an API token that may only read: a sign-in's own token ends after minutes, a run can take longer."""

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def make_account(ctx: SiteContext) -> str:
    base = ctx.base_url.rstrip("/") + "/api/v1"
    ctx.http("POST", base + "/register", None, {"username": ctx.username, "email": "tester@example.invalid", "password": ctx.password})
    signed_in: Any = None
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        status, signed_in = ctx.http("POST", base + "/login", None, {"username": ctx.username, "password": ctx.password})
        if status == 200 and isinstance(signed_in, dict) and signed_in.get("token"):
            break
        time.sleep(2)
    else:
        raise EnvError(f"Vikunja did not make the account '{ctx.username}'")
    auth = {"Authorization": f"Bearer {signed_in['token']}"}
    status, projects = ctx.http("GET", base + "/projects", auth)
    # The list also holds the filter "My Open Tasks" that comes with every account; filters have negative numbers.
    names = [p.get("title") for p in projects if p.get("id", 0) > 0] if status == 200 and isinstance(projects, list) else None
    status, tasks = ctx.http("GET", base + "/tasks", auth)
    if names != ["Inbox"] or status != 200 or tasks:
        raise EnvError(f"Vikunja does not start with one empty project (projects {names}, tasks HTTP {status})")
    ends = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    status, made = ctx.http("PUT", base + "/tokens", auth, {"title": "probes", "expires_at": ends, "permissions": {"tasks": ["read_all", "read_one"], "projects": ["read_all"]}})
    if not isinstance(made, dict) or not made.get("token"):
        raise EnvError(f"Vikunja did not give a token for the probes (HTTP {status}: {str(made)[:200]})")
    ctx.log(f"  made the account '{ctx.username}'; its project Inbox is empty")
    return str(made["token"])


SITES["vikunja-app-29"] = DockerSite(
    name="vikunja-app-29", ready_path="/api/v1/info", first_start_s=120, make_account=make_account,
    sign_in="the server http://10.0.2.2:16050, the user name 'tester' and the password",
)
