"""Account recipe for the nextcloud-7925 server (Nextcloud 20.0.6).

The image installs Nextcloud itself with the account 'tester'. The recipe gives the server a sender address, because a
share by e-mail needs one, and checks that sharing by e-mail is on. No e-mail leaves: the image has no mail program, and
the addresses the agents choose are not real. The share itself is stored all the same, as in the crawl's proof. Returns
base64(user:password), which the tool sends as the Authorization header.
"""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

MAIL = (("mail_smtpmode", "sendmail"), ("mail_sendmailmode", "pipe"), ("mail_from_address", "parity"),
        ("mail_domain", "example.invalid"))


def _occ(ctx: SiteContext, *args: str) -> str:
    return ctx.compose("exec", "-T", "-u", "www-data", "nextcloud", "php", "/var/www/html/occ", *args)


def _account(ctx: SiteContext) -> str:
    for key, value in MAIL:
        _occ(ctx, "config:system:set", key, f"--value={value}")
    # Nextcloud's welcome window opens over the page at an account's first sign-in: onboarding, not part of the task.
    _occ(ctx, "app:disable", "firstrunwizard")
    enabled = _occ(ctx, "app:list").partition("Disabled:")[0]
    if " - sharebymail:" not in enabled or " - files_sharing:" not in enabled:
        raise EnvError("sharing by e-mail is not on in this Nextcloud")
    token = base64.b64encode(f"{ctx.username}:{ctx.password}".encode()).decode()
    status, answer = ctx.http("GET", ctx.base_url + "/ocs/v2.php/apps/files_sharing/api/v1/shares?format=json",
                              {"Authorization": f"Basic {token}", "OCS-APIRequest": "true", "Accept": "application/json"})
    if status != 200 or answer["ocs"]["data"]:
        raise EnvError(f"the server's list of shares is not empty (HTTP {status})")
    ctx.log("  sharing by e-mail is on, nothing is shared yet")
    return token


SITES["nextcloud-7925"] = DockerSite(
    name="nextcloud-7925", ready_path="/login", first_start_s=420, make_account=_account,
    sign_in="the server address, then the account name and the password on the server's own page",
)
