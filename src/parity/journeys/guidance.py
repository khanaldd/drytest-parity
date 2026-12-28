"""Choose at most one grounded website fact using the current GUI and local history."""
import re
from collections import Counter
from urllib.parse import urlsplit

from .evidence import NARRATIVE, area, blocked, in_goal_heading, ingredient_inputs, recipe_draft_record, signals, words
from .dependencies import Prerequisites
from .recovery import screen_key
from .form_memory import visible_editor
from .semantic_entries import bind_entry
from .edits import displayed, next_setting, settings_done, subject
from .bindings import choice_control, counts_done, incomplete_counts, needs_count_first, next_count, submission_hint, unique_control


STOP = set("a an the is are be must required require requires please select choose enter you have to field this value "
           "valid missing cannot blank empty set of".split())


def nouns(message):
    """The words that name the required field in a website validation message."""
    return {w for w in words(message) if w not in STOP}


def unset(e):
    return e.enabled and not (e.value or e.selected or e.checked) and bool(
        re.search(r"\b(?:none selected|not set|not selected|choose|select)\b", e.name, re.I)
        or "type" in e.actions)


def fields_for(fact, obs):
    need = nouns(fact.get("requirement", ""))
    return [e for e in obs.elements if need and need <= set(words(e.name))]


def semantic_titles(obs, goal=""):
    """Headings, and the first visible label unless it may be one entry of a list.

    The first label of a plain-label list (one that is not an adapter list) looks like a title. When another visible
    label is a different record the goal names, the screen shows several records, so the first label proves none."""
    titles = {" ".join(words(h)) for h in obs.headings}
    labels = [" ".join(words(s)) for s in obs.text.split("|")]
    if labels and labels[0]:
        if not (goal and any(p and p != labels[0] and in_goal_heading(p, goal) for p in labels[1:])):
            titles.add(labels[0])
    return titles - {""}


def unlabelled_menu(before, target, after):
    """An unlabelled button that opened a menu over the record page (Komelia's book menu, 2026-12-20): the new screen
    is only a short list of named actions, with no field to fill and nothing left of the page behind it."""
    if target.name or target.tooltip or target.role != "button":
        return False
    enabled = [e for e in after.elements if e.enabled]
    items = [e for e in enabled if e.name and "click" in e.actions and e.role in ("clickable", "button", "option", "menuitem")]
    behind = {e.name.casefold() for e in before.elements if e.name}
    return (2 <= len(items) == len(enabled) <= 12 and not any(e.role in ("textbox", "select") for e in after.elements)
            and not behind & {e.name.casefold() for e in items})


def bind_semantic_record(fact, obs, menu_context=None, goal=""):
    record = fact.get("record", "")
    if obs.platform != "android" or not record or not fact.get("evidence_ids"):
        return None, "missing_record"
    titles = semantic_titles(obs, goal)
    in_verified_menu = (fact.get("operation") in ("tag-editor", "record-function") and not titles and menu_context
                        and menu_context[1] == obs.fingerprint() and record in menu_context[0])
    if fact.get("operation") == "recipe-row":
        if recipe_draft_record(obs, goal) != record:
            return None, "record_mismatch"
        fields=ingredient_inputs(obs)
        if not fields or not all(fields):
            return None, "ingredient_field_available_or_unverified"
    elif record not in titles and not in_verified_menu:
        return None, "record_mismatch"
    controls = function_controls(fact, obs)
    if len(controls) != 1:
        return None, "ambiguous_control" if controls else "unmatched_control"
    return controls[0], "semantic_record"


# Android labels that perform the same function the website verified. A label maps to a function, not a website element.
# Archive and Mark as read are not assumed equivalent: an archive control binds only under the verified website label.
FUNCTION_LABELS = {
    "recipe-row": {"add ingredient", "add another ingredient", "new ingredient"},
    "tag-editor": {"add a tag", "add tag", "edit tags", "manage tags"},
}
# Function-level hints, for an operation whose record identity is a visible title. Recipe rows bind to a draft instead.
# Each phrase states only what the fact's evidence shows: tag-editor is a closed-to-open transition, not a saved edit,
# and archive-record names the verified website label (Mark as read or Archive), never a substitute.
ARCHIVE_LABELS = {"mark as read": "Mark as read", "archive": "Archive"}


def function_phrase(fact, gerund=False):
    """What the website did, worded from the fact's own evidence; None if the evidence is not a known function."""
    if fact.get("operation") == "tag-editor" and fact.get("remedy") == "Open the tag editor":
        return "opening its tag editor" if gerund else "opened this record's tag editor"
    if fact.get("operation") == "archive-record":
        label = ARCHIVE_LABELS.get(" ".join(words(fact.get("remedy", ""))))
        if label:
            return f"using {label}" if gerund else f"used {label} on this record"
    if fact.get("operation") == "record-function" and fact.get("remedy"):
        label = fact["remedy"]
        return f'using "{label}"' if gerund else f'used "{label}" from this record\'s menu'
    return None


def website_step(fact):
    steps = [int(ref[1:]) for ref in fact.get("evidence_ids", ()) if re.fullmatch(r"W\d+", ref)]
    return min(steps) if steps else None


def function_controls(fact, obs):
    if fact.get("operation") == "archive-record":
        verified = " ".join(words(fact.get("remedy", "")))
        labels = {verified} if verified in ARCHIVE_LABELS else set()
    elif fact.get("operation") == "record-function":
        # A website menu function binds only under its own verified label.
        labels = {" ".join(words(fact.get("remedy", "")))} - {""}
    else:
        labels = FUNCTION_LABELS.get(fact.get("operation"), set())
    return [e for e in obs.elements if e.enabled and not e.invalid and not e.selected
            and e.role in ("button", "clickable", "menuitem", "option")
            and "click" in e.actions and "type" not in e.actions
            and " ".join(words(e.name or e.tooltip)) in labels]


def semantic_function(fact, obs, goal=""):
    """Whether this Android screen's own title proves the record the verified website function acted on.

    Used only when no single control maps to the function. Duplicate same-label controls are not proven
    interchangeable and zero matches do not prove the app lacks a control, so the hint names no control."""
    return (obs.platform == "android" and bool(function_phrase(fact)) and bool(fact.get("evidence_ids"))
            and bool(fact.get("record")) and fact["record"] in semantic_titles(obs, goal))


def product_menu(obs):
    """Only suggest the product form where there is a real choice of routes."""
    controls = {re.sub(r"\s+\d+$", "", e.name.strip().casefold())
                for e in obs.elements if e.enabled and "click" in e.actions}
    return {"products", "locations", "quantity units"} <= controls


def required_here(fact, obs, live):
    """Match one editable, unset field. A stale alert cannot override a populated field."""
    fields = fields_for(fact, obs)
    if len(fields) != 1 or not unset(fields[0]):
        return False
    remedy = fact.get("remedy", "").casefold()
    if remedy and any(remedy in e.name.casefold() and (e.checked or e.selected or e in fields)
                      for e in obs.elements):
        return False
    if fact["id"].endswith(":due-date"):
        if (re.search(r"\b(?:no due date required|(?:due )?date (?:is )?(?:optional|not required)|never overdue selected)\b", live)
                or re.search(r"\b(?:optional|not required)\b", fields[0].name, re.I)):
            return False
        # Do not spend the reminder while the next clear step is entering the
        # amount. Wait until submission is plausible, unless validation is live.
        if fact["requirement"].casefold() not in live and any(
                e.enabled and "type" in e.actions and not e.value and re.match(
                    r"^(?:new stock )?amount(?: in .+)?$", e.name, re.I) for e in obs.elements):
            return False
    return True


def filtered_bookmarks(obs, term):
    names = {"unread", "read later"} if term in ("unread", "read later") else {term}
    titles = {s.strip().casefold() for s in (*obs.headings, obs.text.split("|")[0])}
    return (any(f"{name} bookmarks" in titles for name in names)
            or any((e.selected or e.checked) and e.name.casefold() in names for e in obs.elements))


FORM_AREAS = ("create", "purchase", "consume", "inventory", "transfer", "split")
OUTCOMES = dict(create="creating the record", purchase="the purchase", consume="the consumption",
                inventory="the stock count", transfer="moving stock between locations", split="the bill")


def wanted_fields(fact, obs):
    names = [n.strip() for n in fact.get("remedy", "").split(",") if n.strip()]
    return [n for n in names if any(e.enabled and unset(e) and set(words(n)) <= set(words(e.name))
                                    for e in obs.elements)]


def priority(fact):
    fid = fact["id"]
    return (0 if fid == "date-choice" or fid.startswith("required-choice:") else 1 if fid.startswith("form-fields:")
            else 4 if fid.startswith(("editor-form:", "editor-entry:")) else 3 if fid.startswith("route:") else 2)


def route_target(fact, obs):
    """A destination must resolve to exactly one visible non-input control."""
    label = fact.get("remedy", "").casefold().strip()
    if not label:
        return None
    matches = []
    for item in obs.elements:
        if not item.enabled or "click" not in item.actions or "type" in item.actions or item.invalid:
            continue
        for name in (item.name, item.tooltip):
            local = re.sub(r"^(?:button drawer |button |drawer )", "", name.strip().casefold())
            if re.sub(r"\s+\(?\d+\)?$", "", local) == label:
                matches.append(item)
                break
    return matches[0] if len(matches) == 1 else None


def route_visible(fact, obs):
    return route_target(fact, obs) is not None


def route_navigation(fact, obs, state, op, prerequisites):
    """Suggest a numbered navigation control, never an inferred record tap."""
    if (obs.platform != "android" or blocked(obs) or state.query or state.pending_on(obs)
            or any("type" in e.actions or e.checked is not None or re.match(
                r"^(?:save|submit|confirm|discard|cancel|delete|apply|checkout)(?:\b|$)",
                e.name.strip(), re.I) for e in obs.elements)):
        return None
    def buttons(pattern):
        return [e for e in obs.elements if e.enabled and "click" in e.actions and e.role == "button"
                and any(re.fullmatch(pattern, label.strip(), re.I) for label in (e.name, e.tooltip))]
    menus = buttons(r"(?:open )?(?:(?:main |navigation )?menu|navigation drawer|navigate up to menu)")
    if len(menus) == 1:
        return menus[0], "menu"
    if menus or op == "overview":
        return None
    # A completed, confirmed dependency provides evidence to leave the current
    # read-only view. A similarly named row or an unfinished draft does not.
    required = prerequisites.promised(fact["operation"])
    if required and required <= state.memory_created:
        back = buttons(r"(?:go )?back|navigate up")
        if len(back) == 1:
            return back[0], "back"
    return None


def record_scope(fact, obs, operation):
    """Separate repeated edits only when an unambiguous identity is visible on this form."""
    if not fact.get("evidence_ids") or operation not in ("bookmark-edit", "edit", "other") or not fact["id"].startswith(
            ("shared-fields:", "edit-fields")):
        return None
    # Use a local opaque key only. Never put the identity into transferable facts or logs.
    values = [e.value for e in obs.elements if e.enabled and "type" in e.actions and e.value
              and (re.match(r"^https?://", e.value, re.I) if operation == "bookmark-edit"
                   else e.name.casefold() in ("product", "record name", "item name"))]
    return hash(values[0]) if len(values) == 1 else None


def tag_input(obs):
    """Match a tag input and its Add control without trusting positions from a previous screen."""
    if area(obs) != "bookmark-edit" or "read later" not in obs.text.casefold():
        return None
    add = unique_control(obs, "Add")
    if not add:
        return None
    index = obs.elements.index(add)
    if not index or not any(e.role == "checkbox" for e in obs.elements[:index-1]):
        return None
    field = obs.elements[index-1]
    if (field.enabled and "type" in field.actions and not field.value
            and field.name.casefold() in ("tags", "tag", "text field", "")):
        return field
    return None


def matching_rows(obs, names):
    for item in obs.elements:
        if not item.enabled or "click" not in item.actions or "type" in item.actions:
            continue
        # A menu such as "Shopping list 0 items are on your list" is not a product.
        row = re.fullmatch(r"(.+?)\s+\d+(?:[.,]\d+)?\s+[\w-]+", item.name)
        if row and all(w.removesuffix("s") in names for w in words(row[1])):
            return True
    return False


def shared_form(fact, obs, goal, operation, live):
    """Only suggest co-editing on a compatible form and in the goal's scope."""
    if fact["operation"] != operation:
        return False
    editable = {e.name.strip().casefold() for e in obs.elements if e.enabled and
                ("type" in e.actions or "select" in e.actions or e.checked is not None)}
    if operation == "bookmark-edit":
        if "read later" in live and any(e.enabled and e.role == "checkbox" for e in obs.elements):
            editable.add("mark as unread")
        # The tag section can be collapsed until a search starts. On this form an
        # editable field followed by Add after Read later is also a tag editor.
        tag_editor = any(e.name.casefold() == "add" and e.enabled and "click" in e.actions
                         and i > 0 and "type" in obs.elements[i-1].actions
                         and any(f.role == "checkbox" for f in obs.elements[:i-1])
                         for i, e in enumerate(obs.elements))
        if (re.search(r"\b(?:added tags|no tags|tags)\b", live) or tag_editor) and any(
                e.enabled and "type" in e.actions for e in obs.elements):
            editable.add("tags")
        # A category may identify the only records that should also change read status.
        # Compare the displayed URL locally, never include it in guidance.
        if "mark as unread" in fact["remedy"]:
            scope = re.search(r"\bmake (?:the )?(\w+) (?:ones|bookmarks|links) read[- ]later\b", goal, re.I)
            if scope:
                domain = re.search(r"""['"]?""" + re.escape(scope[1]) + r"""['"]?\s+for\s+([\w.-]+\.\w+)\b""", goal, re.I)
                if not domain:
                    return False
                host = domain[1].casefold()
                try:
                    visible = {urlsplit(e.value).hostname for e in obs.elements
                               if "type" in e.actions and re.match(r"https?://", e.value, re.I)}
                except ValueError:
                    return False
                if len(visible) != 1 or not any(h and (h == host or h.endswith("." + host)) for h in visible):
                    return False
    return set(fact["remedy"].split(", ")) <= editable


def after_save(fact, obs, state, operation):
    """A just-reset form still showing the same record's receipt can be used for an inspection."""
    if operation != fact["operation"] or operation not in state.completed_areas:
        return False
    verb = {"consume": "Consumed", "purchase": "Purchased", "transfer": "Transferred"}.get(operation)
    if not verb:
        return False
    receipt = rf"{verb} \d+(?:[.,]\d+)? [\w -]+ of {re.escape(fact['record'])}(?: Undo)?"
    fields = [e for e in obs.elements if e.enabled and e.name.casefold() == "product" and "type" in e.actions]
    return (len(fields) == 1 and not fields[0].value and unique_control(obs, "Product overview") is not None
            and any(re.fullmatch(receipt, line.strip(), re.I) for line in (*obs.messages, *obs.text.split("|"))))


def render(fact, local=False):
    if fact["id"] == "product-choices":
        return "Try Products first. Location and stock unit were selectable inside the website form."
    if fact["id"] == "use-destination":
        return ("The website used stock from the transfer destination. Check the selected location before consuming. "
                "The product default may still be the source.")
    if fact["id"] == "mark-open":
        return "The website used Mark as opened. Look for an open action on this product. Check the requested details before making another stock change."
    if fact["id"] == "inspect-entries":
        return "The website checked individual Stock entries. If available, inspect those rows for each location. A combined product total cannot show the split."
    if fact["id"] == "list:check":
        return ("The website needed another entry after filling the shopping list. "
                "Compare the list with all required quantities, including nested ingredients, before buying.")
    if fact["id"] == "list:entries":
        return ("The website used separate list purchases. Check More options for a group purchase "
                "only if every entry belongs to this task. Verify each amount and store.")
    if fact["id"] == "list:purchase":
        return ("The website bought several entries from the list together. "
                "If every listed item belongs to this task, check More options for Purchase all items. Verify each store and amount.")
    if fact["id"].startswith("lookup:"):
        return (f"The website filled {fact['remedy']} with a number outside the goal. "
                "Check the current records and calculate it here before submitting.")
    if fact["id"].startswith("record-choice:"):
        return f"For {fact['record']}, the website used {fact['value']} in {fact['remedy']}."
    if fact["id"].startswith("submission:"):
        return f"The website used {fact['remedy']} for {fact['record']} during {fact['operation']}. Check the record and unit."
    if fact["id"].startswith("record-edit:"):
        return (f"For {fact['record']}, the website set {fact['remedy']} to {fact['value']} in product settings. "
                "A stock count alone may leave the setting unchanged.")
    if fact["id"] == "empty-tags":
        if local:
            return "Untagged is already open. If there is no bulk editor, work one item at a time. Use a named row with a URL and avoid unlabeled icons."
        return "The website tagged untagged bookmarks. Check the menu for an Untagged filter before scrolling through all bookmarks."
    if fact["id"] == "inspect:after-save":
        return (f"The website checked {fact['remedy']} after saving. "
                f"If the Product field is empty, select {fact['record']} before opening its details. Avoid another stock change.")
    if fact["id"] == "inspect:opened":
        return f"The website used {fact['remedy']} to check the opened item. That option is visible here. Inspect the matching entries before making any further changes."
    if fact["id"] == "separate-edits":
        return ("The website changed tags and read status in separate batches. If this record needs both, "
                "check whether this form allows both edits before saving. A change may remove it from a filtered list.")
    if fact["id"] == "tag-before-read":
        return ("The website added tags before marking bookmarks read. If marking one read removes it from a filtered list, "
                "finish its other edits first. Check which items still qualify before the next change.")
    if fact["id"].startswith("shared-fields:"):
        if fact["operation"] == "bookmark-edit" and fact["remedy"] == "mark as unread, tags":
            return "The website saved both edits together. Check tags and Read later before saving this bookmark."
        return ("The website edited " + fact["remedy"] + " together before saving. "
                "Only change the fields that apply to this record.")
    if fact["id"].startswith("filter:"):
        return f"The website narrowed the list with {fact['remedy']}. If available here, use the matching filter before editing. Check which records still qualify after each change."
    if fact["id"].startswith("batch:"):
        return f"The website used {fact['remedy']} for multiple records. Check whether this screen supports selection and verify the selected set before applying changes."
    if fact["id"] == "list-shortcut":
        if local:
            return "Add missing products is visible here. Check the below-minimum items before adding them once."
        return "After checking the counts and minimums, open Shopping list and look in More options for the bulk action. Avoid adding products individually."
    if fact["id"] == "edit-fields":
        return "The website changed these product settings separately from stock counts: " + fact["remedy"] + ". Check the product before editing."
    if fact["id"] == "multiple-records":
        return "For each count, reuse the matching product row here if it offers a stock adjustment. Verify its location before recording the count."
    if fact["id"].startswith("form-fields:"):
        return f"Fields used on this form on the website: {fact.get('remedy', '')}. Check the corresponding values here."
    if fact["id"].startswith("route:"):
        outcome = OUTCOMES.get(fact["operation"], fact["operation"])
        label = fact.get("remedy", "")
        if local:
            return f"{label} is visible here and matches the website area for {outcome}. Check it before exploring other settings."
        return (f"The website used {label} for {outcome}. If it is not visible, look for navigation "
                f"to {label}; do not substitute a different task area.")
    if fact["id"].startswith("required-choice:"):
        requirement = " ".join(fact.get("requirement", "").rstrip(".").split()[:12])
        remedy = " ".join(fact.get("remedy", "").split()[:6])
        return (f"The website would not save this form until a choice was made ({requirement}). "
                + (f"{remedy} worked there. " if remedy else "") + "Check this form's choices before saving.")
    if fact["id"] == "date-choice":
        if fact["strength"] == "explicit":
            return ("If the purchase asks for a due date, make an explicit choice. Leaving it blank can block saving."
                    + (" If appropriate, choose Never overdue." if fact["remedy"] else ""))
        return "Never overdue was a demonstrated due date choice. Check whether this form offers it."
    if fact["id"] == "inline-product":
        return "If the product is missing, check whether the purchase form offers creating it here."
    if fact["id"] == "split-members":
        return "Check that every intended participant is included in this split. Project membership alone may leave someone out."
    return ""


class Guide:
    def __init__(self, goal, plan, variant):
        self.goal, self.variant = goal, variant
        self.plan = [f for f in plan if variant != "empty" and not
                     (variant == "remove-date" and (f["id"] == "date-choice" or
                         f["id"].startswith("required-choice:") and f["id"].endswith(":due-date")))]
        self.prerequisites = Prerequisites(self.plan)
        self.shown = set()
        self.ineffective = Counter()
        self.exposures = Counter()
        self.interrupt()

    def interrupt(self):
        # Losing the current screen does not replenish the hint budget.
        self.key = None
        self.previous = ""
        self.previous_text = ""
        self.effect = ""
        self.record_menu = None

    def observe_record_menu(self, before, action, after, effect, performed, setup=False):
        # Carry the record only into the immediately observed overflow menu, never across views or runs.
        self.record_menu = None
        if (setup or not performed or effect not in ("changed", "selected", "confirmed")
                or action.type != "click" or before.platform != "android" or after.platform != "android"
                or not before.location or before.location != after.location
                or blocked(before) or blocked(after) or semantic_titles(after)):
            return
        target = before.element(action.element)
        marked = [e for e in before.elements if e.enabled and "click" in e.actions
                  and " ".join(words(e.name or e.tooltip)) in {"more options", "more actions"}]
        if not target:
            return
        if marked:
            if len(marked) != 1 or marked[0].id != target.id:
                return
            if sum(e.enabled and e.role in ("option", "menuitem") for e in after.elements) < 2:
                return
        elif not unlabelled_menu(before, target, after):
            return
        titles = semantic_titles(before, self.goal)
        if len(titles) == 1:
            self.record_menu = (titles, after.fingerprint())

    def same_record_functions(self, fact):
        """Website functions on the same named record, in the order the verified website run performed them."""
        same = [f for f in self.plan if f["id"].startswith("semantic-record:") and f.get("record") == fact.get("record")
                and website_step(f) is not None]
        return sorted(same, key=website_step) if fact in same else []

    def function_hint(self, fact):
        # Function-level context only. No control id: the agent decides how this app performs the function.
        hint = f"The verified website run {function_phrase(fact)}. Look for this app's equivalent for this record."
        # State only the order the website demonstrated on this record, naming the neighbouring function it performed.
        # It is order, not a claim that the neighbouring function finished or must finish here.
        same = [f for f in self.same_record_functions(fact) if function_phrase(f)]
        if fact in same:
            index = same.index(fact)
            before = [f for f in same[:index] if f["operation"] != fact["operation"]]
            after = [f for f in same[index + 1:] if f["operation"] != fact["operation"]]
            if before:
                hint += f" The website did this after {function_phrase(before[-1], gerund=True)}."
            elif after:
                hint += f" The website did this before {function_phrase(after[0], gerund=True)}."
        return hint

    def feedback(self, effect):
        self.effect = effect
        if self.key:
            self.exposures[self.key[0]] += 1
            self.shown.add(self.key)
            if effect in ("unchanged", "no_effect", "blocked", "refused", "failed", "unresolved"):
                self.ineffective[self.key] += 1
            self.key = None

    def select(self, state, obs, setup=False):
        operation = area(obs)
        live = signals(obs).lower()
        dates = [e for e in obs.elements if re.search(r"due date|best before|expiry", e.name, re.I)]
        labels = [e for e in obs.elements if e.name.lower() in ("product", "product name")]
        # A partly typed name is a search in progress, not a different record: only while the field is being typed
        # in or its suggestions are open. A complete name that merely starts the goal's ("Quartz" for
        # "Quartz Premium") is another record.
        searching = any(e.role == "option" for e in obs.elements)
        conflict = any(e.value and state.object and e.value.casefold() != state.object.casefold()
                       and (not state.object.casefold().startswith(e.value.casefold())
                            or not (e.focused or searching))
                       for e in labels)
        candidates, reason = [], "no_matching_fact"
        semantic, semantic_targets, semantic_functions, lookups = {}, {}, {}, {}
        counting, following, row_id = None, None, None
        if setup or operation == "login":
            reason = "setup"
        elif state.suspended or state.pending_on(obs):
            reason = "verify_prior_effect"
        elif conflict:
            reason = "different_record"
        else:
            routes = []
            if self.variant != "static" and operation == "overview" and not blocked(obs):
                counting, row_id = next_count(self.plan, obs)
                if counting:
                    candidates.append(counting)
                else:
                    following, row_id = next_setting(self.plan, state.edits, obs)
                    if following and counts_done(self.plan, obs):
                        candidates.append(following)
            # A visible matching row takes precedence over website navigation.
            names = {word.removesuffix("s") for word in words(self.goal)}
            matching_row = matching_rows(obs, names)
            for fact in self.plan:
                if self.prerequisites.blocks(state, obs, fact):
                    reason = "awaiting_named_prerequisite"
                    continue
                if fact["id"].startswith("sequence:") or fact["id"] in NARRATIVE:
                    continue  # an executable trace or the route the controller shows: not text to repeat in a hint
                if fact["id"].startswith(("editor-form:", "editor-entry:")):
                    if not blocked(obs) and visible_editor(fact, obs):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith(("semantic-entry:", "semantic-record:")):
                    control, binding = (None, "blocked_screen") if blocked(obs) else (
                        bind_semantic_record(fact, obs, self.record_menu, self.goal) if fact["id"].startswith("semantic-record:")
                        else bind_entry(fact, obs, self.goal))
                    semantic[fact["id"]] = binding
                    if control:
                        semantic_targets[fact["id"]] = control
                        candidates.append(fact)
                    elif (binding in ("unmatched_control", "ambiguous_control") and self.variant != "static"
                          and not self.exposures[(fact["id"], "function")]
                          and semantic_function(fact, obs, self.goal)):
                        # Map the website's function, not its element: the same record is titled here, but this app
                        # exposes the function differently. Hint once; the agent finds the equivalent itself.
                        semantic[fact["id"]] = binding + ":function"
                        semantic_functions[fact["id"]] = binding
                        candidates.append(fact)
                    continue
                if self.variant == "static":
                    candidates.append(fact)
                    continue
                if fact["id"] == "product-choices":
                    if (operation in ("other", "overview") and not matching_row and product_menu(obs)
                            and "create" not in state.visited | state.completed_areas | state.done):
                        candidates.append(fact)
                    continue
                if fact["id"] == "use-destination":
                    if ("transfer" in state.completed_areas and "consume" not in state.completed_areas
                            and operation == "consume" and state.bound(obs, labels)
                            and any(e.value and e.value.casefold() in state.goal.casefold() for e in labels)
                            and any(e.enabled and re.match(r"^Location\b", e.name, re.I) for e in obs.elements)):
                        candidates.append(fact)
                    continue
                if fact["id"] == "mark-open":
                    if ("purchase" in state.completed_areas and "open" not in state.completed_areas
                            and operation in ("overview", "product-detail", "consume")
                            and re.search(r"\b(?:button open|mark as opened)\b", live)):
                        candidates.append(fact)
                    continue
                if fact["id"] == "inspect-entries":
                    required = "open" if any(f["id"] == "mark-open" for f in self.plan) else "consume"
                    if (required in state.completed_areas and "entries" not in state.visited and
                            operation in ("overview", "consume", "product-detail") and "stock entries" in live):
                        candidates.append(fact)
                    continue
                if fact["id"] == "transaction-order":
                    if state.execution.transactions.suggestion(obs):
                        candidates.append(fact)
                    continue
                if fact["id"] == "archive-tag":
                    if (operation == "bookmark-detail" and state.execution.review_after_edit
                            and unique_control(obs, "Archive bookmark")):
                        candidates.append(fact)
                    continue
                if fact["id"] in ("list:check", "list:purchase", "list:entries"):
                    if (fact["id"] in ("list:purchase", "list:entries") and state.execution.entry_added
                            and unique_control(obs, "Purchase all items") and not self.exposures[(fact["id"], None)]
                            and "purchase" not in state.completed_areas):
                        candidates.append(fact)
                    elif (operation == "shopping" and not any("type" in e.actions for e in obs.elements)
                            and not self.exposures[(fact["id"], None)] and "purchase" not in state.completed_areas):
                        extra_needed = any(f["id"] == "list:check" for f in self.plan)
                        if fact["id"] == "list:check" and not state.execution.entry_added:
                            candidates.append(fact)
                        elif fact["id"] in ("list:purchase", "list:entries") and (not extra_needed or state.execution.entry_added):
                            candidates.append(fact)
                    continue
                if fact["id"].startswith("draft:"):
                    continue
                if fact["id"].startswith("lookup:"):
                    fields = [e for e in obs.elements if e.enabled and "type" in e.actions
                              and e.name.casefold() == fact["remedy"].casefold()]
                    empty = sum(not e.value for e in fields)
                    exposed = bool(self.exposures[(fact["id"], None)])
                    scoped = operation == fact["operation"]
                    lookups[fact["id"]] = dict(scope_matches=scoped, empty_fields=empty,
                                                populated_fields=len(fields) - empty, already_exposed=exposed)
                    if scoped and not exposed and empty == 1:
                        candidates.append(fact)
                    continue
                if fact["id"].startswith("record-choice:"):
                    if (operation == fact["operation"] and not self.exposures[(fact["id"], None)]
                            and choice_control(fact, obs)):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith("submission:"):
                    if (operation not in state.done and not state.query and not self.exposures[(fact["id"], None)]
                            and submission_hint(fact, obs, operation)):
                        candidates.append(fact)
                    continue
                if fact["id"] == "empty-tags":
                    if operation == "bookmark-edit" and tag_input(obs):
                        candidates.append(fact)
                        continue
                    if operation != "bookmarks":
                        continue
                    title = obs.text.split("|", 1)[0].strip().casefold()
                    if title == "untagged bookmarks":
                        if any(e.enabled and "click" in e.actions and re.search("https?://", e.name, re.I)
                               for e in obs.elements):
                            candidates.append(fact)
                    elif title == "all bookmarks" and any(
                            e.enabled and "click" in e.actions and e.name.casefold() == "menu" for e in obs.elements):
                        candidates.append(fact)
                    continue
                if fact["id"] == "inspect:after-save":
                    if after_save(fact, obs, state, operation):
                        candidates.append(fact)
                    continue
                if fact["id"] == "inspect:opened":
                    if state.opened and operation == "overview" and route_visible(fact, obs):
                        candidates.append(fact)
                    continue
                if fact["id"] in ("tag-before-read", "separate-edits") and operation == "bookmarks":
                    if (obs.text.split("|")[0].strip().casefold() in ("read later bookmarks", "unread bookmarks")
                            and re.search(r"\b(?:every|all|each)\s+unread\s+bookmarks?\b", self.goal, re.I)):
                        candidates.append(fact)
                    continue
                if fact["id"] == "separate-edits":
                    if operation == "bookmark-edit" and re.search(r"\b(?:read later|unread)\b", live):
                        candidates.append(fact)
                    continue
                if fact["id"] == "tag-before-read":
                    if operation in ("bookmarks", "bookmark-edit") and re.search(r"\b(?:read later|unread)\b", live):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith("shared-fields:"):
                    if shared_form(fact, obs, self.goal, operation, live):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith(("filter:", "batch:")):
                    # Only offer a batch shortcut if this client visibly supports selection.
                    if fact["id"].startswith("batch:") and not (
                            re.search(r"\b(?:select all|bulk edit|multi.select|select items|edit selected)\b", live)
                            or sum(e.role == "checkbox" for e in obs.elements) >= 2):
                        continue
                    if fact["id"].startswith("filter:") and (not route_visible(fact, obs)
                            or operation == "bookmarks" and filtered_bookmarks(obs, fact["remedy"].casefold())):
                        continue
                    if operation == fact["operation"] and not any(e.selected or e.checked for e in obs.elements
                                                                 if fact["remedy"].casefold() in e.name.casefold()):
                        candidates.append(fact)
                    continue
                if fact["id"] == "multiple-records":
                    if (not counting and matching_row and operation == "overview"
                            and ("inventory" not in state.visited or incomplete_counts(self.plan))):
                        candidates.append(fact)
                    continue
                if fact["id"] == "list-shortcut":
                    # The website's last step: point to it from the stock list once its earlier counts and
                    # settings visibly hold here, before the agent looks for another way to fill the list.
                    ready = (operation == "overview" and counts_done(self.plan, obs)
                             and settings_done(self.plan, state.edits))
                    if ((operation == "shopping" or unique_control(obs, "Add missing products") or ready)
                            and "shopping" not in state.completed_areas):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith("record-edit:"):
                    record = subject(obs).casefold()
                    field = fact["remedy"]
                    if (record and record == fact["record"].casefold()
                            and not needs_count_first(self.plan, fact, obs)
                            and (record, field) not in state.edits.submitted
                            and (record, field) not in state.edits.seen
                            and displayed(obs).get(field, "").casefold() != fact["value"].casefold()
                            and not self.exposures[(fact["id"], None)]
                            and not self.exposures[(fact["id"], "next-visible-record")]):
                        candidates.append(fact)
                    continue
                if fact["id"] == "edit-fields":
                    if operation == "edit" and any(w in live for w in ("location", "minimum", "min. stock")):
                        candidates.append(fact)
                    continue
                if fact["id"].startswith("route:"):
                    if (fact["operation"] == "consume" and "transfer" not in state.completed_areas
                            and (any(f["operation"] == "transfer" for f in self.plan)
                                 or re.search(r"\b(move|transfer)\b.*?\b(use|consume)\b", self.goal, re.I))):
                        reason = "awaiting_transfer"
                        continue
                    if matching_row or (fact["operation"] == "inventory" and
                                        any(f["id"] == "multiple-records" for f in self.plan)):
                        reason = "native_route"
                        continue
                    # Visiting a form is not completing it: the user may have backed
                    # out before a dependency was ready. Only verified progress retires a route.
                    moved_on = fact["operation"] in state.done or fact["operation"] in state.completed_areas
                    if operation in ("overview", "products", "other") and not moved_on:
                        routes.append(fact)
                    continue
                if fact["operation"] != operation or operation in state.done:
                    continue
                if fact["id"].startswith("form-fields:"):
                    if wanted_fields(fact, obs):
                        candidates.append(fact)
                    continue
                if fact["id"] == "date-choice":
                    # Decide from the visible form: the intended record fills the field, and no search is open.
                    if labels and not state.bound(obs, labels):
                        reason = "record_not_bound"
                        continue
                    if not labels and state.query:
                        continue
                    empty = any(not e.value and (re.search(r"none selected|not set|no date|choose", e.name, re.I)
                                or e.name.lower() in ("due date", "best before", "expiry")) for e in dates)
                    if (empty or re.search("due date is required", live)) and not re.search(
                            "date optional|not required|never overdue selected|no due date required", live):
                        candidates.append(fact)
                if fact["id"].startswith("required-choice:"):
                    # A website requirement applies where this form shows the same field still unset.
                    if labels and not state.bound(obs, labels):
                        reason = "record_not_bound"
                        continue
                    if not labels and state.query:
                        continue
                    if required_here(fact, obs, live):
                        candidates.append(fact)
                if fact["id"] == "inline-product" and not state.selected and "create" not in state.done and (
                        state.query or re.search("product not found|new product", live)):
                    candidates.append(fact)
                if fact["id"] == "split-members":
                    people = [e for e in obs.elements if e.group.lower() in ("split", "participants")
                              and e.name.lower() in words(self.goal) and e.checked is not None]
                    if people and any(e.checked is False for e in people):
                        candidates.append(fact)
            if not candidates and routes:
                first = min(routes, key=lambda f: int(f["id"].split(":")[1]))
                if (first["operation"] != operation and first.get("remedy", "").casefold() != operation
                        and (route_visible(first, obs) or route_navigation(
                            first, obs, state, operation, self.prerequisites))):
                    candidates.append(first)
        candidates.sort(key=priority)
        # Among website functions, offer the one the website performed first. This orders hints; it never infers that
        # an earlier function is complete, so an unsupported or unhinted earlier function cannot block a later one.
        slots = [i for i, f in enumerate(candidates) if f["id"].startswith("semantic-record:")]
        for i, f in zip(slots, sorted((candidates[i] for i in slots), key=website_step)):
            candidates[i] = f
        self.key = None
        hint = chosen = ""
        for fact in candidates:
            route = fact["id"].startswith("route:")
            target = route_target(fact, obs) if route and self.variant != "static" else None
            navigation = None
            if route and self.variant != "static":
                if blocked(obs):
                    continue
                if not target:
                    navigation = route_navigation(fact, obs, state, operation, self.prerequisites)
                    if not navigation or sum(self.exposures[(fact["id"], ("route-nav", mode))]
                                             for mode in ("menu", "back")) >= 2:
                        reason = "unbound_route"
                        continue
            local = bool(target) if self.variant != "static" else route and route_visible(fact, obs)
            if fact["id"] == "list-shortcut" and self.variant != "static":
                local = bool(unique_control(obs, "Add missing products"))
            if fact["id"] == "empty-tags" and self.variant != "static":
                local = obs.text.split("|", 1)[0].strip().casefold() == "untagged bookmarks"
            if fact["id"].startswith("form-fields:") and self.variant != "static":
                fact = dict(fact, remedy=", ".join(wanted_fields(fact, obs)))
            # A different field becoming valid does not renew advice for an unchanged field.
            related = dates if fact["id"] == "date-choice" else fields_for(fact, obs)
            scope = record_scope(fact, obs, operation)
            if fact["id"].startswith(("editor-form:", "editor-entry:")):
                scope = "visible-editor"
            if fact["id"] == "transaction-order":
                scope = ("entry", state.execution.transactions.submitted)
            if fact["id"] == "archive-tag":
                scope = state.execution.review_after_edit
            if fact["id"] in ("tag-before-read", "separate-edits") and operation == "bookmarks":
                scope = "first-read-list"
            if fact["id"] == "empty-tags" and operation == "bookmark-edit":
                scope = "first-tag-editor"
            if fact is counting:
                scope = "visible-count"
            if fact is following:
                scope = "next-visible-record"
            if fact["id"] in semantic_functions:
                scope = "function"
            if navigation:
                scope = ("route-nav", navigation[1])
                if ((fact["id"], scope), screen_key(obs), "route-navigation") in self.shown:
                    reason = "waiting_for_control"
                    continue
            budget = (fact["id"], scope)
            key = (budget, operation, state.selected, local, fact.get("remedy"),
                   tuple((e.name, e.value, e.invalid) for e in related))
            if self.ineffective[key] >= 2 and self.variant != "static":
                reason = "quarantined"
                continue
            if self.exposures[budget] >= 2 and self.variant != "static":
                reason = "exposure_limit"
                continue
            if self.variant != "static":
                if state.recovering and (route or priority(fact) > 0):
                    reason = "recovery"
                    continue
                if (route or fact["id"] == "list-shortcut") and self.exposures[budget] and not local and not navigation:
                    reason = "waiting_for_control"
                    continue
                if scope is not None and self.exposures[budget] and not navigation:
                    reason = "record_already_guided"
                    continue
                if key in self.shown and not fact["id"].startswith("filter:") and (
                        priority(fact) > 0 or self.effect not in (
                        "unchanged", "no_effect", "blocked", "refused", "failed")):
                    reason = "already_shown"
                    continue
            self.key = key
            hint, chosen, reason = render(fact, local), fact["id"], "visible_control" if local else "matched"
            if navigation:
                control, mode = navigation
                self.key = (budget, screen_key(obs), "route-navigation")
                label = fact["remedy"]
                hint = (f"{label} is not visible. Use [{control.id}] to "
                        + ("return to navigation; do not open a record." if mode == "back"
                           else "open the navigation menu, then check for the matching destination."))
                reason = "route_navigation"
            elif target:
                hint = f"[{target.id}] matches the website destination {fact['remedy']}. Check that it opens that area."
            fid = fact["id"]
            if fid.startswith("semantic-entry:"):
                control = semantic_targets[fid]
                hint = (f"The website opened {fact['remedy']}. [{control.id}] "
                        "may open the corresponding form here. Check it before making changes.")
                reason = "semantic_entry"
            if fid.startswith("semantic-record:") and fid in semantic_functions:
                hint, reason = self.function_hint(fact), "semantic_function"
            elif fid.startswith("semantic-record:"):
                control = semantic_targets[fid]
                hint = (f"The website used {fact['remedy']} for this record. On Android, [{control.id}] "
                        "is the matching control. Use it only if this is the next unfinished goal step "
                        "and any earlier requested edits to this record are saved.")
                reason = "semantic_record"
            if fid == "multiple-records" and incomplete_counts(self.plan):
                hint = ("Some verified website counts could not be matched. Check every named record in the goal "
                        "against the live list before moving on to later tasks.")
            if fid.startswith(("editor-form:", "editor-entry:")):
                controls = visible_editor(fact, obs)
                if fid.startswith("editor-entry:"):
                    hint = (f"The website opened the editor from [{controls[0].id}]. "
                            "Use it if it matches the next unfinished part of your goal.")
                else:
                    fields = ", ".join(f"[{control.id}]" for control in controls)
                    hint = (f"The website edited {fields} together before saving. "
                            "Check those fields against the goal if this is the matching record.")
                reason = "visible_control"
            elif self.variant != "static":
                if fid.startswith("required-choice:") and fid.endswith(":due-date"):
                    field = fields_for(fact, obs)[0]
                    prefix = "Save unconfirmed. Stay here. " if self.effect in ("no_effect", "blocked") else ""
                    remedy = fact.get("remedy", "")
                    hint = (prefix + f"Set Due date [{field.id}] before saving. Required on web."
                            + (f" {remedy} worked there." if remedy else ""))
                    reason = "visible_control"
                elif fid == "transaction-order":
                    hint = state.execution.transactions.suggestion(obs)
                elif fid == "archive-tag":
                    button = unique_control(obs, "Archive bookmark")
                    hint = (f"This row showed the tag '{fact['remedy']}'. Check the edit was saved. "
                            f"If this matches the archive condition, use [{button.id}] Archive bookmark before leaving.")
                    reason = "visible_control"
                elif fid.startswith("record-choice:"):
                    control = choice_control(fact, obs)
                    hint = f"[{control.id}] {fact['remedy']} is empty. For {fact['record']}, the website selected {fact['value']}."
                    reason = "visible_control"
                elif fid in ("tag-before-read", "separate-edits") and operation == "bookmarks":
                    hint = ("Open a named bookmark row. In Edit, add the tag before removing the read-later flag. "
                            "Unlabeled icons can remove an item from this list.")
                    reason = "visible_control"
                elif fact is counting:
                    hint = (f"Check [{row_id}] {fact['record']}. Its count differs from the goal. "
                            "Use its Inventory control if available. Skip rows already at their requested amount.")
                    reason = "visible_control"
                elif fact is following:
                    hint = (f"Next website edit was {fact['record']}, visible here at [{row_id}]. "
                            f"Set {fact['remedy']} to {fact['value']} if still needed.")
                    reason = "visible_control"
                elif fid.startswith("submission:"):
                    hint, reason = submission_hint(fact, obs, operation), "visible_control"
                elif fid in ("empty-tags", "tag-before-read") and (editor := tag_input(obs)):
                    hint = (f"The website edited tags. Check the empty field [{editor.id}] beside Add before scrolling. "
                            + ("Finish other edits before marking this read." if fid == "tag-before-read"
                               else "Save each bookmark after adding its tag."))
                    reason = "visible_control"
                elif fid == "empty-tags" and local:
                    rows = [e for e in obs.elements if e.enabled and "click" in e.actions and e.name.strip()
                            and re.search(r"\S+\s+https?://", e.name, re.I)]
                    if rows:
                        hint = (f"Untagged is already open. The website edited one bookmark at a time. "
                                f"Use a named URL row such as [{rows[0].id}]. Avoid unlabeled icons.")
            break
        if (not hint and not setup and operation != "login" and not conflict and not state.suspended
                and not state.url_changed and not state.pending_on(obs) and self.variant == "adaptive"
                and (cue := state.execution.next_hint(state, obs))):
            fact, code, text = cue
            budget = (fact["id"], code)
            if not self.exposures[budget]:
                self.key = (budget, operation, code)
                chosen, reason, hint = fact["id"], code, text
                candidates.append(fact)
        if (not hint and not setup and self.variant == "adaptive" and operation in ("overview", "products", "other")
                and not state.recovering and not state.suspended and not state.url_changed
                and not state.pending_on(obs) and not blocked(obs) and not conflict):
            for rule in self.plan:
                if not rule["id"].startswith("route:") or not self.prerequisites.blocks(state, obs, rule):
                    continue
                control = route_target(rule, obs)
                budget = (rule["id"], "defer-until-created")
                if control and not self.exposures[budget]:
                    fact, chosen, reason = rule, rule["id"], "defer_until_created"
                    candidates.append(rule)
                    self.key = (budget, operation, "defer-until-created")
                    hint = (f"Defer [{control.id}] {rule['remedy']} until the named record is confirmed. "
                            "Create it using the app's navigation first.")
                    break
        if len(hint.split()) + 1 > 45:
            self.key = None
            hint, chosen, reason = "", "", "too_long"
        audit = dict(candidates=[f["id"] for f in candidates], selected=chosen, reason=reason, context=operation,
                     field_evidence=[e.name for e in dates], hint=hint, words=len(hint.split()), chars=len(hint),
                     repeated=bool(hint and hint == self.previous_text),
                     expired=bool(self.previous and (chosen != self.previous or hint != self.previous_text)))
        if semantic:
            audit["semantic_bindings"] = semantic
        if lookups:
            audit["lookup_bindings"] = lookups
        if chosen:
            audit["evidence_ids"] = list(fact.get("evidence_ids", ()))
        self.previous, self.previous_text = chosen, hint
        return audit
