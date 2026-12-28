"""docker/grocy-758/recipe.py: the report's units and conversion are made with the server, in the report's order."""

import importlib.util
from pathlib import Path

import pytest

from parity.dockersites import SiteContext
from parity.errors import EnvError

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("grocy_758_recipe", ROOT / "docker" / "grocy-758" / "recipe.py")
recipe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(recipe)


class FakeGrocy:
    """Answers like grocy 4.0.2: ids count up, and a conversion brings its inverse with it (unless told not to)."""

    def __init__(self, units=("Piece", "Pack"), adds_inverse=True):
        self.units = [{"id": number, "name": name} for number, name in enumerate(units, start=2)]
        self.conversions = []
        self.adds_inverse = adds_inverse
        self.calls = []

    def __call__(self, method, url, headers=None, body=None):
        self.calls.append((method, url.split("/api/", 1)[1], body))
        assert headers == {"GROCY-API-KEY": "key"}
        path = url.split("/api/", 1)[1]
        if method == "GET" and path == "objects/quantity_units":
            return 200, self.units
        if method == "POST" and path == "objects/quantity_units":
            self.units.append({"id": self.units[-1]["id"] + 1, "name": body["name"]})
            return 200, {"created_object_id": str(self.units[-1]["id"])}
        if method == "POST" and path == "objects/quantity_unit_conversions":
            self.conversions.append({**body, "product_id": None})
            if self.adds_inverse:
                self.conversions.append({"from_qu_id": body["to_qu_id"], "to_qu_id": body["from_qu_id"],
                                         "factor": 1 / body["factor"], "product_id": None})
            return 200, {"created_object_id": str(len(self.conversions))}
        if method == "GET" and path == "objects/quantity_unit_conversions":
            return 200, self.conversions
        raise AssertionError(f"unexpected call {method} {path}")


def _context(http):
    lines = []
    ctx = SiteContext(name="grocy-758", base_url="http://127.0.0.1:9227", username="tester", email="", password="pw",
                      log=lines.append, compose=lambda *args: "", http=http)
    return ctx, lines


def test_the_units_come_in_the_reports_order_and_one_conversion_brings_its_inverse():
    grocy = FakeGrocy()
    ctx, lines = _context(grocy)
    ids = recipe.seed_units(ctx, "key")
    assert ids == {"Gramme": 4, "Kilogramme": 5}
    assert ids["Gramme"] < ids["Kilogramme"]  # the report: Gramme 5, Kilogramme 12
    posted = [body for method, path, body in grocy.calls if method == "POST" and "conversions" in path]
    assert posted == [{"from_qu_id": 5, "to_qu_id": 4, "factor": 1000}]  # the inverse is grocy's own
    assert "seeded the units Gramme (id 4) and Kilogramme (id 5)" in lines[-1]


def test_a_server_that_already_has_the_units_is_refused():
    ctx, _lines = _context(FakeGrocy(units=("Piece", "Gramme")))
    with pytest.raises(EnvError, match=r"already has the unit\(s\) Gramme.*servers.sh reset grocy-758"):
        recipe.seed_units(ctx, "key")


def test_a_missing_inverse_conversion_is_an_error():
    ctx, _lines = _context(FakeGrocy(adds_inverse=False))
    with pytest.raises(EnvError, match="did not store the inverse conversion 1 Gramme = 0.001 Kilogramme"):
        recipe.seed_units(ctx, "key")
