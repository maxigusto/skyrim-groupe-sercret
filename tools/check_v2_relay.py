r"""
Verification complete de bout en bout (E2E) de SkyrimNet Together Bridge V2 :
Lance 3 VRAIS processus independants avec le code de production non modifie :
  1. server/relay_server.py (:18770)
  2. bridge_daemon.py (PC 1 "Maxence" :18765 + vraie base SQLite SkyrimNet + dossier overlay)
  3. bridge_daemon.py (PC 2 "Pote"    :18766, rejoint le salon EN RETARD pour tester le rattrapage auto)

Usage :
  python -B tools\check_v2_relay.py
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RELAY_SCRIPT = os.path.join(REPO_ROOT, "server", "relay_server.py")
DAEMON_SCRIPT = os.path.join(REPO_ROOT, "src", "daemon", "bridge_daemon.py")

RELAY_PORT = 18770
PC1_PORT = 18765
PC2_PORT = 18766
ROOM = "salon-test-rivebois"
PASS = "motdepasse-jdr-2026"


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_json(url, method="GET", payload=None, headers=None, timeout=5.0):
    hdrs = dict(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode("utf-8", errors="ignore"))


def wait_http_ok(url, headers=None, timeout_sec=8.0):
    deadline = time.time() + timeout_sec
    last_err = None
    while time.time() < deadline:
        try:
            code, body = http_json(url, headers=headers, timeout=1.5)
            if code == 200:
                return body
        except Exception as e:
            last_err = e
        time.sleep(0.1)
    raise RuntimeError(f"Timeout waiting for {url} ({last_err})")


def init_mock_skyrimnet_db(db_path):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, event_type TEXT, event_data TEXT)")
    cur.execute("CREATE TABLE uuid_mappings (uuid TEXT PRIMARY KEY, actor_name TEXT)")
    cur.execute("CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_uuid TEXT, content TEXT, always_inject INTEGER DEFAULT 0)")
    cur.execute("CREATE TABLE diary_entries (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_uuid TEXT, content TEXT)")
    # Seed 1 initial event so db_watcher_loop attaches at id=1
    cur.execute("INSERT INTO events (event_type, event_data) VALUES (?, ?)", ("init", json.dumps({"info": "boot"})))
    con.commit()
    con.close()


def insert_dialogue_event(db_path, speaker, listener, text):
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    cur.execute(
        "INSERT INTO events (event_type, event_data) VALUES (?, ?)",
        ("dialogue", json.dumps({"speaker": speaker, "listener": listener, "dialogue": text})),
    )
    con.commit()
    con.close()


def setup_pc_dir(base_tmp, folder_name, player_name, port, voice_preset):
    pc_dir = os.path.join(base_tmp, folder_name)
    ov_dir = os.path.join(pc_dir, "overwrite_skyrimnet")
    su_dir = os.path.join(pc_dir, "storage_util")
    os.makedirs(os.path.join(ov_dir, "overlay", "prompts"), exist_ok=True)
    os.makedirs(su_dir, exist_ok=True)

    shutil.copy2(DAEMON_SCRIPT, os.path.join(pc_dir, "bridge_daemon.py"))
    db_path = os.path.join(ov_dir, "data", "SkyrimNet-test.db")
    init_mock_skyrimnet_db(db_path)

    cfg = {
        "player_name": player_name,
        "player_description": f"Heros {player_name}",
        "role": "host" if port == PC1_PORT else "client",
        "sync_mode": "option_a",
        "transport_mode": "relay",
        "relay_url": f"http://127.0.0.1:{RELAY_PORT}",
        "relay_room": ROOM,
        "relay_token": PASS,
        "auth_token": PASS,
        "listen_host": "127.0.0.1",
        "listen_port": port,
        "skyrimnet_url": "http://127.0.0.1:19999",  # mock offline SkyrimNet C++ server
        "skyrimnet_overwrite_dir": ov_dir,
        "storage_util_dir": su_dir,
        "poll_interval_sec": 0.2,
        "hear_distance_m": 0,  # pas de filtrage distance hors jeu
        "play_remote_audio": False,  # pas de son haut-parleur pendant l'autotest
        "show_dice_overlay": False,  # pas de popup GUI pendant l'autotest CI
        "dice_hotkey": "Aucune",
        "my_voice": {"kind": "preset", "voice_id": voice_preset, "wav_path": ""},
    }
    with open(os.path.join(pc_dir, "config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    return pc_dir, db_path, ov_dir


def main():
    print("=== VERIFICATION E2E SKYRIMNET TOGETHER BRIDGE V2 (3 PROCESSUS REELS) ===")
    tmp_root = tempfile.mkdtemp(prefix="sntb_v2_e2e_")
    procs = []
    try:
        # 1. Demarrage du serveur relais V2 (avec persistance isolee dans tmp_root)
        relay_env = dict(os.environ, RELAY_DATA_DIR=os.path.join(tmp_root, "relay_rooms"))
        p_relay = subprocess.Popen(
            [sys.executable, "-B", RELAY_SCRIPT, "--host", "127.0.0.1", "--port", str(RELAY_PORT)],
            env=relay_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        procs.append(p_relay)
        health = wait_http_ok(f"http://127.0.0.1:{RELAY_PORT}/health")
        old_srv_id = health.get("server_id", "")
        assert str(health.get("version", "")).startswith("2."), f"Version inattendue: {health}"
        print(f"[OK 1/8] Serveur Relais V2 actif sur :{RELAY_PORT} (version {health['version']}, id={old_srv_id})")

        # 2. Demarrage du PC 1 (Maxence, Hote) SEUL dans le salon avec une bio MJ locale existante
        pc1_dir, db1, ov1 = setup_pc_dir(tmp_root, "pc1_maxence", "Maxence", PC1_PORT, "maleyoungeager")
        host_bio_fp = os.path.join(ov1, "overlay", "prompts", "quetes", "gerdur_secret.prompt")
        os.makedirs(os.path.dirname(host_bio_fp), exist_ok=True)
        with open(host_bio_fp, "w", encoding="utf-8") as bf:
            bf.write("Gerdur cache une clef ancienne sous son etabli.")

        p_pc1 = subprocess.Popen(
            [sys.executable, "-B", os.path.join(pc1_dir, "bridge_daemon.py")],
            cwd=pc1_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        procs.append(p_pc1)
        hdr_coop = {"X-Coop-Token": PASS}
        hdr_room = {"X-Room-Token": PASS}
        wait_http_ok(f"http://127.0.0.1:{PC1_PORT}/status", headers=hdr_coop)

        # Attendre que PC 1 soit connecte au salon V2
        deadline = time.time() + 5.0
        while time.time() < deadline:
            _, st1 = http_json(f"http://127.0.0.1:{PC1_PORT}/status", headers=hdr_coop)
            if st1.get("relay_status", {}).get("connected"):
                break
            time.sleep(0.1)
        assert st1["relay_status"]["connected"], f"PC 1 non connecte au relais: {st1['relay_status']}"

        # PC 1 publie du Lore Mondial AVANT l'arrivee de PC 2 (la bio MJ locale est deja publiee auto par l'Hote !)
        http_json(
            f"http://127.0.0.1:{PC1_PORT}/world-lore",
            method="POST",
            payload={"content": "Un dragon noir a survole Rivebois a l'aube."},
            headers=hdr_coop,
        )
        time.sleep(0.4)
        print("[OK 2/8] PC 1 (Hote Maxence) connecte + voix, lore et bio MJ locale publies automatiquement")

        # 3. Verification securite mot de passe du salon (401 attendu)
        got_401 = False
        try:
            http_json(f"http://127.0.0.1:{RELAY_PORT}/room/{ROOM}/status", headers={"X-Room-Token": "mauvais-mdp"})
        except urllib.error.HTTPError as e:
            got_401 = (e.code == 401)
        assert got_401, "Un mauvais mot de passe aurait du renvoyer HTTP 401 !"
        print("[OK 3/8] Securite Salon V2 verifiee (HTTP 401 sur mauvais mot de passe)")

        # 4. Demarrage TARDIF du PC 2 (Pote) -> test du rattrapage automatique (catch-up)
        pc2_dir, db2, ov2 = setup_pc_dir(tmp_root, "pc2_pote", "Pote", PC2_PORT, "malenord")
        p_pc2 = subprocess.Popen(
            [sys.executable, "-B", os.path.join(pc2_dir, "bridge_daemon.py")],
            cwd=pc2_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        procs.append(p_pc2)
        wait_http_ok(f"http://127.0.0.1:{PC2_PORT}/status", headers=hdr_coop)

        caught_bio_path = os.path.join(ov2, "overlay", "prompts", "quetes", "gerdur_secret.prompt")
        deadline = time.time() + 6.0
        st2 = {}
        while time.time() < deadline:
            _, st2 = http_json(f"http://127.0.0.1:{PC2_PORT}/status", headers=hdr_coop)
            _, st1 = http_json(f"http://127.0.0.1:{PC1_PORT}/status", headers=hdr_coop)
            if (
                os.path.isfile(caught_bio_path)
                and "maxence" in st2.get("friend_voices", {})
                and "pote" in st1.get("friend_voices", {})
            ):
                break
            time.sleep(0.15)

        assert os.path.isfile(caught_bio_path), "PC 2 n'a pas rattrape le fichier bio overlay !"
        assert st2.get("friend_voices", {}).get("maxence", {}).get("voice_id") == "maleyoungeager", f"Voix Maxence absente chez PC 2: {st2.get('friend_voices')}"
        assert st1.get("friend_voices", {}).get("pote", {}).get("voice_id") == "malenord", f"Voix Pote absente chez PC 1: {st1.get('friend_voices')}"
        _, rstat = http_json(f"http://127.0.0.1:{RELAY_PORT}/room/{ROOM}/status", headers=hdr_room)
        online_names = sorted({m["player"] for m in rstat.get("online_members", [])})
        assert "Maxence" in online_names and "Pote" in online_names, f"Membres en ligne incomplets: {online_names}"
        print(f"[OK 4/8] Rattrapage auto & echange de voix reussis ! Joueurs en ligne dans le salon : {online_names}")

        # 5. Dialogue SQLite temps reel : PC 1 (Gerdur -> Maxence) => recu par PC 2 via Long-Polling
        msg_gerdur = "Bienvenue a Rivebois ! Le bois est coupe de frais."
        insert_dialogue_event(db1, "Gerdur", "Maxence", msg_gerdur)
        t0 = time.perf_counter()
        got_on_pc2 = False
        while time.perf_counter() - t0 < 4.0:
            _, st2 = http_json(f"http://127.0.0.1:{PC2_PORT}/status", headers=hdr_coop)
            hist2 = st2.get("recent_history", [])
            if any(msg_gerdur in str(h.get("text", "")) for h in hist2):
                got_on_pc2 = True
                break
            time.sleep(0.03)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        assert got_on_pc2, f"PC 2 n'a pas recu le dialogue de Gerdur ! Hist2={st2.get('recent_history')}"
        print(f"[OK 5/8] Dialogue SQLite PC 1 -> Serveur V2 -> PC 2 recu en {dt_ms:.0f} ms (poll SQLite 200ms inclus)")

        # 6. Sens inverse : Dialogue SQLite PC 2 (Pote -> Faendal) + Jet d20 Critique => recu par PC 1
        msg_pote = "Faendal, couvre nos arriere vers le tertre !"
        insert_dialogue_event(db2, "Pote", "Faendal", msg_pote)
        http_json(
            f"http://127.0.0.1:{PC2_PORT}/jdr-roll",
            method="POST",
            payload={"player": "Pote", "target_npc": "Faendal", "skill": "Persuasion", "raw_roll": 20, "bonus": 2},
            headers=hdr_coop,
        )
        deadline = time.time() + 4.0
        got_pote_msg = False
        got_pote_roll = False
        while time.time() < deadline:
            _, st1 = http_json(f"http://127.0.0.1:{PC1_PORT}/status", headers=hdr_coop)
            texts1 = [str(h.get("text", "")) for h in st1.get("recent_history", [])]
            got_pote_msg = any(msg_pote in t for t in texts1)
            got_pote_roll = any("REUSSITE CRITIQUE" in t and "22 vs DD 12" in t for t in texts1)
            if got_pote_msg and got_pote_roll:
                break
            time.sleep(0.05)
        assert got_pote_msg and got_pote_roll, f"PC 1 n'a pas recu le dialogue/jet d20 de PC 2: {st1.get('recent_history')}"
        print("[OK 6/8] Sens inverse PC 2 -> Serveur V2 -> PC 1 (Dialogue Faendal + Jet d20 Critique 22 vs DD 12) recu !")

        # 7. Verrou anti-collision PNJ
        _, lk1 = http_json(
            f"http://127.0.0.1:{RELAY_PORT}/room/{ROOM}/lock-npc",
            method="POST",
            payload={"npc": "Gerdur", "player": "Maxence", "ttl_sec": 5.0},
            headers=hdr_room,
        )
        _, lk2 = http_json(
            f"http://127.0.0.1:{RELAY_PORT}/room/{ROOM}/lock-npc",
            method="POST",
            payload={"npc": "Gerdur", "player": "Pote", "ttl_sec": 5.0},
            headers=hdr_room,
        )
        assert lk1.get("acquired") is True and lk2.get("acquired") is False and lk2.get("holder") == "Maxence", f"Lock inattendu: {lk1} / {lk2}"
        print("[OK 7/8] Verrou anti-collision PNJ verifie (Gerdur verrouillee par Maxence -> Pote mis en attente)")

        # 8. Simulation d'un CRASH / SOMMEIL RENDER.COM en pleine partie (RAM 100% videe, seq repart a 0) !
        p_relay.terminate()
        p_relay.wait(timeout=3)
        p_relay2 = subprocess.Popen(
            [sys.executable, "-B", RELAY_SCRIPT, "--host", "127.0.0.1", "--port", str(RELAY_PORT), "--no-persist"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        procs.append(p_relay2)
        h2 = wait_http_ok(f"http://127.0.0.1:{RELAY_PORT}/health")
        new_srv_id = h2.get("server_id", "")
        assert new_srv_id and new_srv_id != old_srv_id

        # Attendre que PC 1 et PC 2 s'auto-guerissent sur le nouveau server_id et republient voix + bios !
        deadline = time.time() + 7.0
        recovered = False
        while time.time() < deadline:
            _, st1 = http_json(f"http://127.0.0.1:{PC1_PORT}/status", headers=hdr_coop)
            _, st2 = http_json(f"http://127.0.0.1:{PC2_PORT}/status", headers=hdr_coop)
            _, rstat2 = http_json(f"http://127.0.0.1:{RELAY_PORT}/room/{ROOM}/status", headers=hdr_room)
            if (
                st1.get("relay_status", {}).get("server_id") == new_srv_id
                and st2.get("relay_status", {}).get("server_id") == new_srv_id
                and rstat2.get("overlays_count", 0) >= 1
                and rstat2.get("voices_count", 0) >= 2
            ):
                recovered = True
                break
            time.sleep(0.15)
        assert recovered, f"Auto-guerison incomplete apres redemarrage serveur ! rstat2={rstat2}"

        # Et verifier qu'un dialogue envoye APRES la remise a zero de seq passe immediatement !
        msg_after_crash = "Sven chante a l'auberge du Geant Endormi !"
        insert_dialogue_event(db1, "Sven", "Maxence", msg_after_crash)
        deadline = time.time() + 4.0
        got_after_crash = False
        while time.time() < deadline:
            _, st2 = http_json(f"http://127.0.0.1:{PC2_PORT}/status", headers=hdr_coop)
            if any(msg_after_crash in str(h.get("text", "")) for h in st2.get("recent_history", [])):
                got_after_crash = True
                break
            time.sleep(0.05)
        assert got_after_crash, "Dialogue apres redemarrage serveur non recu par PC 2 !"
        print(f"[OK 8/8] Auto-guerison apres veille/redemarrage serveur RAM vide (srv {old_srv_id} -> {new_srv_id}) + bios/voix republiees + dialogue temps reel repris !")

        print("\n==> SUCCES TOTAL : 8/8 TESTS REELS V2 (Y COMPRIS CRASH/VEILLE SERVEUR) PASSES !")
        return 0
    finally:
        for p in procs:
            try:
                p.terminate()
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
