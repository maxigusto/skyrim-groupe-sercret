"""
SkyrimNet Together Bridge V2 — Serveur Relais "Salon JDR" (100 % Python stdlib)
Zero dependance externe (aucun pip install requis).
Fonctionne :
  - Gratuitement dans le cloud (Render.com, Fly.io, Railway, VPS) via variable PORT
  - Ou en local sur le PC de l'Hote (port 8770 par defaut)

Fonctionnalites V2 :
  - Multi-salons isoles (room_id + mot de passe verifie par hmac.compare_digest)
  - Diffusion temps reel par HTTP Long-Polling (< 10 ms de latence, zero WebSocket/pip)
  - Rattrapage automatique (catch-up) apres crash ou arrivee tardive :
      * Voix custom .wav / presets de tous les membres du salon
      * Bios dynamiques & quetes MJ (overlay/prompts)
      * Lore mondial JDR & souvenirs recents
  - Presence en direct des membres connectes
  - Verrou anti-collision PNJ (evite les doubles reponses simultanees)
"""
import hashlib
import hmac
import http.server
import json
import os
import re
import threading
import time
import urllib.parse
import uuid

MAX_BODY_BYTES = 7_500_000  # 7.5 Mo (permet les voix .wav en base64)
MAX_EVENTS_PER_ROOM = 120
LONG_POLL_TIMEOUT_SEC = 12.0
MAX_BATCH_BYTES = 950_000
AUDIO_RETENTION_SEC = 35.0
MEMBER_TTL_SEC = 45.0
SERVER_ID = uuid.uuid4().hex[:12]
PERSIST_DIR = os.environ.get(
    "RELAY_DATA_DIR",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "rooms_data"),
)


def _hash_token(token: str) -> str:
    if not token:
        return ""
    return hashlib.sha256(f"sntb_v2|{token}".encode("utf-8")).hexdigest()


def _room_file_path(room_id: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", room_id.lower()).strip("_") or "default"
    return os.path.join(PERSIST_DIR, f"{safe}.json")


class RoomState:
    def __init__(self, room_id: str, token: str):
        self.room_id = room_id
        self.token_hash = _hash_token(token)
        self.cond = threading.Condition()
        self.seq = 0
        self.events = []          # list of {"seq": int, "ts": float, "sender_id": str, "endpoint": str, "payload": dict}
        self.voices = {}          # player_key -> payload (/sync-voice)
        self.overlays = {}        # rel_path -> payload (/sync-overlay)
        self.world_lore = []      # list of str (deduped)
        self.members = {}         # sender_id -> {"player": str, "last_seen": float}
        self.npc_locks = {}       # npc_lower -> {"owner": str, "until": float}

    def check_token(self, provided: str) -> bool:
        if not self.token_hash:
            return True
        return hmac.compare_digest(self.token_hash, _hash_token(str(provided or "")))

    def save_snapshot(self):
        if not PERSIST_DIR:
            return
        try:
            os.makedirs(PERSIST_DIR, exist_ok=True)
            fp = _room_file_path(self.room_id)
            tmp = fp + ".tmp"
            snap = {
                "room_id": self.room_id,
                "token_hash": self.token_hash,
                "seq": self.seq,
                "voices": self.voices,
                "overlays": self.overlays,
                "world_lore": self.world_lore,
                "updated_at": time.time(),
            }
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False)
            os.replace(tmp, fp)
        except Exception:
            pass

    @classmethod
    def load_snapshot(cls, room_id: str):
        if not PERSIST_DIR:
            return None
        fp = _room_file_path(room_id)
        if not os.path.isfile(fp):
            return None
        try:
            with open(fp, "r", encoding="utf-8") as f:
                snap = json.load(f)
            inst = cls(room_id, "")
            inst.token_hash = str(snap.get("token_hash", ""))
            inst.seq = int(snap.get("seq", 0) or 0)
            if isinstance(snap.get("voices"), dict):
                inst.voices = snap["voices"]
            if isinstance(snap.get("overlays"), dict):
                inst.overlays = snap["overlays"]
            if isinstance(snap.get("world_lore"), list):
                inst.world_lore = snap["world_lore"]
            return inst
        except Exception:
            return None

    def touch_member(self, sender_id: str, player_name: str):
        if not sender_id:
            return
        with self.cond:
            self.members[sender_id] = {
                "player": player_name or sender_id,
                "last_seen": time.time(),
            }

    def online_members(self):
        now = time.time()
        with self.cond:
            stale = [k for k, v in self.members.items() if now - v["last_seen"] > MEMBER_TTL_SEC]
            for k in stale:
                del self.members[k]
            return [{"client_id": k, "player": v["player"]} for k, v in self.members.items()]

    def publish(self, sender_id: str, player_name: str, endpoint: str, payload: dict) -> int:
        with self.cond:
            self.seq += 1
            ev = {
                "seq": self.seq,
                "ts": time.time(),
                "sender_id": sender_id,
                "player": player_name,
                "endpoint": endpoint,
                "payload": payload,
            }
            self.events.append(ev)
            if len(self.events) > MAX_EVENTS_PER_ROOM:
                self.events = self.events[-MAX_EVENTS_PER_ROOM:]

            # Met a jour l'etat persistant du salon pour le rattrapage auto (catch-up)
            dirty_persist = False
            if endpoint == "/sync-voice":
                pkey = str(payload.get("player", "")).strip().lower()
                if pkey:
                    self.voices[pkey] = payload
                    dirty_persist = True
            elif endpoint == "/sync-overlay":
                rel = str(payload.get("rel_path", "")).strip()
                if rel:
                    self.overlays[rel] = payload
                    dirty_persist = True
            elif endpoint == "/world-lore":
                c = str(payload.get("content", "")).strip()
                if c and c not in self.world_lore:
                    self.world_lore.append(c)
                    if len(self.world_lore) > 50:
                        self.world_lore = self.world_lore[-50:]
                    dirty_persist = True

            if dirty_persist:
                self.save_snapshot()

            if sender_id:
                self.members[sender_id] = {
                    "player": player_name or sender_id,
                    "last_seen": time.time(),
                }
            self.cond.notify_all()
            return self.seq

    def build_catchup(self, sender_id: str):
        """Renvoie l'etat complet du salon pour un joueur qui rejoint ou se reconnecte apres un crash."""
        with self.cond:
            return {
                "server_id": SERVER_ID,
                "seq": self.seq,
                "voices": list(self.voices.values()),
                "overlays": list(self.overlays.values()),
                "world_lore": list(self.world_lore),
                "online_members": [
                    {"client_id": k, "player": v["player"]}
                    for k, v in self.members.items()
                    if time.time() - v["last_seen"] <= MEMBER_TTL_SEC
                ],
            }

    def wait_events(self, since_seq: int, sender_id: str, timeout: float = LONG_POLL_TIMEOUT_SEC):
        deadline = time.time() + timeout
        with self.cond:
            # Si since_seq > self.seq, le serveur vient de redemarrer : repond immediatement (0 ms)
            # pour que le client relance aussitot son catch-up sans attendre la fin du long-poll !
            if since_seq > self.seq:
                return [], self.seq
            while True:
                pending = [
                    e for e in self.events
                    if e["seq"] > since_seq and e["sender_id"] != sender_id
                ]
                if pending:
                    now = time.time()
                    batch = []
                    approx_bytes = 0
                    for ev in pending:
                        pl = ev.get("payload")
                        # Evite d'envoyer des Mo de vieil audio lors d'une reconnexion tardive (> 35s)
                        if isinstance(pl, dict) and pl.get("audio_b64") and (now - float(ev.get("ts", now))) > AUDIO_RETENTION_SEC:
                            pl = dict(pl, audio_b64=None)
                            ev = dict(ev, payload=pl)
                        ev_sz = len(str(pl.get("audio_b64") or "")) + len(str(pl.get("wav_b64") or "")) + 512 if isinstance(pl, dict) else 512
                        if batch and (approx_bytes + ev_sz > MAX_BATCH_BYTES or len(batch) >= 6):
                            return batch, batch[-1]["seq"]
                        batch.append(ev)
                        approx_bytes += ev_sz
                    return batch, self.seq
                rem = deadline - time.time()
                if rem <= 0:
                    return [], self.seq
                self.cond.wait(timeout=min(rem, 4.0))

    def acquire_npc_lock(self, npc_name: str, owner: str, ttl_sec: float = 4.0):
        key = str(npc_name or "").strip().lower()
        if not key:
            return True, owner
        now = time.time()
        with self.cond:
            cur = self.npc_locks.get(key)
            if cur and cur["until"] > now and cur["owner"] != owner:
                return False, cur["owner"]
            self.npc_locks[key] = {"owner": owner, "until": now + ttl_sec}
            return True, owner

    def release_npc_lock(self, npc_name: str, owner: str) -> bool:
        key = (npc_name or "").strip().lower()
        if not key:
            return True
        with self.cond:
            cur = self.npc_locks.get(key)
            if cur and cur["owner"] == owner:
                del self.npc_locks[key]
                return True
            return False


ALLOWED_PUBLISH_ENDPOINTS = frozenset({
    "/sync-dialogue",
    "/sync-memory",
    "/sync-overlay",
    "/world-lore",
    "/jdr-roll",
    "/jdr-opinion",
    "/mj-narrate",
    "/mj-thought",
    "/mj-whisper",
    "/sync-voice",
    "/jdr-sheet-sync",
})


ROOMS_LOCK = threading.Lock()
ROOMS: dict[str, RoomState] = {}


def get_or_create_room(room_id: str, token: str) -> tuple[RoomState, bool]:
    with ROOMS_LOCK:
        room = ROOMS.get(room_id)
        if room is None:
            loaded = RoomState.load_snapshot(room_id)
            if loaded is not None:
                ROOMS[room_id] = loaded
                return loaded, loaded.check_token(token)
            room = RoomState(room_id, token)
            room.save_snapshot()
            ROOMS[room_id] = room
            return room, True
        return room, room.check_token(token)


class RelayHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _extract_token(self, qs: dict) -> str:
        hdr = self.headers.get("X-Room-Token") or self.headers.get("X-Coop-Token") or ""
        if hdr:
            return hdr.strip()
        return str((qs.get("token") or [""])[0]).strip()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/health"):
            with ROOMS_LOCK:
                rcount = len(ROOMS)
            self._send_json(200, {
                "ok": True,
                "service": "SkyrimNet Together Bridge V2 Relay Server",
                "version": "2.1.0",
                "server_id": SERVER_ID,
                "active_rooms": rcount,
            })
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[0] == "room":
            room_id = parts[1].strip().lower()
            action = parts[2]
            token = self._extract_token(qs)
            sender_id = str((qs.get("client_id") or [""])[0]).strip()
            player_name = str((qs.get("player") or [""])[0]).strip()

            room, ok = get_or_create_room(room_id, token)
            if not ok:
                self._send_json(401, {"ok": False, "error": "Mot de passe du salon incorrect"})
                return
            room.touch_member(sender_id, player_name)

            if action == "catchup":
                self._send_json(200, {"ok": True, **room.build_catchup(sender_id)})
                return

            if action == "status":
                self._send_json(200, {
                    "ok": True,
                    "server_id": SERVER_ID,
                    "room": room_id,
                    "seq": room.seq,
                    "online_members": room.online_members(),
                    "voices_count": len(room.voices),
                    "overlays_count": len(room.overlays),
                    "lore_count": len(room.world_lore),
                })
                return

            if action == "events":
                try:
                    since = int((qs.get("since") or ["0"])[0])
                except ValueError:
                    since = 0
                try:
                    timeout = min(LONG_POLL_TIMEOUT_SEC, max(1.0, float((qs.get("timeout") or [LONG_POLL_TIMEOUT_SEC])[0])))
                except ValueError:
                    timeout = LONG_POLL_TIMEOUT_SEC
                events, latest_seq = room.wait_events(since, sender_id, timeout=timeout)
                self._send_json(200, {
                    "ok": True,
                    "server_id": SERVER_ID,
                    "seq": latest_seq,
                    "events": events,
                    "online_members": room.online_members(),
                })
                return

        self._send_json(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(parsed.query)

        length = int(self.headers.get("Content-Length", "0") or 0)
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"ok": False, "error": "payload_too_large"})
            return
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"ok": False, "error": "invalid_json"})
            return

        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[0] == "room":
            room_id = parts[1].strip().lower()
            action = parts[2]
            token = self._extract_token(qs) or str(data.get("token", "")).strip()
            room, ok = get_or_create_room(room_id, token)
            if not ok:
                self._send_json(401, {"ok": False, "error": "Mot de passe du salon incorrect"})
                return

            if action == "publish":
                sender_id = str(data.get("client_id", "")).strip()
                player_name = str(data.get("player", "")).strip()
                endpoint = str(data.get("endpoint", "")).strip()
                payload = data.get("payload")
                if not endpoint or not isinstance(payload, dict):
                    self._send_json(400, {"ok": False, "error": "missing endpoint or payload"})
                    return
                if endpoint not in ALLOWED_PUBLISH_ENDPOINTS:
                    self._send_json(403, {"ok": False, "error": f"endpoint_not_allowed: {endpoint}"})
                    return
                seq = room.publish(sender_id, player_name, endpoint, payload)
                print(f"[SALON {room_id}] #{seq} {player_name or sender_id} -> {endpoint}")
                self._send_json(200, {"ok": True, "seq": seq})
                return

            if action == "lock-npc":
                npc = str(data.get("npc", "")).strip()
                owner = str(data.get("player") or data.get("client_id") or "?").strip()
                if bool(data.get("release", False)):
                    released = room.release_npc_lock(npc, owner)
                    self._send_json(200, {"ok": True, "released": released})
                    return
                ttl = min(30.0, max(1.0, float(data.get("ttl_sec", 12.0) or 12.0)))
                acquired, holder = room.acquire_npc_lock(npc, owner, ttl_sec=ttl)
                self._send_json(200, {"ok": True, "acquired": acquired, "holder": holder})
                return

        self._send_json(404, {"ok": False, "error": "not_found"})


def main():
    global PERSIST_DIR
    import argparse
    parser = argparse.ArgumentParser(description="SkyrimNet Together Bridge V2 Relay Server")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8770")))
    parser.add_argument("--no-persist", action="store_true", help="Desactive la sauvegarde disque des salons (RAM pure)")
    args = parser.parse_args()
    if args.no_persist:
        PERSIST_DIR = ""
    server = http.server.ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"[SKYRIMNET COOP RELAY V2.1] Serveur Salon JDR actif sur http://{args.host}:{args.port} (id={SERVER_ID})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
