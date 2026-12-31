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
    real = d._hide_keyboard_after
    for turn in (1, 2):
        d._hide_keyboard_after = lambda *a: None
        do(d, "type", "message", f"Hi @Mir{'a' * turn if turn == 1 else ''}", "textbox", wait=2)
        show(f"{turn}-a-keyboard-open", d.observe()); windows(f"{turn}-a-keyboard-open")
        d._key(4); time.sleep(2)
        print("   keyboard now open:", d._link.where() if d._link else "?")
        show(f"{turn}-b-after-back", d.observe()); windows(f"{turn}-b-after-back")
        do(d, "click", "message", role="textbox", wait=2)
        show(f"{turn}-c-field-tapped-again", d.observe()); windows(f"{turn}-c-field-tapped-again")
        d._hide_keyboard_after = real
        do(d, "type", "message", f"Hi @M", "textbox", wait=2)
        show(f"{turn}-d-as-the-tool-does-it", d.observe()); windows(f"{turn}-d-as-the-tool-does-it")
    # the way a person types: letter by letter
    d._hide_keyboard_after = lambda *a: None
    do(d, "type", "message", "Hi ", "textbox", wait=1)
    for letter in "@Mira":
        d._adb.shell(f"input text '{letter}'"); time.sleep(0.5)
    time.sleep(2)
    show("3-letter-by-letter", d.observe()); windows("3-letter-by-letter")
    d.close()
