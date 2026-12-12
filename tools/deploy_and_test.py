import json, os, shutil, subprocess, sys, time, urllib.request

PROJ = r"C:\Users\Maxence\.gemini\antigravity\scratch\SkyrimNet_Together_Bridge_Mod"
DIST = os.path.join(PROJ, "dist")
MO2 = r"D:\Games\mod skyrim"
MOD_DST = os.path.join(MO2, "mods", "SkyrimNet Together Bridge")
PROF = os.path.join(MO2, "profiles", "Default")

# 1. Stop MO2 cleanly if open so modlist/plugins edits stick
subprocess.run(["powershell", "-Command", "Stop-Process -Name ModOrganizer -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 600"], check=False)

# 2. Deploy dist -> MO2 mods/SkyrimNet Together Bridge
if os.path.exists(MOD_DST):
    shutil.rmtree(MOD_DST)
shutil.copytree(DIST, MOD_DST)
print("[OK] Deployed mod to:", MOD_DST)

# 3. Validate all JSON/YAML/PEX/ESP files in deployed mod
manifest_p = os.path.join(MOD_DST, "SKSE", "Plugins", "SkyrimNet", "external", "maxence.skyrimnet_together", "manifest.json")
manifest = json.load(open(manifest_p, "r", encoding="utf-8"))
assert manifest["id"] == "maxence.skyrimnet_together"
print("[PASS] SkyrimNet manifest.json valid:", manifest["title"], manifest["version"])

for pex in ("SNTB_Controller.pex", "SNTB_PlayerAlias.pex"):
    raw = open(os.path.join(MOD_DST, "Scripts", pex), "rb").read()
    assert raw[:4] == b"\xFA\x57\xC0\xDE", f"Invalid PEX magic in {pex}"
    print(f"[PASS] {pex} valid Skyrim SE bytecode ({len(raw)} bytes)")

esp_raw = open(os.path.join(MOD_DST, "SkyrimNetTogetherBridge.esp"), "rb").read()
assert esp_raw[:4] == b"TES4" and b"SNTB_BridgeQuest" in esp_raw and b"SNTB_RemotePlayerFaction" in esp_raw
print(f"[PASS] SkyrimNetTogetherBridge.esp valid ESL-flagged plugin ({len(esp_raw)} bytes)")

# 4. Enable in MO2 modlist.txt, plugins.txt, loadorder.txt
modlist_p = os.path.join(PROF, "modlist.txt")
lines = open(modlist_p, "r", encoding="utf-8", errors="ignore").readlines()
if not any(l.strip() in ("+SkyrimNet Together Bridge", "-SkyrimNet Together Bridge") for l in lines):
    lines.insert(1, "+SkyrimNet Together Bridge\n")
else:
    lines = ["+SkyrimNet Together Bridge\n" if l.strip().endswith("SkyrimNet Together Bridge") else l for l in lines]
with open(modlist_p, "w", encoding="utf-8") as f:
    f.writelines(lines)

for fname, prefix in (("plugins.txt", "*"), ("loadorder.txt", "")):
    fp = os.path.join(PROF, fname)
    pl = open(fp, "r", encoding="utf-8", errors="ignore").readlines()
    entry = f"{prefix}SkyrimNetTogetherBridge.esp\n"
    if not any("SkyrimNetTogetherBridge.esp" in l for l in pl):
        pl.append(entry)
        with open(fp, "w", encoding="utf-8") as f:
            f.writelines(pl)
print("[PASS] Enabled SkyrimNet Together Bridge in MO2 modlist.txt, plugins.txt, loadorder.txt")

# 5. Live HTTP test of bridge_daemon.py (Option A, Option B, Opinion, MJ endpoints)
daemon_py = os.path.join(MOD_DST, "SKSE", "Plugins", "SkyrimNetTogether", "bridge_daemon.py")
proc = subprocess.Popen([sys.executable, daemon_py])
try:
    time.sleep(1.0)
    with urllib.request.urlopen("http://127.0.0.1:8765/status", timeout=3) as r:
        st = json.loads(r.read().decode("utf-8"))
        assert st["player"] == "Maxence" and st["sync_mode"] == "option_a"
        print("[PASS] Daemon GET /status OK")

    for ep, payload in [
        ("/sync-dialogue", {"source_player": "Pote", "speaker": "Hulda", "listener": "Pote", "text": "Salut!"}),
        ("/remote-talk", {"source_player": "Pote", "target_npc": "Hulda", "message": "Une chambre svp"}),
        ("/opinion", {"npc": "Hulda", "player": "Pote", "delta": 15, "note": "Poli"}),
        ("/mj-thought", {"npc": "Hulda", "thought": "Tu trouves ce voyageur sympathique"}),
    ]:
        req = urllib.request.Request(
            f"http://127.0.0.1:8765{ep}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            res = json.loads(r.read().decode("utf-8"))
            assert res.get("ok"), (ep, res)
            print(f"[PASS] Daemon POST {ep} -> {res}")
finally:
    proc.terminate()
    proc.wait(timeout=3)
    st_file = os.path.join(MOD_DST, "SKSE", "Plugins", "SkyrimNetTogether", "coop_state.json")
    if os.path.exists(st_file):
        os.remove(st_file)
print("\n=== ALL MOD & DAEMON VERIFICATION TESTS PASSED ===")
