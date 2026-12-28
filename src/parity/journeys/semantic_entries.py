"""Conservative, hint-only entry points learned from visible website transitions."""
import re


# Treat these as semantic synonyms, never fuzzy labels or evidence of APK success.
# In particular, “Publish release” and “Create pull request” are web commit controls,
# not aliases for opening a form.
ENTRY = {
    "folder": ("New folder", ("Create folder", "Create new folder", "Add folder"),
               ("Files", "All files", "Folders", "Browse files", "Folder list")),
    "release": ("New release", ("Create release form", "Add release"),
                ("Releases", "Release list")),
    "pull-request": ("New pull request", ("Open a pull request", "Start pull request", "Add pull request"),
                     ("Pull requests", "Pull request list")),
}
DRAFT = re.compile(r"^(?:new|create|edit|update|rename|publish|merge|discard|delete|confirm|move|copy)\b", re.I)
COMMIT = re.compile(r"^(?:save|submit|confirm|discard|publish|merge|delete|create)(?:\b|$)", re.I)
UNSAFE_ANNOTATION = re.compile(r"^(?:save|submit|confirm|discard|publish|merge|delete|rename)(?:\b|$)", re.I)


def normalize(text):
    return " ".join(text.casefold().split())

def headings(snapshot):
    return tuple(str(text).strip().casefold() for text in snapshot.get("headings", []))


def fields(snapshot):
    return {str(field.get("field", "")).strip().casefold() for field in snapshot.get("fields", [])}


def entered(kind, snap):
    title = headings(snap)
    names = fields(snap)
    if kind == "folder":
        return "create new folder" in title and "folder name" in names
    if kind == "release":
        return {"tag name", "release title"} <= names
    return any(t == "new pull request" or t.startswith("new pull request select the branch ") for t in title)


def relevant(goal, kind):
    word = {"folder": r"folders?", "release": r"releases?", "pull-request": r"pull requests?"}[kind]
    return bool(re.search(rf"\b{word}\b", goal, re.I))


def discover_entries(events, goal):
    """Emit only the first verified entry of each kind. Never copy website values or commit actions."""
    emitted = set()
    for ref, event in events:
        if event.get("context") != "other" or event.get("outcome") != "changed":
            continue
        action = event.get("action") or {}
        if action.get("kind") != "click":
            continue
        for kind, (label, _, _) in ENTRY.items():
            if (kind not in emitted and relevant(goal, kind)
                    and str(action.get("target", "")).strip().casefold() == label.casefold()
                    and not entered(kind, event["before"]) and entered(kind, event["after"])):
                emitted.add(kind)
                yield kind, ref, label


def bind_entry(fact, obs, goal):
    """Return one currently visible semantic target and a privacy-safe diagnostic, or abstain."""
    kind = str(fact.get("operation", "")).removeprefix("entry-")
    if obs.platform != "android":
        return None, "not_android"
    if kind not in ENTRY or not relevant(goal, kind) or not fact.get("evidence_ids"):
        return None, "operation_mismatch"
    label, aliases, areas = ENTRY[kind]
    if fact.get("remedy") != label:
        return None, "unrecognized_website_label"
    primary = obs.text.split("|", 1)[0].strip()
    if DRAFT.match(primary) or any(DRAFT.match(heading.strip()) for heading in obs.headings):
        return None, "active_draft"
    titles = {normalize(t) for t in (*obs.headings, primary)}
    if not titles.intersection(map(normalize, areas)):
        return None, "surface_mismatch"
    accepted = {normalize(t) for t in (label, *aliases)}

    def semantic_label(e):
        # A tooltip can name an unlabeled icon, but cannot contradict a different visible caption.
        return normalize(e.name or e.tooltip)

    matching = [e for e in obs.elements if semantic_label(e) in accepted]
    viable = [e for e in matching if e.enabled and not e.invalid and not e.selected and "click" in e.actions
              and "type" not in e.actions and not UNSAFE_ANNOTATION.match(e.tooltip.strip())]
    if len(viable) > 1:
        return None, "ambiguous_control"
    if not viable or viable[0].role not in ("button", "menuitem", "clickable"):
        return None, "unavailable_control" if matching else "unmatched_control"
    target = viable[0]
    if any(e is not target and (e.invalid
            or "type" in e.actions and e.role != "searchbox"
            and not re.match(r"^(?:search|filter)(?:\b|$)", e.name.strip(), re.I)
            or e.enabled and COMMIT.match(e.name.strip()))
            for e in obs.elements):
        return None, "active_draft"
    return target, "exact_label" if semantic_label(target) == normalize(label) else "semantic_alias"


def entry_target(fact, obs, goal):
    return bind_entry(fact, obs, goal)[0]
