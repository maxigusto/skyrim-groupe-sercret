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
import hmac
import http.server
import json
import os
import threading
import time
import urllib.parse

MAX_BODY_BYTES = 7_500_000  # 7.5 Mo (permet les voix .wav en base64)
MAX_EVENTS_PER_ROOM = 120
LONG_POLL_TIMEOUT_SEC = 25.0
MEMBER_TTL_SEC = 45.0


class RoomState:
    def __init__(self, room_id: str, token: str):
        self.room_id = room_id
        self.token = token
        self.cond = threading.Condition()
        self.seq = 0
        self.events = []          # list of {"seq": int, "ts": float, "sender_id": str, "endpoint": str, "payload": dict}
        self.voices = {}          # player_key -> payload (/sync-voice)
        self.overlays = {}        # rel_path -> payload (/sync-overlay)
        self.world_lore = []      # list of str (deduped)
        self.members = {}         # sender_id -> {"player": str, "last_seen": float}
        self.npc_locks = {}       # npc_lower -> {"owner": str, "until": float}

    def check_token(self, provided: str) -> bool:
        if not self.token:
            return True
        return hmac.compare_digest(self.token, str(provided or ""))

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
            if endpoint == "/sync-voice":
                pkey = str(payload.get("player", "")).strip().lower()
                if pkey:
                    self.voices[pkey] = payload
            elif endpoint == "/sync-overlay":
                rel = str(payload.get("rel_path", "")).strip()
                if rel:
                    self.overlays[rel] = payload
            elif endpoint == "/world-lore":
                c = str(payload.get("content", "")).strip()
                if c and c not in self.world_lore:
                    self.world_lore.append(c)
                    if len(self.world_lore) > 50:
                        self.world_lore = self.world_lore[-50:]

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
            while True:
                pending = [
                    e for e in self.events
                    if e["seq"] > since_seq and e["sender_id"] != sender_id
                ]
                if pending:
                    return pending, self.seq
                rem = deadline - time.time()
                if rem <= 0:
                    return [], self.seq
                self.cond.wait(timeout=min(rem, 5.0))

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


ROOMS_LOCK = threading.Lock()
ROOMS: dict[str, RoomState] = {}


def get_or_create_room(room_id: str, token: str) -> tuple[RoomState, bool]:
    with ROOMS_LOCK:
        room = ROOMS.get(room_id)
        if room is None:
            room = RoomState(room_id, token)
            ROOMS[room_id] = room
            return room, True
        return room, room.check_token(token)


class RelayHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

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
                "version": "2.0.0",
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
                seq = room.publish(sender_id, player_name, endpoint, payload)
                print(f"[SALON {room_id}] #{seq} {player_name or sender_id} -> {endpoint}")
                self._send_json(200, {"ok": True, "seq": seq})
                return

            if action == "lock-npc":
                npc = str(data.get("npc", "")).strip()
                owner = str(data.get("player") or data.get("client_id") or "?").strip()
                ttl = min(10.0, max(1.0, float(data.get("ttl_sec", 4.0) or 4.0)))
                acquired, holder = room.acquire_npc_lock(npc, owner, ttl_sec=ttl)
                self._send_json(200, {"ok": True, "acquired": acquired, "holder": holder})
                return

        self._send_json(404, {"ok": False, "error": "not_found"})


def main():
    import argparse
    parser = argparse.ArgumentParser(description="SkyrimNet Together Bridge V2 Relay Server")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8770")))
    args = parser.parse_args()
    server = http.server.ThreadingHTTPServer((args.host, args.port), RelayHandler)
    print(f"[SKYRIMNET COOP RELAY V2] Serveur Salon JDR actif sur http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
