"""Follow a verified website sequence on visible Android forms without confirming writes."""
from __future__ import annotations

import re

from .evidence import WRITE_FAILURE, blocked


def transaction_form_view(obs):
    if obs.platform != "android" or obs.text.split("|", 1)[0].strip().casefold() != "add transaction":
        return False
    labels = {e.name.casefold() for e in obs.elements if e.enabled}
    return ("save" in labels and "transaction title" in labels
            and ({"own account", "foreign account"} <= labels
                 or {"source account", "destination account"} <= labels))


def dashboard(obs):
    return (obs.platform == "android" and obs.text.split("|", 1)[0].strip().casefold() == "main dashboard"
            and any(e.enabled and e.name.casefold() == "add transaction" for e in obs.elements))


class TransactionProgress:
    """Only an observed top-level submission can advance the suggested order.

    The counter concerns submissions, never verified saves. Closing a picker or
    starting over in an abandoned form leaves the website position unchanged.
    """
    def __init__(self, plan):
        order = next((f["remedy"] for f in plan if f["id"] == "transaction-order"), "")
        forms = order.split(" then ")
        self.forms = forms if (2 <= len(forms) <= 8 and all(
            re.fullmatch(r"(?:split )?(?:deposit|withdrawal|transfer)", name) for name in forms)) else ()
        self.submitted = 0
        self.selected = ""
        self.on_entry = self.in_form = False

    def observe(self, before, action, after, error, performed):
        self.on_entry = False
        if not self.forms or not performed or error:
            return
        item = before.element(action.element)
        label = item.name.strip().casefold() if item and action.type == "click" else ""
        if dashboard(before) and label == "add transaction" and transaction_form_view(after):
            self.in_form = True
            self.selected = ""
            self.on_entry = not any(e.value for e in after.elements if "type" in e.actions)
        elif (self.in_form and label in ("withdrawal", "deposit", "transfer")
              and transaction_form_view(before) and transaction_form_view(after)
              and {"withdrawal", "deposit", "transfer"} <= {e.name.casefold() for e in before.elements}):
            self.selected = label
        elif self.in_form and dashboard(after):
            self.in_form = False
            if (not transaction_form_view(before) or label != "save" or blocked(after)
                    or any(WRITE_FAILURE.search(s) for s in (*after.messages, after.text))):
                return
            # A transfer has a different pair of fields. Stop if the two routes have diverged.
            if self.submitted >= len(self.forms):
                return
            expected = self.forms[self.submitted]
            transfer = {"source account", "destination account"} <= {e.name.casefold() for e in before.elements}
            if (transfer != expected.endswith("transfer")
                    or (self.selected and self.selected != expected.removeprefix("split "))):
                self.forms = ()
                return
            self.submitted += 1

    def suggestion(self, obs):
        if (not self.on_entry or self.submitted >= len(self.forms)
                or not transaction_form_view(obs) or blocked(obs)):
            return ""
        kind = self.forms[self.submitted]
        detail = ("Keep the splits together." if kind.startswith("split ") else
                  "Check the source and destination." if kind == "transfer" else
                  "Check the account direction.")
        return (f"Website entry {self.submitted + 1} of {len(self.forms)} was a {kind}. "
                "If it matches the next unfinished goal, check the type before filling accounts. " + detail)
