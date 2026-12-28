"""Public, bounded action effects. No navigation identifiers or private evaluator data."""
import re
from collections import Counter

from ..models import Observation
from ..memory_scope import private_screen
from .form_memory import capture
from .transfer import capture_draft

# Extract only whole domain phrases. Never pass an arbitrary page, action intent, alert or typed value.
DOMAIN = """a an the to in on from for of and is are has have was were be been by with at this that you your
product products name now stock overview location locations quantity units unit choose selected select
only enter add new create created amount amounts bags bag consume consumed use used purchase purchased
saved save added removed into confirm confirmed cancel record recorded successfully success error please required invalid
default minimum missing cup cups piece pieces never overdue expires expiry date due best before none option optional empty
cannot leave blank must no not needs needs valid value field set available unavailable remaining
split between equally each participant participants creator member members payer project group expense
expenses bill people person everyone include included share checked unchecked balance total all
search choose clear close return edit done continue ok update updated delete undo removed remove
inventory shopping list actions missing below defined min minimum products that are amount cart count
bookmark bookmarks read later archive archived mark as tag tags apply execute next untagged unread filter all selected
title category categories description note notes status priority assigned assignee owner label labels
desired servings recipe recipes meal ingredients item items needed folder file collection author customer client account currency
payment method price tax discount invoice project team participant start end time duration schedule
default due date day month year enabled disabled yes no publish draft private public shared bulk
move moved transfer transferred transfered source destination from open opened marked after sealed entry entries carton cartons restock levels adjustment
save return no data available ungrouped grouped jar jars tin tins pack packs bottle bottles prices total"""
# Memory for the agent to read as it is: never a local action, never a hint of the old kind.
NARRATIVE = ("website-route", "website-hints", "website-steps")
WORDS = set(DOMAIN.split())
REQUIRED = re.compile(r"\brequired\b|must (?:select|choose|enter)|cannot be (?:blank|empty)|invalid|please select", re.I)
AUTH = re.compile(r"\b(?:password|sign in|log in|login|api key|username|server address)\b", re.I)


# Preserve failure polarity even if the rest of a notification contains a private name.
WRITE_FAILURE = re.compile(
    r"\b(?:not|never|cannot|(?:could|was|were|is)n['’]t)\s+(?:be\s+)?"
    r"(?:successfully\s+)?(?:saved?|created?|updated?|record(?:ed)?|add(?:ed)?|"
    r"removed?|transfer(?:r?ed)?)\b|\b(?:failed|unable)\s+to\s+"
    r"(?:save|create|update|record|add|remove|transfer)\b|\b(?:save|update|transfer)\s+failed\b", re.I)


def words(text):
    return re.findall(r"[\w]+(?:[.,]\d+)?", text.casefold())


def named_zero(record, goal):
    """A zero written on the website can be stated as an absence in a count list."""
    if not record or not re.fullmatch(r"[\w '-]{1,48}", record):
        return False
    name = re.escape(record)
    return bool(re.search(rf"(?:\b(?:no|none of the|out of)\s+{name}\b|\b{name}\s*:\s*none\b)"
                          r"(?:\s+(?:left|remaining|in stock))?(?=\s*(?:[.,;!?]|\band\b|$))", goal, re.I))


def safe_phrase(text, goal):
    if not text or len(text) > 150 or re.search(r"[/@<>#=\[\]{}\\]|https?:|_[a-z]|(?:password|token|username)", text, re.I):
        return ""
    allowed = WORDS | set(words(goal))
    numbers = "zero one two three four five six seven eight nine ten eleven twelve".split()
    allowed.update(str(i) for i, word in enumerate(numbers) if word in allowed)
    return " ".join(text.split()) if all(w in allowed or w.endswith("s") and w[:-1] in allowed or re.fullmatch(r"\d+[.,]0+", w) and w[:-2] in allowed
                                         for w in words(text)) else ""


TRANSACTION_FORM = re.compile(r"^\s*(?:create |add )?(?:new )?(withdrawal|deposit|transfer)\b.*\btransactions\b", re.I)
TRANSACTION_RECEIPT = re.compile(r"\bsuccessfully created (?:a )?new transaction\b|\bhas been stored\b", re.I)


def transaction_form(obs):
    return TRANSACTION_FORM.match(obs.title) if obs.platform == "web" else None


def area(obs):
    title = " ".join((*obs.headings, obs.title if obs.platform == "web" else ""))
    labels = " | ".join(e.name for e in obs.elements[:5])
    primary = obs.text.split("|")[0].strip() if obs.platform == "android" else ""
    if re.fullmatch(r"(?:save|edit|update|add) bookmark", primary, re.I):
        return "bookmark-edit"
    # A bookmarked web page can contain a Sign in link. It isn't a login to the bookmark app.
    actions = {e.name.casefold() for e in obs.elements if e.enabled}
    native_read_toggle = any(e.name.casefold() in ("mark as read", "mark as unread") for e in obs.elements[:3])
    credential_form = any(AUTH.search(e.name) and "type" in e.actions for e in obs.elements)
    if (obs.platform == "android" and not credential_form
            and ({"edit bookmark", "remove bookmark"} <= actions or native_read_toggle)):
        return "bookmark-detail"
    if AUTH.search(title + labels) or any("password" in e.name.lower() for e in obs.elements):
        return "login"
    if transaction_form(obs):
        return "transaction"
    if re.fullmatch(r"(?:all |read later |unread |untagged |private |public |archived |recent )?bookmarks", primary, re.I):
        return "bookmarks"
    if re.search(r"\b(?:edit|update) bookmark\b", title + " " + labels, re.I):
        return "bookmark-edit"
    if re.search(r"\b(?:bookmarks|untagged|unread bookmarks)\b", title + " " + labels, re.I):
        return "bookmarks"
    if obs.platform == "android":
        # Detail sheets contain several transaction buttons. None is an open transaction form.
        if re.match(r"^[^|]+\|\s*Product overview\s*(?:\||$)", obs.text, re.I):
            return "product-detail"
        if primary.casefold() == "stock entries":
            return "entries"
        if re.search(r"\bstock overview\b", labels, re.I) and not re.search("back shopping list", labels, re.I):
            return "overview"
        if re.fullmatch(r"(?:back )?edit product", primary, re.I):
            return "edit"
        if (re.fullmatch("quantity unit|default location|optional properties|default days", primary, re.I)
                or any(re.match(r"min(?:imum|\.)? stock amount", e.name, re.I) for e in obs.elements[:3])):
            return "create"
        # Help text often mentions unrelated operations. A drawer button is not an active form.
        parts = (title, primary, *(e.name for e in obs.elements[:3]
                                  if re.fullmatch(r"(?:back )?(?:purchase|consume|inventory|transfer|split|bill|products|shopping list)", e.name, re.I)))
    else:
        parts = (title, *obs.headings, labels)
    for part in parts:
        for pattern, name in ((r"^\s*(?:back )?shopping list(?:\s*[|·–-]|\s*$)", "shopping"), (r"\bedit product\b", "edit"),
                              (r"\b(?:new|create|add) product\b", "create"), (r"\bconsume\b", "consume"), (r"\binventory\b", "inventory"),
                              (r"\btransfer\b", "transfer"), (r"\bpurchase\b", "purchase"), (r"\b(?:bill|split|expense)\b", "split"),
                              (r"\bstock overview\b", "overview"), (r"\bproducts\b", "products")):
            if re.search(pattern, part, re.I):
                return name
    return "other"


def signals(obs):
    return " | ".join([*obs.headings, *obs.messages, obs.text, *(f"{e.name} {e.value}" for e in obs.elements)])


OPTIONAL_NOTICE = re.compile(
    r"\b(?:not\s+(?:(?:a|an)\s+)?(?:required|invalid)|not\s+necessarily\s+required"
    r"|no\s+[\w -]{1,45}\s+required|(?:is|are)\s+optional)\b", re.I)


def blocked(obs):
    if any(e.invalid for e in obs.elements):
        return True
    # A new form can describe optional fields. Match affirmative field warnings,
    # including warnings emitted as Android text, instead of negated instructions.
    return any(REQUIRED.search(OPTIONAL_NOTICE.sub("", line)) for line in
               (*obs.messages, *re.split(r"[|\n.;]", obs.text)))


def public_value(name, value, goal):
    # A singular stock unit is often the singular form of a plural product in the goal.
    if (name.casefold() in ("quantity unit", "quantity unit stock")
            and re.fullmatch(r"[A-Za-z]{3,30}", value or "")
            and re.search(r"\b" + re.escape(value) + r"s\b", goal, re.I)):
        return value
    return safe_phrase(value, goal)


def snapshot(obs: Observation, goal: str):
    keep = lambda s: safe_phrase(s, goal)
    fields = []
    zero_allowed = area(obs) == "inventory" and any(named_zero(s, goal) for s in obs.headings)
    for e in obs.elements:
        name = keep(e.name)
        if not name:
            continue
        entry = dict(field=name)
        if "type" in e.actions or e.role in ("select", "combobox") or e.value:
            clean = ("0" if name == "New stock amount" and e.value == "0" and zero_allowed
                     else public_value(name, e.value, goal))
            entry["query" if e.autocomplete else "value"] = clean
            if e.value and not clean:
                entry.pop("value", None)
                entry.pop("query", None)
        if e.checked is not None:
            entry["checked"] = e.checked
        for key in ("selected", "required", "invalid", "focused"):
            if getattr(e, key):
                entry[key] = True
        if keep(e.group):
            entry["group"] = keep(e.group)
        if len(entry) > 1 or re.search("never|overdue|due date|split|participant", name, re.I):
            fields.append(entry)
    messages = list(filter(None, (keep(s.lstrip("× ")) for s in obs.messages)))
    if area(obs) == "inventory":
        for s in obs.messages:
            cleaned = s.lstrip("\u00d7 ")
            zero = re.fullmatch(r"Stock amount of (.+?) is now 0 [\w -]+?(?: Undo)?", cleaned, re.I)
            if zero and named_zero(zero[1], goal) and cleaned not in messages:
                if allowed := safe_phrase(cleaned, goal + " 0"):
                    messages.append(allowed)
    if any(WRITE_FAILURE.search(s) for s in obs.messages):
        messages = ["Not saved", *(s for s in messages if s != "Not saved")]
    # Match complete validation sentences, even when the form itself did not change.
    for phrase in re.findall(r"\b(?:A due date is required|Please select a due date|Due date is required)\b",
                             obs.text, re.I):
        if phrase not in messages and not re.search(r"(?:no|not) (?:a )?due date", obs.text, re.I):
            messages.append(phrase)
    return dict(area=area(obs), fields=fields[:24], messages=messages[:8],
                headings=list(filter(None, map(keep, obs.headings)))[:5],
                rows=list(filter(None, map(keep, obs.groups)))[:8])


def selected_group(before, after, target):
    """Check for a master selection without exporting row names, positions or values."""
    def rows(view, checked):
        return Counter((e.name, e.group) for e in view.elements
                       if e.role == "checkbox" and e.enabled and e.name and e.name != target.name
                       and e.checked is checked)
    before_on, after_on = rows(before, True), rows(after, True)
    before_off, after_off = rows(before, False), rows(after, False)
    matches = [k for k, size in before_off.items() if size >= 2 and not before_on[k]
               and after_on[k] == size and not after_off[k]]
    return len(matches) == 1


# Fixed semantic labels, not arbitrary title attributes or DOM text. Do not export values.
_SEMANTIC = {
    "tag": "tag-field", "tags": "tag-field", "add tag": "add-tag", "add tags": "add-tag",
    "mark as read": "mark-read", "done mark as read": "mark-read", "mark as unread": "mark-unread",
    "unarchive mark as unread": "mark-unread", "label_outline add a tag": "tag-editor",
    "add a tag": "tag-editor", "manage tags": "tag-editor",
    "you can add several tags separated by a comma": "tag-field",
    "one or more comma separated tags": "tag-field",
    "archive": "archive", "unarchive": "unarchive", "restore from archive": "unarchive",
}
_REVERSE = {"mark-read": "mark-unread", "mark-unread": "mark-read", "archive": "unarchive", "unarchive": "archive"}


def _semantic_control(element):
    def kind(value):
        return _SEMANTIC.get(" ".join(words(value)))
    name = element.name.strip() if element else ""
    tooltip = element.tooltip if element else ""
    if name and tooltip and kind(name) != kind(tooltip):
        return None
    return kind(name or tooltip)


def semantic_change(goal, before, action, after, target, effect, error):
    if (before.platform != "web" or after.platform != "web" or error
            or effect not in ("changed", "confirmed", "selected")
            or private_screen(before) or private_screen(after) or not target or not target.enabled):
        return None
    # Require a unique explicitly goal-named shared heading; same page title alone never proves record identity.
    anchor = semantic_record(before, after, goal)
    if not anchor:
        return None
    if invoked_menu_function(goal, before, action, after, target):
        return dict(control="menu-function", before="menu", after="invoked")
    kind = _semantic_control(target)
    if not kind or sum(e.enabled and _semantic_control(e) == kind for e in before.elements) != 1:
        return None
    if kind == "tag-field" and action.type == "type" and "type" in target.actions:
        candidates = [e for e in after.elements if e.enabled and "type" in e.actions and _semantic_control(e) == kind]
        if len(candidates) == 1 and not target.value and candidates[0].value:
            return dict(control=kind, before="empty", after="populated")
    if action.type != "click" or "click" not in target.actions:
        return None
    if kind == "tag-editor":
        counts = [sum(e.enabled and "type" in e.actions and _semantic_control(e) == "tag-field"
                      for e in view.elements) for view in (before, after)]
        if counts == [0, 1]:
            return dict(control=kind, before="closed", after="open")
    reverse = _REVERSE.get(kind)
    if reverse and not any(e.enabled and _semantic_control(e) == reverse for e in before.elements):
        if (sum(e.enabled and "click" in e.actions and _semantic_control(e) == reverse for e in after.elements) == 1
                and not any(e.enabled and _semantic_control(e) == kind for e in after.elements)):
            return dict(control=kind, before=kind, after=reverse)
    if kind == "add-tag":
        # A visible remove-chip control signals a tag, not a typed draft. Compare locally, export no label/value.
        def chips(view):
            return {e.name.casefold() for e in view.elements if e.enabled and "click" in e.actions
                    and re.fullmatch(r"remove tag [\w -]{1,48}", e.name, re.I)}
        old, new = chips(before), chips(after)
        if old < new and len(new - old) == 1:
            return dict(control=kind, before="chip_absent", after="chip_visible")
    return None


# A record function offered in an actions menu, named by what it does to the record ("Add to read list").
MENU_FUNCTION = re.compile(r"^(?:add to|remove from|mark as|move to|copy to)\s+(.+)$")


def menu_function(label, goal):
    """The function phrase of a menu label whose object the goal names, else empty. Never a value choice."""
    normalized = " ".join(words(label))
    match = MENU_FUNCTION.match(normalized)
    if not match or len(normalized) > 48:
        return ""
    # The object must appear as a phrase in the goal ("read list", "collection"); a stray shared word is not enough.
    # Marking a state also needs the goal to ask for marking, so "read" inside "read list" cannot license it.
    text = f" {' '.join(words(goal))} "
    obj = match[1]
    if f" {obj} " not in text and f" {obj}s " not in text:
        return ""
    if normalized.startswith("mark as ") and " mark " not in text:
        return ""
    return normalized


def invoked_menu_function(goal, before, action, after, target):
    """A uniquely labeled menu item, used once on the same record's page, that changed the screen and closed the menu.

    Attests that the website invoked the function on that record. It does not attest a saved outcome by itself."""
    label = menu_function(target.name, goal)
    if not label or target.role != "menuitem" or action.type != "click" or "click" not in target.actions:
        return False
    same = [e for e in before.elements if e.enabled and e.role == "menuitem" and " ".join(words(e.name)) == label]
    if len(same) != 1 or before.fingerprint() == after.fingerprint():
        return False
    return not any(e.role == "menuitem" and " ".join(words(e.name)) == label for e in after.elements)


def semantic_record(before, after, goal):
    """Confirm the same explicitly named record; strip only corroborated UI suffixes."""
    def anchors(obs):
        found = set()
        title = " ".join(words(obs.title))
        for heading in obs.headings:
            canonical = " ".join(words(heading))
            for candidate in (canonical, re.sub(r" (?:create|edit)$", "", canonical)):
                if not 4 <= len(candidate) <= 96 or not in_goal_heading(candidate, goal):
                    continue
                if candidate != canonical and not (title == candidate or title.startswith(candidate + " ")):
                    continue
                found.add(candidate)
                break
        if not found:
            # A page title such as "Site - Record" names the record when no heading does. Use whole separated parts
            # (or contiguous runs of them) only; never a substring of a part.
            parts = [p for p in re.split(r"\s+[-\u2013\u2014|]\s+", obs.title.strip()) if p]
            runs = {" ".join(words(" ".join(parts[i:j]))) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)}
            found = {r for r in runs if 4 <= len(r) <= 96 and in_goal_heading(r, goal)}
        return found
    if before.location != after.location:
        return None
    first, second = (anchors(view) for view in (before, after))
    return next(iter(first)) if first == second and len(first) == 1 else None


def in_goal_heading(heading, goal):
    normalized = " ".join(words(heading))
    return len(normalized.split()) >= 2 and f" {normalized} " in f" {' '.join(words(goal))} "


def recipe_draft_record(obs, goal):
    names = [e.value for e in obs.elements if e.enabled and "type" in e.actions
             and " ".join(words(e.name)) in {"name", "recipe name", "recipe title"}]
    if len(names) != 1 or not in_goal_heading(names[0], goal):
        return ""
    return " ".join(words(names[0]))


def ingredient_inputs(obs):
    return [bool(e.value.strip()) for e in obs.elements if e.enabled and "type" in e.actions
            and " ".join(words(e.name)) in {"ingredient", "ingredients"}]


def recipe_row_added(goal, before, after, action, target, effect, error):
    """Observe a form mechanic, not the ingredients or a saved recipe."""
    if (error or effect != "changed" or action.type != "click" or not target or not target.enabled
            or "click" not in target.actions or " ".join(words(target.name)) not in {"add", "add ingredient"}
            or before.platform != "web" or after.platform != "web" or before.location != after.location
            or private_screen(before) or private_screen(after)):
        return ""
    labels={"creating new recipe", "create recipe", "create new recipe", "new recipe", "edit recipe", "editing recipe"}
    if not all(any(" ".join(words(h)) in labels for h in v.headings) for v in (before,after)):
        return ""
    name=recipe_draft_record(before,goal)
    old,new=ingredient_inputs(before),ingredient_inputs(after)
    if name and name==recipe_draft_record(after,goal) and old and all(old) and new==[*old,False]:
        return name
    return ""


def destination_picker_opened(before, after, action, target, effect, error):
    """Attest a visible modal transition, never the chosen record, destination or saved move."""
    if (before.platform != "web" or after.platform != "web" or action.type != "click"
            or not target or not target.enabled or "click" not in target.actions
            or error or effect != "changed" or private_screen(before) or private_screen(after)):
        return False
    heading = "choose destination"
    titles = lambda obs: [h.strip().casefold() for h in obs.headings]
    old, new = titles(before), titles(after)
    if heading in old or new.count(heading) != 1:
        return False
    # The archive retained the containing list title and one filter in the new picker.
    # Never send the title, selected rows, item names, or any field value.
    if not set(old).intersection(h for h in new if h != heading):
        return False
    filters = [e for e in after.elements if e.enabled and "type" in e.actions
               and e.name.strip().casefold() in ("filter file list", "filter destinations", "search destinations")]
    return len(filters) == 1


def transition(index, goal, before, action, after, effect, error=""):
    context, destination = area(before), area(after)
    if "login" in (context, destination):
        return None
    target = before.element(action.element)
    interaction = {"kind": action.type, "target": safe_phrase(target.name, goal) if target else ""}
    if observed := semantic_change(goal, before, action, after, target, effect, error):
        interaction["semantic_change"] = observed
        if observed["control"] in ("tag-editor", "mark-read", "archive", "menu-function"):
            interaction["semantic_record"] = semantic_record(before, after, goal)
    if record := recipe_row_added(goal, before, after, action, target, effect, error):
        interaction["semantic_change"] = dict(control="recipe-row", before="filled", after="new_blank")
        interaction["semantic_record"] = record
    if destination_picker_opened(before, after, action, target, effect, error):
        interaction["destination_picker_opened"] = True
    if (context == "inventory" and not error and (action.type == "click" or action.submit)
            and any(re.fullmatch(r"Stock amount of .+? is now \d+ [\w -]+?(?: Undo)?", s.lstrip("\u00d7 "), re.I)
                    for s in set(after.messages) - set(before.messages))):
        # Count a demonstrated prerequisite even when its details cannot be exported.
        interaction["count_receipt"] = True
    if proof := capture_draft(goal, before, action, after, effect, error):
        interaction["draft_proof"] = proof
    if "other" in (context, destination):
        interaction.update(capture(before, action, after, effect, error))
    if form := transaction_form(before):
        button = target.name.casefold().strip() if action.type == "click" and target else ""
        if button in ("submit", "save", "create") or action.type == "wait":
            # Keep only the form type. A wait needs a matching preceding submit in the compiler.
            kind = form[1].casefold()
            notices = set(after.messages) - set(before.messages)
            fresh = (not error and effect in ("confirmed", "changed")
                     and any(TRANSACTION_RECEIPT.search(s) for s in notices)
                     and not any(WRITE_FAILURE.search(s) for s in after.messages))
            if action.type == "wait":
                if fresh:
                    interaction["delayed_receipt"] = kind
            else:
                interaction["target"] = "Submit"
                if fresh:
                    interaction["saved_form"] = kind
                elif (not error and effect in ("changed", "unchanged", "no_effect")
                      and not after.messages and transaction_form(after)
                      and transaction_form(after)[1].casefold() == kind):
                    interaction["pending_form"] = kind
        elif button == "add another split" and effect == "changed":
            interaction["added_split"] = True
    if action.type == "click" and target and target.role == "checkbox":
        after_target = after.element(action.element)
        if after_target and after_target.role == target.role and after_target.name == target.name:
            interaction["checked_now"] = bool(after_target.checked and not target.checked)
            if interaction["checked_now"] and selected_group(before, after, target):
                interaction["selected_group"] = True
            interaction["multi_checked"] = sum(1 for e in after.elements if e.role == "checkbox"
                                                and e.name == target.name and e.checked) >= 2
    if action.type == "press":
        interaction["key"] = action.text
    if action.type in ("type", "select"):
        interaction["input" if action.type == "type" else "option"] = public_value(interaction["target"], action.text, goal)
        if (context == "inventory" and action.type == "type" and interaction["target"] == "New stock amount"
                and action.text == "0" and any(named_zero(s, goal) for s in before.headings)):
            interaction["input"] = "0"
        interaction["submit"] = action.submit
    # Preserve an explicit draft conversion only when the goal also names the count and
    # unit. Never send inferred balances or the rest of the screen to the compiler.
    if context == "purchase" and action.type == "click":
        matches = re.findall(r"\bThis equals (\d+ [\w-]+)\b", before.text, re.I)
        if len(matches) == 1 and safe_phrase(matches[0], goal):
            interaction["equivalent"] = matches[0]
    # Unsupported amounts stay private. Retain only that an amount needed a separate lookup.
    if (action.type == "type" and not interaction.get("input") and target
            and re.fullmatch(r"amount|total|price|quantity|payment", target.name, re.I)
            and re.fullmatch(r"\d+(?:[.,]\d+)?", action.text or "") and not AUTH.search(target.name)):
        interaction["unlisted_amount"] = True
    if action.direction:
        interaction["direction"] = action.direction
    return dict(id=f"W{index}", phase="task", context=context, action=interaction, outcome=effect,
                error=bool(error), before=snapshot(before, goal), after=snapshot(after, goal))
