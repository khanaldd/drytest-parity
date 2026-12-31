"""Account recipe for the waterfly-779 server (Firefly III 6.6.2, SQLite).

As waterfly-413: the image has no command that makes a user with a password, so the account is made with a small PHP script that starts
the application and uses the server's own user repository (the first user becomes the owner), sets the password chosen by servers.sh,
and makes a Personal Access Token with Laravel Passport (which needs one personal access client first). Then the asset account
'Checking' and the expense account 'Grocery Store' are made over the API: a transaction needs both sides. No transaction is made."""

from parity.dockersites import SITES, DockerSite, SiteContext
from parity.errors import EnvError

_PHP = (
    r"require 'vendor/autoload.php'; $app = require 'bootstrap/app.php';"
    r"$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();"
    r"$repo = app(FireflyIII\Repositories\User\UserRepositoryInterface::class);"
    r"$u = $repo->store(['email' => '{email}', 'role' => 'owner']);"
    r"$u->password = Illuminate\Support\Facades\Hash::make('{password}'); $u->save();"
    # The tour of each page counts as seen: it lies over the form of a new transaction, which is not part of the report.
    r"config(['cache.default' => 'array']);"  # this script runs as root: its cache files would be closed to the website
    r"foreach (array_keys(config('intro')) as $page) { app('preferences')->setForUser($u, 'shown_demo_' . $page, true); }"
    r"echo 'PARITY_KEY=' . $u->createToken('parity')->accessToken;"
)


def _account(ctx: SiteContext) -> str:
    email = ctx.email or f"{ctx.username}@example.test"
    ctx.run("firefly", "php", "artisan", "passport:client", "--personal", "--name=parity", "--no-interaction")
    output = ctx.run("firefly", "php", "-r", _PHP.replace("{email}", email).replace("{password}", ctx.password))
    # The web registration also creates the user's group; the repository does not, and without a group the API
    # answers HTTP 500 for accounts. This command (called firefly-iii:... before) creates the missing membership.
    ctx.run("firefly", "php", "artisan", "correction:create-group-memberships")
    token = next((line.split("PARITY_KEY=", 1)[1].strip() for line in output.splitlines() if "PARITY_KEY=" in line), "")
    if not token:
        raise EnvError("Firefly III did not print a personal access token")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    for body in ({"name": "Checking", "type": "asset", "account_role": "defaultAsset"}, {"name": "Grocery Store", "type": "expense"}):
        status, reply = ctx.http("POST", ctx.base_url + "/api/v1/accounts", headers, body)
        if status != 200:
            raise EnvError(f"Firefly III did not make the account {body['name']} (HTTP {status}: {str(reply)[:200]})")
    ctx.log("  the asset account Checking and the expense account Grocery Store are there; no transaction")
    return token


SITES["waterfly-779"] = DockerSite(
    name="waterfly-779", ready_path="/login", first_start_s=600, make_account=_account,
    sign_in="the server address and a Personal Access Token",
)
