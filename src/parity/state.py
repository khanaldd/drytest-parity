"""Reading the server's stored data: the ground truth both runs are compared on.

A probe is one read-only API call. Only the fields listed in the probe's `keep`
are retained, so ids, timestamps and other values that differ between two
correct runs never reach the comparison.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from typing import Any

from .config import Expectation, Journey, ProbeSpec, ServiceConfig, render
from .errors import ConfigError, EnvError

_MISSING = object()


class FormBody(dict):
    """A request body sent form-encoded (application/x-www-form-urlencoded), not as JSON: for APIs that read
    nothing else, such as qBittorrent's Web API ([[prepare]] / [[cleanup]] calls with `form = { ... }`)."""


def http_json(
    method: str, url: str, headers: dict[str, str] | None = None, body: Any = None, timeout: float = 15,
    *, bearer_token: str = "",
) -> tuple[int, Any]:
    """One HTTP call. Returns (status, parsed JSON or None). Network failure raises EnvError."""
    data = None
    request_headers = {"Accept": "application/json", **(headers or {})}
    if isinstance(body, FormBody):
        data = urllib.parse.urlencode(body).encode("utf-8")
        request_headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, method=method, headers=request_headers)  # noqa: S310
    if bearer_token:
        request.add_unredirected_header("Authorization", f"Bearer {bearer_token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, OSError) as exc:
        raise EnvError(f"{method} {url} failed: {exc}") from exc
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


def dig(data: Any, path: str) -> Any:
    """Follow a dotted path through dicts and lists. Returns _MISSING if it does not exist.

    A part "*" takes the rest of the path in every entry of a list, and gives the list of what was found:
    "members.*.name" is the names of all members (entries without the field are left out)."""
    current = data
    parts = path.split(".")
    for index, part in enumerate(parts):
        if part == "*":
            if not isinstance(current, list):
                return _MISSING
            rest = ".".join(parts[index + 1:])
            found = [dig(item, rest) if rest else item for item in current]
            return [value for value in found if value is not _MISSING]
        if isinstance(current, dict):
            if part not in current:
                return _MISSING
            current = current[part]
        elif isinstance(current, list):
            if not part.isdigit() or int(part) >= len(current):
                return _MISSING
            current = current[int(part)]
        else:
            return _MISSING
    return current


def dig_kept(data: Any, path: str) -> Any:
    """Like dig, for stored probe data: a kept field such as "milestone.title" is stored under
    that dotted name (see _pick), so "1.milestone.title" must also find {"milestone.title": ...}.
    At each dict the longest dotted name that exists is tried first. _MISSING if nothing fits."""
    parts = path.split(".")

    def walk(current: Any, index: int) -> Any:
        if index == len(parts):
            return current
        if isinstance(current, dict):
            for end in range(len(parts), index, -1):
                key = ".".join(parts[index:end])
                if key in current:
                    found = walk(current[key], end)
                    if found is not _MISSING:
                        return found
            return _MISSING
        if isinstance(current, list):
            part = parts[index]
            if not part.isdigit() or int(part) >= len(current):
                return _MISSING
            return walk(current[int(part)], index + 1)
        return _MISSING

    return walk(data, 0)


def _pick(item: Any, keep: tuple[str, ...]) -> Any:
    if not isinstance(item, dict):
        return item
    picked: dict[str, Any] = {}
    for key in keep:
        value = dig(item, key)
        picked[key] = None if value is _MISSING else value
    return picked


def round_number(value: Any, step: float) -> Any:
    """`value` rounded to the nearest multiple of `step`; anything that is not a number is left alone."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    rounded = round(value / step) * step
    return int(rounded) if float(rounded).is_integer() else rounded


def _rounded(item: Any, spec: ProbeSpec) -> Any:
    if not spec.round_to or not isinstance(item, dict):
        return item
    return {key: round_number(value, dict(spec.round_to)[key]) if key in dict(spec.round_to) else value
            for key, value in item.items()}


def normalize(data: Any, spec: ProbeSpec, run_tag: str = "") -> Any:
    """Reduce a probe's reply to the kept fields, in a stable order.

    With spec.tagged_by and a run tag, only the entries whose tagged_by field contains the tag are kept.
    """
    if spec.items:
        found = dig(data, spec.items)
        data = [] if found is _MISSING else found
    if isinstance(data, list):
        if spec.tagged_by and run_tag:
            data = [item for item in data if run_tag in str(dig(item, spec.tagged_by))]
        items = [_rounded(_pick(item, spec.keep), spec) for item in data]
        if spec.sort_by is not None:
            items.sort(key=lambda item: json.dumps(item.get(spec.sort_by) if isinstance(item, dict) else item,
                                                    sort_keys=True, default=str))
        return items
    return _rounded(_pick(data, spec.keep), spec)


def api_headers(service: ServiceConfig, token: str) -> dict[str, str]:
    """The headers of every API call: [api] headers plus the authorization header."""
    headers = dict(service.api.headers)
    headers[service.api.auth_header] = render(service.api.auth_value, {"token": token}, "[api] auth_value")
    return headers


# What a run's own random tag is replaced with in stored data, so that two runs that created
# "parity-3f9a01c2" and "parity-77b0e4d1" are compared as both having created "parity-{run_tag}".
TAG_MARK = "{run_tag}"


def mask_run_tag(data: Any, tag: str) -> Any:
    """`data` with every occurrence of the run's tag, in any string, replaced by TAG_MARK."""
    if not tag:
        return data
    if isinstance(data, str):
        return data.replace(tag, TAG_MARK)
    if isinstance(data, list):
        return [mask_run_tag(item, tag) for item in data]
    if isinstance(data, dict):
        return {key: mask_run_tag(value, tag) for key, value in data.items()}
    return data


def capture_state(
    service: ServiceConfig, journey: Journey, variables: dict[str, str], base_url: str, token: str
) -> dict[str, Any]:
    """Run every probe of a journey. Returns {label: {"status": int, "data": ...}}."""
    headers = api_headers(service, token)

    def read(use: Any) -> dict[str, Any]:
        spec = service.probes[use.probe]
        where = f"journey '{journey.id}' probe '{use.label}'"
        args = {
            key: urllib.parse.quote(render(value, variables, where), safe="")
            for key, value in use.args.items()
        }
        status, data = http_json("GET", base_url + render(spec.path, args, where), headers)
        if status == 200 and spec.detail:
            data, spec = with_details(data, spec, base_url, headers, where), replace(spec, items="")
        return {"status": status, "data": normalize(data, spec, variables.get("run_tag", "")) if status == 200 else None}

    if len(journey.probes) < 2:
        return {use.label: read(use) for use in journey.probes}
    # Only reads, sent together: one after the other they took 0.4 s after every step (Invoice Ninja, 2026-12-21).
    with ThreadPoolExecutor(min(6, len(journey.probes))) as pool:
        return dict(zip([use.label for use in journey.probes], pool.map(read, journey.probes)))


def with_details(data: Any, spec: ProbeSpec, base_url: str, headers: dict[str, str], where: str,
                 http: Any = None) -> list[Any]:
    """The listed entries, each merged with its own details (spec.detail, filled from the entry's fields). An entry
    whose details cannot be read keeps only its listed fields (and 'detail_status'), so the detail fields read as
    missing and the comparison shows it."""
    http = http or http_json
    found = dig(data, spec.items) if spec.items else data
    entries = found if isinstance(found, list) else []
    merged: list[Any] = []
    for entry in entries:
        if not isinstance(entry, dict):
            merged.append(entry)
            continue
        fields = {key: urllib.parse.quote(str(value), safe="") for key, value in entry.items()
                  if isinstance(value, (str, int, float)) and not isinstance(value, bool)}
        status, reply = http("GET", base_url + render(spec.detail, fields, f"{where} detail"), headers)
        details = dig(reply, spec.detail_at) if spec.detail_at else reply
        if status == 200 and spec.detail_as and details is not _MISSING:
            merged.append({**entry, spec.detail_as: details})
        elif status == 200 and isinstance(details, dict):
            merged.append({**entry, **details})
        else:
            merged.append({**entry, "detail_status": status})
    return merged


@dataclass(frozen=True)
class Difference:
    label: str
    path: str
    reference: Any
    target: Any

    def describe(self) -> str:
        where = f"{self.label}: {self.path}" if self.path else self.label
        return f"{where}: reference={json.dumps(self.reference, ensure_ascii=False)} target={json.dumps(self.target, ensure_ascii=False)}"


def _diff(reference: Any, target: Any, path: str, out: list[tuple[str, Any, Any]]) -> None:
    if isinstance(reference, dict) and isinstance(target, dict):
        for key in sorted(set(reference) | set(target)):
            child = f"{path}.{key}" if path else key
            if key not in reference:
                out.append((child, None, target[key]))
            elif key not in target:
                out.append((child, reference[key], None))
            else:
                _diff(reference[key], target[key], child, out)
    elif isinstance(reference, list) and isinstance(target, list):
        if len(reference) != len(target):
            out.append((f"{path}.length" if path else "length", len(reference), len(target)))
        for index in range(min(len(reference), len(target))):
            _diff(reference[index], target[index], f"{path}.{index}" if path else str(index), out)
    elif reference != target or type(reference) is not type(target):
        out.append((path, reference, target))


def diff_states(reference: dict[str, Any], target: dict[str, Any]) -> list[Difference]:
    """Every place where two captured states differ."""
    differences: list[Difference] = []
    for label in sorted(set(reference) | set(target)):
        if label not in reference or label not in target:
            differences.append(Difference(label, "", reference.get(label), target.get(label)))
            continue
        found: list[tuple[str, Any, Any]] = []
        _diff(reference[label], target[label], "", found)
        differences.extend(Difference(label, path, ref, tgt) for path, ref, tgt in found)
    return differences


def check_expectations(
    expectations: tuple[Expectation, ...], state: dict[str, Any], variables: dict[str, str], journey_id: str
) -> list[str]:
    """Check the reference run's stored result against what the journey's author expects."""
    failures: list[str] = []
    for expectation in expectations:
        where = f"journey '{journey_id}' expect '{expectation.label}.{expectation.path}'"
        wanted = render(expectation.equals, variables, where)
        entry = state.get(expectation.label)
        if entry is None:
            raise ConfigError(f"{where}: probe '{expectation.label}' was not captured")
        if entry["status"] != 200:
            failures.append(f"{expectation.label}: the server answered {entry['status']}, expected 200")
            continue
        actual = dig_kept(entry["data"], expectation.path)
        if actual is _MISSING:
            failures.append(f"{expectation.label}.{expectation.path}: not present in the stored data")
        elif str(actual) != wanted:
            failures.append(f"{expectation.label}.{expectation.path}: expected {wanted!r}, found {actual!r}")
    return failures
