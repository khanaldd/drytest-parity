#!/usr/bin/env python3
"""Hand style crash proof: scripted taps, logcat crash check, website check, 3 tries.
No model. A bug is proven only if crash 3 of 3, website task 3 of 3, signature separates.
Config in scripts/crash_candidates.json. Missing setup is a blocker, never a pass.
"""
import json, subprocess, sys, time, urllib.request, pathlib, re
BUG=sys.argv[1]
cfg=json.load(open("scripts/crash_candidates.json"))[BUG]
out=pathlib.Path("results/proof")/BUG; out.mkdir(parents=True,exist_ok=True)
def sh(*a,timeout=120):
    r=subprocess.run(a,capture_output=True,text=True,timeout=timeout)
    return r.returncode,r.stdout+r.stderr
def dump(name):
    sh("adb","shell","uiautomator","dump","/sdcard/ui.xml",timeout=60)
    _,xml=sh("adb","exec-out","cat","/sdcard/ui.xml",timeout=60)
    (out/name).write_text(xml); return xml
def tap_text(xml,words):
    for w in words:
        m=re.search(r'(?:text|content-desc)="[^"]*'+re.escape(w)+r'[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',xml,re.I)
        if m:
            x=(int(m.group(1))+int(m.group(3)))//2; y=(int(m.group(2))+int(m.group(4)))//2
            sh("adb","shell","input","tap",str(x),str(y)); return w
    return None
results=[]
# server reuse if named
if cfg.get("server_bug"):
    code,log=sh("bash","servers.sh","up",cfg["server_bug"],timeout=900)
    (out/"server.txt").write_text(log)
    if code: print(f"{BUG} BLOCKED server {cfg['server_bug']} failed"); sys.exit(2)
# apk
apk=out/"app.apk"
try: urllib.request.urlretrieve(cfg["apk_url"],apk)
except Exception as e: print(f"{BUG} BLOCKED apk download {e}"); sys.exit(2)
for trial in range(1,4):
    sh("adb","uninstall",cfg["package"])
    code,log=sh("adb","install","-r",str(apk),timeout=300)
    if code: print(f"{BUG} BLOCKED install {log[-300:]}"); sys.exit(2)
    sh("adb","logcat","-b","crash","-c")
    sh("adb","shell","monkey","-p",cfg["package"],"-c","android.intent.category.LAUNCHER","1")
    time.sleep(8)
    xml=dump(f"trial{trial}-start.xml")
    for step in cfg["steps"]:
        hit=tap_text(xml,step); time.sleep(3); xml=dump(f"trial{trial}-step.xml")
        print(trial,step,"tapped",hit)
    _,crash=sh("adb","logcat","-b","crash","-d","-v","threadtime")
    (out/f"trial{trial}-crash.txt").write_text(crash)
    crashed="FATAL EXCEPTION" in crash and cfg["package"] in crash
    if cfg.get("exception"): crashed=crashed and cfg["exception"] in crash
    # website: must load and, if task_url given, return 200. Full task scripts are per bug blockers below.
    web=False
    if cfg.get("website_url"):
        try:
            with urllib.request.urlopen(cfg["website_url"],timeout=30) as r: web=r.status==200
        except Exception as e: print("website",e)
    results.append((crashed,web))
    print(f"{BUG} trial {trial} crash={crashed} website_load={web}")
print(f"{BUG} crash {sum(r[0] for r in results)}/3 website_load {sum(r[1] for r in results)}/3 signature={cfg.get('signature','missing')}")
if not cfg.get("signature_ready"):
    print(f"{BUG} BLOCKED signature and website task not scripted yet: {cfg.get('blocker','')}")
    sys.exit(2)
sys.exit(0 if all(all(r) for r in results) else 1)
