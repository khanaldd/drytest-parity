"""Relative dates in a site's files, and the checks that use them."""

from datetime import date, datetime, timedelta, timezone

import pytest

from parity.bugsign import passes
from parity.dates import DATE_NAMES, date_values, dates_used, days_of, host_timezone, mask_dates
from parity.journey_verify import fixture_digest, spec_holds

TUESDAY = date(2026, 12, 15)


def test_names_follow_the_day_of_the_run():
    values = date_values(TUESDAY)
    assert set(values) == DATE_NAMES
    assert (values["today"], values["tomorrow"], values["yesterday"]) == ("2026-12-15", "2026-12-16", "2026-12-14")
    assert (values["friday"], values["monday"]) == ("2026-12-18", "2026-12-21")
    assert values["tuesday"] == "2026-12-22"  # the next one, never today
    assert (values["in_20_days"], values["ago_3_days"]) == ("2027-01-04", "2026-12-12")


def test_only_the_dates_a_site_names_become_variables(tmp_path):
    (tmp_path / "journeys.toml").write_text('a = "{friday}"\nb = "{rice_id}"\n', encoding="utf-8")
    assert dates_used(tmp_path, TUESDAY) == {"friday": "2026-12-18"}


def test_the_same_starting_records_on_two_days_have_one_identity():
    def made(today):
        values = date_values(today)
        ids = {"today": values["today"], "in_12_days": values["in_12_days"], "kettle_id": "4"}
        state = {"chores": {"status": 200, "data": [{"next": values["today"] + " 23:59:59"}, {"next": values["in_12_days"]}]}}
        return state, ids

    assert fixture_digest(*made(TUESDAY)) == fixture_digest(*made(TUESDAY + timedelta(days=1)))
    state, ids = made(TUESDAY)
    state["chores"]["data"][1]["next"] = "2026-12-28"  # a day late
    assert fixture_digest(state, ids) != fixture_digest(*made(TUESDAY))
    assert mask_dates({"day": "2026-12-15"}, {"rice_id": "2026-12-15"}) == {"day": "2026-12-15"}


@pytest.mark.parametrize("value", ["2026-12-18", "2026-12-18 23:59:59", "2026-12-18T12:00:00+00:00",
                                   "2026-12-18T12:00:00Z", 1797595200, "1797595200000"])
def test_on_day_reads_the_ways_apps_store_a_day(value):
    assert passes(value, "on_day", "2026-12-18")
    assert not passes(value, "on_day", "2026-12-20")


@pytest.mark.parametrize("value", [None, "", True, "soon", "2026-13-40", 0.5e30])
def test_on_day_refuses_what_is_no_day(value):
    assert not passes(value, "on_day", "2026-12-18")
    assert days_of(value) == set()


def test_host_timezone_names_the_offset_the_other_way_round(monkeypatch):
    monkeypatch.delenv("PARITY_TZ", raising=False)
    at = lambda hours: datetime(2026, 12, 15, tzinfo=timezone(timedelta(hours=hours)))  # noqa: E731
    assert [host_timezone(at(h)) for h in (-5, 2, 0, 5.5)] == ["Etc/GMT+5", "Etc/GMT-2", "UTC", "UTC"]
    monkeypatch.setenv("PARITY_TZ", "Europe/Amsterdam")
    assert host_timezone(at(-5)) == "Europe/Amsterdam"


def test_rows_counts_exactly():
    state = {"log": {"status": 200, "data": [{"by": "1", "undone": 0}, {"by": "1", "undone": 1}, {"by": "2", "undone": 0}]}}
    rule = {"probe": "log", "where": [{"field": "undone", "op": "==", "value": 0}]}
    assert spec_holds({**rule, "rows": 2}, state)
    assert not spec_holds({**rule, "rows": 1}, state)
    nobody = {"probe": "log", "where": [{"field": "by", "op": "==", "value": "3"}], "rows": 0}
    assert spec_holds(nobody, state)
    assert not spec_holds(nobody, {"log": {"status": 500, "data": None}})  # a failed read proves nothing


def test_same_items_ignores_order_only():
    assert passes(["b", "a"], "same_items", ["a", "b"])
    for wrong in (["a"], ["a", "b", "b"], "a b", None):
        assert not passes(wrong, "same_items", ["a", "b"])
