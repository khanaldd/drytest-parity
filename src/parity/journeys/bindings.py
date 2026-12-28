"""Match an observed website submission to the same live form, record and units."""
from __future__ import annotations

import re

from .evidence import named_zero, words


# Website field, receipt text, and a full Android action label. Never use element numbers from the website.
OPERATIONS = {
    "inventory": ("New stock amount", r"Stock amount of (.+?) is now (\d+) ([\w -]+?)", "Update amount"),
    "purchase": ("Amount", r"Added (\d+) ([\w -]+?) of (.+?) to stock", "Purchase"),
    "consume": ("Amount", r"Removed (\d+) ([\w -]+?) of (.+?) from stock", "Consume"),
    "transfer": ("Amount", r"Transfer(?:r)?ed (\d+) ([\w -]+?) of (.+?) from .+? to .+", "Transfer"),
}


def in_goal(value, goal):
    return bool(value and len(value) <= 50 and re.fullmatch(r"[\w .'-]+", value)
                and re.search(rf"(?<!\w){re.escape(value)}(?!\w)", goal, re.I))


def field_value(view, field):
    values = [f.get("value") for f in view.get("fields", ()) if f.get("field") == field]
    return values[0] if len(values) == 1 else None


def receipt(event, operation):
    """The receipt authenticates a typed value. A calculated balance is never used as an input."""
    new = set(event["after"].get("messages", ())) - set(event["before"].get("messages", ()))
    pattern = OPERATIONS[operation][1]
    matches = [m.groups() for s in new if (m := re.fullmatch(pattern + r"(?: Undo)?", s, re.I))]
    if len(matches) == 1:
        a, b, c = matches[0]
        return (a, b, c) if operation == "inventory" else (c, a, b)
    return None


def unit_key(text):
    unit = text.casefold().strip()
    if unit.endswith(("xes", "ches", "shes", "sses", "zzes")):
        return unit[:-2]
    return unit if unit.endswith("ss") else unit.removesuffix("s")


def submissions(events, goal):
    """Require contiguous selection, entered value, matching field at submit and new receipt."""
    allowed = set(words(goal))
    allowed.update(str(i) for i, word in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())
                   if word in allowed)
    collected = {}
    for i, (end, event) in enumerate(events):
        op = event["context"]
        action = event.get("action", {})
        if op not in OPERATIONS:
            continue
        field = OPERATIONS[op][0]
        submitted_input = (action.get("kind") == "type" and action.get("submit") is True
                           and action.get("target") == field)
        if not submitted_input and not (action.get("kind") == "click" and re.fullmatch(
                r"ok|save|confirm|update amount|" + op, action.get("target", ""), re.I)):
            continue
        proof = receipt(event, op)
        if not proof:
            continue
        name, amount, unit = proof
        named = in_goal(name, goal) or (name.endswith("s") and in_goal(name[:-1], goal))
        if sum(f.get("field") == field for f in event["before"].get("fields", ())) != 1:
            continue
        submitted_amount = action.get("input") if submitted_input else field_value(event["before"], field)
        submitted_unit = field_value(event["before"], "Quantity unit")
        zero = op == "inventory" and submitted_amount == amount == "0" and named_zero(name, goal)
        if not named or not submitted_unit or (not zero and (amount not in allowed or submitted_amount not in allowed)):
            continue
        if unit_key(submitted_unit) != unit_key(unit):
            # A converted receipt confirms the draft only when the web UI explicitly showed
            # its equivalence. Replay the entered quantity in the original unit, never the total.
            if (op != "purchase" or not in_goal(submitted_unit, goal)
                    or not re.fullmatch(r"[1-9]\d*", submitted_amount or "")
                    or action.get("equivalent", "").casefold() != f"{amount} {unit}".casefold()):
                continue
            amount = submitted_amount
        if submitted_amount != amount:
            continue
        location_field = "To location" if op == "transfer" else "Location"
        picked = location = ""
        typed = amount if submitted_input else ""
        ids = [end]
        for offset, (key, prior) in enumerate(reversed(events[:i]), 1):
            if (prior["context"] != op or int(key[1:]) != int(end[1:]) - offset
                    or prior["after"].get("area") != op):
                break
            act = prior.get("action", {})
            kind, target = act.get("kind"), act.get("target", "")
            if (kind == "type" and act.get("submit")) or kind == "back" or target.casefold() in ("back", "cancel", "discard", "ok", "save", "confirm"):
                break
            if kind == "type" and not target:
                # A named, confirmed Enter submission supplies its own record and quantity.
                # Never infer a location from an unlabeled input or cross a new product search.
                same_count = (op == "inventory" and
                              all(field_value(view, field) == amount and
                                  field_value(view, "Quantity unit") == submitted_unit
                                  for view in (prior["before"], prior["after"])) and
                              any("select a location" in m.casefold() for _, e in events[i-offset:i]
                                  for m in e["after"].get("messages", ())))
                if prior.get("outcome") == "queried" or not (
                        submitted_input and in_goal(act.get("input"), goal) or same_count):
                    break
            if kind == "click" and prior.get("outcome") == "selected" and target.casefold() != name.casefold():
                # A checked requirement is not a switch to another record.
                if not act.get("checked_now") or not any(
                        f.get("field") == target and f.get("checked") is True
                        for f in event["before"].get("fields", ())):
                    break
            if kind == "type" and target == field and not typed:
                typed = act.get("input")
                if typed != amount or field_value(prior["after"], field) != amount:
                    break
                ids.append(key)
            if kind == "select" and target == location_field and not location:
                option = act.get("option", "")
                if (not in_goal(option, goal) or field_value(prior["after"], target) != option
                        or field_value(event["before"], target) != option):
                    break
                location = option
                ids.append(key)
            if kind == "click" and prior.get("outcome") == "selected" and target.casefold() == name.casefold():
                picked = target
                ids.append(key)
                break
        if not picked or not typed:
            continue
        key = (op, picked.casefold())
        # Repeated writes to one record are ambiguous without a further phase identifier.
        if key in collected:
            collected[key] = None
        else:
            collected[key] = dict(id="submission:" + end, operation=op, strength="demonstrated",
                                  evidence_ids=tuple(reversed(ids)), remedy=field, record=picked, value=typed,
                                  unit=submitted_unit, location=location)
    yield from (entry for entry in collected.values() if entry)


def next_count(plan, obs):
    """Use the verified inputs only where the live list shows a unique, different amount in the same unit."""
    if not re.match(r"^Stock overview(?:\s*\||$)", obs.text, re.I):
        return None, None
    if not any(f["id"] == "multiple-records" for f in plan):
        return None, None
    for fact in plan:
        if fact["operation"] != "inventory" or not fact["id"].startswith("submission:"):
            continue
        matches = []
        for row in obs.elements:
            found = re.fullmatch(rf"{re.escape(fact['record'])}\s+(\d+)\s+([\w-]+)", row.name.strip(), re.I)
            if found:
                matches.append((row, found))
        if len(matches) != 1:
            return None, None  # A hidden or duplicate record cannot prove the order.
        row, found = matches[0]
        if unit_key(found[2]) != unit_key(fact["unit"]):
            return None, None
        if int(found[1]) != int(fact["value"]):
            if row.enabled and "click" in row.actions and "type" not in row.actions:
                return fact, row.id
            return None, None
    return None, None


def incomplete_counts(plan):
    """A filtered or ambiguous receipt cannot silently erase a prerequisite of a later bulk step."""
    required = {ref for f in plan if f["id"] == "multiple-records" for ref in f["evidence_ids"]}
    represented = {f["evidence_ids"][-1] for f in plan if f["operation"] == "inventory"
                   and f["id"].startswith("submission:") and f["evidence_ids"]}
    return bool(required - represented)


def counts_done(plan, obs):
    """Every website count is visible on the stock list: one row per record, in the same unit, at the same amount."""
    if incomplete_counts(plan):
        return False
    if not re.match(r"^Stock overview(?:\s*\||$)", obs.text, re.I):
        return False
    for fact in plan:
        if fact["operation"] != "inventory" or not fact["id"].startswith("submission:"):
            continue
        rows = [found for e in obs.elements
                if (found := re.fullmatch(rf"{re.escape(fact['record'])}\s+(\d+)\s+([\w-]+)", e.name.strip(), re.I))]
        if (len(rows) != 1 or unit_key(rows[0][2]) != unit_key(fact["unit"])
                or int(rows[0][1]) != int(fact["value"])):
            return False
    return True


def needs_count_first(plan, edit, obs):
    """Delay settings if the website first adjusted a count that still differs on this detail sheet."""
    for fact in plan:
        if (fact["operation"] != "inventory" or not fact["id"].startswith("submission:")
                or fact["record"].casefold() != edit["record"].casefold()
                or int(fact["evidence_ids"][-1][1:]) >= int(edit["evidence_ids"][0][1:])):
            continue
        match = re.search(r"\|\s*Amount\s*\|\s*(\d+)\s+([\w-]+)\s*(?:\||$)", obs.text, re.I)
        if match and unit_key(match[2]) == unit_key(fact["unit"]) and int(match[1]) != int(fact["value"]):
            return True
    return False


def choice_control(fact, obs):
    """Bind a transferable choice to one empty field on the same, unambiguous named record."""
    names = [e for e in obs.elements if e.enabled and e.name.casefold() == "name" and "type" in e.actions]
    if len(names) != 1 or names[0].focused or names[0].value.casefold() != fact["record"].casefold():
        return None
    label = re.escape(fact["remedy"])
    matching = [e for e in obs.elements if re.fullmatch(label + r"(?:\s+(?:none selected|not set))?", e.name, re.I)]
    if len(matching) != 1:
        return None
    item = matching[0]
    if (not item.enabled or item.focused or item.selected or item.value or "type" in item.actions
            or not set(item.actions).intersection(("click", "select"))):
        return None
    if item.options:
        if sum(str(option).casefold() == fact["value"].casefold() for option in item.options) != 1:
            return None
    elif item.name.casefold() == fact["remedy"].casefold():
        return None  # No evidence that this field is unset.
    return item


def unique_control(obs, label):
    """Only a single enabled control on this screen can be a useful reference."""
    matches = [e for e in obs.elements if e.enabled and "click" in e.actions and "type" not in e.actions
               and any(label.casefold() == text.strip().casefold() for text in (e.name, e.tooltip))]
    return matches[0] if len(matches) == 1 else None


def submission_hint(fact, obs, operation):
    """Align names and unit labels. Never treat a query, stale selection or blank as a completed choice."""
    if operation != fact["operation"] or operation not in OPERATIONS:
        return ""
    products = [e for e in obs.elements if e.name.casefold() == "product" and e.enabled and "type" in e.actions]
    if (len(products) != 1 or products[0].focused or products[0].value.casefold() != fact["record"].casefold()
            or any(e.role == "option" or e.invalid for e in obs.elements)):
        return ""
    amounts = [e for e in obs.elements if e.enabled and "type" in e.actions
               and (m := re.fullmatch(r"Amount in (.+)", e.name, re.I))
               and unit_key(m[1]) == unit_key(fact["unit"])]
    if len(amounts) != 1 or amounts[0].value != fact["value"]:
        return ""
    title = fact["record"]
    location = fact["location"]
    if location:
        label = "To location" if operation == "transfer" else "Location"
        fields = [e for e in obs.elements if e.enabled and "click" in e.actions
                  and e.name.casefold().startswith(label.casefold() + " ")]
        if len(fields) != 1:
            return ""
        if fields[0].name.casefold() != (label + " " + location).casefold():
            return f"The website used {location} for {title} on this form. Check [{fields[0].id}] {label} before saving."
    button_label = OPERATIONS[operation][2]
    button = unique_control(obs, button_label)
    if not button or any(e.enabled and re.search("none selected|not set|choose", e.name, re.I)
                         for e in obs.elements):
        return ""
    return (f"The {fact['record']} amount and unit match the website. "
            f"Check remaining choices. [{button.id}] {button_label} is already visible.")
