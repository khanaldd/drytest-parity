"""Preparing and cleaning up a journey on a hosted service, through its API.

A local test server is reset from a snapshot before every journey. A real service such
as GitHub, or a server running in Docker, is not reset; each journey run instead works in
things made for it alone: [[prepare]] calls create them (a repository named
"parity-{run_tag}", a seed issue), and [[cleanup]] calls remove them afterwards, even when
the journey failed.

A call can keep values from its answer for later calls (`save`): the id of the album it
created, or the id of the album the journey created, found by its name.

Safety rule: a DELETE is sent only if its path contains this run's random tag, or an id
that this run created (saved from the answer to one of its own POST calls) or found by a
filter that contains its tag. The tool can therefore remove only what the same run made,
never an existing repository, album or project of the account.
"""

from __future__ import annotations

import time
import urllib.parse
from collections.abc import Callable
from typing import Any

from .config import ApiCall, call_placeholders, parse_selector, render
from .errors import EnvError
from .state import _MISSING, FormBody, dig, http_json

# A thing created a moment ago is sometimes not visible to the next call yet (GitHub creates a
# repository's first commit in the background). These answers are retried; any other is final.
_NOT_READY = (404, 409, 422)
_ATTEMPTS = 4
_PAUSE_S = 2.0

HttpCall = Callable[..., tuple[int, Any]]


def render_body(body: Any, variables: dict[str, str], where: str) -> Any:
    """Every string inside a body (tables and lists included) with its placeholders filled."""
    if isinstance(body, str):
        return render(body, variables, where)
    if isinstance(body, list):
        return [render_body(item, variables, where) for item in body]
    if isinstance(body, dict):
        return {key: render_body(value, variables, where) for key, value in body.items()}
    return body


def call_path(call: ApiCall, variables: dict[str, str], where: str) -> str:
    """The call's path with each placeholder value URL-encoded, as probes do."""
    quoted = {key: urllib.parse.quote(value, safe="") for key, value in variables.items()}
    return render(call.path, quoted, where)


def select(data: Any, selector: str, variables: dict[str, str], where: str) -> tuple[str | None, bool]:
    """(the value at `selector` as text, or None if absent; whether a filter on the run's tag found it)."""
    current = data
    tagged = False
    run_tag = variables.get("run_tag", "")
    for part in parse_selector(selector):
        if isinstance(part, tuple):
            field_name, template = part
            wanted = render(template, variables, where)
            if run_tag and run_tag in wanted:
                tagged = True
            if not isinstance(current, list):
                return None, False
            current = next((item for item in current if _text(dig(item, field_name)) == wanted), _MISSING)
        else:
            current = dig(current, part)
        if current is _MISSING:
            return None, False
    if isinstance(current, bool) or not isinstance(current, str | int):
        return None, False
    return str(current), tagged


def _text(value: Any) -> str | None:
    if value is _MISSING or isinstance(value, dict | list) or value is None:
        return None
    return str(value)


def check_delete(method: str, path: str, run_tag: str, where: str, own_values: set[str] | frozenset[str] = frozenset()) -> None:
    """Refuse a DELETE that is not limited to what this run created."""
    if method != "DELETE":
        return
    segments = path.split("?", 1)[0].strip("/").split("/")
    if len(run_tag) >= 8 and run_tag in path:
        return
    if any(segment in own_values for segment in segments if segment):
        return
    raise EnvError(f"{where}: refused DELETE {path}: the path holds neither this run's tag nor an id this run "
                   "created, so it could remove something the run did not create")


def run_calls(
    calls: tuple[ApiCall, ...],
    *,
    base_url: str,
    headers: dict[str, str],
    variables: dict[str, str],
    run_tag: str,
    what: str,
    log: Callable[[str], None],
    keep_going: bool = False,
    own_values: set[str] | None = None,
    http: HttpCall = http_json,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Send each call in order. A status outside the call's `ok` list raises EnvError.

    Saved values are added to `variables` (so probes and later paths can use them) and, when
    the run created them, to `own_values` (so a later DELETE may name them).

    With keep_going (cleanup), every call is still tried after a failure, and the failures
    are raised together at the end, so one stuck call does not leave everything else behind.
    A cleanup call that needs a value nobody saved (the journey never created the thing) is
    skipped: there is nothing to remove.
    """
    own = own_values if own_values is not None else set()
    failures: list[str] = []
    for number, call in enumerate(calls, start=1):
        where = f"{what} call {number}"
        missing = sorted(name for name in call_placeholders(call) if name not in variables)
        if missing:
            names = ", ".join("{" + name + "}" for name in missing)
            if keep_going:
                log(f"  {what}: skipped {call.method} {call.path}: nothing to remove ({names} was not found)")
                continue
            raise EnvError(f"{where}: {call.method} {call.path} needs {names}, which no earlier call saved")
        try:
            path = call_path(call, variables, where)
            check_delete(call.method, path, run_tag, where, own)
            body = render_body(call.body, variables, where) if call.body is not None else None
            if call.form and body is not None:
                body = FormBody(body)
            status: int | None = None
            reply: Any = None
            for attempt in range(1, _ATTEMPTS + 1):
                status, reply = http(call.method, base_url + path, headers, body)
                if status in call.ok or status not in _NOT_READY or attempt == _ATTEMPTS:
                    break
                sleep(_PAUSE_S)
            if status not in call.ok:
                detail = str(reply)[:300] if reply is not None else "no body"
                raise EnvError(f"{where}: {call.method} {path} answered HTTP {status} ({detail})")
            log(f"  {what}: {call.method} {path} -> {status}")
            for name, selector in call.save:
                value, tagged = select(reply, selector, variables, where)
                if value is None:
                    message = f"{where}: {call.method} {path}: the answer has nothing at '{selector}' for {{{name}}}"
                    if keep_going:
                        log(f"  {what}: {message}; later calls that need it are skipped")
                        continue
                    raise EnvError(message)
                variables[name] = value
                if call.method == "POST" or tagged:
                    own.add(value)
        except EnvError as exc:
            if not keep_going:
                raise
            failures.append(str(exc))
    if failures:
        raise EnvError("; ".join(failures))
