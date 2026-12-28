"""Opt-in synthetic task context; never stores PNG data in observations."""
import json
import re

from .secretvalues import BLANK

# No app-content-only trusted capture exists. Filtered XML and foreground ownership
# do not describe every display pixel. A transport capability flag cannot change this.
APP_CONTENT_IMAGE_TRANSPORT_READY = False
MAX_IMAGE_BYTES = 1_000_000
MAX_XML_BYTES = 2400
MAX_CONTROLS = 16
_SENSITIVE = re.compile(r"\b(?:sign[ -]?in|log[ -]?in|pass(?:word|code)|verification|permission|authentication|oauth|credential|secret|token|account|otp|2fa|mfa|biometric|allow access|choose an account)\b|\*{8}|<<[a-z_]+>>", re.I)
_IDENTIFIER = re.compile(r"[\w.+-]+@[\w.-]+|https?://\S+|\b[a-f0-9]{16,}\b|\b\d{6,}\b", re.I)

def sensitive(observation, sanitize=lambda value: value):
    values = [observation.location, observation.title, observation.text, *observation.headings,
              *observation.messages, *observation.groups]
    for element in observation.elements:
        values += [element.name, element.value, element.role, element.group, element.tooltip]
    return any(_SENSITIVE.search(value) or sanitize(value) != value for value in values)

def describe_controls(observation, sanitize):
    def clean(value):
        return _IDENTIFIER.sub(BLANK, sanitize(value))[:96]

    lines = []
    used = 0
    controls = sorted(observation.elements, key=lambda e: (not e.focused, "type" not in e.actions, not e.name, e.id))
    for element in controls:
        if not element.enabled or not element.actions:
            continue
        row = json.dumps({"id": element.id, "role": clean(element.role), "name": clean(element.name),
                          "group": clean(element.group), "focus": element.focused,
                          "editable": "type" in element.actions, "bounds": element.bounds},
                         separators=(",", ":"), ensure_ascii=False)
        size = len(row.encode("utf-8")) + 1
        if used + size > MAX_XML_BYTES or len(lines) >= MAX_CONTROLS:
            break
        used += size
        lines.append(row)
    return "\n".join(lines)
