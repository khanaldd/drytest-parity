"""Match edits from a verified website form to controls on the current Android screen."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from hashlib import sha256

SAVE = re.compile(r"(?:save(?: and close| changes)?|update(?: settings)?|submit|apply changes)", re.I)
EDITOR = re.compile(r"(?:add|create|change|edit|manage|configure|open|new)\s+\S.+", re.I)
MUTATION = re.compile(r"\b(?:delete|remove|send|pay|publish|archive|reset|approve|accept)\b", re.I)
PRIVATE_LABEL = re.compile(r"\b(?:sign in|log in|login|password|passcode|username|secret|token|api\s*key|pin|server address|verification code)\b", re.I)
PLACEHOLDERS = {"field", "text", "text field", "input", "select", "select option", "choose", "choose option"}
RECEIPT = re.compile(r"^(?:success[!.: ]+)?(?:"
                     r"(?:successfully\s+)?(?:saved|updated|created)(?: successfully)?[.!]?"
                     r"|(?:the\s+)?(?:[^\W\d_]+ +){1,6}(?:(?:has|have) been|was|were) "
                     r"(?:successfully )?(?:saved|updated|created)(?: successfully)?[.!]?"
                     r"|(?:[^\W\d_]+ +){1,6}(?:saved|updated|created) successfully[.!]?)$", re.I)
NOTICE_PREFIX = re.compile(r"^(?:×\s*|close\s+|dismiss\s+)+", re.I)
REJECTION = re.compile(r"\b(?:no|not|never|cannot|failed|error|unsuccessful)\b", re.I)


def label_key(name):
    """Hash only a short control label. No values, identifiers or page content are accepted."""
    label = " ".join(unicodedata.normalize("NFKC", name).split()).casefold().rstrip(":")
    if (not label or len(label) > 60 or label in PLACEHOLDERS or PRIVATE_LABEL.search(label)
            or len(label.split()) > 7 or any(not (c.isalpha() or c in " -'’") for c in label)):
        return ""
    return sha256(label.encode()).hexdigest()


def field_kind(element):
    if element.role in ("checkbox", "switch") and element.checked is not None:
        return "toggle"
    if element.role in ("select", "combobox") or "select" in element.actions:
        return "choice"
    if "type" in element.actions and element.role == "textbox":
        return "text"
    return ""


def edit_controls(obs):
    controls = {}
    counts = Counter()
    for element in obs.elements:
        kind = field_kind(element)
        label = label_key(element.name) if kind and element.enabled else ""
        if label:
            counts[label] += 1
            controls[label] = element
    return {key: element for key, element in controls.items() if counts[key] == 1}


def save_control(obs):
    matches = [e for e in obs.elements if e.role in ("button", "clickable") and "click" in e.actions
               and any(SAVE.fullmatch(label.strip()) for label in (e.name, e.tooltip))]
    return matches[0] if len(matches) == 1 else None


def editor_key(element):
    if (not element or not element.enabled or "click" not in element.actions or field_kind(element)
            or element.role not in ("link", "button", "clickable")):
        return ""
    label = element.name.strip()
    if EDITOR.fullmatch(label) and not MUTATION.search(label):
        return label_key(label)
    return ""


def _draft(obs):
    controls = edit_controls(obs)
    save = save_control(obs)
    return controls if 2 <= len(controls) <= 24 and save else {}


def capture(before, action, after, effect, error):
    """Export only the shape of an editor and evidence that particular fields changed."""
    if (before.platform != "web" or after.platform != "web" or error
            or effect in ("failed", "refused", "blocked", "no_effect", "unresolved")
            or any(e.invalid for e in after.elements)):
        return {}
    old = _draft(before)
    new = _draft(after)
    target = before.element(action.element)
    result = {}
    if not old and new and action.type == "click" and effect == "changed" and (entry := editor_key(target)):
        return {"opens_editor": entry, "draft_after": sorted(new)}
    if not old:
        return result
    result["draft_before"] = sorted(old)
    result["draft_after"] = sorted(new)
    if target and action.type == "click" and target == save_control(before) and target.enabled:
        notices = set(after.messages) - set(before.messages)
        if (any(RECEIPT.fullmatch(NOTICE_PREFIX.sub("", s.strip())) for s in notices)
                and not any(REJECTION.search(s) for s in notices)):
            result["editor_saved"] = True
        return result
    if old.keys() == new.keys() and target and (key := label_key(target.name)) in old:
        if old[key].id == target.id:
            kind = field_kind(old[key])
            if kind == field_kind(new[key]):
                if (kind == "toggle" and action.type == "click" and old[key].checked != new[key].checked
                        or kind in ("text", "choice") and action.type in ("type", "select")
                        and old[key].value != new[key].value):
                    result["editor_change"] = key
    return result


def completed_editors(events):
    """Find consecutive changes on one draft followed by an explicit save and a fresh receipt."""
    form, changes, entry = (), {}, None
    previous = 0
    for key, event in events:
        step = int(key[1:])
        if step != previous + 1:
            form, changes, entry = (), {}, None
        previous = step
        action = event["action"]
        before = tuple(action.get("draft_before", ()))
        after = tuple(action.get("draft_after", ()))
        if action.get("opens_editor") and after:
            form, changes, entry = after, {}, (action["opens_editor"], key)
            continue
        if not before or before != form:
            form, changes, entry = before, {}, None
        if action.get("editor_saved"):
            if len(changes) >= 2:
                keys = tuple(changes)[:4]
                refs = (*(changes[k] for k in keys), key)
                yield keys, refs, entry
            form, changes, entry = (), {}, None
        elif before and before == after and (field := action.get("editor_change")) in before:
            if len(changes) < 4:
                changes.setdefault(field, key)
        elif before and before == after and action.get("kind") in ("wait", "scroll"):
            continue
        else:
            form, changes, entry = (), {}, None


def visible_editor(fact, obs):
    """Return numbered controls only when they all match one editable form."""
    if obs.platform != "android":
        return []
    keys = fact.get("controls", ())
    if not keys:
        return []
    if fact["id"].startswith("editor-entry:"):
        if save_control(obs):
            return []
        matches = [e for e in obs.elements if editor_key(e) == keys[0]]
        return matches if len(matches) == 1 else []
    controls = _draft(obs)
    if not all(key in controls for key in keys):
        return []
    return [controls[key] for key in keys]
