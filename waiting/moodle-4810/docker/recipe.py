"""Account recipe for the moodle-4810 server (Moodle 4.5): the student 'tester' in the course 'Field trips'.

The site, the course and its empty database activity 'Trip requests' are part of the image (site.php): the report's first two steps, making the
activity and its two date fields, are a teacher's work on the website that the app cannot do. The probes read parity.php with a key of its own."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError


def _account(ctx: SiteContext) -> str:
    output = ctx.run("moodle", "php", "-d", "max_input_vars=10000", "/var/www/html/account.php", ctx.username)
    for line in output.splitlines():
        if line.startswith("PARITY_KEY="):
            ctx.log("  the student is in the course Field trips; its database Trip requests has no entry")
            return line.split("=", 1)[1].strip()
    raise EnvError(f"Moodle did not make the account: {output[-300:]}")


SITES["moodle-4810"] = DockerSite(
    name="moodle-4810", ready_path="/login/index.php", first_start_s=900, make_account=_account,
    sign_in="the site's address, then the user name and the password",
)
