"""Account recipe for the woocommerce-12687 server (WordPress 6.7.1 with WooCommerce 9.6.0).

setup.sh, run in WordPress's own command line container, installs the empty shop with the account 'tester'. The product, the coupons and the
order are made in the task. The 'token' is the HTTP Basic value of tester and an application password made for the probes."""

import base64

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _account(ctx: SiteContext) -> str:
    lines = [line.strip() for line in ctx.compose("exec", "-T", "cli", "sh", "/setup.sh").splitlines() if line.strip()]
    if not lines or not lines[-1].isalnum():
        raise EnvError("the shop's set-up gave no application password")
    token = base64.b64encode(f"{ctx.username}:{lines[-1]}".encode()).decode()
    status, found = ctx.http("GET", ctx.base_url.rstrip("/") + "/wp-json/wc/v3/orders", {"Authorization": f"Basic {token}"})
    if status != 200 or found:
        raise EnvError(f"the shop does not answer with an empty list of orders (HTTP {status})")
    ctx.log("  the shop is empty: no product, no coupon, no order")
    return token


SITES["woocommerce-12687"] = DockerSite(
    name="woocommerce-12687", ready_path="/wp-login.php", first_start_s=600, make_account=_account,
    sign_in="the app opens at the sign-in for this shop (start_link in service.toml); then the password",
)
