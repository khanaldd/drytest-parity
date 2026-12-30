#!/usr/bin/env python3
"""Hand style crash proof: scripted taps, logcat crash check, website check, 3 tries.
No model. A bug is proven only if crash 3 of 3, website task 3 of 3, signature separates.
Config in scripts/crash_candidates.json. Missing setup is a blocker, never a pass.

Steps are lists. A plain list of words taps the first matching text or content
description. Rich steps: ["tap", word], ["longtap", word], ["text", value],
["key", "BACK"], ["wait", seconds], ["swipe", "up"], ["rotate"], ["tapxy", x, y],
["field", hint, value] taps a field by hint then types. Text values may hold
{username}, {password}, {token}, {server}, {host}: filled from .parity/servers.env
and config/<server_bug>/service.toml on the runner, never printed.
"""
import json, os, subprocess, sys, time, urllib.request, pathlib, re

BUG = sys.argv[1]
cfg = json.load(open("scripts/crash_candidates.json"))[BUG]
out = pathlib.Path("results/proof") / BUG
out.mkdir(parents=True, exist_ok=True)
summary = {"bug": BUG, "trials": [], "blocker": cfg.get("blocker", "")}

def load_secrets():
    vals = {"username": "tester", "email": "tester@example.com", "password": "", "token": "",
            "server": "", "host": ""}
    if cfg.get("website_url"):
        vals["host"] = cfg["website_url"].split("://", 1)[-1].replace("127.0.0.1", "10.0.2.2")
        vals["server"] = "http://" + vals["host"]
    if cfg.get("server_bug"):
        svc = pathlib.Path("config") / cfg["server_bug"] / "service.toml"
        if svc.exists():
            m = re.search(r'username = "([^"]+)"', svc.read_text())
            if m:
                vals["username"] = m.group(1)
            m = re.search(r'email = "([^"]+)"', svc.read_text())
            if m:
                vals["email"] = m.group(1)
        env_file = pathlib.Path(".parity/servers.env")
        key = "PARITY_" + cfg["server_bug"].upper().replace("-", "_")
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if line.startswith(key + "_PASSWORD="):
                    vals["password"] = line.split("=", 1)[1].strip().strip('"')
                if line.startswith(key + "_TOKEN="):
                    vals["token"] = line.split("=", 1)[1].strip().strip('"')
    return vals

SECRETS = load_secrets()

def type_text(value):
    # Quoted shell form so special characters in passwords survive adb input.
    import shlex
    sh("adb", "shell", "input text " + shlex.quote(fill(value).replace(" ", "%s")))

def fill(value):
    out_v = str(value)
    for k, v in SECRETS.items():
        out_v = out_v.replace("{" + k + "}", v)
    return out_v


def sh(*a, timeout=120):
    r = subprocess.run(a, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def finish(code, note):
    summary["result"] = note
    (out / "proof.json").write_text(json.dumps(summary, indent=1))
    print(f"{BUG} {note}")
    sys.exit(code)


def ensure_emulator():
    code, devs = sh("adb", "devices")
    if "\tdevice" in devs:
        return
    avd = os.environ.get("PARITY_AVD", "parity")
    args = os.environ.get("PARITY_EMULATOR_ARGS", "-no-window -no-audio -no-boot-anim").split()
    print("starting emulator", avd, args, flush=True)
    log = open(out / "emulator.log", "w")
    subprocess.Popen(["emulator", "-avd", avd, *args], stdout=log, stderr=subprocess.STDOUT)
    sh("adb", "wait-for-device", timeout=300)
    for _ in range(90):
        _, boot = sh("adb", "shell", "getprop", "sys.boot_completed", timeout=30)
        if boot.strip().endswith("1"):
            break
        time.sleep(5)
    else:
        finish(2, "BLOCKED emulator did not boot")
    sh("adb", "shell", "input", "keyevent", "82")  # unlock
    sh("adb", "shell", "settings", "put", "global", "window_animation_scale", "0")
    sh("adb", "shell", "settings", "put", "global", "transition_animation_scale", "0")
    sh("adb", "shell", "settings", "put", "global", "animator_duration_scale", "0")
    print("emulator booted", flush=True)


def dump(name):
    sh("adb", "shell", "uiautomator", "dump", "/sdcard/ui.xml", timeout=60)
    _, xml = sh("adb", "exec-out", "cat", "/sdcard/ui.xml", timeout=60)
    (out / name).write_text(xml)
    return xml


def find(xml, words):
    nodes = []
    for m in re.finditer(r'<node[^>]*>', xml):
        n = m.group(0)
        def attr(k, n=n):
            mm = re.search(k + r'="([^"]*)"', n)
            return mm.group(1) if mm else ""
        bounds = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', attr("bounds"))
        if not bounds:
            continue
        x = (int(bounds.group(1)) + int(bounds.group(3))) // 2
        y = (int(bounds.group(2)) + int(bounds.group(4))) // 2
        if x or y:
            nodes.append((attr("text"), attr("content-desc"), attr("resource-id"),
                          attr("clickable") == "true", x, y))
    for mode in ("exact", "contains", "id"):
        for w in words:
            hits = []
            for text, desc, rid, clickable, x, y in nodes:
                if mode == "exact" and w.lower() in (text.lower(), desc.lower()):
                    hits.append((clickable, w, x, y))
                elif mode == "contains" and (w.lower() in text.lower() or w.lower() in desc.lower()):
                    hits.append((clickable, w, x, y))
                elif mode == "id" and rid.lower().endswith("/" + w.lower()):
                    hits.append((clickable, w, x, y))
            if hits:
                hits.sort(key=lambda h: not h[0])
                return hits[0][1], hits[0][2], hits[0][3]
    return None


def run_step(xml, step, trial, idx):
    if step and step[0] in ("tap", "longtap", "longtapxy", "text", "key", "wait", "swipe", "swipexy", "rotate", "tapxy", "clear", "field", "fieldclear", "fieldchunk", "texts"):
        kind, rest = step[0], step[1:]
    else:
        kind, rest = "tap", step
    hit = None
    if kind == "texts":
        try:
            seen = set()
            for m in re.finditer(r'<node[^>]*>', xml or ""):
                node = m.group(0)
                def attr(k, node=node):
                    mm = re.search(k + r'="([^"]*)"', node)
                    return mm.group(1) if mm else ""
                text, desc, bounds = attr("text"), attr("content-desc"), attr("bounds")
                if (text or desc) and (text, desc, bounds) not in seen:
                    seen.add((text, desc, bounds))
                    print(trial, "texts", repr(text), repr(desc), bounds, flush=True)
            hit = f"texts {len(seen)}"
        except Exception as e:
            print(trial, "texts failed", e, flush=True)
            hit = "texts failed"
    elif kind in ("tap", "longtap"):
        found = find(xml, [str(r) for r in rest])
        if found:
            hit, x, y = found
            if kind == "tap":
                sh("adb", "shell", "input", "tap", str(x), str(y))
            else:
                sh("adb", "shell", "input", "swipe", str(x), str(y), str(x), str(y), "900")
    elif kind == "longtapxy":
        sh("adb", "shell", "input", "swipe", str(rest[0]), str(rest[1]), str(rest[0]), str(rest[1]), "900")
        hit = f"long {rest[0]},{rest[1]}"
    elif kind == "swipexy":
        sh("adb", "shell", "input", "swipe", *[str(v) for v in rest[:4]], "350")
        hit = "swipexy"
    elif kind == "tapxy":
        sh("adb", "shell", "input", "tap", str(rest[0]), str(rest[1]))
        hit = f"{rest[0]},{rest[1]}"
    elif kind == "text":
        # adb input text: spaces as %s
        type_text(rest[0])
        hit = "text"
    elif kind == "fieldchunk":
        found = find(xml, [str(rest[0])]) if rest[0] else None
        if found:
            hit, x, y = found
            sh("adb", "shell", "input", "tap", str(x), str(y))
            time.sleep(1)
            value = fill(rest[1])
            for i in range(0, len(value), 24):
                type_text(value[i:i + 24])
                time.sleep(0.6)
    elif kind in ("field", "fieldclear"):
        found = find(xml, [str(rest[0])]) if rest[0] else None
        if found:
            hit, x, y = found
            sh("adb", "shell", "input", "tap", str(x), str(y))
            time.sleep(1)
            if kind == "fieldclear":
                sh("adb", "shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_A")
                time.sleep(0.5)
                sh("adb", "shell", "input", "keyevent", "KEYCODE_DEL")
                time.sleep(0.5)
                sh("adb", "shell", "input", "keyevent", "KEYCODE_MOVE_END")
                for _ in range(12):
                    sh("adb", "shell", "input", "keyevent", "KEYCODE_DEL")
                    time.sleep(0.3)
            type_text(rest[1])
    elif kind == "key":
        sh("adb", "shell", "input", "keyevent", str(rest[0]))
        hit = str(rest[0])
    elif kind == "wait":
        time.sleep(float(rest[0]))
        hit = str(rest[0])
    elif kind == "swipe":
        coords = {"up": (540, 1800, 540, 700), "down": (540, 700, 540, 1800),
                  "left": (900, 1200, 200, 1200), "right": (200, 1200, 900, 1200)}[rest[0]]
        sh("adb", "shell", "input", "swipe", *[str(c) for c in coords], "300")
        hit = rest[0]
    elif kind == "rotate":
        sh("adb", "shell", "settings", "put", "system", "accelerometer_rotation", "0")
        _, cur = sh("adb", "shell", "settings", "get", "system", "user_rotation")
        sh("adb", "shell", "settings", "put", "system", "user_rotation",
           "0" if cur.strip().endswith("1") else "1")
        hit = "rotate"
    print(trial, step, "hit", hit, flush=True)
    time.sleep(3)
    return hit, dump(f"trial{trial}-step{idx}.xml")


# server reuse if named
if cfg.get("server_bug"):
    code, log = sh("bash", "servers.sh", "up", cfg["server_bug"], timeout=900)
    (out / "server.txt").write_text(log)
    if code:
        finish(2, f"BLOCKED server {cfg['server_bug']} failed")
    print("server up", cfg["server_bug"], flush=True)
    SECRETS.update(load_secrets())
    print("secrets present password", bool(SECRETS["password"]), "token", bool(SECRETS["token"]), flush=True)

# apk, kept out of the artifact
apk = pathlib.Path("/tmp") / f"{BUG}.apk"
try:
    urllib.request.urlretrieve(cfg["apk_url"], apk)
except Exception as e:
    finish(2, f"BLOCKED apk download {e}")
print("apk bytes", apk.stat().st_size, flush=True)

ensure_emulator()

def setup_nextcloud_account():
    # Same deep link the tool uses (drivers/android_setup.py): Files app signed in,
    # smaller Nextcloud apps then offer that account. Password never printed.
    apk_nc = pathlib.Path("/tmp/nextcloud-files.apk")
    files_url = cfg.get("files_apk_url") or "https://f-droid.org/archive/com.nextcloud.client_30340190.apk"
    if cfg.get("server_bug") and not cfg.get("files_apk_url"):
        svc = pathlib.Path("config") / cfg["server_bug"] / "service.toml"
        if svc.exists():
            urls = re.findall(r'apk_url = "([^"]*nextcloud[^"]*)"', svc.read_text())
            if urls:
                files_url = urls[-1]
    print("files apk", files_url, flush=True)
    if not apk_nc.exists():
        urllib.request.urlretrieve(files_url, apk_nc)
    sh("adb", "uninstall", "com.nextcloud.client")
    code, log = sh("adb", "install", "-r", "-g", str(apk_nc), timeout=300)
    if code:
        print("nextcloud files install failed", log[-200:])
        return
    link = f"nc://login/server:{SECRETS['server']}&user:{SECRETS['username']}&password:{SECRETS['password']}"
    sh("adb", "shell", "am", "start", "-W", "-a", "android.intent.action.VIEW",
       "-d", "'" + link + "'", "com.nextcloud.client", timeout=60)
    for _ in range(60):
        _, accounts = sh("adb", "shell", "dumpsys", "account", timeout=30)
        if SECRETS["username"] + "@" in accounts and "type=nextcloud" in accounts:
            print("nextcloud account ready", flush=True)
            break
        time.sleep(2)
    else:
        print("nextcloud account not ready in 120s", flush=True)
    sh("adb", "shell", "monkey", "-p", "com.nextcloud.client",
       "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(8)
    xml = dump("files-open.xml")
    for word in ("Allow", "OK", "Get started", "Skip"):
        found = find(xml, [word])
        if found:
            _, x, y = found
            sh("adb", "shell", "input", "tap", str(x), str(y))
            time.sleep(3)
            break
    dump("files-open2.xml")
    sh("adb", "shell", "input", "keyevent", "KEYCODE_HOME")

if cfg.get("nextcloud_account"):
    setup_nextcloud_account()
sh("adb", "uninstall", cfg["package"])
for attempt in range(4):
    sh("adb", "wait-for-device", timeout=120)
    code, log = sh("adb", "install", "-r", "-g", str(apk), timeout=300)
    if not code:
        break
    print("install retry", attempt, log[-160:], flush=True)
    time.sleep(10)
if code:
    finish(2, f"BLOCKED install {log[-300:]}")


# ---- website task and signature hooks (plain HTTP, placeholders only) ----
import base64, urllib.error, urllib.parse, datetime

def http(method, url, body=None, headers=None, raw=False):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = r.read()
            return r.status, payload if raw else payload.decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")
    except Exception as e:
        return 0, str(e)

def basic_headers():
    token = base64.b64encode(f"{SECRETS['username']}:{SECRETS['password']}".encode()).decode()
    return {"Authorization": "Basic " + token, "OCS-APIRequest": "true",
            "Accept": "application/json"}

def deck_card():
    base = cfg["website_url"]
    code, text = http("GET", base + "/index.php/apps/deck/api/v1.0/boards", headers=basic_headers())
    boards = json.loads(text)
    board = next(b for b in boards if b["title"] == "Parity")
    code, text = http("GET", f"{base}/index.php/apps/deck/api/v1.0/boards/{board['id']}/stacks",
                      headers=basic_headers())
    for stack in json.loads(text):
        for card in stack.get("cards") or []:
            if card["title"].startswith("Parity colour card"):
                return board["id"], stack["id"], card
    raise RuntimeError("deck card not found")

def deck_set_title(title):
    board_id, stack_id, card = deck_card()
    card = dict(card)
    card["title"] = title
    card["owner"] = SECRETS["username"]
    code, text = http("PUT",
        f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}",
        card, basic_headers())
    print("deck set title", code, flush=True)
    return code in (200, 201, 204)

def grocy_headers():
    return {"GROCY-API-KEY": SECRETS["token"], "Accept": "application/json"}

def grocy_get(path):
    code, text = http("GET", cfg["website_url"] + path, headers=grocy_headers())
    return json.loads(text) if code == 200 else []

def grocy_seed(name, amount, break_what):
    locations = grocy_get("/api/objects/locations")
    units = grocy_get("/api/objects/quantity_units")
    fridge = next((x for x in locations if x["name"] in ("Fridge", "Pantry")), locations[0])
    piece = next((x for x in units if x["name"] == "Piece"), units[0])
    products = grocy_get("/api/objects/products")
    product = next((x for x in products if x["name"] == name), None)
    if product is None:
        if break_what == "location":
            code, text = http("POST", cfg["website_url"] + "/api/objects/locations",
                              {"name": "ProofLoc" + name}, grocy_headers())
            print("grocy seed POST locations", code, text[:200], flush=True)
            loc_id = json.loads(text)["created_object_id"]
            code, text = http("POST", cfg["website_url"] + "/api/objects/products",
                {"name": name, "location_id": loc_id, "qu_id_purchase": piece["id"],
                 "qu_id_stock": piece["id"], "qu_factor_purchase_to_stock": 1}, grocy_headers())
            print("grocy seed POST products", code, text[:200], flush=True)
            pid = json.loads(text)["created_object_id"]
            code, text = http("POST", f"{cfg['website_url']}/api/stock/products/{pid}/add",
                 {"amount": amount, "best_before_date": "2999-12-31", "location_id": fridge["id"]},
                 grocy_headers())
            print("grocy seed POST stock add", code, text[:200], flush=True)
            code, text = http("DELETE", f"{cfg['website_url']}/api/objects/locations/{loc_id}",
                              headers=grocy_headers())
            print("grocy delete product location", code, flush=True)
        else:
            existing = next((x for x in units if x["name"].startswith("ProofUnit" + name)), None)
            if existing:
                unit_id = existing["id"]
                print("grocy seed reuse unit", unit_id, existing["name"], flush=True)
            else:
                stamp = str(int(time.time()))
                code, text = http("POST", cfg["website_url"] + "/api/objects/quantity_units",
                                  {"name": "ProofUnit" + name + stamp,
                                   "name_plural": "ProofUnits" + name + stamp},
                                  grocy_headers())
                print("grocy seed POST quantity_units", code, text[:200], flush=True)
                unit_id = json.loads(text)["created_object_id"]
            code, text = http("POST", cfg["website_url"] + "/api/objects/products",
                {"name": name, "location_id": fridge["id"], "qu_id_purchase": unit_id,
                 "qu_id_stock": unit_id, "qu_id_consume": unit_id, "qu_id_price": unit_id,
                 "qu_factor_purchase_to_stock": 1}, grocy_headers())
            print("grocy seed POST products", code, text[:200], flush=True)
            pid = json.loads(text)["created_object_id"]
            code, text = http("POST", f"{cfg['website_url']}/api/stock/products/{pid}/add",
                 {"amount": amount, "best_before_date": "2999-12-31", "location_id": fridge["id"]},
                 grocy_headers())
            print("grocy seed POST stock add", code, text[:200], flush=True)
            code, text = http("DELETE", f"{cfg['website_url']}/api/objects/quantity_units/{unit_id}",
                              headers=grocy_headers())
            print("grocy delete product unit", code, flush=True)
    else:
        pid = product["id"]
        # re-break after a website repair, and top stock back up
        if break_what == "unit" and product.get("qu_id_stock"):
            existing = next((x for x in grocy_get("/api/objects/quantity_units")
                             if x["name"].startswith("ProofUnit" + name)), None)
            if existing:
                unit_id = existing["id"]
                print("grocy seed reuse unit", unit_id, existing["name"], flush=True)
            else:
                stamp = str(int(time.time()))
                code, text = http("POST", cfg["website_url"] + "/api/objects/quantity_units",
                                  {"name": "ProofUnit" + name + stamp,
                                   "name_plural": "ProofUnits" + name + stamp}, grocy_headers())
                print("grocy seed POST quantity_units", code, text[:200], flush=True)
                unit_id = json.loads(text)["created_object_id"]
            product = dict(product)
            product["qu_id_stock"] = unit_id
            product["qu_id_purchase"] = unit_id
            product["qu_id_consume"] = unit_id
            product["qu_id_price"] = unit_id
            code, text = http("PUT", f"{cfg['website_url']}/api/objects/products/{pid}", product, grocy_headers())
            print("grocy seed PUT products", code, text[:200], flush=True)
            http("DELETE", f"{cfg['website_url']}/api/objects/quantity_units/{unit_id}",
                 headers=grocy_headers())
        stock = grocy_get("/api/stock")
        row = next((x for x in stock if x["product"]["name"] == name), None)
        have = float(row["amount"]) if row else 0
        if have < amount:
            code, text = http("POST", f"{cfg['website_url']}/api/stock/products/{pid}/add",
                 {"amount": amount - have, "best_before_date": "2999-12-31",
                  "location_id": fridge["id"]}, grocy_headers())
            print("grocy seed POST stock add", code, text[:200], flush=True)
    products = grocy_get("/api/objects/products")
    product = next(x for x in products if x["name"] == name)
    stock = grocy_get("/api/stock")
    row = next((x for x in stock if x["product"]["name"] == name), None)
    print("grocy seed", name, "location_id", product.get("location_id"),
          "qu_id_stock", product.get("qu_id_stock"),
          "amount", row["amount"] if row else None, flush=True)
    return pid, fridge["id"], piece["id"]

HOOK_STATE = {}

def notes_share_path():
    if HOOK_STATE.get("notes_path"):
        return HOOK_STATE["notes_path"]
    headers = basic_headers()
    headers["Depth"] = "1"
    headers["Content-Type"] = "application/xml"
    body = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:">'
            '<d:prop><d:displayname/></d:prop></d:propfind>')
    code, text = http("PROPFIND",
        f"{cfg['website_url']}/remote.php/dav/files/{SECRETS['username']}/Notes/",
        body, headers)
    print("notes propfind", code, flush=True)
    names = re.findall(r"<d:href>([^<]+)</d:href>", text)
    for href in names:
        name = urllib.parse.unquote(href.rstrip("/").split("/")[-1])
        if name.startswith("Parity proof note"):
            HOOK_STATE["notes_path"] = "/Notes/" + name
            print("notes share path", HOOK_STATE["notes_path"], flush=True)
            return HOOK_STATE["notes_path"]
    raise RuntimeError("note file not found " + str(names[:5]))

def notes_shares():
    path = notes_share_path()
    code, text = http("GET",
        cfg["website_url"] + "/ocs/v2.php/apps/files_sharing/api/v1/shares?format=json&path="
        + urllib.parse.quote(path), headers=basic_headers())
    data = json.loads(text).get("ocs", {}).get("data", []) if code == 200 else []
    if isinstance(data, dict):
        data = [data]
    return [s for s in data if str(s.get("share_type")) == "3"]


def firefly_headers():
    return {"Authorization": "Bearer " + SECRETS["token"],
            "Accept": "application/json", "Content-Type": "application/json"}

def firefly_proof_ids():
    code, text = http("GET", cfg["website_url"] + "/api/v1/transactions?limit=100",
                      headers=firefly_headers())
    ids = []
    if code == 200:
        for row in json.loads(text).get("data", []):
            txs = row.get("attributes", {}).get("transactions", [])
            if any(t.get("description") == "Proof218" for t in txs):
                ids.append(row["id"])
    print("firefly probe ids", code, ids, flush=True)
    return ids

def hook_seed(trial):
    try:
        if BUG == "nextcloud-deck-1953":
            deck_set_title("Parity colour card")
            board_id, stack_id, card = deck_card()
            code, text = http("POST",
                f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}/comments",
                {"message": "Proof comment"}, basic_headers())
            print("deck comment seed", code, flush=True)
            card = dict(card)
            card["owner"] = SECRETS["username"]
            tomorrow = datetime.date.today() + datetime.timedelta(days=1)
            card["duedate"] = tomorrow.isoformat() + "T10:00:00+00:00"
            code, text = http("PUT",
                f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}",
                card, basic_headers())
            print("deck duedate seed", code, flush=True)
        elif BUG == "nextcloud-deck-1786":
            board_id, stack_id, card = deck_card()
            code, text = http("GET",
                f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}/attachments",
                headers=basic_headers())
            for att in json.loads(text) if code == 200 else []:
                http("DELETE",
                    f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}/attachments/{att['id']}",
                    headers=basic_headers())
            import base64 as _b64
            jpeg = _b64.b64decode("/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AvwH/2Q==")
            sh("adb", "shell", "mkdir", "-p", "/sdcard/Pictures")
            sh("adb", "shell", "rm", "-f", "/sdcard/Pictures/proof-*.jpg")
            for suffix in ("a", "b", "c"):
                local = pathlib.Path(f"/tmp/proof-{suffix}-{trial}.jpg")
                comment = b"\xff\xfe\x00\x06" + suffix.encode() * 2 + str(trial).encode() * 2
                local.write_bytes(jpeg[:-2] + comment + jpeg[-2:])
                sh("adb", "push", str(local), f"/sdcard/Pictures/proof-{suffix}-{trial}.jpg")
                sh("adb", "shell", "am", "broadcast", "-a",
                   "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                   "-d", f"file:///sdcard/Pictures/proof-{suffix}-{trial}.jpg")
            time.sleep(5)
        elif BUG == "grocy-959":
            HOOK_STATE["grocy"] = grocy_seed("Proof959", 2, "location")
        elif BUG == "grocy-833":
            HOOK_STATE["grocy"] = grocy_seed("Proof833", 6, "unit")
        elif BUG == "nextcloud-notes-3469":
            HOOK_STATE.pop("notes_path", None)
            code, text = http("GET", cfg["website_url"] + "/index.php/apps/notes/api/v1/notes",
                              headers=basic_headers())
            notes = json.loads(text) if code == 200 else []
            for n in notes:
                if n.get("title") == "Parity share note":
                    code, text = http("DELETE",
                        cfg["website_url"] + f"/index.php/apps/notes/api/v1/notes/{n['id']}",
                        headers=basic_headers())
                    print("notes old seed delete", code, flush=True)
            if not any(n.get("title") == "Parity proof note" for n in notes):
                code, text = http("POST", cfg["website_url"] + "/index.php/apps/notes/api/v1/notes",
                    {"title": "Parity proof note",
                     "content": "Parity proof note\nProof body.",
                     "category": "", "favorite": False}, basic_headers())
                print("notes seed create", code, flush=True)
            else:
                print("notes seed exists", flush=True)
            for share in notes_shares():
                code, text = http("DELETE",
                    f"{cfg['website_url']}/ocs/v2.php/apps/files_sharing/api/v1/shares/{share['id']}?format=json",
                    headers=basic_headers())
                print("notes share delete", share["id"], code, flush=True)
        elif BUG == "paperless-433":
            for query in ("title__icontains=Proof433", "original_filename__icontains=proof-large"):
                code, text = http("GET",
                    cfg["website_url"] + f"/api/documents/?page_size=100&{query}",
                    headers=basic_headers())
                docs = json.loads(text).get("results", []) if code == 200 else []
                for doc in docs:
                    code, text = http("DELETE",
                        cfg["website_url"] + f"/api/documents/{doc['id']}/",
                        headers=basic_headers())
                    print("paperless old doc delete", doc["id"], code, flush=True)
            big = pathlib.Path("/tmp/proof-large.pdf")
            if not big.exists() or big.stat().st_size < 80_000_000:
                stream = b"BT /F1 24 Tf 72 720 Td (Proof433) Tj ET\n%" + b"0" * 80_000_000 + b"\n"
                objs = [
                    b"<< /Type /Catalog /Pages 2 0 R >>",
                    b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
                    b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
                    b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                ]
                with open(big, "wb") as fh:
                    fh.write(b"%PDF-1.4\n")
                    offsets = []
                    for i, body in enumerate(objs, 1):
                        offsets.append(fh.tell())
                        fh.write(str(i).encode() + b" 0 obj\n" + body + b"\nendobj\n")
                    xref = fh.tell()
                    fh.write(b"xref\n0 6\n0000000000 65535 f \n")
                    for off in offsets:
                        fh.write(("%010d 00000 n \n" % off).encode())
                    fh.write(b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"
                             + str(xref).encode() + b"\n%%EOF\n")
            sh("adb", "shell", "mkdir", "-p", "/sdcard/Download", "/sdcard/Documents")
            for folder in ("Download", "Documents"):
                sh("adb", "push", str(big), f"/sdcard/{folder}/proof-large.pdf", timeout=300)
                sh("adb", "shell", "am", "broadcast", "-a",
                   "android.intent.action.MEDIA_SCANNER_SCAN_FILE",
                   "-d", f"file:///sdcard/{folder}/proof-large.pdf")
                code, log = sh("adb", "shell", "cmd", "media_provider", "scan-file",
                               f"/sdcard/{folder}/proof-large.pdf")
                print("paperless media scan", folder, code, log.strip()[:200], flush=True)
            time.sleep(10)
            print("paperless large pdf pushed", big.stat().st_size, flush=True)
        elif BUG == "k9-8606":
            import imaplib
            box = imaplib.IMAP4("127.0.0.1", 16313)
            box.login(SECRETS["username"], SECRETS["password"])
            for folder in ("Drafts", "INBOX.Drafts"):
                try:
                    typ, _ = box.select(folder)
                    if typ != "OK":
                        print("k9 seed select skipped", folder, typ, flush=True)
                        continue
                    _, data = box.search(None, "SUBJECT", "Proof8606")
                    for num in data[0].split():
                        box.store(num, "+FLAGS", "\\Deleted")
                    box.expunge()
                except Exception as e:
                    print("k9 seed clean", folder, e, flush=True)
            box.logout()
        elif BUG == "firefly-218":
            for tid in firefly_proof_ids():
                code, text = http("DELETE",
                    cfg["website_url"] + f"/api/v1/transactions/{tid}",
                    headers=firefly_headers())
                print("firefly old transaction delete", tid, code, flush=True)
        elif BUG == "fossify-1030":
            cal = f"calproof{trial}"
            HOOK_STATE["cal"] = cal
            adapter = cfg["website_url"].replace(":9253", ":9256")
            http("DELETE", f"{adapter}/calendars/{cal}")
            code, text = http("POST", adapter + "/calendars", {"name": cal})
            print("fossify calendar seed", cal, code, flush=True)
    except Exception as e:
        print("hook seed failed", BUG, e, flush=True)

def hook_probe(trial, phase):
    """Return True when server state matches phase: app=start state, web=target state."""
    try:
        if BUG == "nextcloud-deck-1953":
            _, _, card = deck_card()
            want = "Parity colour card" if phase == "app" else "Parity colour card updated"
            print("deck probe", phase, card["title"], flush=True)
            return card["title"] == want
        if BUG == "nextcloud-deck-1786":
            board_id, stack_id, card = deck_card()
            code, text = http("GET",
                f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}/attachments",
                headers=basic_headers())
            names = sorted((a.get("data") or a.get("name") or "").split("/")[-1]
                           for a in json.loads(text))
            print("deck attachments probe", phase, names, flush=True)
            want = [f"proof-a-{trial}.jpg", f"proof-b-{trial}.jpg", f"proof-c-{trial}.jpg"]
            return names != want if phase == "app" else names == want
        if BUG in ("grocy-959", "grocy-833"):
            name = "Proof959" if BUG == "grocy-959" else "Proof833"
            start, target = (2, 1) if BUG == "grocy-959" else (6, 5)
            stock = grocy_get("/api/stock")
            row = next((x for x in stock if x["product"]["name"] == name), None)
            amount = float(row["amount"]) if row else -1
            print("grocy probe", phase, name, amount, flush=True)
            return amount == (start if phase == "app" else target)
        if BUG == "nextcloud-notes-3469":
            shares = notes_shares()
            print("notes probe", phase, "public shares", len(shares), flush=True)
            return len(shares) == 0 if phase == "app" else len(shares) >= 1
        if BUG == "paperless-433":
            count = 0
            for query in ("title__icontains=Proof433", "original_filename__icontains=proof-large"):
                code, text = http("GET",
                    cfg["website_url"] + f"/api/documents/?page_size=100&{query}",
                    headers=basic_headers())
                count = max(count, json.loads(text).get("count", 0) if code == 200 else -1)
            print("paperless probe", phase, count, flush=True)
            return count == 0 if phase == "app" else count >= 1
        if BUG == "k9-8606":
            import imaplib
            box = imaplib.IMAP4("127.0.0.1", 16313)
            box.login(SECRETS["username"], SECRETS["password"])
            found = False
            for folder in ("Drafts", "INBOX.Drafts"):
                try:
                    box.select(folder, readonly=True)
                    _, data = box.search(None, "SUBJECT", "Proof8606")
                    found = found or bool(data[0].split())
                except Exception:
                    pass
            box.logout()
            print("k9 probe", phase, "draft", found, flush=True)
            return (not found) if phase == "app" else found
        if BUG == "firefly-218":
            found = bool(firefly_proof_ids())
            print("firefly probe", phase, found, flush=True)
            return (not found) if phase == "app" else found
        if BUG == "fossify-1030":
            adapter = cfg["website_url"].replace(":9253", ":9256")
            code, text = http("GET", f"{adapter}/events?calendar={HOOK_STATE['cal']}")
            events = json.loads(text) if code == 200 else []
            found = any(e.get("summary") == f"Proof1030 {trial}" for e in events)
            print("fossify probe", phase, "events", len(events), "found", found, flush=True)
            return (not found) if phase == "app" else found
    except Exception as e:
        print("hook probe failed", BUG, phase, e, flush=True)
    return False

def hook_website(trial):
    try:
        if BUG == "nextcloud-deck-1953":
            return deck_set_title("Parity colour card updated")
        if BUG == "nextcloud-deck-1786":
            board_id, stack_id, card = deck_card()
            ok = True
            jpeg = base64.b64decode("/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AvwH/2Q==")
            for suffix in ("a", "b", "c"):
                fname = f"proof-{suffix}-{trial}.jpg"
                uploaded = False
                for type_value in ("file", "deck_file", "attachment", None):
                    boundary = "----drytestproof"
                    type_part = ""
                    if type_value is not None:
                        type_part = (f"--{boundary}\r\nContent-Disposition: form-data; "
                                     f"name=\"type\"\r\n\r\n{type_value}\r\n")
                    body = (type_part +
                        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{fname}\"\r\n"
                        "Content-Type: image/jpeg\r\n\r\n").encode() + jpeg + f"\r\n--{boundary}--\r\n".encode()
                    headers = basic_headers()
                    headers["OCS-APIRequest"] = "true"
                    headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
                    code, text = http("POST",
                        f"{cfg['website_url']}/index.php/apps/deck/api/v1.0/boards/{board_id}/stacks/{stack_id}/cards/{card['id']}/attachments",
                        body, headers)
                    print("deck attachment upload", fname, "type", type_value, code, text, flush=True)
                    if code in (200, 201, 204):
                        uploaded = True
                        break
                ok = ok and uploaded
            return ok
        if BUG in ("grocy-959", "grocy-833"):
            pid, fridge_id, piece_id = HOOK_STATE["grocy"]
            if BUG == "grocy-833":
                products = grocy_get("/api/objects/products")
                product = dict(next(x for x in products if x["id"] == pid))
                for key in ("qu_id_stock", "qu_id_purchase", "qu_id_consume", "qu_id_price"):
                    product[key] = piece_id
                code, text = http("PUT", f"{cfg['website_url']}/api/objects/products/{pid}",
                                  product, grocy_headers())
                print("grocy repair unit", code, flush=True)
            code = 0
            for attempt in range(2):
                code, text = http("POST", f"{cfg['website_url']}/api/stock/products/{pid}/consume",
                    {"amount": 1, "transaction_type": "consume", "spoiled": False,
                     "location_id": fridge_id}, grocy_headers())
                print("grocy website consume", attempt, code, flush=True)
                if code in (200, 201, 204):
                    break
                time.sleep(5)
            return code in (200, 201, 204)
        if BUG == "nextcloud-notes-3469":
            headers = basic_headers()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urllib.parse.urlencode({"path": notes_share_path(), "shareType": 3,
                                           "permissions": 1})
            code, text = http("POST",
                cfg["website_url"] + "/ocs/v2.php/apps/files_sharing/api/v1/shares?format=json",
                body, headers)
            print("notes website share", code, text[:200], flush=True)
            return code in (200, 201, 204)
        if BUG == "paperless-433":
            boundary = "----drytestproof433"
            pdf = pathlib.Path("/tmp/proof-large.pdf").read_bytes()
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nProof433\r\n"
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"proof-large.pdf\"\r\n"
                    "Content-Type: application/pdf\r\n\r\n").encode() + pdf + f"\r\n--{boundary}--\r\n".encode()
            headers = basic_headers()
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
            code, text = http("POST", cfg["website_url"] + "/api/documents/post_document/", body, headers)
            print("paperless website upload", code, text[:160], flush=True)
            for _ in range(12):
                if hook_probe(trial, "web"):
                    return True
                time.sleep(10)
            return code in (200, 201, 202, 204)
        if BUG == "k9-8606":
            import imaplib, email.message
            msg = email.message.EmailMessage()
            msg["From"] = SECRETS["username"]
            msg["To"] = SECRETS["username"]
            msg["Subject"] = "Proof8606"
            msg.set_content("Proof draft body.")
            box = imaplib.IMAP4("127.0.0.1", 16313)
            box.login(SECRETS["username"], SECRETS["password"])
            ok = False
            for folder in ("Drafts", "INBOX.Drafts"):
                try:
                    typ, _ = box.append(folder, "\\Draft", None, msg.as_bytes())
                    ok = ok or typ == "OK"
                    if ok:
                        break
                except Exception as e:
                    print("k9 append", folder, e, flush=True)
            box.logout()
            print("k9 website draft append", ok, flush=True)
            return ok
        if BUG == "firefly-218":
            today = datetime.date.today().isoformat()
            code, text = http("POST", cfg["website_url"] + "/api/v1/transactions",
                {"transactions": [{"type": "withdrawal", "date": today,
                  "amount": "12", "description": "Proof218",
                  "source_name": "Checking", "destination_name": "Grocery Store"}]},
                firefly_headers())
            print("firefly website create", code, text[:200], flush=True)
            return code in (200, 201, 204)
        if BUG == "fossify-1030":
            tomorrow = datetime.date.today() + datetime.timedelta(days=1)
            day = tomorrow.strftime("%Y%m%d")
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            ics = "\r\n".join([
                "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//drytest//proof//EN",
                "BEGIN:VEVENT", f"UID:proof1030-{trial}@drytest", f"DTSTAMP:{stamp}",
                f"DTSTART:{day}T100000Z", f"DTEND:{day}T110000Z",
                f"SUMMARY:Proof1030 {trial}", "END:VEVENT", "END:VCALENDAR", ""])
            headers = basic_headers()
            headers["Content-Type"] = "text/calendar; charset=utf-8"
            code, text = http("PUT",
                f"{cfg['website_url']}/remote.php/dav/calendars/{SECRETS['username']}/{HOOK_STATE['cal']}/proof1030-{trial}.ics",
                ics, headers)
            print("fossify website event put", code, flush=True)
            return code in (200, 201, 204)
    except Exception as e:
        print("hook website failed", BUG, e, flush=True)
    return False

_, pkg_info = sh("adb", "shell", "dumpsys", "package", cfg["package"])
summary["version"] = [ln.strip() for ln in pkg_info.splitlines()
                      if "versionName" in ln or "versionCode" in ln][:2]
results = []
for trial in range(1, 4):
    hook_seed(trial)
    sh("adb", "shell", "pm", "clear", cfg["package"])
    for perm in cfg.get("grant", []):
        sh("adb", "shell", "pm", "grant", cfg["package"], perm)
    sh("adb", "logcat", "-b", "crash", "-c")
    sh("adb", "shell", "settings", "put", "system", "user_rotation", "0")
    code, launch = sh("adb", "shell", "monkey", "-p", cfg["package"],
                      "-c", "android.intent.category.LAUNCHER", "1")
    print(trial, "launch", code, launch.strip().splitlines()[-1:] , flush=True)
    time.sleep(8)
    xml = dump(f"trial{trial}-start.xml")
    if "isn't responding" in xml or "is not responding" in xml:
        hit, xml = run_step(xml, ["tap", "Close app" if "Pixel Launcher" in xml else "Wait"], trial, 0)
        time.sleep(5)
        xml = dump(f"trial{trial}-start.xml")
    hits = []
    for idx, step in enumerate(cfg.get("steps", []), 1):
        if "isn't responding" in xml or "is not responding" in xml:
            found = find(xml, ["Close app" if "Pixel Launcher" in xml else "Wait"])
            if found:
                _, x, y = found
                sh("adb", "shell", "input", "tap", str(x), str(y))
                time.sleep(6)
                xml = dump(f"trial{trial}-anr{idx}.xml")
        hit, xml = run_step(xml, step, trial, idx)
        hits.append(hit)
    time.sleep(2)
    _, crash = sh("adb", "logcat", "-b", "crash", "-d", "-v", "threadtime")
    (out / f"trial{trial}-crash.txt").write_text(crash)
    crashed = "FATAL EXCEPTION" in crash and cfg["package"] in crash
    if "Oops! Something went wrong" in xml:
        crashed = True
        print(trial, "oops error screen counts as crash", flush=True)
    if cfg.get("exception"):
        crashed = crashed and cfg["exception"] in crash
    app_state = hook_probe(trial, "app")
    web = hook_website(trial)
    if not web and cfg.get("website_url"):
        try:
            with urllib.request.urlopen(cfg["website_url"], timeout=30) as r:
                web = r.status == 200
        except Exception as e:
            print("website", e)
    web_state = hook_probe(trial, "web")
    sig = bool(app_state and web_state)
    results.append((crashed, web, sig))
    summary["trials"].append({"trial": trial, "crash": crashed, "website_load": web,
                              "app_state": app_state, "web_state": web_state, "hits": hits})
    print(f"{BUG} trial {trial} crash={crashed} website={web} app_state={app_state} web_state={web_state}", flush=True)

summary["crash_count"] = sum(r[0] for r in results)
summary["website_load_count"] = sum(r[1] for r in results)
summary["signature_count"] = sum(r[2] for r in results)
print(f"{BUG} crash {summary['crash_count']}/3 website {summary['website_load_count']}/3 "
      f"signature {summary['signature_count']}/3")
if not cfg.get("signature_ready"):
    finish(2, f"BLOCKED signature and website task not scripted yet: {cfg.get('blocker', '')}")
finish(0 if all(all(r) for r in results) else 1,
       "PROVEN" if all(all(r) for r in results) else "NOT PROVEN")
