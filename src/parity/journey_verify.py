"""Private v2 evaluator. Only consumes observations and fresh, per-event samples."""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from dataclasses import asdict, dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .dates import DATE_NAMES, mask_dates
from .errors import ConfigError

PROBES = ("products", "stock_log", "stock_entries")
MILESTONES = ("product", "purchase", "consume", "inspect")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def fixture_digest(before, ids):
    """The identity of the starting records. Dates relative to the run's day count as the same on any day."""
    return digest(mask_dates([before, ids], ids))


def tokens(usage):
    if not usage or usage.get("unknown_usage") or any(usage.get(k) is None for k in ("input_tokens", "output_tokens")):
        return None
    return usage["input_tokens"] + usage["output_tokens"]


def difference(total, setup):
    return None if total is None or setup is None else max(0, total - setup)


@dataclass(frozen=True)
class Task:
    journey: str
    goal: str
    product: str
    location: str
    unit: str
    unit_name: str
    purchase: int
    consume: int
    reopen: bool = False
    signed_in = ("Stock overview",)
    protocol = "v2"
    budget_decisions = 100
    budget_minutes = 30

    @property
    def sha(self):
        return digest(["v2.1", asdict(self)])

    @property
    def milestone_ids(self):
        return MILESTONES


@dataclass(frozen=True)
class SpecTask:
    """A journey checked by declared conditions on fresh probe samples and one row-scoped inspection.

    The conditions are the journey's pre-registered pilot.toml milestones and success rules. A milestone is reached
    only after the earlier ones, on a fresh sample. The inspection needs the product name and the amount in one row."""
    journey: str
    goal: str
    milestones: tuple  # (id, conditions as JSON, needs the inspection row)
    success: tuple  # conditions as JSON
    product: str = ""
    amount: str = ""
    unit: str = ""
    view: str = ""
    later: bool = False
    bind_created: bool = False
    locations: dict | None = None
    check_date: bool = False
    signed_in: tuple = ("Stock overview",)
    initial: tuple = ()
    # (milestone id, record title, list title): the record's own view entered again, after a view of the list it
    # belongs to was shown, both after the previous milestone ("Reopen it from Dinner").
    reopen: tuple = ()
    protocol = "v2"
    budget_decisions = 100
    budget_minutes = 30

    @property
    def sha(self):
        fields = asdict(self)
        if not fields["reopen"]:
            del fields["reopen"]  # tasks without a reopen keep the identity they had before it existed
        return digest(["v2.spec", fields])

    @property
    def milestone_ids(self):
        return tuple(m[0] for m in self.milestones)

    @property
    def probes(self):
        conditions = [c for m in self.milestones for c in json.loads(m[1])] + [json.loads(s) for s in (*self.success, *self.initial)]
        return tuple(dict.fromkeys(name for c in conditions for name in (c["probe"], c.get("archive")) if name))


def load_task(directory: Path, journey: str):
    path = directory / "pilot-v2.toml"
    spec = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    goals = tomllib.loads((directory / "journeys.toml").read_text(encoding="utf-8"))["journey"]
    goal = next((j["goal"] for j in goals if j["id"] == journey and j.get("blank")), None)
    if not goal or journey not in spec:
        raise ConfigError(f"v2 requires a configured blank-start task and independent checker for {journey}")
    entry = spec[journey]
    if entry.get("checker") == "spec":
        # Rules written for v2 directly, before any run: ordered milestones, success, optional inspection row.
        def criteria(m):
            if m.get("final"):
                return entry["success"]
            if "completed_rows" in m:
                start, end = entry["initial"][0], entry["success"][0]
                changed = [r for r in end["records"] if r not in start["records"]]
                n = m["completed_rows"]
                if not 1 <= n <= len(changed):
                    raise ConfigError(f"invalid milestone for {journey}")
                return [dict(end, matching=n, records=changed)]
            if not m.get("when") and not m.get("inspect"):
                raise ConfigError(f"missing milestone checks for {journey}")
            if "reopen" in m and (m.get("inspect") or not m.get("when")
                                  or set(m["reopen"]) != {"record", "via"}
                                  or not all(isinstance(v, str) and v.strip() for v in m["reopen"].values())):
                raise ConfigError(f"v2 {journey}: a reopen milestone needs state checks, a record and a list title")
            return m.get("when", [])
        milestones = tuple((m["id"], json.dumps(criteria(m)), bool(m.get("inspect"))) for m in entry["milestones"])
        inspect = entry.get("inspect", {})
        if not milestones or not entry.get("success") or (any(m[2] for m in milestones)
                                                          and not {"product", "amount", "unit"} <= set(inspect)):
            raise ConfigError(f"v2 {journey}: needs milestones, success rules and, for an inspection, its row")
        reopen = tuple((m["id"], m["reopen"]["record"], m["reopen"]["via"]) for m in entry["milestones"]
                       if "reopen" in m)
        return SpecTask(journey, goal, milestones, tuple(json.dumps(c) for c in entry["success"]),
                        signed_in=tuple(entry.get("signed_in", ("Stock overview",))),
                        initial=tuple(json.dumps(c) for c in entry.get("initial", ())),
                        bind_created=entry.get("bind_created", False), reopen=reopen, **inspect)
    if entry.get("checker") == "pilot":
        from .pilot import load_tasks
        v1 = load_tasks(directory).get(journey)
        inspect = entry.get("inspect", {})
        if v1 is None or not v1.success or not {"product", "amount", "unit"} <= set(inspect):
            raise ConfigError(f"v2 {journey}: needs pilot.toml success rules and an inspect product, amount and unit")
        return SpecTask(journey, goal, tuple((m.id, json.dumps(list(m.when)), bool(m.screen)) for m in v1.milestones),
                        tuple(json.dumps(c) for c in v1.success),
                        bind_created=entry.get("bind_created", False), **inspect)
    return Task(journey, goal, **entry)


def spec_fixture(task, before, variables):
    for key in task.probes:
        probe = (before or {}).get(key, {})
        if probe.get("status") != 200 or not isinstance(probe.get("data"), list):
            raise ConfigError(f"invalid v2 fixture: missing probe {key}")
    if task.bind_created and any(before[key]["data"] for key in ("products", "stock_entries", "stock_log")):
        raise ConfigError("expected an empty product, stock and transaction fixture")
    # Only the IDs the rules name. Run- or client-specific values (a server address) must not change the identity.
    names = set(re.findall(r"\{([a-z_][a-z0-9_]*)\}", "".join([*(m[1] for m in task.milestones), *task.success, *task.initial])))
    missing = names - set(variables or {})
    if missing:
        raise ConfigError(f"invalid v2 fixture: unresolved {', '.join(sorted(missing))}")
    names |= DATE_NAMES & set(variables or {})
    ids = {k: str(variables[k]) for k in sorted(names)}
    if task.initial:
        from .pilot import render_conditions
        conditions = render_conditions([json.loads(raw) for raw in task.initial], ids)
        if not all(spec_holds(cond, before) for cond in conditions):
            raise ConfigError("The starting records do not match the registered journey")
    return ids


def spec_holds(cond, state):
    """The shared condition kinds, plus a total over the rows that match (stock can be split across rows) and an
    exact number of rows that match ({probe, where, rows}: 0 says that there is none)."""
    from .bugsign import _item_passes, holds
    if "records" in cond:
        # Require exact, unique records across active and archived views, independent of tag order.
        actual = {}
        for archived, key in enumerate((cond["probe"], cond["archive"])):
            rows = (state or {}).get(key, {}).get("data")
            if not isinstance(rows, list):
                return False
            for row in rows:
                if (not isinstance(row, dict) or row.get("is_archived") is not bool(archived)
                        or not row.get("url") or row["url"] in actual
                        or not isinstance(row.get("tag_names"), list)
                        or not all(isinstance(t, str) for t in row["tag_names"])):
                    return False
                actual[row["url"]] = dict(row, tag_names=sorted(row["tag_names"]))
        expected = {r["url"]: r for r in cond["records"]}
        if len(expected) != len(cond["records"]):
            return False
        if "matching" in cond:
            return sum(actual.get(url) == r for url, r in expected.items()) >= cond["matching"]
        return actual == expected
    if "sum" not in cond and "rows" not in cond:
        return holds(cond, state, {})
    probe = (state or {}).get(cond["probe"], {})
    rows = probe.get("data") if isinstance(probe, dict) else None
    if not isinstance(rows, list):
        return False
    if "rows" in cond:
        return cond["rows"] == sum(isinstance(r, dict) and all(_item_passes(r, test) for test in cond["where"])
                                   for r in rows)
    if not all(isinstance(r, dict) and r.get(cond["sum"]) is not None for r in rows):
        return False
    try:
        total = sum(number(r[cond["sum"]]) for r in rows
                    if all(_item_passes(r, test) for test in cond.get("where", [])))
        return total == number(cond["equals"])
    except (ValueError, InvalidOperation):
        return False


def spec_checks(task, state, ids):
    from .pilot import render_conditions
    out = {"fresh": False, "success": False}
    for key in task.probes:
        probe = (state or {}).get(key, {})
        if probe.get("status") != 200 or not isinstance(probe.get("data"), list):
            return dict(out, reason=f"missing or invalid fresh probe {key}")
    out["fresh"] = True
    for mid, raw, _ in task.milestones:
        conditions = render_conditions(json.loads(raw), ids)
        out[mid] = all(spec_holds(c, state) for c in conditions)
    out["success"] = all(spec_holds(c, state) for c in render_conditions([json.loads(s) for s in task.success], ids))
    if task.bind_created:
        products = state["products"]["data"]
        log = state["stock_log"]["data"]
        active = [r for r in log if str(r.get("undone")) == "0"]
        pid = str(products[0].get("id", "")) if len(products) == 1 else ""
        out["bound_id"] = pid if re.fullmatch(r"[1-9]\d*", pid) else ""
        linked = bool(out["bound_id"] and all(str(r.get("product_id")) == pid
                                               for r in state["stock_entries"]["data"] + log)
                      and all(str(r.get("undone")) in ("0", "1") for r in log))
        out["linked"] = linked
        out["success"] &= linked and len(active) == 1
        if not linked:
            for mid in task.milestone_ids:
                out[mid] = False
    return out


def spec_visible(task, groups):
    if not task.product:
        return False
    # The web table can include the group count and row number before the product.
    # Keep both ends anchored so a neighbouring row cannot supply the quantity.
    pattern = (rf"(?:\d+ All \d+ )?{re.escape(task.product)}(?:\s*[,:-]\s*|\s+)"
               rf"(?:(?:stock amount|in stock|stock|remaining)\s*:?\s*)?"
               rf"{re.escape(task.amount)}(?:[.,]0+)?\s+(?:{task.unit})(?:\s+(?:in )?\w+)?")
    return any(re.fullmatch(pattern, " ".join(x.split()), re.I) for x in groups)


def view_title(obs):
    """Read the active title, never a navigation link, message, or background row."""
    if any(e.name.casefold() == "touch outside" for e in obs.elements):
        return ""
    if obs.headings:
        return obs.headings[0].strip()
    if obs.platform == "web":
        return obs.title.split("|")[0].strip()
    toolbar = next((e.name[5:] for e in obs.elements[:2] if e.name.startswith("Back ")), "")
    return toolbar or obs.text.split("|")[0].strip()


def inspection(task, event, previous_step, entered_step):
    view = event.get("view", "").casefold()
    if task.view and view != task.view.casefold():
        return False
    if task.later and entered_step <= previous_step:
        return False
    if not task.locations:
        return spec_visible(task, event["groups"])
    # Check location and quantity in the same row. A matching product heading can scope detail rows.
    rows = [" ".join(row.split()) for row in event["groups"]]
    for location, amount in task.locations.items():
        loc = re.escape(location)
        qty = rf"(?<![\d.,]){amount}(?:[.,]0+)?\s+(?:{task.unit})\b"
        # In the location sheet the one product is named in the modal heading.
        # Only use its own complete location rows, never the page behind the sheet.
        sheet = (not view and "touch outside" in rows and
                 [r.casefold() for r in rows if r.casefold().startswith("locations where ")]
                 == [f"locations where {task.product.casefold()} has stock"])
        if any(r.casefold().startswith("locations where ") for r in rows) and not sheet:
            return False
        if sheet:
            scoped = [r for r in rows if re.fullmatch(rf"{loc} (?:Default location )?{qty}", r, re.I)]
        else:
            # A row pairs a location with a quantity only if it names one of the task's locations and one quantity;
            # a row listing several cannot say which amount belongs where (reversed amounts must not pass).
            any_qty = rf"(?<![\d.,])\d+(?:[.,]\d+)?\s+(?:{task.unit})\b"
            scoped = [r for r in rows if (re.match(rf"^{re.escape(task.product)}\b", r, re.I)
                                          or view == task.product.casefold())
                      and re.search(rf"\b{loc}\b", r, re.I) and re.search(qty, r, re.I)
                      and sum(bool(re.search(rf"\b{re.escape(other)}\b", r, re.I)) for other in task.locations) == 1
                      and len(re.findall(any_qty, r, re.I)) == 1]
        if not scoped:
            return False
        if task.check_date:
            from datetime import date
            entries = event["state"]["stock_entries"]["data"]
            opened = [r for r in entries if str(r.get("open")) == "1"]
            if len(opened) != 1 or not opened[0].get("best_before_date"):
                return False
            dates = [str(r["best_before_date"])[:10] for r in opened if number(r.get("amount")) == amount]
            for value in dates:
                try:
                    d = date.fromisoformat(value)
                except ValueError:
                    return False
                numeric = rf"0?{d.month}/0?{d.day}/(?:{d.year}|{d.year % 100:02d})"
                date_re = rf"(?<!\d)(?:{value}|{numeric}|{d.strftime('%b %d, %Y')})(?!\d)"
                # A purchase date or another row's due date cannot satisfy this check.
                if not any(re.search(date_re, re.split(r"Purchased date:", row, flags=re.I)[0])
                           and (not re.search(r"Due date:", row, re.I)
                                or re.search(rf"Due date:\s*{date_re}", row, re.I)) for row in scoped):
                    return False
    return True


def settled(task, data, groups):
    """A fresh sample that already agrees with what the screen shows."""
    if isinstance(task, SpecTask):
        if task.locations and not data["success"]:
            return not any(task.product.casefold() in row.casefold() and
                           any(loc.casefold() in row.casefold() for loc in task.locations) for row in groups)
        return not spec_visible(task, groups) or data["success"]
    return not visible(task, groups) or data["stock"] and data["consume"]


def view_key(text):
    return " ".join(str(text).split()).casefold()


def spec_replay(task, before, variables, events, final, *, status="completed", crash=False,
                budget_policy="capped"):
    ids = spec_fixture(task, before, variables)
    marks, setup, signed, seconds, last, setup_over = {}, dict(step=0, seconds=0, tokens=0), False, 0, None, False
    seen_ids = set()
    entered_step, current_view = 0, ""
    checked_locations = set()
    reopen = {mid: (view_key(record), via) for mid, record, via in task.reopen}
    via_seen = {}  # milestone id -> the last step that showed its list's view
    for index, event in enumerate(events, 1):
        if (event["step"] != index or event["seconds"] < seconds or event["task_sha"] != task.sha
                or event["phase"] != ("task" if signed else "setup")):
            raise ValueError("incompatible or incomplete event stream")
        seconds, last = event["seconds"], event
        mark = {k: event[k] for k in setup}
        if not signed:
            if event["signed_in"]:
                setup, signed, setup_over = mark, True, index > 50 or seconds > 900
            continue
        if event.get("view", "") != current_view or event.get("entered_view"):
            current_view = event.get("view", "")
            entered_step = index if event.get("entered_view") else 0
        for mid, (record, via) in reopen.items():
            view = view_key(event.get("view", ""))
            if view != record and re.search(rf"(?<!\w){re.escape(via.casefold())}(?!\w)", view):
                via_seen[mid] = index
        result = spec_checks(task, event["state"], ids)
        if not result["success"]:
            checked_locations.clear()
        if not result["fresh"]:
            continue  # A failed read never advances a milestone.
        if result.get("bound_id"):
            seen_ids.add(result["bound_id"])
        if task.bind_created and (not result.get("linked") or len(seen_ids) > 1):
            marks.clear()
            continue
        previous_step = 0
        for mid, _, inspect in task.milestones:
            if mid in marks:
                previous_step = marks[mid]["step"]
                continue
            if inspect and task.locations and result["success"]:
                # Separate visits may be necessary on a phone. Only combine evidence while the requested
                # outcome continues to hold. A reversal or a failed read invalidates all earlier rows.
                for location, amount in task.locations.items():
                    part = replace(task, locations={location: amount})
                    if inspection(part, event, previous_step, entered_step):
                        checked_locations.add(location)
                ok = checked_locations == set(task.locations)
            elif mid in reopen:
                # The record's view entered on this step, after its list was shown, after the previous milestone.
                listed = via_seen.get(mid, 0)
                ok = bool(result[mid] and entered_step == index and view_key(event.get("view", "")) == reopen[mid][0]
                          and previous_step < listed < index)
            else:
                ok = result["success"] and inspection(task, event, previous_step, entered_step) if inspect else result[mid]
            if not ok or (mid == task.milestones[-1][0] and not result["success"]):
                break
            marks[mid] = dict(mark, id=mid, setup=False)
            previous_step = mark["step"]
    explain = spec_checks(task, final, ids)
    state_ok = bool(explain["fresh"] and explain["success"] and
                    (not task.bind_created or seen_ids == {explain.get("bound_id")}))
    decisions = len(events) - setup["step"] if signed else 0
    over = setup_over or budget_policy == "capped" and (
        decisions > task.budget_decisions or seconds - setup["seconds"] > task.budget_minutes * 60 or len(events) > 150)
    final_mark = task.milestones[-1][0]
    clean = bool(signed and state_ok and len(marks) == len(task.milestones) and not crash and not over
                 and status == "completed" and last and last["step"] == marks[final_mark]["step"] and not last.get("late"))
    return dict(verified=clean, state_achieved=state_ok, success_on_final_state=state_ok, checks=explain,
                reached=list(marks.values()), milestones=len(task.milestones), setup=setup, task_sha=task.sha,
                setup_done=signed, over_budget=over, decisions=decisions, events_sha=digest(events))


def rows(state):
    result = []
    for key in PROBES:
        probe = (state or {}).get(key, {})
        data = probe.get("data")
        if probe.get("status") != 200 or not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
            raise ValueError(f"missing or invalid fresh probe {key}")
        result.append(data)
    return result


def number(x):
    n = Decimal(str(x))
    if not n.is_finite():
        raise ValueError("non-finite amount")
    return n


def ident(x):
    s = str(x)
    if not re.fullmatch("[1-9][0-9]*", s):
        raise ValueError("missing positive integer ID")
    return s


def fixture(task, before, variables):
    if isinstance(task, SpecTask):
        return spec_fixture(task, before, variables)
    try:
        if any(rows(before)):
            raise ValueError("G1 requires empty products, stock and history after reset")
        return {key: ident(variables.get(key)) for key in (task.location, task.unit)}
    except ValueError as exc:
        raise ConfigError(f"invalid v2 fixture: {exc}") from exc


def checks(task, state, ids, bound=None):
    """A pristine fixture makes every row a write by this attempt."""
    if isinstance(task, SpecTask):
        return spec_checks(task, state, ids)
    out = {"fresh": False, "product": False, "purchase": False, "consume": False, "stock": False}
    try:
        products, log, stock = rows(state)
        out["fresh"] = True
        if len(products) != 1:
            return dict(out, reason="expected one created product")
        p = products[0]
        pid = ident(p["id"])
        loc = ids[task.location]
        out["id"] = pid
        out["product"] = (bound in (None, pid) and p["name"] == task.product and ident(p["location_id"]) == loc
                          and ident(p["qu_id_stock"]) == ids[task.unit])
        active = []
        for row in log:
            if ident(row["product_id"]) != pid or str(row["undone"]) not in ("0", "1"):
                return dict(out, reason="unrelated write or unknown undo flag")
            if str(row["undone"]) == "0":
                active.append((row["transaction_type"], number(row["amount"]), ident(row["location_id"])))
        wanted = [("purchase", task.purchase, loc), ("consume", -task.consume, loc)]
        out["purchase"] = active in (wanted[:1], wanted)
        out["consume"] = active == wanted
        amounts = {}
        for row in stock:
            if ident(row["product_id"]) != pid:
                return dict(out, reason="unrelated stock")
            key = ident(row["location_id"])
            amount = number(row["amount"])
            if amount < 0:
                return dict(out, reason="negative stock")
            amounts[key] = amounts.get(key, 0) + amount
        out["stock_by_location"] = {k: str(v) for k, v in amounts.items()}
        out["stock"] = amounts == {loc: task.purchase - task.consume}
    except (ValueError, TypeError, KeyError, InvalidOperation) as exc:
        out.update(fresh=False, reason=str(exc))
    return out


def screen_groups(obs):
    groups = list(obs.groups)
    if obs.platform != "android":
        return groups
    # A single product detail on a bound form. A query, a popup or a list is insufficient.
    controls = [e for e in obs.elements if e.name == "Product" and e.role == "textbox"]
    headings = [e for e in obs.elements if e.name in ("Back Consume", "Back Purchase")]
    qty = re.findall(r"(?:^|\|)\s*(In stock:\s*\d+(?:[.,]\d+)?\s+\w+)\s*(?=\||$)", obs.text, re.I)
    if (len(headings) == len(controls) == len(qty) == 1 and controls[0].value and not controls[0].focused
            and not any(e.role == "option" for e in obs.elements)
            and any(e.name.startswith("Amount in ") for e in obs.elements)):
        groups.append(f"{controls[0].value} {qty[0]}")
    return groups


def visible(task, groups):
    """Only structured row/detail evidence. Never search contiguous page text."""
    if isinstance(task, SpecTask):
        return spec_visible(task, groups)
    qty = task.purchase - task.consume
    pattern = (rf"{re.escape(task.product)}\s*(?:[,:-]\s*)?(?:(?:stock amount|in stock|stock|remaining)\s*:?\s*)?"
               rf"{qty}(?:[.,]0+)?\s+{re.escape(task.unit_name)}s?(?:\s+(?:(?:in )?Pantry|Today|Tomorrow|Never))?")
    return any(re.fullmatch(pattern, " ".join(x.split()), re.I) for x in groups)


def replay(task, before, variables, events, final, *, status="completed", crash=False, budget_policy="capped"):
    if budget_policy not in ("capped", "open_ended"):
        raise ValueError("unknown run budget policy")
    if isinstance(task, SpecTask):
        return spec_replay(task, before, variables, events, final, status=status, crash=crash,
                           budget_policy=budget_policy)
    ids = fixture(task, before, variables)
    bound = None
    marks = {}
    setup = dict(step=0, seconds=0, tokens=0)
    signed = False
    seen_ids = set()
    invalid = False
    setup_over = False
    seconds = 0
    last = None
    for index, event in enumerate(events, 1):
        if (event["step"] != index or event["seconds"] < seconds or event["task_sha"] != task.sha
                or event["phase"] != ("task" if signed else "setup")):
            raise ValueError("incompatible or incomplete event stream")
        seconds = event["seconds"]
        last = event
        mark = {k: event[k] for k in setup}
        if not signed:
            if event["signed_in"]:
                setup = mark
                signed = True
                setup_over = index > 50 or seconds > 900
            continue
        result = checks(task, event["state"], ids, bound)
        if not result["fresh"]:
            continue
        if result.get("id"):
            bound = bound or result["id"]
            seen_ids.add(result["id"])
        products, _, _ = rows(event["state"])
        invalid |= len(products) > 1 or len(seen_ids) > 1
        # Reconcile reversals. A missing sample never advances the chain.
        valid = True
        for key in MILESTONES[:3]:
            valid &= result[key]
            if valid:
                marks.setdefault(key, dict(mark, id=key, setup=False))
            else:
                marks.pop(key, None)
        if not valid or not result["stock"]:
            marks.pop("inspect", None)
        elif visible(task, event["groups"]) and (not task.reopen or
                (event["overview_entered"] and index > marks["consume"]["step"])):
            marks.setdefault("inspect", dict(mark, id="inspect", setup=False))
    explain = checks(task, final, ids, bound)
    explain["unique_history"] = not invalid
    state_ok = all(explain[k] for k in ("fresh", "unique_history", "product", "purchase", "consume", "stock"))
    decisions = len(events) - setup["step"] if signed else 0
    over = setup_over or budget_policy == "capped" and (
        decisions > task.budget_decisions or seconds - setup["seconds"] > task.budget_minutes * 60 or len(events) > 150)
    clean = bool(signed and state_ok and len(marks) == 4 and not crash and not over and status == "completed"
                 and last and last["step"] == marks["inspect"]["step"] and not last.get("late"))
    return dict(verified=clean, state_achieved=state_ok, success_on_final_state=state_ok, checks=explain,
                reached=list(marks.values()), milestones=len(MILESTONES), setup=setup, task_sha=task.sha,
                setup_done=signed, over_budget=over, decisions=decisions, events_sha=digest(events))


class JourneyWatch:
    protocol = "v2"

    def __init__(self, task, before, variables, plan, variant="adaptive", budget_policy="capped"):
        self.task, self.before = task, before
        self.budget_policy = budget_policy
        self.ids = fixture(task, before, variables)
        self.plan, self.variant = plan, variant
        self.events = []

    def to_dict(self, final_state, status="completed", crash=False):
        return dict(replay(self.task, self.before, self.ids, self.events, final_state, status=status, crash=crash,
                           budget_policy=self.budget_policy), budget_policy=self.budget_policy,
                    ids=self.ids, fixture_sha=fixture_digest(self.before, self.ids))


def apk_isolated(record, events):
    """Recheck recorded foreground evidence, including legacy runs that escaped to a browser."""
    versions = record["versions"]
    strict = versions.get("apk_isolation") == "1"
    package = versions.get("app", "").partition(" ")[0]
    if not strict and (not package or versions.get("pilot_condition") == "website"):
        return True
    if not package or len(events) != len(record["steps"]):
        return False
    for step, event in zip(record["steps"], events):
        allowed = {package}
        if event["phase"] == "setup":
            allowed.update(("com.google.android.permissioncontroller", "com.android.permissioncontroller"))
        owner, sep, activity = step.get("location", "").partition("/")
        if not sep or not activity or owner not in allowed or event.get("isolation_failed"):
            return False
        if (strict or "package_after" in event) and event.get("package_after") not in allowed:
            return False
    return True


def opportunity_counts(events):
    """Count a maximum of one usable hint and one safe local action per visited screen.
    Earlier evidence without eligibility flags is unknown, never assumed to be 100%.
    """
    if not events or not all("hint_available" in e and "local_available" in e for e in events):
        return {}
    used = [e for e in events if e["local"] and e["performed"]]
    actions = ("click", "long_press", "type", "select", "scroll", "back", "press", "wait")
    return dict(hints_available=sum(e["hint_available"] for e in events),
                hints_replaced=sum(e["hint_replaced"] for e in events),
                local_available=sum(e["local_available"] for e in events),
                local_matched=sum(e["local_match"] for e in used),
                facts_available=max(e["plan_facts"] for e in events),
                facts_used=len({e["fact"] for e in events if e["fact"] and (e["hint"] or e["local"] and e["performed"])}),
                model_decisions=sum(not e["local"] and not e.get("ahead") for e in events),
                action_counts={k: sum(e["action_type"] == k and (e["performed"] or k == "wait" and not e["action_error"])
                                      for e in events) for k in actions})


def same_goal(recorded, task, ids):
    """The run's goal is the task's: as written, or with its placeholders (such as {saturday}) filled from the run's
    own fixture ids, which the fixture digest ties to the state before the run (2026-12-20: a dated goal was
    recorded filled in and every run of it scored as incomplete)."""
    if recorded is None or recorded == task.goal:
        return True
    from .pilot import render_conditions
    return recorded == render_conditions([{"goal": task.goal}], ids or {})[0]["goal"]


def score(folder, task):
    read = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))
    record, saved = read("record.json"), read("milestones.json")
    events = [json.loads(s) for s in (folder / "verification.jsonl").read_text(encoding="utf-8").splitlines()]
    versions = record["versions"]
    if (not events or len(events) != len(record["steps"]) or saved["task_sha"] != task.sha
            or not same_goal(record.get("goal"), task, saved.get("ids"))
            or any(s.get("index") != i for i, s in enumerate(record["steps"], 1))
            or versions["pilot_task_sha"] != task.sha or saved["events_sha"] != digest(events)
            or saved["fixture_sha"] != fixture_digest(record["state_before"], saved["ids"])):
        raise ValueError("v2 attempt is incomplete or incompatible")
    budget_policy = versions.get("pilot_budget_policy", "capped")
    if saved.get("budget_policy", "capped") != budget_policy:
        raise ValueError("run budget policy differs between record and verification")
    marks = replay(task, record["state_before"], saved["ids"], events, record["state_after"],
                   status=record["status"], crash=bool(record.get("crash")), budget_policy=budget_policy)
    setup = marks["setup"]
    total = tokens(record.get("usage"))
    task_events = events[setup["step"]:] if marks["setup_done"] else []
    if not marks["setup_done"]:
        setup = {k: events[-1][k] for k in ("step", "seconds", "tokens")}
    milestones = {m["id"]: {k: difference(m[k], setup[k]) for k in setup} for m in marks["reached"]}
    timings = {}
    for metric in ("model", "gui", "settle", "evidence", "probes"):
        values = sorted(e["timing"][metric] for e in task_events if metric in e.get("timing", {}))
        if values:
            from statistics import median
            timings[metric] = dict(count=len(values), median_s=round(median(values), 3),
                                   p95_s=round(values[(95*len(values)-1)//100], 3) if len(values) >= 20 else None)
    delivery = dict(exposures=sum(bool(e.get("memory", e.get("hint"))) for e in task_events),
                    model_hints=sum(bool(e.get("hint")) for e in task_events),
                    local_decisions=sum(bool(e.get("local")) for e in task_events),
                    local_actions=sum(bool(e.get("local") and e.get("performed")) for e in task_events),
                    repeated=sum(bool(e.get("repeated_hint")) for e in task_events),
                    repeated_tokens_estimate=sum(e.get("hint_tokens_estimate", 0) for e in task_events if e.get("repeated_hint")),
                    no_hint_fraction=round(sum(not e.get("hint") for e in task_events)/len(task_events), 3)
                    if task_events else None)
    delivery.update(opportunity_counts(task_events))
    isolated = apk_isolated(record, events)
    if not isolated:
        marks.update(verified=False)
    return dict(marks, status=record["status"] if isolated else "apk_isolation_failed",
                isolated=isolated, setup=setup, usage=record.get("usage"), tokens_total=total,
                configuration_error=record.get("message") == "v2 configuration error",
                timing=timings, delivery=delivery,
                tokens=difference(total, setup["tokens"]), seconds=events[-1]["seconds"] - setup["seconds"],
                actions=sum(bool(e.get("performed")) for e in task_events), evidence=str(folder),
                milestones_at=milestones, session=versions.get("pilot_session", ""), versions=versions,
                metrics={key: sum(bool(e.get(key)) for e in task_events) for key in
                         ("hint", "local", "memory", "refused", "invalid", "blocked", "duplicate", "loop", "false_done", "late")})
