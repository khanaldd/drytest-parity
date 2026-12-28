"""Current-run evidence gates for named entities created before later website operations."""
import re


def key(value):
    return " ".join(str(value or "").casefold().split())


def evidence_steps(fact):
    return [int(e[1:]) for e in fact.get("evidence_ids", ()) if re.fullmatch(r"W[1-9]\d*", e)]


class Prerequisites:
    def __init__(self, plan):
        self.producers = {}
        self.by_operation = {}
        for fact in plan:
            event = evidence_steps(fact)
            record = key(fact.get("record"))
            # Draft field captions or a name in the goal alone cannot prove a dependency.
            if (fact["id"].startswith("draft:") and fact.get("operation") == "create"
                    and key(fact.get("remedy")) in ("name", "title")
                    and fact.get("strength") == "demonstrated" and record
                    and record == key(fact.get("value")) and len(event) >= 2):
                self.producers[record] = min(self.producers.get(record, max(event)), max(event))
        for fact in plan:
            record = key(fact.get("record"))
            event = evidence_steps(fact)
            if (fact["id"].startswith("submission:") and record in self.producers and event
                    and self.producers[record] < min(event) and fact.get("operation") != "create"):
                self.by_operation.setdefault(fact["operation"], set()).add(record)

    def promised(self, op, record=""):
        needs = self.by_operation.get(op, set())
        return (needs & {key(record)}) if record else needs

    def missing(self, state, obs, op, record=""):
        verified = set(getattr(state, "memory_created", ()))
        # A selectable, uniquely matching live result is stronger evidence than typed form text.
        if (not getattr(state, "pending", "") and not any(item.invalid for item in obs.elements)):
            targets = self.promised(op, record)
            for name in targets:
                candidates = [e for e in obs.elements if e.enabled and e.role in ("option", "listitem")
                              and "click" in e.actions and key(e.name) == name]
                if len(candidates) == 1 or (key(getattr(state, "selected", "")) == name
                        and not getattr(state, "query", "")
                        and any(key(e.value) == name and not e.focused for e in obs.elements)):
                    verified.add(name)
        return self.promised(op, record) - verified

    def blocks(self, state, obs, fact):
        return bool(self.missing(state, obs, fact.get("operation"), fact.get("record")))

    def record_creation(self, state, obs):
        # The caller has already recorded a confirmed create, not merely a filled draft.
        shown = {key(e.value) for e in obs.elements if "type" in e.actions
                 and key(e.name) in ("name", "title") and e.value}
        matches = shown & self.producers.keys()
        if not matches and not shown:
            matches = {key(getattr(state, "object", ""))} & self.producers.keys()
        if len(matches) == 1:
            state.memory_created.update(matches)
