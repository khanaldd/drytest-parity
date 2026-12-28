"""Writes the record of a bug (dataset/<slug>/) in the form of the other records: rec(slug, ...). Run in the project's folder."""
import hashlib
import os
import tomllib
from pathlib import Path

L, D = "=" * 100, "-" * 100


def num(lines):
    return "\n".join(f"{i}. {x}" for i, x in enumerate(lines, 1))


def rec(slug, *, app, issue, title, opened, fix, before, after, after_note, server, api_check, symptom, website_stores, app_stores, steps, web, needs, domain, api,
        website, source, why, validation, second_app="", report_note="", built="2026-12-24"):
    k = Path("dataset") / slug
    k.mkdir(parents=True, exist_ok=True)
    w = lambda f, x: (k / f).write_text(x.strip("\n") + "\n", encoding="utf-8", newline="\n")
    site = tomllib.loads((Path("config") / slug / "service.toml").read_text(encoding="utf-8"))
    c = site["android"]
    g = tomllib.loads((Path("config") / slug / "journeys.toml").read_text(encoding="utf-8"))["journey"][0]
    apk = Path(os.path.expandvars(c["apk"]))
    data = apk.read_bytes()
    port = site["server"]["web_url"].rsplit(":", 1)[1]
    fixed_file = c.get("apk_fixed", "").rsplit("/", 1)[-1] or after_note["file"]
    fixed_url = c.get("apk_fixed_url", "") or after_note["url"]
    fixed_code = f", versionCode {c['version_code_fixed']}" if c.get("version_code_fixed") else ""
    w("bug.md", f"""# {app} #{issue.rsplit('/', 1)[1]}: {title}

- Report:           {issue} (opened {opened})
- The fix:          {fix}, in {after}
- APK before fix:   {before}, versionCode {c['version_code']}{report_note}
- APK after fix:    {after}{fixed_code} (see apk-after.txt)
- Server version:   {server}
- Server API check: {api_check}
- Record from:      our own search of the projects' issues (dataset/CANDIDATES.md, 2026-12-24)

## Symptom on the server (one sentence)
{symptom}

## Steps in the app (after connecting)
{num(steps)}

## Neutral goal (the task without the symptom)
{g['goal']}

## Expected difference
Website stores: {website_stores}
App (before fix) stores: {app_stores}

## Needs
{needs}""")
    w("app.txt", f"""APP:          {app}, package {c['package']}, source {source}
Server:       {server}; images pinned in docker/{slug}
""" + (f"Second app:   {second_app}\n" if second_app else "") + f"""Website:      {website}
API:          {api}
Account:      {site['account'].get('email') or site['account']['username']}, made with the server (docker/{slug}/recipe.py)
Domain:       {domain}
Site:         config/{slug} (built {built}; journey {g['id']}), port {port}; the emulator reaches it at 10.0.2.2:{port}""")
    w("journey.txt", f"""{L}
THE JOURNEY, LINE BY LINE
{L}

Where it comes from: {issue} (word for word in bug-report.txt).

A. WHAT BOTH AGENTS GET
{D}
    The bug report as the reporter wrote it, and how to connect. Not the steps below, not the expected values.

B. WHAT IS ON THE SERVER BEFORE THE TASK (made with the server, not by the agents)
{D}
    {needs}

C. A PATH IN THE APP
{D}
{num(steps)}

D. THE SAME ON THE WEBSITE
{D}
{num(web)}""")
    w("apk-before.txt", f"""File:         {apk.name}
URL:          {c['apk_url']}
Package:      {c['package']}
Version:      {before}, versionCode {c['version_code']}
Size:         {len(data)} bytes
SHA-256:      {hashlib.sha256(data).hexdigest()}
Checked:      {built}, downloaded and read with aapt2
Why this version: {why}""")
    w("apk-after.txt", f"""File:         {fixed_file}
URL:          {fixed_url}
Package:      {c['package']}
Version:      {after}{fixed_code}
Size:         {after_note['size']} (not downloaded, the tests use only the APK with the bug)
Why this version: it has the fix""")
    w("validation.md", f"# Validation: {slug}\n\n{validation}")
