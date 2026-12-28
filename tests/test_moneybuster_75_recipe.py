"""docker/moneybuster-75/recipe.py: Cospend at the report's version, and no welcome window over the first sign-in."""

import base64
import importlib.util
from pathlib import Path

from parity.dockersites import SiteContext

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("moneybuster_75_recipe", ROOT / "docker" / "moneybuster-75" / "recipe.py")
recipe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(recipe)


def test_the_recipe_installs_cospend_and_switches_off_the_welcome_window():
    commands = []
    installed = []

    def compose(*args):
        commands.append(args)
        if args[-1] == "app:list":
            return f"Enabled:\n  - cospend: {recipe.COSPEND_VERSION}\n" if installed else "Enabled:\n"
        if "app:enable" in args:
            installed.append(True)
        return ""

    ctx = SiteContext(name="moneybuster-75", base_url="http://127.0.0.1:9218", username="tester", email="",
                      password="pw", log=lambda line: None, compose=compose, http=None)
    token = recipe._account(ctx)
    assert base64.b64decode(token).decode() == "tester:pw"
    scripts = [args[-1] for args in commands if args[-3:-1] == ("sh", "-c")]
    assert any("cospend.tgz" in script for script in scripts)
    # 2026-12-07: a reset server's new account met Nextcloud's welcome window at every website run.
    assert "php /var/www/html/occ app:disable firstrunwizard || true" in scripts
