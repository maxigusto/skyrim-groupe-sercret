"""
SkyrimNet Together Bridge - Demon Reseau Compagnon (v1.0)
Relie deux instances Skyrim Together Reborn + SkyrimNet via Radmin VPN / Tailscale
en appelant directement la quete Papyrus native SNTB_BridgeQuest (SNTB_Controller.pex)
a travers l'API locale de SkyrimNet (http://127.0.0.1:8080).

Supporte :
  - Option A ("option_a") : chacun sa cle API OpenRouter, synchro memoire/opinions/audio.
  - Option B ("option_b") : cerveau IA unique sur le PC Hote, le pote parle via le relais.
  - Onglet MJ integre : injection de pensees secretes (GenerateNPCThought) et camera libre.
"""
import base64
import glob
import http.server
import json
import os
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime

try:
    import winsound
except ImportError:
    winsound = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(BASE_DIR, "coop_state.json")


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


class CoopState:
    def __init__(self, cfg):
        self.cfg = cfg
        self.lock = threading.Lock()
        self.players = {
            cfg["player_name"]: {
                "description": cfg.get("player_description", "Aventurier"),
                "last_seen": time.time(),
            }
        }
        self.opinions = {}
        self.shared_history = []
        self.seen_hashes = set()
        self._load()

    def _load(self):
        if os.path.exists(STATE_PATH):
            try:
                with open(STATE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.players.update(data.get("players", {}))
                self.opinions = data.get("opinions", {})
                self.shared_history = data.get("shared_history", [])[-30:]
            except Exception as e:
                print(f"[WARN] Chargement coop_state.json ignore: {e}")

    def save(self):
        with self.lock:
            payload = {
                "players": self.players,
                "opinions": self.opinions,
                "shared_history": self.shared_history[-30:],
            }
            with open(STATE_PATH, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)

    def register_player(self, name, description):
        with self.lock:
            self.players[name] = {
                "description": description or "Aventurier",
                "last_seen": time.time(),
            }
        self.save()

    def add_dialogue(self, speaker, listener, text, source_player):
        h = f"{speaker}|{listener}|{text[:80]}"
        with self.lock:
            if h in self.seen_hashes:
                return False
            self.seen_hashes.add(h)
            self.shared_history.append(
                {
                    "ts": datetime.now().strftime("%H:%M:%S"),
                    "speaker": speaker,
                    "listener": listener,
                    "text": text,
                    "source_player": source_player,
                }
            )
            max_h = int(self.cfg.get("max_shared_history", 15))
            if len(self.shared_history) > max_h * 2:
                self.shared_history = self.shared_history[-max_h * 2 :]
        self.save()
        return True

    def format_history_block(self):
        with self.lock:
            hist = self.shared_history[-int(self.cfg.get("max_shared_history", 15)) :]
        return "\n".join(f"- [{e['ts']}] {e['speaker']} -> {e['listener']} : {e['text']}" for e in hist)

    def update_opinion(self, npc_name, player_name, delta=0, note=None):
        with self.lock:
            npc_ops = self.opinions.setdefault(npc_name, {})
            rec = npc_ops.setdefault(player_name, {"score": 0, "notes": []})
            rec["score"] = max(-100, min(100, rec["score"] + int(delta)))
            if note and note not in rec["notes"]:
                rec["notes"].append(note)
                rec["notes"] = rec["notes"][-5:]
            block = self._format_npc_opinion_locked(npc_name)
        self.save()
        return block

    def _format_npc_opinion_locked(self, npc_name):
        pmap = self.opinions.get(npc_name, {})
        lines = []
        for pname, rec in pmap.items():
            score = rec.get("score", 0)
            label = "Amical" if score >= 20 else ("Hostile/Mefiant" if score <= -20 else "Neutre")
            notes = "; ".join(rec.get("notes", []))
            suffix = f" ({notes})" if notes else ""
            lines.append(f"- Opinion sur {pname} : {label} ({score:+d}){suffix}")
        return "\n".join(lines)


def call_sntb_quest(cfg, fn_name, args):
    """Appelle une fonction native sur SNTB_BridgeQuest / SNTB_Controller.pex via SkyrimNet :8080."""
    url = cfg["skyrimnet_url"].rstrip("/") + "/debug?api=execute-quest-function"
    body = json.dumps(
        {
            "questEditorId": "SNTB_BridgeQuest",
            "scriptName": "SNTB_Controller",
            "functionName": fn_name,
            "arguments": args,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as e:
        return {"success": False, "error": str(e)}


def call_sntb_async(cfg, fn_name, args):
    threading.Thread(target=call_sntb_quest, args=(cfg, fn_name, args), daemon=True).start()


def send_to_peer(cfg, endpoint, payload):
    peer = cfg.get("peer_url", "").rstrip("/")
    if not peer:
        return False
    url = peer + endpoint
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def send_to_peer_async(cfg, endpoint, payload):
    threading.Thread(target=send_to_peer, args=(cfg, endpoint, payload), daemon=True).start()


def read_live_papyrus_state(cfg):
    su_dir = cfg.get("storage_util_dir", "")
    fp = os.path.join(su_dir, "SkyrimNetTogetherState.json")
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def find_latest_db(cfg):
    db_dir = os.path.join(cfg["skyrimnet_overwrite_dir"], "data")
    dbs = sorted(glob.glob(os.path.join(db_dir, "SkyrimNet-*.db")), key=os.path.getmtime, reverse=True)
    return dbs[0] if dbs else None


def find_latest_tts_wav(cfg, since_ts):
    ov = cfg["skyrimnet_overwrite_dir"]
    best = None
    best_mt = since_ts
    for sub in ("cache", "audio", "tts_cache", "temp"):
        d = os.path.join(ov, sub)
        if not os.path.isdir(d):
            continue
        for root, _, files in os.walk(d):
            for fn in files:
                if fn.lower().endswith(".wav"):
                    fp = os.path.join(root, fn)
                    mt = os.path.getmtime(fp)
                    if mt > best_mt and os.path.getsize(fp) < 5_000_000:
                        best_mt = mt
                        best = fp
    return best


def play_wav_bytes_async(wav_bytes):
    if not winsound or not wav_bytes:
        return
    def _play():
        tmp = os.path.join(BASE_DIR, "_remote_tts.wav")
        try:
            with open(tmp, "wb") as f:
                f.write(wav_bytes)
            winsound.PlaySound(tmp, winsound.SND_FILENAME)
        except Exception as e:
            print(f"[AUDIO] Erreur lecture TTS distant: {e}")
    threading.Thread(target=_play, daemon=True).start()


def db_watcher_loop(state: CoopState, stop_event: threading.Event):
    cfg = state.cfg
    local_player = cfg["player_name"]
    last_id = None
    last_db = None
    last_audio_ts = time.time()

    print(f"[WATCHER] Surveillance SQLite SkyrimNet active ({local_player} / {cfg.get('sync_mode')})...")
    while not stop_event.is_set():
        try:
            db = find_latest_db(cfg)
            if db:
                if db != last_db:
                    last_db = db
                    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                    cur = con.cursor()
                    cur.execute("SELECT MAX(id) FROM events")
                    last_id = cur.fetchone()[0] or 0
                    con.close()
                    print(f"[WATCHER] Base SQLite connectee: {os.path.basename(db)} (last_id={last_id})")
                else:
                    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                    cur = con.cursor()
                    cur.execute(
                        "SELECT id, event_type, event_data FROM events WHERE id > ? ORDER BY id ASC",
                        (last_id,),
                    )
                    rows = cur.fetchall()
                    con.close()
                    for eid, etype, edata in rows:
                        last_id = eid
                        try:
                            d = json.loads(edata)
                        except Exception:
                            continue
                        if "dialogue" in d:
                            speaker = d.get("speaker") or "?"
                            listener = d.get("listener") or local_player
                            text = str(d.get("dialogue", "")).strip()
                            if not text:
                                continue
                            if speaker == "Player":
                                speaker = local_player
                            if listener == "Player":
                                listener = local_player
                            added = state.add_dialogue(speaker, listener, text, local_player)
                            if added:
                                print(f"[LOCAL -> PEER] {speaker} -> {listener}: {text}")
                                call_sntb_async(cfg, "UpdateSharedHistory", [state.format_history_block()])
                                wav_b64 = None
                                if speaker != local_player:
                                    wav_path = find_latest_tts_wav(cfg, last_audio_ts)
                                    if wav_path:
                                        last_audio_ts = os.path.getmtime(wav_path)
                                        with open(wav_path, "rb") as wf:
                                            wav_b64 = base64.b64encode(wf.read()).decode("ascii")
                                send_to_peer_async(
                                    cfg,
                                    "/sync-dialogue",
                                    {
                                        "speaker": speaker,
                                        "listener": listener,
                                        "text": text,
                                        "source_player": local_player,
                                        "player_description": cfg.get("player_description", ""),
                                        "audio_b64": wav_b64,
                                    },
                                )
        except Exception as e:
            print(f"[WATCHER ERR] {e}")
        time.sleep(float(cfg.get("poll_interval_sec", 0.6)))


DASHBOARD_HTML = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>SkyrimNet Together Bridge</title>
<style>
body{font-family:system-ui,sans-serif;background:#0f1218;color:#e5e7eb;padding:20px;max-width:960px;margin:auto}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:#191e29;border:1px solid #2b3345;border-radius:10px;padding:16px;margin-bottom:14px}
h1{color:#93c5fd;margin:0 0 14px} h2{color:#bfdbfe;margin:0 0 10px;font-size:16px}
input,select,button{background:#10141d;color:#f3f4f6;border:1px solid #374151;border-radius:6px;padding:8px;margin:4px 0;width:100%;box-sizing:border-box}
button{background:#2563eb;border:none;cursor:pointer;font-weight:600} button:hover{background:#1d4ed8}
pre{white-space:pre-wrap;font-size:12px;background:#0c0f15;padding:10px;border-radius:6px;max-height:260px;overflow:auto}
</style></head><body>
<h1>SkyrimNet Together Bridge</h1>
<div class="grid">
  <div class="card">
    <h2>Parler a un PNJ (Relais Option B)</h2>
    <input id="npc" placeholder="Nom du PNJ (ex: Hulda)">
    <input id="msg" placeholder="Message a dire au PNJ...">
    <button onclick="sendTalk()">Envoyer au PNJ (via Cerveau Hote)</button>
  </div>
  <div class="card">
    <h2>Opinion d'un PNJ par Joueur</h2>
    <input id="op_npc" placeholder="Nom du PNJ (ex: Hulda)">
    <input id="op_player" placeholder="Nom du joueur">
    <input id="op_delta" type="number" value="10" placeholder="Variation (-100 a +100)">
    <input id="op_note" placeholder="Raison (ex: A paye une tournee)">
    <button onclick="sendOpinion()">Mettre a jour l'opinion</button>
  </div>
</div>
<div class="card">
  <h2>Outils Maitre du Jeu (Optionnel)</h2>
  <div class="grid">
    <div>
      <input id="mj_npc" placeholder="Nom du PNJ cible">
      <input id="mj_thought" placeholder="Pensee secrete a injecter...">
      <button onclick="sendThought()">Injecter Pensee IA (GenerateNPCThought)</button>
    </div>
    <div>
      <button onclick="toggleCam(true)">Activer Camera Libre MJ</button>
      <button onclick="toggleCam(false)" style="background:#4b5563">Desactiver Camera Libre</button>
    </div>
  </div>
</div>
<div class="card"><h2>Etat en direct (Papyrus + Reseau)</h2><pre id="out">Chargement...</pre></div>
<script>
async function post(ep, obj){
  const r = await fetch(ep,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
  return r.json();
}
async function sendTalk(){
  await post('/remote-talk',{target_npc:npc.value,message:msg.value}); msg.value=''; tick();
}
async function sendOpinion(){
  await post('/opinion',{npc:op_npc.value,player:op_player.value,delta:parseInt(op_delta.value||0),note:op_note.value}); tick();
}
async function sendThought(){
  await post('/mj-thought',{npc:mj_npc.value,thought:mj_thought.value}); mj_thought.value='';
}
async function toggleCam(on){ await post('/mj-freecam',{enable:on,speed:6.0}); }
async function tick(){
  const j = await (await fetch('/status')).json();
  document.getElementById('out').textContent = JSON.stringify(j, null, 2);
}
tick(); setInterval(tick, 2000);
</script></body></html>"""


def make_handler(state: CoopState):
    class BridgeHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/status":
                with state.lock:
                    payload = {
                        "player": state.cfg["player_name"],
                        "role": state.cfg["role"],
                        "sync_mode": state.cfg.get("sync_mode", "option_a"),
                        "papyrus_live_state": read_live_papyrus_state(state.cfg),
                        "players": state.players,
                        "opinions": state.opinions,
                        "recent_history": state.shared_history[-10:],
                    }
                self._send_json(200, payload)
                return
            if self.path in ("/", "/index.html"):
                b = DASHBOARD_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "invalid_json"})
                return

            if self.path == "/sync-dialogue":
                src_p = data.get("source_player", "Compagnon")
                state.register_player(src_p, data.get("player_description", "Compagnon aventurier"))
                speaker = data.get("speaker", "?")
                listener = data.get("listener", src_p)
                text = data.get("text", "")
                added = state.add_dialogue(speaker, listener, text, src_p)
                if added:
                    print(f"[PEER -> LOCAL] {speaker} -> {listener}: {text}")
                    call_sntb_async(state.cfg, "UpdateSharedHistory", [state.format_history_block()])
                    if speaker == src_p:
                        call_sntb_async(state.cfg, "SyncRemotePlayerSpeech", [src_p, listener, text, False])
                    else:
                        call_sntb_async(state.cfg, "RelayNpcReply", [speaker, listener, text])
                    if state.cfg.get("play_remote_audio", True) and data.get("audio_b64"):
                        try:
                            play_wav_bytes_async(base64.b64decode(data["audio_b64"]))
                        except Exception:
                            pass
                self._send_json(200, {"ok": True, "added": added})
                return

            if self.path == "/remote-talk":
                # Option B : le client envoie un message au PC Hote pour que le Cerveau Unique reponde
                target_npc = str(data.get("target_npc", "")).strip()
                message = str(data.get("message", "")).strip()
                sender = data.get("source_player") or state.cfg["player_name"]
                if not target_npc or not message:
                    self._send_json(400, {"error": "missing target_npc or message"})
                    return
                if state.cfg.get("role") == "client" and not data.get("_forwarded"):
                    fwd = {"source_player": sender, "target_npc": target_npc, "message": message, "_forwarded": True}
                    send_to_peer_async(state.cfg, "/remote-talk", fwd)
                    self._send_json(200, {"ok": True, "relayed_to_host": True})
                    return
                # Cote Hote : declenche le vrai PNJ via notre quete Papyrus SNTB_Controller !
                state.add_dialogue(sender, target_npc, message, sender)
                call_sntb_async(state.cfg, "UpdateSharedHistory", [state.format_history_block()])
                call_sntb_async(state.cfg, "SyncRemotePlayerSpeech", [sender, target_npc, message, True])
                self._send_json(200, {"ok": True, "triggered_on_host": True})
                return

            if self.path == "/opinion":
                npc = data.get("npc")
                player = data.get("player")
                delta = int(data.get("delta", 0))
                note = data.get("note")
                if not npc or not player:
                    self._send_json(400, {"error": "missing npc or player"})
                    return
                block = state.update_opinion(npc, player, delta=delta, note=note)
                call_sntb_async(state.cfg, "UpdateNpcOpinions", [npc, block])
                if not data.get("_forwarded"):
                    fwd = dict(data)
                    fwd["_forwarded"] = True
                    send_to_peer_async(state.cfg, "/opinion", fwd)
                self._send_json(200, {"ok": True})
                return

            if self.path == "/mj-thought":
                npc = data.get("npc", "")
                thought = data.get("thought", "")
                if npc and thought:
                    call_sntb_async(state.cfg, "InjectNpcThought", [npc, thought])
                self._send_json(200, {"ok": True})
                return

            if self.path == "/mj-freecam":
                enable = bool(data.get("enable", False))
                speed = float(data.get("speed", 6.0))
                call_sntb_async(state.cfg, "ToggleGmFreeCam", [enable, speed])
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"error": "not_found"})

    return BridgeHandler


def main():
    cfg = load_config()
    state = CoopState(cfg)
    stop_event = threading.Event()
    t = threading.Thread(target=db_watcher_loop, args=(state, stop_event), daemon=True)
    t.start()

    server = http.server.ThreadingHTTPServer(
        (cfg.get("listen_host", "0.0.0.0"), int(cfg.get("listen_port", 8765))),
        make_handler(state),
    )
    print(f"[READY] SkyrimNet Together Bridge actif sur http://127.0.0.1:{cfg.get('listen_port', 8765)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop_event.set()
        server.shutdown()


if __name__ == "__main__":
    main()
