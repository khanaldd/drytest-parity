#!/usr/bin/env python3
"""Hand style crash proof: scripted taps, logcat crash check, website check, 3 tries.
No model. A bug is proven only if crash 3 of 3, website task 3 of 3, signature separates.
Config in scripts/crash_candidates.json. Missing setup is a blocker, never a pass.

Steps are lists. A plain list of words taps the first matching text or content
description. Rich steps: ["tap", word], ["longtap", word], ["text", value],
["key", "BACK"], ["wait", seconds], ["swipe", "up"], ["rotate"], ["tapxy", x, y].
"""
import json, os, subprocess, sys, time, urllib.request, pathlib, re

BUG = sys.argv[1]
cfg = json.load(open("scripts/crash_candidates.json"))[BUG]
out = pathlib.Path("results/proof") / BUG
out.mkdir(parents=True, exist_ok=True)
summary = {"bug": BUG, "trials": [], "blocker": cfg.get("blocker", "")}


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
    # exact text or content-desc first, then contains, then resource-id suffix
    for mode in ("exact", "contains", "id"):
        for w in words:
            if mode == "exact":
                pat = r'(?:text|content-desc)="' + re.escape(w) + r'"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
            elif mode == "contains":
                pat = r'(?:text|content-desc)="[^"]*' + re.escape(w) + r'[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
            else:
                pat = r'resource-id="[^"]*/' + re.escape(w) + r'"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
            m = re.search(pat, xml, re.I)
            if m:
                x = (int(m.group(1)) + int(m.group(3))) // 2
                y = (int(m.group(2)) + int(m.group(4))) // 2
                if x or y:
                    return w, x, y
    return None


def run_step(xml, step, trial, idx):
    if step and step[0] in ("tap", "longtap", "text", "key", "wait", "swipe", "rotate", "tapxy", "clear"):
        kind, rest = step[0], step[1:]
    else:
        kind, rest = "tap", step
    hit = None
    if kind in ("tap", "longtap"):
        found = find(xml, [str(r) for r in rest])
        if found:
            hit, x, y = found
            if kind == "tap":
                sh("adb", "shell", "input", "tap", str(x), str(y))
            else:
                sh("adb", "shell", "input", "swipe", str(x), str(y), str(x), str(y), "900")
    elif kind == "tapxy":
        sh("adb", "shell", "input", "tap", str(rest[0]), str(rest[1]))
        hit = f"{rest[0]},{rest[1]}"
    elif kind == "text":
        # adb input text: spaces as %s
        sh("adb", "shell", "input", "text", str(rest[0]).replace(" ", "%s"))
        hit = "text"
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

# apk, kept out of the artifact
apk = pathlib.Path("/tmp") / f"{BUG}.apk"
try:
    urllib.request.urlretrieve(cfg["apk_url"], apk)
except Exception as e:
    finish(2, f"BLOCKED apk download {e}")
print("apk bytes", apk.stat().st_size, flush=True)

ensure_emulator()
sh("adb", "uninstall", cfg["package"])
code, log = sh("adb", "install", "-r", "-g", str(apk), timeout=300)
if code:
    finish(2, f"BLOCKED install {log[-300:]}")

results = []
for trial in range(1, 4):
    sh("adb", "shell", "pm", "clear", cfg["package"])
    for perm in cfg.get("grant", []):
        sh("adb", "shell", "pm", "grant", cfg["package"], perm)
    sh("adb", "logcat", "-b", "crash", "-c")
    sh("adb", "shell", "settings", "put", "system", "user_rotation", "0")
    sh("adb", "shell", "monkey", "-p", cfg["package"], "-c", "android.intent.category.LAUNCHER", "1")
    time.sleep(8)
    xml = dump(f"trial{trial}-start.xml")
    hits = []
    for idx, step in enumerate(cfg.get("steps", []), 1):
        hit, xml = run_step(xml, step, trial, idx)
        hits.append(hit)
    time.sleep(2)
    _, crash = sh("adb", "logcat", "-b", "crash", "-d", "-v", "threadtime")
    (out / f"trial{trial}-crash.txt").write_text(crash)
    crashed = "FATAL EXCEPTION" in crash and cfg["package"] in crash
    if cfg.get("exception"):
        crashed = crashed and cfg["exception"] in crash
    # website: must load and, if task_url given, return 200. Full task scripts are per bug blockers below.
    web = False
    if cfg.get("website_url"):
        try:
            with urllib.request.urlopen(cfg["website_url"], timeout=30) as r:
                web = r.status == 200
        except Exception as e:
            print("website", e)
    results.append((crashed, web))
    summary["trials"].append({"trial": trial, "crash": crashed, "website_load": web, "hits": hits})
    print(f"{BUG} trial {trial} crash={crashed} website_load={web}", flush=True)

summary["crash_count"] = sum(r[0] for r in results)
summary["website_load_count"] = sum(r[1] for r in results)
print(f"{BUG} crash {summary['crash_count']}/3 website_load {summary['website_load_count']}/3 "
      f"signature={cfg.get('signature', 'missing')}")
if not cfg.get("signature_ready"):
    finish(2, f"BLOCKED signature and website task not scripted yet: {cfg.get('blocker', '')}")
finish(0 if all(all(r) for r in results) else 1,
       "PROVEN" if all(all(r) for r in results) else "NOT PROVEN")
