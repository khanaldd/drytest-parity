"""Looks at two screens with the tool's own drivers and fixed steps, without a language model: BeeCount's website when an account
cannot be created, and Element's message field when a member is to be mentioned."""
import json, os, pathlib, re, subprocess, sys, time

BUG = sys.argv[1]
OUT = pathlib.Path("results/proof") / BUG
OUT.mkdir(parents=True, exist_ok=True)
if subprocess.run(["bash", "servers.sh", "up", BUG]).returncode:
    sys.exit(2)
sys.path.insert(0, "src")
from parity.cli import _log, servers_env_file
from parity.config import load_config
from parity.dotenv import load_env_file
from parity.models import Action
from parity.orchestrator import App

root = pathlib.Path.cwd()
load_env_file(servers_env_file(root))
app = App(root, load_config(root / "config" / BUG), _log)
password = app.password()


def show(name, obs):
    text = (f"location: {obs.location}\n{obs.text}\n" + "\n".join(f"[{e.id}] {e.role} {e.name!r} value={e.value!r}" for e in obs.elements))
    text = text.replace(password, "SECRET")
    (OUT / f"{name}.txt").write_text(text, encoding="utf-8")
    print(f"--- {name}\n{text[:2500]}", flush=True)


def pick(obs, words, role=None, last=False):
    hits = [e for e in obs.elements if re.search(words, e.name, re.I) and (role is None or e.role == role)]
    if not hits:
        raise SystemExit(f"NOT FOUND {words}: {[e.name for e in obs.elements]}")
    return hits[-1 if last else 0].id


def do(driver, kind, words, text=None, role=None, last=False, wait=2.0):
    for turn in range(8):
        obs = driver.observe()
        if any(re.search(words, e.name, re.I) and (role is None or e.role == role) for e in obs.elements):
            break
        time.sleep(2)
    driver.act(Action(kind, words, element=pick(obs, words, role, last), text=text), obs)
    print("did", kind, words, flush=True)
    time.sleep(wait)


if BUG == "beecount-574":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    do(d, "type", "email", "tester@example.test", "textbox", wait=0)
    do(d, "type", "password", password, "textbox", wait=0)
    do(d, "click", "^log ?in$|^sign in$", role="button", wait=4)
    do(d, "click", "^accounts$")
    do(d, "click", "create account")
    do(d, "type", "^name", "Real estate x1", "textbox", wait=0)
    do(d, "type", "^init", "100", "textbox", wait=0)
    do(d, "click", "^create account$", role="button", last=True, wait=0)
    for i in range(6):
        show(f"after-{i}", d.observe())
        found = d._page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => !e.children.length && /ledger from/i.test(e.innerText || ''))
          .map(e => { const up = []; for (let a = e; a && a !== document.documentElement; a = a.parentElement) { const c = getComputedStyle(a), r = a.getBoundingClientRect();
            up.push({tag: a.tagName, attrs: [...a.attributes].map(x => x.name + '=' + x.value.slice(0, 160)).join(' '), position: c.position, z: c.zIndex, events: c.pointerEvents, box: [r.x, r.y, r.width, r.height].map(Math.round)}); } return up; })""")
        print(i, "TOAST", json.dumps(found), flush=True)
        d._page.screenshot(path=str(OUT / f"after-{i}.png"))
        time.sleep(1)
    d.close()
elif BUG == "kitchenowl-759":
    for turn in range(3):
        d = app.make_driver("web", "/", signed_out=True)
        d.open(); time.sleep(5)
        obs = d.observe()
        if any("accessibility" in e.name.lower() for e in obs.elements):
            do(d, "click", "accessibility")
        do(d, "type", "^Username$", "tester", "textbox", last=bool(turn % 2), wait=1)
        do(d, "type", "^Password$", password, "textbox", wait=1)
        do(d, "click", "^login$", role="button", wait=6)
        obs = d.observe(); show(f"{turn}-signed-in", obs)
        print("RESULT", turn, "signed in:", "/signin" not in obs.location and "Wrong" not in obs.text, flush=True)
        d.close()
elif BUG == "fossify-641":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    do(d, "type", "account name", "tester", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^log in$", role="button", wait=6)
    do(d, "click", "^calendar$", role="link", wait=8)
    obs = d.observe(); show("calendar", obs); d._page.screenshot(path=str(OUT / "calendar.png"))
    print("RESULT welcome window gone:", "puts you in control" not in obs.text, flush=True)
    d.close()
elif BUG == "lespas-105":
    d = app.make_driver("web", "/", signed_out=True)
    d.open()
    d._page.on("response", lambda r: print("RESULT", r.request.method, r.status, r.url[-90:], flush=True) if r.request.method in ("PUT", "MKCOL", "SEARCH") else None)
    do(d, "type", "account name|username", "tester", "textbox", wait=0)
    do(d, "type", "^password", password, "textbox", wait=0)
    do(d, "click", "^log in$", role="button", wait=6)
    d._page.goto(app.service.server.url + "/apps/photos/albums"); time.sleep(5)
    show("albums", d.observe())
    do(d, "click", "new album|create", wait=3)
    do(d, "type", ".*(name|title).*", "Album x1", "textbox", wait=1)
    do(d, "click", "add photos|create", role="button", last=True, wait=5)
    show("album", d.observe())
    if not any(e.name.startswith("Add to") for e in d.observe().elements):
        do(d, "click", "add photos", wait=4)
    do(d, "click", "^add$", role="button", wait=15)
    show("uploaded", d.observe()); d._page.screenshot(path=str(OUT / "uploaded.png"))
    print("RESULT upload failures:", d.app_log().count("Failed uploading"), flush=True)
    import urllib.request
    def stored():
        print("RESULT stored:", urllib.request.urlopen("http://127.0.0.1:13405/pictures").read().decode()[:700], flush=True)
    stored()
    print("RESULT log:", d.app_log()[-1500:].replace("\n", " / "), flush=True)
    do(d, "click", "close modal", wait=2)
    do(d, "click", "add photos", wait=8)
    show("picker-again", d.observe()); d._page.screenshot(path=str(OUT / "picker-again.png"))
    print("RESULT picker empty after reopening:", "no photos or videos yet" in " ".join(d._page.locator("[role=dialog]").all_inner_texts()), flush=True)
    d._page.reload(); time.sleep(5)
    do(d, "click", "add photos", wait=8)
    show("picker-reloaded", d.observe()); d._page.screenshot(path=str(OUT / "picker-reloaded.png"))
    print("RESULT picker empty after a reload:", "no photos or videos yet" in " ".join(d._page.locator("[role=dialog]").all_inner_texts()), flush=True)
    d.close()
else:
    app.prepare_device()
    d = app.make_driver("android", "/", signed_out=True)
    d.clear_app_data()
    d.isolate(setup=True, combined=True)
    d.open()
    print("helper", d.use_agent(), d.agent_note, flush=True)

    def windows(name):
        """Every window of the phone, read with Android's own command, and the picture."""
        link, d._link = d._link, None
        if link:
            link.stop()
        raw = d._adb.run("exec-out", "uiautomator", "dump", "--windows", "/dev/tty", timeout=60, check=False)
        (OUT / f"{name}.xml").write_text(raw.replace(password, "SECRET"), encoding="utf-8")
        (OUT / f"{name}.png").write_bytes(d._adb.run_bytes("exec-out", "screencap", "-p", timeout=60))
        print(f"   {name}: windows {raw.count('<window')}, rows with Mira:", sorted(set(re.findall(r'(?:text|content-desc)="([^"]*[Mm]ira[^"]*)"', raw))), flush=True)
        d.use_agent()

    show("start", d.observe())
    do(d, "click", "get started", wait=3)
    do(d, "click", "^other|custom", wait=3)
    do(d, "type", ".", "http://10.0.2.2:16330", "textbox", wait=1)
    do(d, "click", "^continue|^connect", wait=5)
    show("server", d.observe())
    do(d, "click", "^sign in", wait=5)
    do(d, "type", "username|email", "tester", "textbox", wait=1)
    do(d, "type", "password", password, "textbox", wait=1)
    do(d, "click", "^sign in", wait=12)
    show("home", d.observe())
    do(d, "click", "^rooms", wait=3)
    do(d, "click", "harbour crew", wait=5)
    # the tool as it is now: an "@" typed by the agent, the name chosen from the list, the message sent
    do(d, "type", "message", "Hi @Mira", "textbox", wait=1)
    obs = d.observe(); show("typed", obs)
    print("RESULT list shown:", any(e.name == "Mira Holm" for e in obs.elements), d.typed_check, flush=True)
    do(d, "click", "^Mira Holm$", wait=1)
    show("chosen", d.observe())
    do(d, "click", "^send$", role="button", wait=4)
    show("sent", d.observe())
    d.close()
