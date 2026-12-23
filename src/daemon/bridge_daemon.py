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
import array
import base64
import ctypes
import glob
import hashlib
import hmac
import http.server
import json
import math
import os
import queue
import random
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime

try:
    import winsound
except ImportError:
    winsound = None

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(BASE_DIR, "coop_state.json")


def _build_self_daemon_cmd(*extra_args) -> list:
    """Construit la commande pour lancer un sous-processus (overlay d20, sous-titres, popup Shift+G / Shift+H),
    compatible a la fois en mode script Python (.py) et en executable unique (.exe PyInstaller, meme ancien via --daemon)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--daemon", *extra_args]
    py_exe = sys.executable
    pyw = os.path.join(os.path.dirname(py_exe), "pythonw.exe")
    runner = pyw if os.path.isfile(pyw) else py_exe
    return [runner, os.path.abspath(__file__), *extra_args]


def auto_detect_mo2_overwrite_base(current_base_dir: str) -> str:
    """Detecte automatiquement le VRAI dossier 'overwrite' de Mod Organizer 2 (ModOrganizer.ini + AppData + disques)."""
    candidates = [
        os.path.normpath(os.path.join(current_base_dir, "..", "..", "..", "..", "overwrite")),
    ]
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        candidates.append(os.path.join(local_app, "ModOrganizer", "Skyrim Special Edition", "overwrite"))
        mod_org_root = os.path.join(local_app, "ModOrganizer")
        if os.path.isdir(mod_org_root):
            try:
                for sub in os.listdir(mod_org_root):
                    inst_dir = os.path.join(mod_org_root, sub)
                    ini_fp = os.path.join(inst_dir, "ModOrganizer.ini")
                    if os.path.isfile(ini_fp):
                        try:
                            with open(ini_fp, "r", encoding="utf-8", errors="ignore") as inf:
                                for line in inf:
                                    ls = line.strip()
                                    if ls.startswith(("overwrite_directory=", "base_directory=")):
                                        val = ls.split("=", 1)[1].strip()
                                        if val.startswith("@ByteArray(") and val.endswith(")"):
                                            val = val[11:-1].replace("\\\\", "\\")
                                        val = os.path.normpath(val)
                                        if ls.startswith("overwrite_directory="):
                                            candidates.insert(0, val)
                                        else:
                                            candidates.insert(0, os.path.join(val, "overwrite"))
                        except Exception:
                            pass
                    candidates.append(os.path.join(inst_dir, "overwrite"))
                    mods_dir = os.path.join(inst_dir, "mods")
                    if os.path.isdir(mods_dir):
                        for msub in os.listdir(mods_dir):
                            if "skyrimnet" in msub.lower() and "bridge" not in msub.lower():
                                candidates.append(os.path.join(mods_dir, msub))
            except Exception:
                pass
    for drv in ("C:\\", "D:\\", "E:\\", "F:\\"):
        for folder in (
            "Games\\mod skyrim\\overwrite",
            "ModOrganizer2\\overwrite",
            "MO2\\overwrite",
            "Games\\MO2\\overwrite",
            "Games\\ModOrganizer2\\overwrite",
            "Skyrim\\MO2\\overwrite",
            "skyrim\\overwrite",
            "skyrim\\Data",
        ):
            candidates.append(os.path.join(drv, folder))
    # Priorite 1 : contient une vraie base SQLite SkyrimNet-*.db ! (evite un faux C:\ModOrganizer2 cree par /sync-overlay)
    for cand in candidates:
        if glob.glob(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet", "data", "SkyrimNet-*.db")):
            return os.path.normpath(cand)
    # Priorite 2 : contient une vraie config SkyrimNet
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet", "config")):
            return os.path.normpath(cand)
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet")):
            return os.path.normpath(cand)
    return ""


def _has_skyrimnet_db(sn_ov_dir: str) -> bool:
    if not sn_ov_dir or not os.path.isdir(sn_ov_dir):
        return False
    return bool(glob.glob(os.path.join(sn_ov_dir, "data", "SkyrimNet-*.db")))


def _ensure_valid_mo2_paths(cfg: dict) -> bool:
    """Remplit ou corrige automatiquement skyrimnet_overwrite_dir si vide, inexistant, ou pointe sur un faux dossier sans DB."""
    changed = False
    sn_ov = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
    su_ov = str(cfg.get("storage_util_dir", "") or "").strip()
    if not _has_skyrimnet_db(sn_ov):
        ov_base = auto_detect_mo2_overwrite_base(BASE_DIR)
        if ov_base:
            new_sn = os.path.normpath(os.path.join(ov_base, "SKSE", "Plugins", "SkyrimNet"))
            if os.path.normpath(sn_ov or "") != new_sn and (_has_skyrimnet_db(new_sn) or not sn_ov or not os.path.isdir(sn_ov)):
                new_su = os.path.normpath(os.path.join(ov_base, "SKSE", "Plugins", "StorageUtilData"))
                cfg["skyrimnet_overwrite_dir"] = new_sn
                if not su_ov or not os.path.isdir(su_ov) or "C:\\ModOrganizer2" in su_ov:
                    cfg["storage_util_dir"] = new_su
                changed = True
                print(f"[AUTO-MO2] Vrai dossier SkyrimNet detecte automatiquement : {new_sn}")
    return changed


def load_config():
    # utf-8-sig : tolere un BOM UTF-8 (Notepad / PowerShell 5) sans planter au demarrage
    created = False
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            cfg = json.load(f)
    else:
        created = True
        ex_path = os.path.join(BASE_DIR, "config.example.json")
        if os.path.exists(ex_path):
            with open(ex_path, "r", encoding="utf-8-sig") as f:
                cfg = json.load(f)
        else:
            cfg = {
                "role": "client",
                "sync_mode": "option_a",
                "transport_mode": "relay",
                "relay_url": "https://skyrimnet-coop-relay-v2.onrender.com",
                "relay_room": "tamriel-coop",
                "player_name": "Aventurier",
                "listen_host": "127.0.0.1",
                "listen_port": 8765,
                "skyrimnet_url": "http://127.0.0.1:8080",
                "skyrimnet_overwrite_dir": "",
                "storage_util_dir": "",
                "play_remote_audio": True,
                "show_dice_overlay": True,
                "dice_hotkey": "Shift+G",
                "dice_hotkey_dc": "Normal (12)",
                "mj_hotkey": "Shift+H",
                "hear_distance_m": 20.0,
            }
    if _ensure_valid_mo2_paths(cfg) or created:
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
    return cfg


def _setup_file_logging():
    """Le lanceur demarre le demon avec pythonw.exe : stdout/stderr partent dans le vide.
    On duplique donc toute la sortie dans bridge_daemon.log (a cote du config.json)."""
    try:
        log_fp = os.path.join(BASE_DIR, "bridge_daemon.log")
        fh = open(log_fp, "a", encoding="utf-8", buffering=1)
        fh.write(f"\n===== Demarrage {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")

        if sys.__stdout__ and hasattr(sys.__stdout__, "reconfigure"):
            try:
                sys.__stdout__.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
            except Exception:
                pass

        class _Tee:
            def write(self, s):
                try:
                    if sys.__stdout__:
                        sys.__stdout__.write(s)
                        if "\n" in s:
                            sys.__stdout__.flush()
                except Exception:
                    pass
                try:
                    fh.write(s)
                except Exception:
                    pass

            def flush(self):
                for target in (sys.__stdout__, fh):
                    try:
                        if target:
                            target.flush()
                    except Exception:
                        pass

        sys.stdout = _Tee()
        sys.stderr = _Tee()
        return fh
    except Exception:
        return None


def get_hear_distance_m(cfg):
    """Portee d'ecoute en METRES (unite renvoyee par SkyrimNet nearby-characters). 0 ou negatif = filtre desactive."""
    try:
        return float(cfg.get("hear_distance_m", 20.0))
    except (TypeError, ValueError):
        return 20.0


def _auth_token(cfg):
    """Token partage optionnel entre les PC. Vide = pas d'authentification (usage LAN/VPN prive)."""
    return str(cfg.get("auth_token", "") or "").strip()


JDR_SKILLS = ["Persuasion", "Intimidation", "Mensonge", "Charme", "Perception", "Discrétion"]
JDR_LEVEL_XP = [0, 100, 250, 450, 700, 1000, 1350, 1750, 2200, 2700]
JDR_BASE_POINTS = 4
JDR_MIN_SKILL = -1
JDR_MAX_SKILL = 6
JDR_XP_COOLDOWN_SEC = 90


def _default_jdr_sheet(archetype: str = "Aventurier") -> dict:
    return {
        "archetype": archetype or "Aventurier",
        "level": 1,
        "xp": 0,
        "inspiration": 0,
        "skills": {sk: 0 for sk in JDR_SKILLS},
        "stats": {"rolls": 0, "successes": 0, "crits": 0, "fumbles": 0},
        "last_xp_ts": 0.0,
        "updated_at": time.time(),
    }


def _normalize_jdr_sheet(raw: dict) -> dict:
    base = _default_jdr_sheet(str((raw or {}).get("archetype") or "Aventurier").strip()[:48])
    try:
        lvl = max(1, min(len(JDR_LEVEL_XP), int((raw or {}).get("level", 1) or 1)))
    except (TypeError, ValueError):
        lvl = 1
    try:
        xp = max(0, int((raw or {}).get("xp", 0) or 0))
    except (TypeError, ValueError):
        xp = 0
    while lvl < len(JDR_LEVEL_XP) and xp >= JDR_LEVEL_XP[lvl]:
        lvl += 1
    try:
        insp = max(0, min(3, int((raw or {}).get("inspiration", 0) or 0)))
    except (TypeError, ValueError):
        insp = 0
    raw_sk = (raw or {}).get("skills") or {}
    skills = {}
    for sk in JDR_SKILLS:
        try:
            v = int(raw_sk.get(sk, 0) or 0)
        except (TypeError, ValueError):
            v = 0
        skills[sk] = max(JDR_MIN_SKILL, min(JDR_MAX_SKILL, v))
    raw_st = (raw or {}).get("stats") or {}
    stats = {}
    for k in ("rolls", "successes", "crits", "fumbles"):
        try:
            stats[k] = max(0, int(raw_st.get(k, 0) or 0))
        except (TypeError, ValueError):
            stats[k] = 0
    try:
        last_xp_ts = float((raw or {}).get("last_xp_ts", 0.0) or 0.0)
    except (TypeError, ValueError):
        last_xp_ts = 0.0
    try:
        updated_at = float((raw or {}).get("updated_at", time.time()) or time.time())
    except (TypeError, ValueError):
        updated_at = time.time()

    total_budget = JDR_BASE_POINTS + (lvl - 1)
    used = sum(skills.values())
    base.update({
        "level": lvl,
        "xp": xp,
        "next_level_xp": JDR_LEVEL_XP[lvl] if lvl < len(JDR_LEVEL_XP) else None,
        "total_points": total_budget,
        "used_points": used,
        "unspent_points": total_budget - used,
        "inspiration": insp,
        "skills": skills,
        "stats": stats,
        "last_xp_ts": last_xp_ts,
        "updated_at": updated_at,
    })
    return base


def sync_jdr_reputation_to_skyrimnet(cfg: dict, player_name: str, sheet: dict):
    """Ecrit un fichier .prompt discret dans overlay/prompts pour que les PNJ SkyrimNet percoivent la reputation JDR."""
    ov_dir = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
    if not ov_dir:
        return
    prompts_dir = os.path.join(ov_dir, "overlay", "prompts")
    if not os.path.isdir(prompts_dir):
        return
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(player_name or "joueur").strip())[:32] or "joueur"
    fpath = os.path.join(prompts_dir, f"sntb_jdr_reputation_{safe}.prompt")
    lvl = int(sheet.get("level", 1))
    arch = str(sheet.get("archetype") or "Aventurier").strip()
    skills = sheet.get("skills") or {}
    notable = []
    traits_high = {
        "Persuasion": "orateur convaincant",
        "Intimidation": "presence imposante et menacante",
        "Mensonge": "beau parleur ruse",
        "Charme": "prestance seduisante et charismatique",
        "Perception": "regard vif qui remarque chaque detail",
        "Discrétion": "allure furtive et silencieuse",
    }
    traits_low = {
        "Persuasion": "maladroit dans ses arguments",
        "Intimidation": "peu intimidant",
        "Mensonge": "pietre menteur facile a percer",
        "Charme": "manque de tact en societe",
        "Perception": "distrait",
        "Discrétion": "bruyant et peu discret",
    }
    for sk in JDR_SKILLS:
        val = int(skills.get(sk, 0) or 0)
        if val >= 5:
            notable.append(f"{traits_high[sk]} (maitrise legendaire +{val})")
        elif val >= 3:
            notable.append(f"{traits_high[sk]} (+{val})")
        elif val <= -1:
            notable.append(f"{traits_low[sk]} ({val})")
    if not notable and lvl <= 1 and arch.lower() == "aventurier":
        return
    lines = [
        f"[Profil RP JDR de {player_name}]",
        f"Archetype : {arch} (Niveau JDR {lvl}/10).",
    ]
    if notable:
        lines.append("Traits perceptibles par les PNJ : " + "; ".join(notable) + ".")
    try:
        with open(fpath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except Exception:
        pass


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
        self.jdr_sheets = {cfg["player_name"]: _normalize_jdr_sheet({})}
        self.seen_hashes = set()
        self.seen_event_ids = []
        self.seen_event_set = set()
        self._load()

    def _load(self):
        if os.path.exists(STATE_PATH):
            try:
                with open(STATE_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.players.update(data.get("players", {}))
                self.opinions = data.get("opinions", {})
                self.shared_history = data.get("shared_history", [])[-30:]
                raw_ids = [str(x) for x in (data.get("seen_event_ids") or []) if x][-500:]
                self.seen_event_ids = raw_ids
                self.seen_event_set = set(raw_ids)
                raw_sheets = data.get("jdr_sheets") or {}
                for pname, sh in raw_sheets.items():
                    if isinstance(sh, dict):
                        self.jdr_sheets[pname] = _normalize_jdr_sheet(sh)
            except Exception as e:
                print(f"[WARN] Chargement coop_state.json ignore: {e}")

    def save(self):
        with self.lock:
            payload = {
                "players": self.players,
                "opinions": self.opinions,
                "shared_history": self.shared_history[-30:],
                "jdr_sheets": self.jdr_sheets,
                "seen_event_ids": self.seen_event_ids[-500:],
            }
            tmp_path = STATE_PATH + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, STATE_PATH)

    def get_jdr_sheet(self, player_name: str) -> dict:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        with self.lock:
            sh = self.jdr_sheets.get(pn)
            if sh is None:
                sh = _normalize_jdr_sheet({})
                self.jdr_sheets[pn] = sh
            else:
                sh = _normalize_jdr_sheet(sh)
                self.jdr_sheets[pn] = sh
            return json.loads(json.dumps(sh))

    def get_jdr_skill_bonus(self, player_name: str, skill: str) -> int:
        sh = self.get_jdr_sheet(player_name)
        return int((sh.get("skills") or {}).get(skill, 0) or 0)

    def update_jdr_sheet(self, player_name: str, archetype=None, skills=None) -> tuple:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        with self.lock:
            cur = _normalize_jdr_sheet(self.jdr_sheets.get(pn) or {})
            if archetype is not None:
                clean_arch = str(archetype).strip()[:48] or "Aventurier"
                cur["archetype"] = clean_arch
            if isinstance(skills, dict):
                new_sk = dict(cur["skills"])
                for sk in JDR_SKILLS:
                    if sk in skills:
                        try:
                            new_sk[sk] = max(JDR_MIN_SKILL, min(JDR_MAX_SKILL, int(skills[sk])))
                        except (TypeError, ValueError):
                            pass
                budget = JDR_BASE_POINTS + (cur["level"] - 1)
                if sum(new_sk.values()) > budget:
                    return (False, f"Budget depasse ({sum(new_sk.values())}/{budget} pts)", cur)
                if cur["level"] == 1 and any(v > 2 for v in new_sk.values()):
                    return (False, "Au niveau 1, maximum +2 par competence.", cur)
                cur["skills"] = new_sk
            cur["updated_at"] = time.time()
            cur = _normalize_jdr_sheet(cur)
            self.jdr_sheets[pn] = cur
        self.save()
        sync_jdr_reputation_to_skyrimnet(self.cfg, pn, cur)
        return (True, "OK", cur)

    def reset_jdr_sheet(self, player_name: str) -> dict:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        with self.lock:
            cur = _normalize_jdr_sheet(self.jdr_sheets.get(pn) or {})
            cur["skills"] = {sk: 0 for sk in JDR_SKILLS}
            cur["updated_at"] = time.time()
            cur = _normalize_jdr_sheet(cur)
            self.jdr_sheets[pn] = cur
        self.save()
        sync_jdr_reputation_to_skyrimnet(self.cfg, pn, cur)
        return cur

    def consume_inspiration(self, player_name: str) -> bool:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        with self.lock:
            cur = _normalize_jdr_sheet(self.jdr_sheets.get(pn) or {})
            if cur["inspiration"] <= 0:
                return False
            cur["inspiration"] -= 1
            cur["updated_at"] = time.time()
            self.jdr_sheets[pn] = _normalize_jdr_sheet(cur)
        self.save()
        return True

    def grant_inspiration(self, player_name: str, amount: int = 1) -> dict:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        with self.lock:
            cur = _normalize_jdr_sheet(self.jdr_sheets.get(pn) or {})
            cur["inspiration"] = max(0, min(3, cur["inspiration"] + int(amount or 1)))
            cur["updated_at"] = time.time()
            cur = _normalize_jdr_sheet(cur)
            self.jdr_sheets[pn] = cur
        self.save()
        return cur

    def award_jdr_roll_xp(self, player_name: str, dc: int, raw_roll: int, verdict: str, target_npc: str, intent: str) -> dict:
        pn = str(player_name or self.cfg.get("player_name", "Aventurier")).strip() or "Aventurier"
        now = time.time()
        has_context = bool(str(target_npc or "").strip() or str(intent or "").strip())
        with self.lock:
            cur = _normalize_jdr_sheet(self.jdr_sheets.get(pn) or {})
            st = cur["stats"]
            st["rolls"] += 1
            is_succ = "REUSSITE" in verdict
            if is_succ:
                st["successes"] += 1
            if raw_roll == 20:
                st["crits"] += 1
            elif raw_roll == 1:
                st["fumbles"] += 1

            insp_gained = False
            if raw_roll == 20 and cur["inspiration"] < 3:
                cur["inspiration"] += 1
                insp_gained = True

            awarded_xp = 0
            cooldown_left = 0
            if has_context:
                elapsed = now - float(cur.get("last_xp_ts", 0.0) or 0.0)
                if elapsed >= JDR_XP_COOLDOWN_SEC:
                    if is_succ:
                        if dc >= 18:
                            awarded_xp = 60
                        elif dc >= 15:
                            awarded_xp = 40
                        elif dc >= 12:
                            awarded_xp = 25
                        else:
                            awarded_xp = 15
                        if raw_roll == 20:
                            awarded_xp *= 2
                    else:
                        awarded_xp = 10
                    cur["xp"] += awarded_xp
                    cur["last_xp_ts"] = now
                else:
                    cooldown_left = int(max(1, JDR_XP_COOLDOWN_SEC - elapsed))

            old_lvl = cur["level"]
            cur["updated_at"] = now
            cur = _normalize_jdr_sheet(cur)
            new_lvl = cur["level"]
            leveled_up = new_lvl > old_lvl
            self.jdr_sheets[pn] = cur
        self.save()
        if leveled_up or insp_gained:
            sync_jdr_reputation_to_skyrimnet(self.cfg, pn, cur)
        return {
            "awarded_xp": awarded_xp,
            "leveled_up": leveled_up,
            "new_level": new_lvl,
            "inspiration_gained": insp_gained,
            "cooldown_left": cooldown_left,
            "sheet": cur,
        }

    def merge_remote_jdr_sheet(self, player_name: str, sheet: dict) -> dict:
        pn = str(player_name or "").strip()
        if not pn or not isinstance(sheet, dict):
            return {}
        norm = _normalize_jdr_sheet(sheet)
        with self.lock:
            self.jdr_sheets[pn] = norm
        self.save()
        sync_jdr_reputation_to_skyrimnet(self.cfg, pn, norm)
        return norm

    def register_player(self, name, description):
        with self.lock:
            self.players[name] = {
                "description": description or "Aventurier",
                "last_seen": time.time(),
            }
        self.save()

    def add_dialogue(self, speaker, listener, text, source_player, event_id=None):
        eid = str(event_id or "").strip()
        h = f"{speaker}|{listener}|{text[:120]}"
        echo_sig = f"{str(speaker or '').strip().lower()}|{str(text or '').strip()}"
        now_ts = time.time()
        with self.lock:
            echo_map = getattr(self, "_recent_echo_ts", None)
            if echo_map is None:
                echo_map = {}
                self._recent_echo_ts = echo_map
            if len(echo_map) > 300:
                cutoff = now_ts - 30.0
                self._recent_echo_ts = {k: v for k, v in echo_map.items() if v >= cutoff}
                echo_map = self._recent_echo_ts
            if eid:
                if eid in self.seen_event_set:
                    return False
                self.seen_event_set.add(eid)
                self.seen_event_ids.append(eid)
                if len(self.seen_event_ids) > 500:
                    dropped = self.seen_event_ids.pop(0)
                    self.seen_event_set.discard(dropped)
                self.seen_hashes.add(h)
            else:
                if h in self.seen_hashes:
                    return False
                # Anti-echo SQLite : RelayNpcReply injecte la replique distante dans SkyrimNet (listener=joueur local),
                # ce qui re-ecrit la meme phrase dans SQLite ~0.5s plus tard. On bloque ce rebond pendant 12s.
                if echo_sig and (now_ts - echo_map.get(echo_sig, 0.0)) < 12.0:
                    return False
                self.seen_hashes.add(h)
                if len(self.seen_hashes) > 400:
                    self.seen_hashes.clear()
            if echo_sig:
                echo_map[echo_sig] = now_ts
            self.shared_history.append(
                {
                    "ts": datetime.now().strftime("%H:%M:%S"),
                    "speaker": speaker,
                    "listener": listener,
                    "text": text,
                    "source_player": source_player,
                    "event_id": eid or None,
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


def get_peer_urls(cfg):
    urls = []
    raw_list = cfg.get("peer_urls")
    if isinstance(raw_list, list):
        for u in raw_list:
            s = str(u).strip().rstrip("/")
            if s and s not in urls:
                urls.append(s)
    single = str(cfg.get("peer_url", "")).strip().rstrip("/")
    if single and single not in urls:
        urls.append(single)
    return urls


RELAY_CLIENT_ID = f"c_{uuid.uuid4().hex[:10]}"
RELAY_STATUS = {"mode": "p2p", "connected": False, "room": "", "online_members": [], "last_error": ""}


def is_relay_mode(cfg) -> bool:
    return (
        str(cfg.get("transport_mode", "p2p")).strip().lower() == "relay"
        and bool(str(cfg.get("relay_url", "")).strip())
        and bool(str(cfg.get("relay_room", "")).strip())
    )


def _relay_headers(cfg) -> dict:
    h = {"Content-Type": "application/json"}
    tok = str(cfg.get("relay_token") or cfg.get("auth_token") or "").strip()
    if tok:
        h["X-Room-Token"] = tok
    return h


def send_via_relay(cfg, endpoint: str, payload: dict) -> bool:
    base = str(cfg.get("relay_url", "")).strip().rstrip("/")
    room = urllib.parse.quote(str(cfg.get("relay_room", "")).strip().lower())
    url = f"{base}/room/{room}/publish"
    body = json.dumps({
        "client_id": RELAY_CLIENT_ID,
        "player": effective_player_name(cfg),
        "endpoint": endpoint,
        "payload": payload,
    }).encode("utf-8")
    for attempt in range(2):
        req = urllib.request.Request(url, data=body, headers=_relay_headers(cfg), method="POST")
        try:
            with urllib.request.urlopen(req, timeout=12) as r:
                if r.status == 200:
                    return True
        except Exception as e:
            RELAY_STATUS["last_error"] = str(e)
            if attempt == 0:
                time.sleep(0.4)
    return False


def seed_local_overlays_to_relay_async(cfg, existing_rel_paths: set):
    """Si l'Hote rejoint un salon vide ou reveille de veille Render, republie automatiquement
    toutes les bios/quetes dynamiques locales (overlay/prompts/) manquantes sur le serveur."""
    if str(cfg.get("role", "host")).strip().lower() != "host":
        return

    def _seed():
        ov_prompts = os.path.join(str(cfg.get("skyrimnet_overwrite_dir", "")), "overlay", "prompts")
        if not os.path.isdir(ov_prompts):
            return
        seeded = 0
        for root, _, files in os.walk(ov_prompts):
            for fn in files:
                if not fn.lower().endswith((".prompt", ".yaml", ".json", ".txt")):
                    continue
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, ov_prompts).replace("\\", "/")
                if rel in existing_rel_paths:
                    continue
                try:
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        txt = f.read()
                    if len(txt) > 250_000:
                        continue
                    h = hashlib.sha256(txt.encode("utf-8")).hexdigest()
                    if send_via_relay(cfg, "/sync-overlay", {"rel_path": rel, "content": txt, "sha256": h}):
                        seeded += 1
                except Exception:
                    pass
        if seeded:
            print(f"[RELAY V2] Hote : {seeded} fichier(s) bio/quete MJ republie(s) dans le salon.")

    threading.Thread(target=_seed, daemon=True).start()


def _dispatch_relay_event_locally(cfg, endpoint: str, payload: dict):
    port = int(cfg.get("listen_port", 8765))
    body_obj = dict(payload)
    body_obj["_forwarded"] = True
    body_obj["_is_reply"] = True
    headers = {"Content-Type": "application/json"}
    tok = _auth_token(cfg)
    if tok:
        headers["X-Coop-Token"] = tok
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{endpoint}",
        data=json.dumps(body_obj).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
    except Exception as e:
        print(f"[RELAY DISPATCH ERR] {endpoint}: {e}")


def relay_poll_loop(state: CoopState, stop_event: threading.Event):
    cfg = state.cfg
    base = str(cfg.get("relay_url", "")).strip().rstrip("/")
    room = urllib.parse.quote(str(cfg.get("relay_room", "")).strip().lower())
    player_q = urllib.parse.quote(str(cfg.get("player_name", "Aventurier")))
    RELAY_STATUS["mode"] = "relay"
    RELAY_STATUS["room"] = str(cfg.get("relay_room", "")).strip().lower()
    since_seq = 0
    known_server_id = ""
    caught_up = False
    print(f"[RELAY V2] Connexion au salon '{RELAY_STATUS['room']}' sur {base} (reveil auto supporte jusqu'a 45s)...")

    while not stop_event.is_set():
        try:
            player_q = urllib.parse.quote(effective_player_name(cfg))
            headers = _relay_headers(cfg)
            if not caught_up:
                cu_url = f"{base}/room/{room}/catchup?client_id={RELAY_CLIENT_ID}&player={player_q}"
                req = urllib.request.Request(cu_url, headers=headers)
                # 45s : absorbe sans erreur le cold-start gratuit Render.com (~30s apres inactivite)
                with urllib.request.urlopen(req, timeout=45) as r:
                    cu = json.loads(r.read().decode("utf-8", errors="ignore"))
                since_seq = int(cu.get("seq", 0) or 0)
                known_server_id = str(cu.get("server_id", "") or "")
                RELAY_STATUS["connected"] = True
                RELAY_STATUS["server_id"] = known_server_id
                RELAY_STATUS["online_members"] = cu.get("online_members", [])
                RELAY_STATUS["last_error"] = ""
                overlays_list = cu.get("overlays") or []
                print(f"[RELAY V2] Connecte au salon '{RELAY_STATUS['room']}' (seq={since_seq}, srv={known_server_id or 'v2'}, {len(cu.get('voices',[]))} voix, {len(overlays_list)} bios, {len(cu.get('world_lore',[]))} lore)")
                for v in cu.get("voices") or []:
                    _dispatch_relay_event_locally(cfg, "/sync-voice", v)
                existing_ov_rels = set()
                for ov in overlays_list:
                    if isinstance(ov, dict) and ov.get("rel_path"):
                        existing_ov_rels.add(str(ov["rel_path"]).replace("\\", "/"))
                    _dispatch_relay_event_locally(cfg, "/sync-overlay", ov)
                for lore in cu.get("world_lore") or []:
                    _dispatch_relay_event_locally(cfg, "/world-lore", {"content": lore})
                caught_up = True
                if bool(cfg.get("send_network_audio", False)):
                    broadcast_my_voice_async(cfg)
                seed_local_overlays_to_relay_async(cfg, existing_ov_rels)
                try:
                    me_p = str(cfg.get("player_name", "") or "").strip()
                    if me_p:
                        send_to_peer_async(cfg, "/jdr-sheet-sync", {"player": me_p, "sheet": state.get_jdr_sheet(me_p), "_forwarded": True})
                except Exception:
                    pass

            ev_url = f"{base}/room/{room}/events?since={since_seq}&client_id={RELAY_CLIENT_ID}&player={player_q}&timeout=12"
            req2 = urllib.request.Request(ev_url, headers=headers)
            with urllib.request.urlopen(req2, timeout=25) as r2:
                res = json.loads(r2.read().decode("utf-8", errors="ignore"))
            srv_id = str(res.get("server_id", "") or "")
            srv_seq = int(res.get("seq", since_seq) or 0)
            # Auto-guerison : si le serveur relais a redemarre (nouveau server_id ou seq reparti a zero)
            if (srv_id and known_server_id and srv_id != known_server_id) or (srv_seq < since_seq):
                print(f"[RELAY V2] Redemarrage du serveur detecte (srv {known_server_id}->{srv_id}, seq {since_seq}->{srv_seq}) : resynchronisation transparente...")
                caught_up = False
                since_seq = 0
                known_server_id = srv_id
                continue

            if srv_id:
                known_server_id = srv_id
                RELAY_STATUS["server_id"] = srv_id
            RELAY_STATUS["connected"] = True
            RELAY_STATUS["online_members"] = res.get("online_members", [])
            RELAY_STATUS["last_error"] = ""
            for ev in res.get("events") or []:
                ep = ev.get("endpoint")
                pl = ev.get("payload")
                if ep and isinstance(pl, dict):
                    _dispatch_relay_event_locally(cfg, ep, pl)
            since_seq = max(since_seq, srv_seq)
        except Exception as e:
            RELAY_STATUS["connected"] = False
            RELAY_STATUS["last_error"] = str(e)
            print(f"[RELAY V2] Reconnexion auto dans 2s ({e})")
            time.sleep(2.0)


def send_to_peer(cfg, endpoint, payload):
    if is_relay_mode(cfg):
        return send_via_relay(cfg, endpoint, payload)
    peers = get_peer_urls(cfg)
    if not peers:
        return False
    ok_any = False
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    token = _auth_token(cfg)
    if token:
        headers["X-Coop-Token"] = token
    for peer in peers:
        url = peer + endpoint
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                if r.status == 200:
                    ok_any = True
        except Exception:
            pass
    return ok_any


OUTBOX_QUEUE: "queue.Queue[tuple]" = queue.Queue(maxsize=300)
OUTBOX_PATH = os.path.join(BASE_DIR, "outbox_pending.json")
OUTBOX_LOCK = threading.Lock()
OUTBOX_PENDING: list = []


def _save_outbox_pending_locked():
    try:
        tmp = OUTBOX_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(OUTBOX_PENDING[-100:], f, ensure_ascii=False)
        os.replace(tmp, OUTBOX_PATH)
    except Exception:
        pass


def acquire_relay_npc_lock(cfg, npc_name: str, ttl_sec: float = 25.0) -> tuple:
    """Verrouille un PNJ sur le Salon V2 avant une reaction scriptee par le Bridge. En P2P, renvoie (True, player)."""
    npc = str(npc_name or "").strip()
    owner = str(cfg.get("player_name") or RELAY_CLIENT_ID).strip()
    if not npc or not is_relay_mode(cfg):
        return (True, owner)
    base = str(cfg.get("relay_url", "")).strip().rstrip("/")
    room = urllib.parse.quote(str(cfg.get("relay_room", "")).strip().lower())
    url = f"{base}/room/{room}/lock-npc"
    body = json.dumps({"npc": npc, "player": owner, "client_id": RELAY_CLIENT_ID, "ttl_sec": ttl_sec}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=_relay_headers(cfg), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=2.5) as r:
            res = json.loads(r.read().decode("utf-8", errors="ignore"))
            return (bool(res.get("acquired", True)), str(res.get("holder") or owner))
    except Exception:
        return (True, owner)


def release_relay_npc_lock(cfg, npc_name: str):
    npc = str(npc_name or "").strip()
    if not npc or not is_relay_mode(cfg):
        return
    owner = str(cfg.get("player_name") or RELAY_CLIENT_ID).strip()
    base = str(cfg.get("relay_url", "")).strip().rstrip("/")
    room = urllib.parse.quote(str(cfg.get("relay_room", "")).strip().lower())
    url = f"{base}/room/{room}/lock-npc"
    body = json.dumps({"npc": npc, "player": owner, "client_id": RELAY_CLIENT_ID, "release": True}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=_relay_headers(cfg), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=2.0) as r:
            r.read()
    except Exception:
        pass


def send_to_peer_async(cfg, endpoint, payload):
    pl = dict(payload or {})
    if not pl.get("event_id"):
        pl["event_id"] = uuid.uuid4().hex
    eid = pl["event_id"]
    # Persiste les petits messages critiques (hors gros WAV base64) pour survivre a un crash/redemarrage
    if endpoint not in ("/sync-voice",) and not pl.get("audio_b64"):
        with OUTBOX_LOCK:
            OUTBOX_PENDING.append({"id": eid, "endpoint": endpoint, "payload": pl})
            _save_outbox_pending_locked()
    try:
        OUTBOX_QUEUE.put_nowait((cfg, endpoint, pl, eid))
    except queue.Full:
        threading.Thread(target=send_to_peer, args=(cfg, endpoint, pl), daemon=True).start()


def outbox_worker_loop(state: CoopState, stop_event: threading.Event):
    """File reseau unique avec retry backoff (remplace la creation de dizaines de threads jetables)."""
    if os.path.exists(OUTBOX_PATH):
        try:
            with open(OUTBOX_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, list):
                for item in saved[-50:]:
                    if isinstance(item, dict) and item.get("endpoint") and isinstance(item.get("payload"), dict):
                        try:
                            OUTBOX_QUEUE.put_nowait((state.cfg, item["endpoint"], item["payload"], item.get("id", "")))
                        except queue.Full:
                            break
        except Exception:
            pass

    while not stop_event.is_set():
        try:
            cfg, endpoint, pl, eid = OUTBOX_QUEUE.get(timeout=0.5)
        except queue.Empty:
            continue
        ok = False
        for delay in (0.0, 1.5, 4.0):
            if stop_event.is_set():
                break
            if delay > 0:
                time.sleep(delay)
            ok = send_to_peer(cfg, endpoint, pl)
            if ok:
                break
        if ok and eid:
            with OUTBOX_LOCK:
                OUTBOX_PENDING[:] = [it for it in OUTBOX_PENDING if it.get("id") != eid]
                _save_outbox_pending_locked()
        OUTBOX_QUEUE.task_done()


def read_live_papyrus_state(cfg):
    su_dir = str(cfg.get("storage_util_dir", "") or "").strip()
    if not su_dir:
        return {}  # pas de dossier configure : ne jamais lire par accident le JSON du dossier courant
    fp = os.path.join(su_dir, "SkyrimNetTogetherState.json")
    if os.path.exists(fp):
        try:
            with open(fp, "r", encoding="utf-8-sig", errors="ignore") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def read_live_strings(cfg):
    """Renvoie le sous-dict 'string' de SkyrimNetTogetherState.json (JsonUtil imbrique tout sous 'string'/'int').
    Accepte aussi un JSON plat au cas ou (retro-compatibilite)."""
    st = read_live_papyrus_state(cfg)
    if isinstance(st.get("string"), dict) and st["string"]:
        return st["string"]
    return {k: v for k, v in st.items() if isinstance(v, str)}


def effective_player_name(cfg) -> str:
    """Renvoie le vrai nom du personnage en jeu si config.json contient encore la valeur generique."""
    raw = str(cfg.get("player_name", "") or "").strip()
    if not raw or raw.lower() in ("aventurier", "nomdetonperso", "player"):
        live = str(read_live_strings(cfg).get("local_player", "") or "").strip()
        if live and live.lower() != "player":
            return live
    return raw or "Aventurier"


def find_latest_db(cfg):
    sn_ov = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
    if not _has_skyrimnet_db(sn_ov):
        if _ensure_valid_mo2_paths(cfg):
            try:
                with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
        sn_ov = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
    if not sn_ov:
        return None
    db_dir = os.path.join(sn_ov, "data")
    dbs = sorted(glob.glob(os.path.join(db_dir, "SkyrimNet-*.db")), key=os.path.getmtime, reverse=True)
    return dbs[0] if dbs else None


def find_latest_tts_wav(cfg, since_ts):
    ov = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
    if not ov:
        return None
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


AUDIO_QUEUE: "queue.Queue[bytes]" = queue.Queue(maxsize=25)
_AUDIO_WORKER_LOCK = threading.Lock()
_AUDIO_WORKER_STARTED = False


def _audio_worker_loop():
    slot = 0
    while True:
        wav_bytes = AUDIO_QUEUE.get()
        try:
            slot = (slot + 1) % 4
            tmp = os.path.join(BASE_DIR, f"_remote_tts_{slot}.wav")
            with open(tmp, "wb") as f:
                f.write(wav_bytes)
            winsound.PlaySound(tmp, winsound.SND_FILENAME)
        except Exception as e:
            print(f"[AUDIO] Erreur lecture TTS distant: {e}")
        finally:
            AUDIO_QUEUE.task_done()


def play_wav_bytes_async(wav_bytes):
    """File d'attente audio FIFO : les repliques de l'ami puis du PNJ s'enchainent fluidement
    sans jamais se couper la parole ni provoquer de conflit de fichier verrouille sous Windows."""
    global _AUDIO_WORKER_STARTED
    if not winsound or not wav_bytes:
        return
    with _AUDIO_WORKER_LOCK:
        if not _AUDIO_WORKER_STARTED:
            threading.Thread(target=_audio_worker_loop, daemon=True).start()
            _AUDIO_WORKER_STARTED = True
    try:
        AUDIO_QUEUE.put_nowait(wav_bytes)
    except queue.Full:
        pass


# Seuls les vrais dialogues IA / joueurs doivent etre relayes aux amis (exclut les cris de combat
# 'dialogue_background', les instructions internes en anglais 'gamemaster_dialogue' et les phrases vanilla 'dialogue_npc').
RELAYABLE_DIALOGUE_EVENT_TYPES = {
    "dialogue",
    "dialogue_player_text",
    "dialogue_player_stt",
    "dialogue_player_voice",
}


def is_relayable_dialogue_event(etype: str, d: dict) -> bool:
    if not isinstance(d, dict) or "dialogue" not in d:
        return False
    spk = str(d.get("speaker") or "").strip().lower()
    lst = str(d.get("listener") or "").strip().lower()
    if spk.startswith(("sntb_voice_", "voix_")) or lst.startswith(("sntb_voice_", "voix_")):
        return False
    et = str(etype or "").strip().lower()
    if et in RELAYABLE_DIALOGUE_EVENT_TYPES or et.startswith("dialogue_player_"):
        return True
    # 'dialogue_player' sans suffixe : uniquement si speaker ou listener est renseigne (exclut les clics menu vanilla Helgen)
    if et == "dialogue_player" and (d.get("speaker") or d.get("listener")):
        return True
    return False


def strip_rp_actions_for_tts(text: str) -> str:
    """Retire les didascalies *entre asterisques* uniquement pour la synthese vocale PocketTTS
    (le texte complet avec *actions* reste conserve dans le HUD et la memoire partagee)."""
    s = str(text or "")
    s = re.sub(r"\*[^*\n]{1,300}\*", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def format_item_transfer_notification(etype: str, raw_data: str) -> str:
    """Transforme les evenements SeverActions (item_given, item_give_failed, item_taken, item_brought)
    en notification HUD claire en francais, car SeverActions transfere les objets en mode abSilent=true."""
    et = str(etype or "").strip().lower()
    if et not in ("item_given", "item_give_failed", "item_taken", "item_brought"):
        return ""
    txt = str(raw_data or "").strip().strip('"').strip("'")
    try:
        obj = json.loads(raw_data)
        if isinstance(obj, dict):
            txt = str(obj.get("content") or obj.get("raw") or txt).strip()
        elif isinstance(obj, str):
            txt = obj.strip()
    except Exception:
        pass
    if not txt:
        return ""

    if et == "item_given":
        m = re.match(r"^(.+?)\s+gave\s+(.+?)\s+to\s+(.+)$", txt, flags=re.IGNORECASE)
        if m:
            return f"[Échange] {m.group(1)} a donné {m.group(2)} à {m.group(3)}"
        return f"[Échange] {txt}"
    if et == "item_give_failed":
        m = re.match(r"^(.+?)\s+couldn't give everything asked for:\s*only\s+(.+?),\s*not\s+(.+)$", txt, flags=re.IGNORECASE)
        if m:
            return f"[Échange] {m.group(1)} n'avait que {m.group(2)} sur {m.group(3)}"
        return f"[Échange] {txt}"
    if et == "item_brought":
        m = re.match(r"^(.+?)\s+brought\s+(.+?)\s+to\s+(.+)$", txt, flags=re.IGNORECASE)
        if m:
            return f"[Échange] {m.group(1)} a apporté {m.group(2)} à {m.group(3)}"
        return f"[Échange] {txt}"
    return f"[Échange] {txt}"


DB_STATUS = {"connected": False, "db_name": "", "events": 0, "error": ""}


def purge_legacy_voice_virtual_entities(cfg: dict):
    """Desactive et supprime les anciens VirtualNPC 'sntb_voice_*' / 'Voix_*' qui polluaient le menu F1 de SkyrimNet."""
    sn_url = str(cfg.get("skyrimnet_url", "http://127.0.0.1:8080") or "http://127.0.0.1:8080").rstrip("/")
    try:
        with urllib.request.urlopen(f"{sn_url}/virtual-entities?api=list", timeout=2.5) as r:
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
        entities = data.get("entities") if isinstance(data, dict) else []
        for ent in entities or []:
            if not isinstance(ent, dict) or ent.get("fixed"):
                continue
            ename = str(ent.get("entityName") or "").strip()
            dname = str(ent.get("displayName") or "").strip()
            if ename.lower().startswith(("sntb_voice_", "voix_")) or dname.lower().startswith(("sntb_voice_", "voix_")):
                try:
                    req_dis = urllib.request.Request(
                        f"{sn_url}/virtual-entities?api=set-enabled",
                        data=json.dumps({"entityName": ename, "enabled": False}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(req_dis, timeout=2.0).read()
                except Exception:
                    pass
                try:
                    qname = urllib.parse.quote(ename, safe="")
                    req_del = urllib.request.Request(
                        f"{sn_url}/virtual-entities?api=delete&name={qname}",
                        method="DELETE",
                    )
                    urllib.request.urlopen(req_del, timeout=2.0).read()
                    print(f"[CLEAN F1] VirtualNPC supprime du menu F1 : {ename} ({dname})")
                except Exception:
                    pass
    except Exception:
        pass


def db_watcher_loop(state: CoopState, stop_event: threading.Event):
    cfg = state.cfg
    local_player = cfg["player_name"]
    last_id = None
    last_mem_id = None
    last_diary_id = None
    last_db = None
    last_audio_ts = time.time()

    print(f"[WATCHER] Surveillance SQLite SkyrimNet active (dialogues + memories + diaries)...")
    warned_no_db = False
    while not stop_event.is_set():
        try:
            db = find_latest_db(cfg)
            if not db:
                DB_STATUS.update({"connected": False, "db_name": "", "error": "Aucune base SkyrimNet-*.db"})
                if not warned_no_db:
                    warned_no_db = True
                    print(f"[WATCHER ATTENTION] Aucune base SkyrimNet-*.db trouvee dans '{cfg.get('skyrimnet_overwrite_dir', '')}' ! Verifie le dossier overwrite MO2 dans Configuration.")
            if db:
                warned_no_db = False
                if db != last_db:
                    last_db = db
                    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                    cur = con.cursor()
                    last_id = cur.execute("SELECT MAX(id) FROM events").fetchone()[0] or 0
                    try:
                        last_mem_id = cur.execute("SELECT MAX(id) FROM memories").fetchone()[0] or 0
                    except Exception:
                        last_mem_id = 0
                    try:
                        last_diary_id = cur.execute("SELECT MAX(id) FROM diary_entries").fetchone()[0] or 0
                    except Exception:
                        last_diary_id = 0
                    con.close()
                    DB_STATUS.update({"connected": True, "db_name": os.path.basename(db), "events": int(last_id), "error": ""})
                    print(f"[WATCHER] Base SQLite connectee: {os.path.basename(db)} (events={last_id}, mem={last_mem_id}, diary={last_diary_id})")
                    threading.Thread(target=purge_legacy_voice_virtual_entities, args=(cfg,), daemon=True).start()
                else:
                    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                    cur = con.cursor()
                    rows = cur.execute(
                        "SELECT id, event_type, event_data FROM events WHERE id > ? ORDER BY id ASC",
                        (last_id,),
                    ).fetchall()
                    try:
                        mem_rows = cur.execute(
                            "SELECT m.id, COALESCE(u.actor_name, ''), m.content, COALESCE(m.always_inject, 0) "
                            "FROM memories m LEFT JOIN uuid_mappings u ON m.actor_uuid = u.uuid "
                            "WHERE m.id > ? ORDER BY m.id ASC",
                            (last_mem_id,),
                        ).fetchall()
                    except Exception:
                        mem_rows = []
                    try:
                        diary_rows = cur.execute(
                            "SELECT d.id, COALESCE(u.actor_name, ''), d.content "
                            "FROM diary_entries d LEFT JOIN uuid_mappings u ON d.actor_uuid = u.uuid "
                            "WHERE d.id > ? ORDER BY d.id ASC",
                            (last_diary_id,),
                        ).fetchall()
                    except Exception:
                        diary_rows = []
                    con.close()

                    for eid, etype, edata in rows:
                        last_id = eid
                        notif = format_item_transfer_notification(etype, edata)
                        if notif:
                            print(f"[HUD ECHANGE] {notif}")
                            call_sntb_async(cfg, "ShowHudNotification", [notif])
                            continue
                        try:
                            d = json.loads(edata)
                        except Exception:
                            continue
                        if is_relayable_dialogue_event(etype, d):
                            live_local = effective_player_name(cfg)
                            raw_spk = str(d.get("speaker") or "").strip()
                            raw_lst = str(d.get("listener") or "").strip()
                            text = str(d.get("dialogue", "")).strip()
                            if not text:
                                continue
                            speaker = live_local if raw_spk in ("", "Player") else raw_spk
                            if raw_lst in ("", "Player") or (speaker == live_local and raw_lst == live_local):
                                if speaker == live_local:
                                    # Push-to-Talk ouvert SkyrimNet 1.4.2 : listener est vide -> cible le PNJ proche (ex: Embry)
                                    # sinon 'Proximité' (ne JAMAIS mettre Maxou->Maxou sinon le filtre cherche un PNJ nomme Maxou !)
                                    listener = _detect_nearest_npc_15m(cfg) or "Proximité"
                                else:
                                    listener = live_local
                            else:
                                listener = raw_lst
                            added = state.add_dialogue(speaker, listener, text, live_local)
                            if added:
                                npc_name = resolve_heard_npc_name(speaker, listener, live_local, cfg)
                                print(f"[LOCAL -> SALON] {speaker} -> {listener}: {text}")
                                call_sntb_async(cfg, "UpdateSharedHistory", [state.format_history_block()])
                                # Priorite 100% texte par defaut : pas d'envoi .wav lourd sur le reseau sauf si send_network_audio=true
                                if bool(cfg.get("send_network_audio", False)):
                                    wav_b64 = None
                                    if speaker != live_local:
                                        wav_path = find_latest_tts_wav(cfg, last_audio_ts)
                                        if wav_path:
                                            last_audio_ts = os.path.getmtime(wav_path)
                                            with open(wav_path, "rb") as wf:
                                                wav_b64 = base64.b64encode(wf.read()).decode("ascii")

                                    def _emit_with_tts(_spk=speaker, _lst=listener, _txt=text, _me=live_local, _npc=npc_name, _wb64=wav_b64):
                                        if not _wb64:
                                            _wb64 = synthesize_outgoing_wav_b64(cfg, _spk, (_spk == _me), _txt)
                                        send_to_peer_async(
                                            cfg,
                                            "/sync-dialogue",
                                            {
                                                "speaker": _spk,
                                                "listener": _lst,
                                                "text": _txt,
                                                "source_player": _me,
                                                "player_description": cfg.get("player_description", ""),
                                                "audio_b64": _wb64,
                                                "heard_npc": _npc,
                                            },
                                        )

                                    threading.Thread(target=_emit_with_tts, daemon=True).start()
                                else:
                                    send_to_peer_async(
                                        cfg,
                                        "/sync-dialogue",
                                        {
                                            "speaker": speaker,
                                            "listener": listener,
                                            "text": text,
                                            "source_player": live_local,
                                            "player_description": cfg.get("player_description", ""),
                                            "heard_npc": npc_name,
                                        },
                                    )

                    for mid, actor_name, content, always_inj in mem_rows:
                        last_mem_id = mid
                        content = str(content or "").strip()
                        if not content:
                            continue
                        h = hashlib.sha256(f"{actor_name}|{content}".encode("utf-8")).hexdigest()
                        if h in SEEN_MEM_HASHES:
                            continue
                        SEEN_MEM_HASHES.add(h)
                        print(f"[MEM -> PEER] ({actor_name or 'MONDE'}) {content[:80]}")
                        send_to_peer_async(cfg, "/sync-memory", {
                            "actor_name": actor_name,
                            "content": content,
                            "is_world": bool(always_inj) or (actor_name == ""),
                            "hash": h,
                        })

                    for did, actor_name, content in diary_rows:
                        last_diary_id = did
                        content = str(content or "").strip()
                        if not content:
                            continue
                        h = hashlib.sha256(f"diary|{actor_name}|{content}".encode("utf-8")).hexdigest()
                        if h in SEEN_MEM_HASHES:
                            continue
                        SEEN_MEM_HASHES.add(h)
                        print(f"[DIARY -> PEER] ({actor_name}) {content[:80]}")
                        send_to_peer_async(cfg, "/sync-memory", {
                            "actor_name": actor_name,
                            "content": f"Journal de {actor_name}: {content}",
                            "is_world": False,
                            "hash": h,
                        })
        except Exception as e:
            print(f"[WATCHER ERR] {e}")
        time.sleep(float(cfg.get("poll_interval_sec", 0.6)))


SEEN_MEM_HASHES = set()
OVERLAY_HASHES = {}
# Idempotence /mj-ai : evite 2 appels LLM factures sur un double-clic ou un retry reseau (TTL 10 min)
MJ_REQUEST_CACHE = {}
MJ_REQUEST_TTL = 600.0


def _mj_cache_get(request_id):
    if not request_id:
        return None
    rec = MJ_REQUEST_CACHE.get(request_id)
    if not rec:
        return None
    ts, result = rec
    if time.time() - ts > MJ_REQUEST_TTL:
        MJ_REQUEST_CACHE.pop(request_id, None)
        return None
    return result


def _mj_cache_put(request_id, result):
    if not request_id:
        return
    MJ_REQUEST_CACHE[request_id] = (time.time(), result)
    # Purge des entrees expirees (cache volontairement petit)
    now = time.time()
    for k in [k for k, (ts, _) in MJ_REQUEST_CACHE.items() if now - ts > MJ_REQUEST_TTL]:
        MJ_REQUEST_CACHE.pop(k, None)


def overlay_watcher_loop(state: CoopState, stop_event: threading.Event):
    cfg = state.cfg
    initialized = False
    while not stop_event.is_set():
        try:
            sn_ov = str(cfg.get("skyrimnet_overwrite_dir", "") or "").strip()
            ov_prompts = os.path.join(sn_ov, "overlay", "prompts") if sn_ov else ""
            if ov_prompts and os.path.isdir(ov_prompts):
                for root, _, files in os.walk(ov_prompts):
                    for fn in files:
                        if not fn.lower().endswith((".prompt", ".yaml", ".json", ".txt")):
                            continue
                        fp = os.path.join(root, fn)
                        rel = os.path.relpath(fp, ov_prompts).replace("\\", "/")
                        try:
                            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                                text = f.read()
                        except Exception:
                            continue
                        h = hashlib.sha256(text.encode("utf-8")).hexdigest()
                        if not initialized:
                            OVERLAY_HASHES[rel] = h
                        elif OVERLAY_HASHES.get(rel) != h:
                            OVERLAY_HASHES[rel] = h
                            print(f"[BIO/OVERLAY -> PEER] {rel}")
                            send_to_peer_async(cfg, "/sync-overlay", {
                                "rel_path": rel,
                                "content": text,
                                "sha256": h,
                            })
            initialized = True
        except Exception as e:
            print(f"[OVERLAY ERR] {e}")
        time.sleep(3.0)


def read_openrouter_key_local(cfg):
    # Lit la cle OpenRouter uniquement en memoire locale (jamais loggee ni transmise aux pairs)
    k = str(cfg.get("mj_api_key", "")).strip()
    if k:
        return k
    prov = os.path.join(cfg.get("skyrimnet_overwrite_dir", ""), "config", "Providers.yaml")
    if os.path.exists(prov):
        try:
            with open(prov, "r", encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            m = re.search(r"sk-or-v1-[A-Za-z0-9_-]{20,}", txt)
            if m:
                return m.group(0)
        except Exception:
            pass
    return ""


def fetch_skyrimnet_nearby_characters(sn_url: str, timeout: float = 2.5):
    # Compatible SkyrimNet 1.4.2 (/config?api=nearby-characters) + fallback 1.3.1 (/test?api=nearby-characters)
    sn_url = sn_url.rstrip("/")
    for path in ("/config?api=nearby-characters", "/test?api=nearby-characters"):
        try:
            req = urllib.request.Request(f"{sn_url}{path}")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                parsed = json.loads(r.read().decode("utf-8", errors="ignore"))
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict):
                return parsed.get("characters", [])
        except Exception:
            continue
    return []


def _norm_name(s):
    return str(s or "").strip().lower()


def is_known_human_name(cfg, name):
    """True si 'name' correspond a un joueur humain connu (local ou avatar distant STR).
    Source : live_players ecrit par SNTB_Controller + player_name de la config."""
    n = _norm_name(name)
    if not n:
        return False
    if n == _norm_name(cfg.get("player_name")):
        return True
    live = read_live_strings(cfg).get("live_players", "") or ""
    for line in str(live).splitlines():
        # format Papyrus : "- Nom (Race, joueur local)" / "- Nom (Race, compagnon humain a 12m)"
        m = line.strip().lstrip("-").strip()
        if " (" in m:
            m = m.split(" (", 1)[0]
        if m and _norm_name(m) == n:
            return True
    return False


def resolve_heard_npc_name(speaker, listener, src_p, cfg=None):
    """Quel acteur est le PNJ de l'echange (celui dont la proximite determine l'audibilite) ?
    1) Si le speaker est le joueur distant (source_player) -> le PNJ est le listener.
    2) Si le speaker EST un avatar de joueur humain (source_player ou nom liste dans live_players)
       -> le PNJ est aussi le listener.
    3) Sinon le speaker est le PNJ qui repond.
    On renvoie le nom tel quel (la normalisation est faite par _norm_name)."""
    spn, lin = str(speaker or "").strip(), str(listener or "").strip()
    s = _norm_name(spn)
    if not s:
        return lin
    if src_p and s == _norm_name(src_p):
        return lin
    if cfg is not None and is_known_human_name(cfg, spn):
        return lin
    return spn


def _api_distance_to_meters(cfg, raw_distance):
    """L'API nearby-characters renvoie des UNITES DE JEU (~70 unites = 1 m), alors que les prompts
    affiches par SkyrimNet sont deja convertis en metres (ex: 22.92 meters away).
    On divise donc par 'skyrimnet_distance_divisor' (defaut 70) pour comparer a hear_distance_m."""
    try:
        div = float(cfg.get("skyrimnet_distance_divisor", 70.0) or 70.0)
    except (TypeError, ValueError):
        div = 70.0
    if div <= 0:
        div = 1.0
    try:
        return float(raw_distance) / div
    except (TypeError, ValueError):
        return 0.0


def is_actor_near(cfg, actor_name, max_dist_m):
    """True si le PNJ de ce nom est a moins de max_dist_m metres du joueur local (PC RECEPTEUR).
    - Si le PNJ est present dans nearby-characters : verifie sa vraie distance en metres (meme si remote_count
      a 2s de retard juste apres avoir franchi une porte -> zero faux 'hors de portee').
    - Si nearby-characters renvoie les PNJ de notre cellule mais PAS ce PNJ : il est trop loin / dans une autre
      ville (supporte 3+ joueurs repartis dans plusieurs villes) -> False.
    - Si l'API SkyrimNet est hors-ligne / liste vide : bloque si remote_count == 0, sinon fail-open True."""
    if max_dist_m is None or max_dist_m <= 0:
        return True
    target = _norm_name(actor_name)
    if not target or target in ("proximite", "groupe", "tous") or is_known_human_name(cfg, actor_name):
        # Parole ouverte a proximite sans PNJ cible precis : audible si un compagnon humain est dans la zone (ou inconnu)
        try:
            pstate = read_live_papyrus_state(cfg)
            if isinstance(pstate, dict) and isinstance(pstate.get("int"), dict) and "remote_count" in pstate["int"]:
                if int(pstate["int"]["remote_count"] or 0) == 0:
                    print("[PROXIMITE] Parole ouverte mais aucun compagnon humain proche (remote_count=0) -> hors de portee")
                    return False
        except Exception:
            pass
        return True

    # 0) Priorite directe Skyrim Together : si au moins 1 compagnon humain est present dans notre zone (remote_count > 0),
    # on affiche toujours les sous-titres sans attendre un appel /nearby-characters susceptible d'expirer en jeu.
    try:
        pstate = read_live_papyrus_state(cfg)
        if isinstance(pstate, dict) and isinstance(pstate.get("int"), dict):
            if int(pstate["int"].get("remote_count", 0) or 0) > 0:
                return True
    except Exception:
        pass

    # 1) Distance reelle du PNJ autour du joueur local via l'API SkyrimNet (compat 1.4.2 + fallback 1.3.1)
    chars = fetch_skyrimnet_nearby_characters(cfg.get("skyrimnet_url", ""), timeout=1.5)
    if chars:
        for c in chars:
            if _norm_name(c.get("name")) == target:
                dist_m = _api_distance_to_meters(cfg, c.get("distance", 0))
                print(f"[PROXIMITE] '{actor_name}' : {c.get('distance')} unites = {dist_m:.1f} m (portee {max_dist_m:.0f} m)")
                return dist_m <= max_dist_m
        print(f"[PROXIMITE] '{actor_name}' absent des {len(chars)} PNJ proches de notre zone -> hors de portee")
        return False

    # 2) Liste vide (API en chargement / cellule vide / hors-jeu) : si Papyrus confirme 0 compagnon proche -> silencieux
    try:
        pstate = read_live_papyrus_state(cfg)
        if isinstance(pstate, dict) and isinstance(pstate.get("int"), dict) and "remote_count" in pstate["int"]:
            if int(pstate["int"]["remote_count"] or 0) == 0:
                return False
    except Exception:
        pass
    return True


def compute_audibility(cfg, speaker, listener, src_p):
    """Renvoie (audible, npc_name, distance_m). N'appelle le Papyrus que si passe le filtre Python."""
    max_m = get_hear_distance_m(cfg)
    npc_name = resolve_heard_npc_name(speaker, listener, src_p, cfg)
    if max_m <= 0:
        return True, npc_name, None
    audible = is_actor_near(cfg, npc_name, max_m)
    return audible, npc_name, max_m


def gather_live_mj_context(state: CoopState):
    cfg = state.cfg
    ctx = {
        "players_live": read_live_strings(cfg).get("live_players", ""),
        "nearby_npcs": [],
        "recent_dialogues": [],
        "recent_memories": [],
        "existing_bio_files": [],
    }
    try:
        chars = fetch_skyrimnet_nearby_characters(cfg["skyrimnet_url"], timeout=2.0)
        ctx["nearby_npcs"] = [
            {"name": c.get("name"), "distance": round(float(c.get("distance", 0)), 1)}
            for c in chars if not c.get("isVirtual") and not c.get("isPlayer")
        ]
    except Exception:
        pass

    db = find_latest_db(cfg)
    if db:
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            cur = con.cursor()
            ev_rows = cur.execute("SELECT event_type, event_data FROM events ORDER BY id DESC LIMIT 40").fetchall()
            for et, ed in reversed(ev_rows):
                try:
                    d = json.loads(ed)
                    if is_relayable_dialogue_event(et, d):
                        ctx["recent_dialogues"].append(f"{d.get('speaker','?')} -> {d.get('listener','?')}: {d.get('dialogue','')}")
                except Exception:
                    pass
            ctx["recent_dialogues"] = ctx["recent_dialogues"][-18:]
            try:
                m_rows = cur.execute(
                    "SELECT COALESCE(u.actor_name, 'MONDE'), m.content FROM memories m "
                    "LEFT JOIN uuid_mappings u ON m.actor_uuid = u.uuid ORDER BY m.id DESC LIMIT 10"
                ).fetchall()
                ctx["recent_memories"] = [f"[{a}] {c}" for a, c in reversed(m_rows)]
            except Exception:
                pass
            con.close()
        except Exception:
            pass

    bio_dir = os.path.join(cfg.get("skyrimnet_overwrite_dir", ""), "overlay", "prompts", "characters")
    if os.path.isdir(bio_dir):
        ctx["existing_bio_files"] = sorted([fn for fn in os.listdir(bio_dir) if fn.endswith(".prompt")])[:30]
    return ctx


MJ_SYSTEM_PROMPT = """Tu es le Maitre du Jeu (MJ) IA d'une campagne JDR cooperative dans Skyrim (Skyrim Together Reborn + SkyrimNet).
On te fournit l'etat en direct de la partie (joueurs humains, PNJ proches, derniers dialogues, souvenirs) et un ordre du joueur ou du MJ.
Tu dois repondre UNIQUEMENT en JSON valide (sans markdown autour) suivant exactement ce schema :
{
  "public_summary": "Resume immersif en francais SANS SPOILER de ce que tu viens de mettre en place en coulisses (2-4 phrases).",
  "gm_notes": "Details complets pour le MJ (secrets, qui trahit qui, etapes de quete, fiches modifiees).",
  "narrator_line": "Narration d'ambiance (1 a 3 phrases immersives en francais) lue par la voix Narratrice en jeu (ou chaine vide \"\").",
  "world_lore": ["Fait majeur ou debut de quete a graver dans la connaissance du monde sur tous les PC"],
  "npc_thoughts": [{"npc": "NomExactDuPNJProche", "thought": "Intention ou pensee secrete immediate pour pousser le PNJ a agir ou aborder le groupe"}],
  "npc_bios": [{"npc_name": "NomPNJ", "filename": "nom_pnj_mj.prompt", "content": "Bloc de consignes/secrets RP en francais pour ce PNJ"}],
  "quest_scenario": {"filename": "0150_mj_quete_active.prompt", "content": "Consignes globales de quete/evenement actif pour les PNJ concernes (ou vide si pas de quete)"}
}
Regles :
- Utilise en priorite les PNJ proches reels listes dans le contexte.
- Ne mets dans npc_bios / quest_scenario que ce qui est pertinent pour l'ordre demande (laisse [] ou \"\" si inutile).
- Ecris tout en francais naturel et immersif, adapte a l'univers de Skyrim."""

DICE_DC_CHOICES = ["Facile (8)", "Normal (12)", "Difficile (15)", "Héroïque (18)", "Auto (MJ IA)"]

DC_EVAL_SYSTEM_PROMPT = (
    "Tu es l'arbitre JDR (Maitre du Jeu) d'une partie coop dans Skyrim. "
    "Evalue le Degre de Difficulte (DD / DC sur un d20) de l'action tentee par le joueur.\n"
    "Echelle JDR stricte :\n"
    "- 6 a 8 (Facile) : faveur anodine, biere ou repas gratuit chez un tavernier sympa, info banale, compliment.\n"
    "- 10 a 12 (Normal) : negociation standard, mensonge credible, petite remise marchande.\n"
    "- 14 a 16 (Difficile) : grosse remise, aveu compromettant, intimider un guerrier ou un garde, acces prive.\n"
    "- 17 a 19 (Heroique) : soudoyer un garde sur un crime, exiger un objet precieux/couteux gratuitement, trahir un serment.\n"
    "- 20 (Quasi impossible) : demande absurde ou totalement contraire a la nature du PNJ.\n"
    "Reponds UNIQUEMENT en JSON valide : {\"dc\": <entier 5..20>, \"reason\": \"<justification RP tres courte 2 a 5 mots>\"}"
)


def parse_dice_dc_choice(choice: str) -> tuple:
    """Retourne (dc_mode, dc_val) depuis un libelle ('Normal (12)' -> ('manual', 12), 'Auto (MJ IA)' -> ('auto', 12))."""
    s = str(choice or "").strip()
    if "auto" in s.lower():
        return ("auto", 12)
    m = re.search(r"(\d+)", s)
    if m:
        return ("manual", max(2, min(25, int(m.group(1)))))
    return ("manual", 12)


def evaluate_jdr_roll_dc_ai(state: CoopState, player: str, target_npc: str, skill: str, intent: str) -> tuple:
    """Demande au LLM OpenRouter un DD (5..20) adapte a l'intention RP et au PNJ. Repli instantane sur 12 si indisponible."""
    clean_intent = str(intent or "").strip()
    if not clean_intent:
        return (12, "")
    cfg = state.cfg
    api_key = read_openrouter_key_local(cfg)
    if not api_key:
        return (12, "")
    with state.lock:
        recent = [
            f"{d.get('speaker')} -> {d.get('listener')}: {d.get('text')}"
            for d in state.shared_history[-4:]
        ]
    model = cfg.get("mj_model") or "deepseek/deepseek-v3.2"
    user_msg = (
        f"Joueur : {player}\n"
        f"Competence : {skill}\n"
        f"PNJ cible : {target_npc or 'Interlocuteur proche'}\n"
        f"Intention tentee : {clean_intent}\n"
    )
    if recent:
        user_msg += "Contexte recent :\n" + "\n".join(recent)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": DC_EVAL_SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.2,
        "max_tokens": 90,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://skyrimnet-together-bridge.local",
            "X-Title": "SkyrimNet Together JDR DC",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
        content = raw["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
        obj = json.loads(content)
        dc_val = max(5, min(20, int(obj.get("dc", 12))))
        reason = str(obj.get("reason", "") or "").strip()[:42]
        print(f"[D20 IA DD] '{clean_intent}' sur {target_npc or 'PNJ'} -> DD {dc_val} ({reason})")
        return (dc_val, reason)
    except Exception as e:
        print(f"[D20 IA DD WARN] Repli DD 12 ({e})")
        return (12, "")


def run_mj_ai_order(state: CoopState, order_text: str, no_spoiler: bool = True, speak_narrator: bool = True):
    cfg = state.cfg
    api_key = read_openrouter_key_local(cfg)
    if not api_key:
        return {
            "ok": False,
            "error": "Cle API OpenRouter introuvable. Verifie SkyrimNet/config/Providers.yaml ou renseigne-la dans le lanceur.",
        }

    ctx = gather_live_mj_context(state)
    model = cfg.get("mj_model") or "deepseek/deepseek-v3.2"
    user_payload = (
        f"ORDRE DU JOUEUR / MJ :\n{order_text}\n\n"
        f"CONTEXTE EN DIRECT DE LA PARTIE :\n{json.dumps(ctx, ensure_ascii=False, indent=2)}"
    )
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": MJ_SYSTEM_PROMPT},
            {"role": "user", "content": user_payload},
        ],
        "temperature": 0.8,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://skyrimnet-together-bridge.local",
            "X-Title": "SkyrimNet Together MJ IA",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = json.loads(resp.read().decode("utf-8", errors="ignore"))
        content = raw["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.DOTALL).strip()
        plan = json.loads(content)
    except Exception as e:
        return {"ok": False, "error": f"Erreur appel LLM MJ ({model}): {e}"}

    applied = {"lore": 0, "thoughts": 0, "bios": 0, "quest": False, "narrator": False}
    ov_prompts = os.path.join(cfg.get("skyrimnet_overwrite_dir", ""), "overlay", "prompts")

    # 1. Lore mondial (sur tous les PC)
    for lore in plan.get("world_lore") or []:
        lore = str(lore).strip()
        if not lore:
            continue
        h = hashlib.sha256(f"|{lore}".encode("utf-8")).hexdigest()
        SEEN_MEM_HASHES.add(h)
        call_sntb_async(cfg, "SyncSharedMemory", ["", lore, True])
        send_to_peer_async(cfg, "/world-lore", {"content": lore, "_forwarded": True})
        applied["lore"] += 1

    # 2. Pensees secretes PNJ (declenchent des actions/rencontres en jeu)
    for item in plan.get("npc_thoughts") or []:
        npc = str(item.get("npc", "")).strip()
        th = str(item.get("thought", "")).strip()
        if npc and th:
            call_sntb_async(cfg, "InjectNpcThought", [npc, th])
            send_to_peer_async(cfg, "/mj-thought", {"npc": npc, "thought": th})
            applied["thoughts"] += 1

    # 3. Bios / intentions secretes PNJ dans overlay/prompts/characters/ (synchro 2 PC)
    for bio in plan.get("npc_bios") or []:
        fn = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(bio.get("filename", "")).strip())
        txt = str(bio.get("content", "")).strip()
        if fn and txt:
            if not fn.endswith(".prompt"):
                fn += ".prompt"
            rel = f"characters/{fn}"
            dest = os.path.join(ov_prompts, "characters", fn)
            try:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "w", encoding="utf-8") as f:
                    f.write(txt + "\n")
                h = hashlib.sha256((txt + "\n").encode("utf-8")).hexdigest()
                OVERLAY_HASHES[rel] = h
                send_to_peer_async(cfg, "/sync-overlay", {"rel_path": rel, "content": txt + "\n", "sha256": h})
                applied["bios"] += 1
            except Exception as e:
                print(f"[MJ BIO ERR] {e}")

    # 4. Quete / scenario actif dans overlay/prompts/submodules/guidelines/ (synchro 2 PC)
    q = plan.get("quest_scenario") or {}
    q_fn = re.sub(r"[^a-zA-Z0-9_.-]", "_", str(q.get("filename", "")).strip())
    q_txt = str(q.get("content", "")).strip()
    if q_fn and q_txt:
        if not q_fn.endswith(".prompt"):
            q_fn += ".prompt"
        rel = f"submodules/guidelines/{q_fn}"
        dest = os.path.join(ov_prompts, "submodules", "guidelines", q_fn)
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(q_txt + "\n")
            h = hashlib.sha256((q_txt + "\n").encode("utf-8")).hexdigest()
            OVERLAY_HASHES[rel] = h
            send_to_peer_async(cfg, "/sync-overlay", {"rel_path": rel, "content": q_txt + "\n", "sha256": h})
            applied["quest"] = True
        except Exception as e:
            print(f"[MJ QUEST ERR] {e}")

    # 5. Voix du Narrateur (optionnelle, sur tous les PC, liee aux PNJ mentionnes)
    narr = str(plan.get("narrator_line", "")).strip()
    if narr:
        mentioned = find_mentioned_npcs_in_text(cfg, narr)
        p1 = mentioned[0] if len(mentioned) > 0 else ""
        p2 = mentioned[1] if len(mentioned) > 1 else ""
        state.add_dialogue("Narrateur MJ", p1 or "Groupe", narr, "MJ")
        call_sntb_async(cfg, "UpdateSharedHistory", [state.format_history_block()])
        call_sntb_async(cfg, "NarrateScene", [narr, False, p1, p2])
        if speak_narrator and cfg.get("play_remote_audio", True):
            play_narrator_tts_async(cfg, narr)
        send_to_peer_async(cfg, "/mj-narrate", {
            "text": narr,
            "add_to_lore": False,
            "speak_tts": speak_narrator,
            "mentioned_npcs": mentioned,
            "_forwarded": True,
        })
        applied["narrator"] = True

    return {
        "ok": True,
        "public_summary": plan.get("public_summary", "Scénario mis à jour en coulisses."),
        "gm_notes": "" if no_spoiler else plan.get("gm_notes", ""),
        "applied": applied,
        "context_snapshot": {
            "nearby_count": len(ctx["nearby_npcs"]),
            "nearby_names": [n["name"] for n in ctx["nearby_npcs"][:10]],
        },
    }


FRIEND_VOICES_DIR = os.path.join(BASE_DIR, "friend_voices")
FRIEND_VOICES_JSON = os.path.join(BASE_DIR, "friend_voices.json")
FRIEND_VOICES_LOCK = threading.Lock()


def load_friend_voices() -> dict:
    if os.path.exists(FRIEND_VOICES_JSON):
        try:
            with open(FRIEND_VOICES_JSON, "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def save_friend_voices(mapping: dict):
    os.makedirs(FRIEND_VOICES_DIR, exist_ok=True)
    with open(FRIEND_VOICES_JSON, "w", encoding="utf-8") as f:
        json.dump(mapping, f, indent=2, ensure_ascii=False)


def apply_friend_voice_locally(cfg, names: list, kind: str, voice_id: str = "", wav_bytes: bytes = None, sha256_hex: str = ""):
    clean_names = [str(n).strip() for n in names if str(n or "").strip()]
    if not clean_names:
        return False
    primary = clean_names[0]
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", primary.lower()).strip("_") or "friend"

    with FRIEND_VOICES_LOCK:
        mapping = load_friend_voices()
        if kind == "wav" and wav_bytes:
            if len(wav_bytes) > 4_500_000 or wav_bytes[:4] != b"RIFF":
                print(f"[VOIX CUSTOM] Fichier WAV invalide ou trop lourd pour {primary}")
                return False
            os.makedirs(FRIEND_VOICES_DIR, exist_ok=True)
            local_wav = os.path.abspath(os.path.join(FRIEND_VOICES_DIR, f"{safe}.wav"))
            with open(local_wav, "wb") as wf:
                wf.write(wav_bytes)
            sn_ov = cfg.get("skyrimnet_overwrite_dir", "")
            sn_v_id = f"sntb_{safe}"
            if sn_ov and os.path.isdir(os.path.dirname(sn_ov)):
                try:
                    sn_voices = os.path.join(sn_ov, "voices")
                    os.makedirs(sn_voices, exist_ok=True)
                    with open(os.path.join(sn_voices, f"{sn_v_id}.wav"), "wb") as sf:
                        sf.write(wav_bytes)
                except Exception:
                    pass
            entry = {
                "player": primary,
                "kind": "wav",
                "voice_id": sn_v_id,
                "wav_path": local_wav,
                "sha256": sha256_hex or hashlib.sha256(wav_bytes).hexdigest(),
            }
            for nm in clean_names:
                mapping[nm.lower()] = entry
            save_friend_voices(mapping)
            print(f"[VOIX CUSTOM] Voix WAV clonee recue pour {clean_names} -> {local_wav}")
            return True

        if kind == "preset" and voice_id:
            entry = {"player": primary, "kind": "preset", "voice_id": voice_id.strip()}
            for nm in clean_names:
                mapping[nm.lower()] = entry
            save_friend_voices(mapping)
            print(f"[VOIX CUSTOM] Voix Skyrim '{voice_id}' enregistree pour {clean_names}")
            return True
    return False


def _compact_voice_wav_bytes(raw_wav: bytes, max_sec: float = 8.0) -> bytes:
    """Reduit un gros WAV stereo/48kHz (ex: 2.2 Mo) en mono 24 kHz 16-bit <= 8s (~384 Ko) pour un transfert instantane."""
    if len(raw_wav) <= 420_000:
        return raw_wav
    try:
        import array as _arr
        import io as _io
        import wave as _wv
        with _wv.open(_io.BytesIO(raw_wav), "rb") as wr:
            nch = wr.getnchannels()
            sw = wr.getsampwidth()
            fr = wr.getframerate()
            max_frames = int(fr * max_sec)
            frames = wr.readframes(min(wr.getnframes(), max_frames))
        if sw != 2 or nch < 1:
            return raw_wav
        samples = _arr.array("h")
        samples.frombytes(frames)
        if nch > 1:
            samples = _arr.array("h", (samples[i] for i in range(0, len(samples), nch)))
        if fr > 24000:
            step = fr / 24000.0
            n_out = int(len(samples) / step)
            samples = _arr.array("h", (samples[min(len(samples) - 1, int(i * step))] for i in range(n_out)))
            fr = 24000
        out_io = _io.BytesIO()
        with _wv.open(out_io, "wb") as ww:
            ww.setnchannels(1)
            ww.setsampwidth(2)
            ww.setframerate(fr)
            ww.writeframes(samples.tobytes())
        return out_io.getvalue()
    except Exception:
        return raw_wav


def build_my_voice_sync_payload(cfg) -> dict:
    my_v = cfg.get("my_voice") or {}
    kind = str(my_v.get("kind", "")).strip()
    if kind not in ("wav", "preset"):
        return {}
    cfg_name = str(cfg.get("player_name", "")).strip()
    live_name = str(read_live_strings(cfg).get("local_player", "")).strip()
    aliases = []
    for n in (live_name, cfg_name):
        if n and n not in aliases and not (live_name and n.lower() in ("aventurier", "nomdetonperso", "player")):
            aliases.append(n)
    if not aliases:
        return {}

    if kind == "preset":
        vid = str(my_v.get("voice_id", "")).strip()
        if not vid:
            return {}
        return {"player": aliases[0], "aliases": aliases, "kind": "preset", "voice_id": vid}

    wav_path = str(my_v.get("wav_path", "")).strip()
    if not wav_path or not os.path.isfile(wav_path):
        return {}
    raw = _compact_voice_wav_bytes(open(wav_path, "rb").read(), max_sec=8.0)
    if len(raw) > 4_500_000 or raw[:4] != b"RIFF":
        print(f"[VOIX CUSTOM] Attention: '{wav_path}' doit etre un .wav valide <= 4.5 Mo.")
        return {}
    return {
        "player": aliases[0],
        "aliases": aliases,
        "kind": "wav",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "wav_b64": base64.b64encode(raw).decode("ascii"),
    }


def broadcast_my_voice_async(cfg, is_reply: bool = False):
    def _send():
        payload = build_my_voice_sync_payload(cfg)
        if payload:
            if is_reply:
                payload["_is_reply"] = True
            ok = send_to_peer(cfg, "/sync-voice", payload)
            print(f"[VOIX CUSTOM] Diffusion de ma voix ({payload.get('kind')}) aux amis -> ok={ok}")
    threading.Thread(target=_send, daemon=True).start()


def _fetch_audio_id_wav_bytes(sn_url: str, audio_id: str, is_v142: bool = True) -> bytes:
    if not audio_id:
        return b""
    stream_eps = ["/audio?api=stream&id=", "/test?api=audio&id="] if is_v142 else ["/test?api=audio&id=", "/audio?api=stream&id="]
    for s_ep in stream_eps:
        try:
            req3 = urllib.request.Request(f"{sn_url}{s_ep}{audio_id}")
            with urllib.request.urlopen(req3, timeout=8) as resp3:
                wav_bytes = resp3.read()
            if wav_bytes and wav_bytes[:4] == b"RIFF" and len(wav_bytes) <= 3_500_000:
                return wav_bytes
        except Exception:
            continue
    return b""


def synthesize_outgoing_wav_b64(cfg, speaker_name: str, is_local_player: bool, text: str):
    """Genere les octets WAV (~75 Ko en ~350 ms) directement sur le PC emetteur (ou SkyrimNet :8080 tourne)
    afin que les amis entendent 100% des dialogues (voix clonee joueur + vraie voix du PNJ) via winsound,
    meme si PocketTTS/SkyrimNet n'est pas actif chez le recepteur."""
    spoken = strip_rp_actions_for_tts(text)[:360].strip()
    if not spoken:
        return None
    sn_url = str(cfg.get("skyrimnet_url", "http://127.0.0.1:8080") or "http://127.0.0.1:8080").rstrip("/")

    # 1) Si c'est le joueur local qui parle et qu'il a une voix WAV custom configuree
    if is_local_player:
        my_v = cfg.get("my_voice") if isinstance(cfg.get("my_voice"), dict) else {}
        if my_v.get("kind") == "wav":
            wpath = str(my_v.get("wav_path", "") or "").strip()
            if wpath and os.path.isfile(wpath):
                try:
                    body = json.dumps({
                        "voice_type_id": "maleeventoned",
                        "sample_path": os.path.abspath(wpath),
                        "test_text": spoken,
                    }).encode("utf-8")
                    req = urllib.request.Request(
                        f"{sn_url}/voice-samples?api=test-tts&format=asset_id",
                        data=body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=8) as resp:
                        res = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    wb = _fetch_audio_id_wav_bytes(sn_url, res.get("audio_id", ""), True)
                    if wb:
                        return base64.b64encode(wb).decode("ascii")
                except Exception:
                    pass

    # 2) Voix exacte du PNJ (actorUUID) ou voix par defaut du joueur via /config?api=test-tts
    char_uuid = None if is_local_player else resolve_actor_uuid_for_tts(cfg, speaker_name)
    uuid_variants = [char_uuid] if char_uuid else [None]
    if char_uuid and not str(char_uuid).lower().startswith("0x"):
        uuid_variants.append("0x" + str(char_uuid))

    for uv in uuid_variants:
        payload = {"text": spoken}
        if uv:
            payload["actorUUID"] = uv
            payload["character_uuid"] = uv
        raw_body = json.dumps(payload).encode("utf-8")
        for tts_ep, v142_flag in (("/config?api=test-tts", True), ("/test?api=tts", False)):
            try:
                req2 = urllib.request.Request(
                    f"{sn_url}{tts_ep}",
                    data=raw_body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=8) as resp2:
                    res = json.loads(resp2.read().decode("utf-8", errors="ignore"))
                wb = _fetch_audio_id_wav_bytes(sn_url, res.get("audio_id", ""), v142_flag)
                if wb:
                    return base64.b64encode(wb).decode("ascii")
            except Exception:
                continue
    return None


def _stream_and_play_audio_id(sn_url: str, audio_id: str, is_v142: bool = True):
    if not audio_id:
        return False
    stream_eps = ["/audio?api=stream&id=", "/test?api=audio&id="] if is_v142 else ["/test?api=audio&id=", "/audio?api=stream&id="]
    for s_ep in stream_eps:
        try:
            req3 = urllib.request.Request(f"{sn_url}{s_ep}{audio_id}")
            with urllib.request.urlopen(req3, timeout=10) as resp3:
                wav_bytes = resp3.read()
            if wav_bytes and wav_bytes[:4] == b"RIFF":
                play_wav_bytes_async(wav_bytes)
                return True
        except Exception:
            continue
    if is_v142:
        try:
            req_play = urllib.request.Request(
                f"{sn_url}/audio?api=play",
                data=json.dumps({"id": audio_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req_play, timeout=5).close()
            return True
        except Exception:
            pass
    return False


def synthesize_custom_voice_profile(cfg, profile: dict, speaker_name: str, text: str) -> bool:
    """Joue un texte avec une voix custom d'ami (clonage .wav zero-shot OU preset Skyrim via VirtualNPC)."""
    spoken = strip_rp_actions_for_tts(text)
    if not spoken:
        return True
    sn_url = cfg["skyrimnet_url"].rstrip("/")
    kind = profile.get("kind")

    # A) Clonage WAV direct via /voice-samples?api=test-tts&format=asset_id (SkyrimNet 1.4.2)
    if kind == "wav":
        wav_path = profile.get("wav_path", "")
        if wav_path and os.path.isfile(wav_path):
            body = json.dumps({
                "voice_type_id": "maleeventoned",
                "sample_path": os.path.abspath(wav_path),
                "test_text": spoken,
            }).encode("utf-8")
            try:
                req = urllib.request.Request(
                    f"{sn_url}/voice-samples?api=test-tts&format=asset_id",
                    data=body,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=12) as resp:
                    res = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if res.get("audio_id") and _stream_and_play_audio_id(sn_url, res["audio_id"], True):
                    print(f"[POCKETTTS CUSTOM WAV] '{speaker_name}' lu avec {os.path.basename(wav_path)}")
                    return True
            except Exception as e:
                print(f"[POCKETTTS CUSTOM WAV] Fallback VirtualNPC ({e})")

    # B) Preset Skyrim direct via /voice-samples?api=test-tts (0 VirtualNPC -> ne pollue jamais le menu F1 !)
    vid = str(profile.get("voice_id", "") or "").strip()
    if vid:
        body2 = json.dumps({
            "voice_type_id": vid.lower(),
            "sample_path": "",
            "test_text": spoken,
        }).encode("utf-8")
        try:
            req2 = urllib.request.Request(
                f"{sn_url}/voice-samples?api=test-tts&format=asset_id",
                data=body2,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req2, timeout=12) as resp2:
                res2 = json.loads(resp2.read().decode("utf-8", errors="ignore"))
            if res2.get("audio_id") and _stream_and_play_audio_id(sn_url, res2["audio_id"], True):
                print(f"[POCKETTTS PRESET] '{speaker_name}' lu avec preset {vid}")
                return True
        except Exception:
            pass
    return False


def resolve_actor_uuid_for_tts(cfg, speaker_name: str):
    """
    Resout l'actorUUID exact d'un PNJ (ex: Gerdur, Sven, Frodnar, Narrator) pour PocketTTS 1.4.2 / 1.3.1.
    1) /characters?api=list (source officielle SkyrimNet 1.4.2 avec uuid/actorUUID)
    2) fetch_skyrimnet_nearby_characters (/config?api=nearby-characters ou /test?api=nearby-characters)
    3) Table SQLite uuid_mappings (converti en hex 64-bit majuscule, marche pour tous les PNJ rencontres)
    """
    target = str(speaker_name or "").strip().lower()
    if not target:
        return None
    sn_url = cfg["skyrimnet_url"].rstrip("/")

    # 1) /characters?api=list (SkyrimNet 1.4.2)
    try:
        req = urllib.request.Request(f"{sn_url}/characters?api=list")
        with urllib.request.urlopen(req, timeout=2.0) as r:
            parsed = json.loads(r.read().decode("utf-8", errors="ignore"))
        items = parsed if isinstance(parsed, list) else (parsed.get("characters") or parsed.get("actors") or [])
        for c in items:
            cnames = {
                str(c.get(k) or "").strip().lower()
                for k in ("actorName", "name", "displayName")
            }
            if target in cnames:
                u = c.get("actorUUID") or c.get("uuid") or c.get("actor_uuid")
                if u is not None and str(u).strip():
                    return str(u).strip()
    except Exception:
        pass

    # 2) nearby-characters
    try:
        for c in fetch_skyrimnet_nearby_characters(sn_url, timeout=1.5):
            cname = str(c.get("name") or c.get("displayName") or "").strip().lower()
            if cname == target:
                u = c.get("actorUUID") or c.get("uuid") or c.get("actor_uuid")
                if u is not None and str(u).strip():
                    return str(u).strip()
    except Exception:
        pass

    # 3) SQLite uuid_mappings (fiable a 100% pour Gerdur, Sven, Frodnar, etc.)
    try:
        db = find_latest_db(cfg)
        if db:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            row = con.execute(
                "SELECT uuid FROM uuid_mappings WHERE LOWER(actor_name) = ? ORDER BY updated_at DESC LIMIT 1",
                (target,),
            ).fetchone()
            con.close()
            if row and row[0] is not None:
                val = row[0]
                if isinstance(val, int):
                    return f"{val & 0xFFFFFFFFFFFFFFFF:X}"
                s = str(val).strip()
                if s.isdigit():
                    return f"{int(s) & 0xFFFFFFFFFFFFFFFF:X}"
                return s
    except Exception:
        pass
    return None


def find_mentioned_npcs_in_text(cfg, text: str) -> list:
    """Detecte les PNJ reels mentionnes dans une narration MJ (ex: 'Gerdur', 'Alvor')
    pour leur attacher directement l'evenement en SQLite et declencher leur reaction."""
    txt_low = f" {str(text or '').lower()} "
    if not txt_low.strip():
        return []
    candidates = []
    seen = set()

    # 1) PNJ proches en direct (prioritaires)
    try:
        for c in fetch_skyrimnet_nearby_characters(cfg.get("skyrimnet_url", ""), timeout=1.2):
            if c.get("isPlayer") or c.get("isVirtual"):
                continue
            nm = str(c.get("name") or "").strip()
            if nm and not is_known_human_name(cfg, nm) and nm.lower() not in seen:
                seen.add(nm.lower())
                candidates.append(nm)
    except Exception:
        pass

    # 2) PNJ deja connus dans la base SQLite locale
    try:
        db = find_latest_db(cfg)
        if db:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            rows = con.execute("SELECT DISTINCT actor_name FROM uuid_mappings WHERE actor_name IS NOT NULL").fetchall()
            con.close()
            for (nm,) in rows:
                nm = str(nm or "").strip()
                if nm and nm.lower() not in seen and not is_known_human_name(cfg, nm) and nm.lower() not in ("unknown", "prisonnier", "prisoner"):
                    seen.add(nm.lower())
                    candidates.append(nm)
    except Exception:
        pass

    # Trie par longueur decroissante pour matcher d'abord les noms complets
    candidates.sort(key=len, reverse=True)
    found = []
    for nm in candidates:
        if len(nm) < 3:
            continue
        if re.search(r"(?<!\w)" + re.escape(nm.lower()) + r"(?!\w)", txt_low):
            found.append(nm)
    return found[:4]


def split_sentences_for_tts(text: str, max_chunk_chars: int = 220) -> list:
    """Decoupe un texte multi-phrases en segments propres pour qu'aucune phrase ne soit coupee par PocketTTS."""
    cleaned = strip_rp_actions_for_tts(text)
    if not cleaned:
        return []
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", cleaned) if p.strip()]
    chunks = []
    cur = ""
    for p in parts:
        if cur and len(cur) + 1 + len(p) > max_chunk_chars:
            chunks.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}".strip() if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def _synthesize_tts_to_queue(cfg, speaker_name: str, spoken_text: str, forced_profile: dict = None):
    """Genere un segment WAV PocketTTS et l'ajoute dans la file FIFO AUDIO_QUEUE (bloquant dans son worker)."""
    if not spoken_text:
        return
    if forced_profile:
        if synthesize_custom_voice_profile(cfg, forced_profile, speaker_name, spoken_text):
            return

    sp_key = str(speaker_name or "").strip().lower()
    if sp_key:
        prof = load_friend_voices().get(sp_key)
        if prof and synthesize_custom_voice_profile(cfg, prof, speaker_name, spoken_text):
            return

    sn_url = cfg["skyrimnet_url"].rstrip("/")
    char_uuid = resolve_actor_uuid_for_tts(cfg, speaker_name)
    print(f"[POCKETTTS] '{speaker_name}' -> actorUUID={char_uuid or 'NON_TROUVE(Player)'}")

    uuid_variants = [char_uuid] if char_uuid else [None]
    if char_uuid and not str(char_uuid).lower().startswith("0x"):
        uuid_variants.append("0x" + str(char_uuid))

    audio_id = None
    is_v142 = False
    for uv in uuid_variants:
        payload = {"text": spoken_text}
        if uv:
            payload["actorUUID"] = uv
            payload["character_uuid"] = uv
        data = json.dumps(payload).encode("utf-8")
        for tts_ep, v142_flag in (("/config?api=test-tts", True), ("/test?api=tts", False)):
            try:
                req2 = urllib.request.Request(
                    f"{sn_url}{tts_ep}",
                    data=data,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2, timeout=12) as resp2:
                    res = json.loads(resp2.read().decode("utf-8", errors="ignore"))
                if res.get("audio_id"):
                    audio_id = res["audio_id"]
                    is_v142 = v142_flag
                    break
            except Exception:
                continue
        if audio_id:
            break

    if not audio_id:
        return

    stream_eps = ["/audio?api=stream&id=", "/test?api=audio&id="] if is_v142 else ["/test?api=audio&id=", "/audio?api=stream&id="]
    for s_ep in stream_eps:
        try:
            req3 = urllib.request.Request(f"{sn_url}{s_ep}{audio_id}")
            with urllib.request.urlopen(req3, timeout=10) as resp3:
                wav_bytes = resp3.read()
            if wav_bytes and wav_bytes[:4] == b"RIFF":
                play_wav_bytes_async(wav_bytes)
                return
        except Exception:
            continue

    if is_v142:
        req_play = urllib.request.Request(
            f"{sn_url}/audio?api=play",
            data=json.dumps({"id": audio_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req_play, timeout=5).close()


def play_narrator_tts_async(cfg, text: str):
    """Lit TOUTES les phrases d'une narration MJ avec la voix Narratrice feminine de SkyrimNet
    (femaleeventoned par defaut, jamais la voix du joueur malebrute !)."""
    chunks = split_sentences_for_tts(text, max_chunk_chars=220)
    if not chunks:
        return
    narr_vid = str(cfg.get("narrator_voice_id", "femaleeventoned") or "femaleeventoned").strip()
    narr_prof = {"kind": "preset", "voice_id": narr_vid}

    def _run():
        try:
            for ch in chunks:
                _synthesize_tts_to_queue(cfg, "Narrator", ch, forced_profile=narr_prof)
        except Exception as e:
            print(f"[POCKETTTS NARRATEUR] Erreur: {e}")

    threading.Thread(target=_run, daemon=True).start()


def play_pockettts_for_speaker_async(cfg, speaker_name, text):
    if str(speaker_name or "").strip().lower() in ("narrator", "narrateur", "narrateur mj"):
        play_narrator_tts_async(cfg, text)
        return
    chunks = split_sentences_for_tts(text, max_chunk_chars=240)
    if not chunks:
        return

    def _run():
        try:
            for ch in chunks:
                _synthesize_tts_to_queue(cfg, speaker_name, ch)
        except Exception as e:
            print(f"[POCKETTTS] Erreur relais vocal PocketTTS ({speaker_name}): {e}")

    threading.Thread(target=_run, daemon=True).start()


DASHBOARD_HTML = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>SkyrimNet Together Bridge</title>
<style>
body{font-family:system-ui,sans-serif;background:#0f1218;color:#e5e7eb;padding:20px;max-width:960px;margin:auto}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:#191e29;border:1px solid #2b3345;border-radius:10px;padding:16px;margin-bottom:14px}
h1{color:#93c5fd;margin:0 0 14px} h2{color:#bfdbfe;margin:0 0 10px;font-size:16px}
input,select,button{background:#10141d;color:#f3f4f6;border:1px solid #374151;border-radius:6px;padding:8px;margin:4px 0;width:100%;box-sizing:border-box}
button{background:#2563eb;border:none;cursor:pointer;font-weight:600} button:hover{background:#1d4ed8}
pre{white-space:pre-wrap;font-size:12px;background:#0c0f15;padding:10px;border-radius:6px;max-height:220px;overflow:auto}
#chatfeed{background:#0c0f15;border-radius:6px;padding:10px;max-height:260px;overflow:auto;font-size:14px;line-height:1.45}
.line{padding:5px 0;border-bottom:1px solid #1f2937}
.ts{color:#6b7280;font-size:12px;margin-right:6px}
.spk{color:#60a5fa;font-weight:700}
.lst{color:#9ca3af;font-size:12px}
.row{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.row input[type=checkbox]{width:auto}
</style></head><body>
<h1>SkyrimNet Together Bridge</h1>
<div class="card">
  <h2>Fil de discussion en direct (Option A &amp; B)</h2>
  <div class="row">
    <label style="display:flex;align-items:center;gap:6px;cursor:pointer">
      <input type="checkbox" id="tts_toggle" onchange="toggleTts()">
      Relais vocal PocketTTS automatique pour les discussions de mon ami (sans Discord)
    </label>
  </div>
  <div id="chatfeed">En attente de dialogues...</div>
</div>
<div class="grid">
  <div class="card">
    <h2>Parler a un PNJ (Relais Option B)</h2>
    <input id="sender" placeholder="Qui parle ? (auto-detecte, ex: joueur2)">
    <input id="npc" placeholder="Nom du PNJ (ex: Frodnar)">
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
      <input id="lore_text" placeholder="Fait majeur JDR (ex: Maxou a epouse Camilla a Rivebois)">
      <button onclick="sendLore()" style="background:#059669">Graver dans le Lore Mondial (2 PC)</button>
      <button onclick="toggleCam(true)">Activer Camera Libre MJ</button>
      <button onclick="toggleCam(false)" style="background:#4b5563">Desactiver Camera Libre</button>
    </div>
  </div>
</div>
<div class="card"><h2>Etat en direct (Papyrus + Reseau)</h2><pre id="out">Chargement...</pre></div>
<script>
const COOP_TOKEN = "__COOP_TOKEN__";
const AUTH_HEADERS = COOP_TOKEN ? {'X-Coop-Token': COOP_TOKEN} : {};
async function post(ep, obj){
  const r = await fetch(ep,{method:'POST',headers:Object.assign({'Content-Type':'application/json'},AUTH_HEADERS),body:JSON.stringify(obj)});
  return r.json();
}
async function sendTalk(){
  await post('/remote-talk',{source_player:sender.value.trim(),target_npc:npc.value,message:msg.value}); msg.value=''; tick();
}
async function sendOpinion(){
  await post('/opinion',{npc:op_npc.value,player:op_player.value,delta:parseInt(op_delta.value||0),note:op_note.value}); tick();
}
async function sendThought(){
  await post('/mj-thought',{npc:mj_npc.value,thought:mj_thought.value}); mj_thought.value='';
}
async function sendLore(){
  if(!lore_text.value.trim()) return;
  await post('/world-lore',{content:lore_text.value.trim()}); lore_text.value='';
}
async function toggleCam(on){ await post('/mj-freecam',{enable:on,speed:6.0}); }
async function toggleTts(){
  await post('/toggle-tts',{enabled:document.getElementById('tts_toggle').checked});
}
function esc(s){ return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
async function tick(){
  const j = await (await fetch('/status',{headers:AUTH_HEADERS})).json();
  document.getElementById('out').textContent = JSON.stringify(j, null, 2);
  document.getElementById('tts_toggle').checked = !!j.speak_remote_text;
  const feed = document.getElementById('chatfeed');
  if (j.recent_history && j.recent_history.length) {
    feed.innerHTML = j.recent_history.map(h =>
      `<div class="line"><span class="ts">[${esc(h.ts)}]</span><span class="spk">${esc(h.speaker)}</span> <span class="lst">&rarr; ${esc(h.listener)} :</span> ${esc(h.text)}</div>`
    ).join('');
    feed.scrollTop = feed.scrollHeight;
  }
  const sEl = document.getElementById('sender');
  if (!sEl.value && j.papyrus_live_state && j.papyrus_live_state.string && j.papyrus_live_state.string.live_players) {
    const m = j.papyrus_live_state.string.live_players.match(/-\s+([^\(\n]+?)\s+\([^)]*compagnon humain/);
    if (m && m[1]) sEl.value = m[1].trim();
  }
}
tick(); setInterval(tick, 1500);
</script></body></html>"""


def _rate_limited(cfg, bucket, key, max_per_min):
    """Rate-limit simple en memoire, par (bucket, key). Retourne True si la requete doit etre refusee."""
    limit = int(cfg.get("rate_limit_per_min", max_per_min) or max_per_min)
    if limit <= 0:
        return False
    now = time.time()
    with RATE_LOCK:
        stamps = RATE_BUCKETS.setdefault((bucket, key), [])
        stamps[:] = [t for t in stamps if now - t < 60.0]
        if len(stamps) >= limit:
            return True
        stamps.append(now)
    return False


RATE_BUCKETS = {}
RATE_LOCK = threading.Lock()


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

        def _authorized(self):
            """Token partage optionnel : si 'auth_token' est configure, il est exige sur toutes les routes
            sauf la page de tableau de bord locale. Un pair envoie le header X-Coop-Token."""
            expected = _auth_token(state.cfg)
            if not expected:
                return True
            got = self.headers.get("X-Coop-Token", "")
            return hmac.compare_digest(got.strip(), expected)

        def do_GET(self):
            if self.path == "/status":
                if not self._authorized():
                    self._send_json(401, {"error": "unauthorized", "hint": "header X-Coop-Token requis"})
                    return
                with state.lock:
                    payload = {
                        "player": state.cfg["player_name"],
                        "role": state.cfg["role"],
                        "sync_mode": state.cfg.get("sync_mode", "option_a"),
                        "transport_mode": "relay" if is_relay_mode(state.cfg) else "p2p",
                        "relay_status": dict(RELAY_STATUS),
                        "db_status": dict(DB_STATUS),
                        "speak_remote_text": bool(state.cfg.get("play_remote_audio", True)),
                        "hear_distance_m": get_hear_distance_m(state.cfg),
                        "remote_count": read_live_papyrus_state(state.cfg).get("int", {}).get("remote_count", 0),
                        "papyrus_live_state": read_live_papyrus_state(state.cfg),
                        "players": state.players,
                        "friend_voices": {
                            k: {"player": v.get("player"), "kind": v.get("kind"), "voice_id": v.get("voice_id")}
                            for k, v in load_friend_voices().items()
                        },
                        "opinions": state.opinions,
                        "recent_history": state.shared_history[-10:],
                        "jdr_sheets": state.jdr_sheets,
                        "jdr_level_xp": JDR_LEVEL_XP,
                    }
                self._send_json(200, payload)
                return
            if self.path == "/jdr-sheet":
                if not self._authorized():
                    self._send_json(401, {"error": "unauthorized"})
                    return
                me_p = str(read_live_strings(state.cfg).get("local_player") or state.cfg.get("player_name") or "Aventurier").strip()
                my_sh = state.get_jdr_sheet(me_p)
                with state.lock:
                    all_sh = json.loads(json.dumps(state.jdr_sheets))
                self._send_json(200, {"ok": True, "player": me_p, "sheet": my_sh, "sheets": all_sh, "level_xp": JDR_LEVEL_XP})
                return
            if self.path == "/mj-context":
                # Egalement disponible en GET (le MJ IA / les agents faisaient un GET -> 404 avant)
                if not self._authorized():
                    self._send_json(401, {"error": "unauthorized"})
                    return
                self._send_json(200, {"ok": True, "context": gather_live_mj_context(state)})
                return
            if self.path in ("/", "/index.html"):
                # Le tableau de bord local peut lire le token d'un pair uniquement depuis la machine elle-meme
                is_local = self.client_address[0] in ("127.0.0.1", "::1")
                html = DASHBOARD_HTML.replace("__COOP_TOKEN__", _auth_token(state.cfg) if is_local else "")
                b = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length < 0 or length > 7_000_000:
                self._send_json(413, {"error": "payload_too_large"})
                return
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                self._send_json(400, {"error": "invalid_json"})
                return
            # Controle du token partage (actif seulement si 'auth_token' est configure)
            if not self._authorized():
                print(f"[AUTH 401] Requete {self.path} depuis {self.client_address[0]} REJETEE (X-Coop-Token manquant ou different de config.json) !")
                self._send_json(401, {"error": "unauthorized", "hint": "header X-Coop-Token requis"})
                return

            if self.path == "/sync-dialogue":
                src_p = data.get("source_player", "Compagnon")
                state.register_player(src_p, data.get("player_description", "Compagnon aventurier"))
                speaker = data.get("speaker", "?")
                listener = data.get("listener", src_p)
                text = data.get("text", "")
                added = state.add_dialogue(speaker, listener, text, src_p, event_id=data.get("event_id"))
                if added:
                    # Proximite evaluee 100% sur CE PC recepteur (supporte 2, 3, 4+ joueurs dans des zones differentes)
                    audible, _npc, _d = compute_audibility(state.cfg, speaker, listener, src_p)
                    call_sntb_async(state.cfg, "UpdateSharedHistory", [state.format_history_block()])
                    mem_npc = _npc if (_npc and _norm_name(_npc) not in ("proximite", "groupe", "tous") and not is_known_human_name(state.cfg, _npc)) else ""
                    if audible:
                        print(f"[PEER -> LOCAL] {speaker} -> {listener}: {text}")
                        push_coop_subtitle(state.cfg, speaker, listener, text, kind="dialogue")
                        rc_now = int((read_live_papyrus_state(state.cfg).get("int") or {}).get("remote_count", 0) or 0)
                        if rc_now > 0:
                            if speaker == src_p:
                                call_sntb_async(state.cfg, "SyncRemotePlayerSpeech", [src_p, listener, text, False])
                            else:
                                call_sntb_async(state.cfg, "RelayNpcReply", [speaker, listener, text])
                        elif mem_npc:
                            # Fallback si l'avatar Skyrim Together n'est pas encore detecte par Papyrus (remote_count=0)
                            call_sntb_async(state.cfg, "SyncSharedMemory", [mem_npc, f"{speaker} -> {listener} : \"{text}\"", False])
                        if state.cfg.get("play_remote_audio", True) and data.get("audio_b64"):
                            try:
                                play_wav_bytes_async(base64.b64decode(data["audio_b64"]))
                            except Exception:
                                pass
                    else:
                        print(f"[PEER -> LOCAL] (hors de portee -> memoire seule) {speaker} -> {listener}: {text}")
                        if mem_npc:
                            # Silence total a l'ecran de l'ami eloigne (0 spoil), mais le PNJ lui-meme s'en souvient immediatement !
                            call_sntb_async(state.cfg, "SyncSharedMemory", [mem_npc, f"{speaker} -> {listener} : \"{text}\"", False])
                self._send_json(200, {"ok": True, "added": added, "audible": locals().get("audible")})
                return

            if self.path == "/toggle-tts":
                state.cfg["play_remote_audio"] = bool(data.get("enabled", True))
                self._send_json(200, {"ok": True, "play_remote_audio": state.cfg["play_remote_audio"]})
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
                    # Envoi SYNCHRONE : on remonte le vrai resultat au lieu d'annoncer un succes aveugle
                    ok = send_to_peer(state.cfg, "/remote-talk", fwd)
                    if not ok:
                        self._send_json(502, {"ok": False, "relayed_to_host": False,
                                              "error": "hote injoignable (verifie l'IP Tailscale/LAN et le port 8765)"})
                        return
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
                    # Anti-boucle : si un pair nous l'a transmis, on ne le renvoie pas (sinon A <-> B infini)
                    if not data.get("_forwarded"):
                        send_to_peer_async(state.cfg, "/mj-thought",
                                           {"npc": npc, "thought": thought, "_forwarded": True})
                self._send_json(200, {"ok": True})
                return

            if self.path == "/sync-memory":
                actor_name = str(data.get("actor_name", "")).strip()
                content = str(data.get("content", "")).strip()
                is_world = bool(data.get("is_world", False))
                h = data.get("hash") or hashlib.sha256(f"{actor_name}|{content}".encode("utf-8")).hexdigest()
                if content and h not in SEEN_MEM_HASHES:
                    SEEN_MEM_HASHES.add(h)
                    print(f"[PEER -> LOCAL MEM] ({actor_name or 'MONDE'}) {content[:80]}")
                    call_sntb_async(state.cfg, "SyncSharedMemory", [actor_name, content, is_world])
                self._send_json(200, {"ok": True})
                return

            if self.path == "/sync-overlay":
                rel = str(data.get("rel_path", "")).replace("\\", "/").lstrip("/")
                content = str(data.get("content", "") or "")
                h = data.get("sha256") or hashlib.sha256(content.encode("utf-8")).hexdigest()
                if rel and ".." not in rel and rel.lower().endswith((".prompt", ".yaml", ".json", ".txt")):
                    ov_prompts = os.path.normpath(os.path.join(state.cfg["skyrimnet_overwrite_dir"], "overlay", "prompts"))
                    dest = os.path.normpath(os.path.join(ov_prompts, rel))
                    try:
                        in_tree = os.path.commonpath([ov_prompts, dest]) == ov_prompts
                    except ValueError:
                        in_tree = False
                    if in_tree and dest != ov_prompts:
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        OVERLAY_HASHES[rel] = h
                        with open(dest, "w", encoding="utf-8") as f:
                            f.write(content)
                        print(f"[PEER -> LOCAL BIO/OVERLAY] {rel}")
                self._send_json(200, {"ok": True})
                return

            if self.path == "/world-lore":
                content = str(data.get("content", "")).strip()
                if content:
                    h = hashlib.sha256(f"|{content}".encode("utf-8")).hexdigest()
                    SEEN_MEM_HASHES.add(h)
                    call_sntb_async(state.cfg, "SyncSharedMemory", ["", content, True])
                    if not data.get("_forwarded"):
                        send_to_peer_async(state.cfg, "/world-lore", {"content": content, "_forwarded": True})
                self._send_json(200, {"ok": True})
                return

            if self.path == "/jdr-sheet/update":
                me_p = str(data.get("player") or read_live_strings(state.cfg).get("local_player") or state.cfg.get("player_name") or "Aventurier").strip()
                ok_u, msg_u, cur_sh = state.update_jdr_sheet(me_p, archetype=data.get("archetype"), skills=data.get("skills"))
                if not ok_u:
                    self._send_json(200, {"ok": False, "error": msg_u, "sheet": cur_sh})
                    return
                send_to_peer_async(state.cfg, "/jdr-sheet-sync", {"player": me_p, "sheet": cur_sh, "_forwarded": True})
                self._send_json(200, {"ok": True, "player": me_p, "sheet": cur_sh})
                return

            if self.path == "/jdr-sheet/reset":
                me_p = str(data.get("player") or read_live_strings(state.cfg).get("local_player") or state.cfg.get("player_name") or "Aventurier").strip()
                cur_sh = state.reset_jdr_sheet(me_p)
                send_to_peer_async(state.cfg, "/jdr-sheet-sync", {"player": me_p, "sheet": cur_sh, "_forwarded": True})
                self._send_json(200, {"ok": True, "player": me_p, "sheet": cur_sh})
                return

            if self.path == "/jdr-sheet/grant-inspiration":
                target_p = str(data.get("player") or state.cfg.get("player_name") or "").strip()
                amt = int(data.get("amount", 1) or 1)
                is_fwd = bool(data.get("_forwarded", False))
                cur_sh = state.grant_inspiration(target_p, amt)
                if not is_fwd:
                    call_sntb_async(state.cfg, "ShowHudNotification", [f"[JDR] {target_p} recoit +{amt} Jeton d'Inspiration !"])
                    send_to_peer_async(state.cfg, "/jdr-sheet-sync", {"player": target_p, "sheet": cur_sh, "_forwarded": True})
                self._send_json(200, {"ok": True, "player": target_p, "sheet": cur_sh})
                return

            if self.path == "/jdr-sheet-sync":
                src_p = str(data.get("player") or "").strip()
                raw_sh = data.get("sheet")
                if src_p and isinstance(raw_sh, dict):
                    state.merge_remote_jdr_sheet(src_p, raw_sh)
                self._send_json(200, {"ok": True})
                return

            if self.path == "/jdr-roll":
                live_local = read_live_strings(state.cfg).get("local_player") or state.cfg["player_name"]
                player = str(data.get("player") or live_local).strip()
                target_npc = str(data.get("target_npc", "")).strip()
                skill = str(data.get("skill", "Persuasion")).strip()
                if data.get("bonus") is None or bool(data.get("use_sheet_bonus", False)):
                    bonus = state.get_jdr_skill_bonus(player, skill)
                else:
                    bonus = int(data.get("bonus", 0) or 0)
                intent = str(data.get("intent", "")).strip()
                is_forwarded = bool(data.get("_forwarded", False))

                dc_mode = str(data.get("dc_mode", "manual") or "manual").strip().lower()
                if "dc_choice" in data and "dc" not in data and dc_mode != "auto":
                    dc_mode, parsed_dc = parse_dice_dc_choice(data.get("dc_choice"))
                else:
                    try:
                        parsed_dc = max(2, min(25, int(data.get("dc") or 12)))
                    except (TypeError, ValueError):
                        parsed_dc = 12

                dc_reason = str(data.get("dc_reason", "") or "").strip()
                dc_auto = bool(data.get("dc_auto", False))
                if not is_forwarded and dc_mode == "auto" and intent:
                    if not _rate_limited(state.cfg, "jdr-dc", self.client_address[0], 20):
                        dc, dc_reason = evaluate_jdr_roll_dc_ai(state, player, target_npc, skill, intent)
                        dc_auto = True
                    else:
                        dc = parsed_dc
                else:
                    dc = parsed_dc

                adv_rolls = data.get("advantage_rolls") if isinstance(data.get("advantage_rolls"), list) else None
                if not is_forwarded and data.get("raw_roll") is None:
                    if bool(data.get("use_advantage", False)) and state.consume_inspiration(player):
                        r1, r2 = random.randint(1, 20), random.randint(1, 20)
                        adv_rolls = [r1, r2]
                        raw_roll = max(r1, r2)
                    else:
                        raw_roll = random.randint(1, 20)
                else:
                    raw_roll = int(data.get("raw_roll") or random.randint(1, 20))
                total = raw_roll + bonus

                if raw_roll == 20:
                    verdict = "REUSSITE CRITIQUE"
                    effect = "est irresistible et magistrale : la cible est totalement convaincue et cede sur-le-champ."
                elif raw_roll == 1:
                    verdict = "ECHEC CRITIQUE"
                    effect = "echoue de facon catastrophique et maladroite : la cible est vexee, mefiante ou furieuse."
                elif total >= dc:
                    verdict = "REUSSITE"
                    effect = "reussit : la cible hesite puis se laisse convaincre."
                else:
                    verdict = "ECHEC"
                    effect = "echoue : la cible reste sceptique et refuse."

                xp_res = {"awarded_xp": 0, "leveled_up": False, "new_level": state.get_jdr_sheet(player)["level"], "inspiration_gained": False, "cooldown_left": 0}
                if not is_forwarded:
                    xp_res = state.award_jdr_roll_xp(player, dc, raw_roll, verdict, target_npc, intent)
                    if xp_res.get("leveled_up"):
                        call_sntb_async(state.cfg, "ShowHudNotification", [f"[JDR] {player} passe Niveau {xp_res['new_level']} ! +1 pt de competence"])
                    elif xp_res.get("inspiration_gained"):
                        call_sntb_async(state.cfg, "ShowHudNotification", [f"[JDR] 20 naturel ! +1 Jeton d'Inspiration"])

                intent_part = f" ({intent})" if intent else ""
                target_part = f" envers {target_npc}" if target_npc else ""
                dc_lbl = f"DD {dc}" + (f" - {dc_reason}" if dc_reason else "")
                adv_lbl = f" [Avantage 2d20: {adv_rolls[0]}/{adv_rolls[1]}]" if adv_rolls and len(adv_rolls) == 2 else ""
                narration = (
                    f"[JET DE DES JDR : {raw_roll}{'+' + str(bonus) if bonus > 0 else (str(bonus) if bonus < 0 else '')}={total} vs {dc_lbl} — {verdict} en {skill}{adv_lbl}] "
                    f"La tentative de {player}{target_part}{intent_part} {effect}"
                )
                trigger_npc = bool(data.get("trigger_npc", True)) and (not is_forwarded)
                if trigger_npc and target_npc:
                    acq, holder = acquire_relay_npc_lock(state.cfg, target_npc, ttl_sec=20.0)
                    if not acq:
                        print(f"[LOCK PNJ] {target_npc} deja occupe par {holder} : reaction differee")
                        trigger_npc = False

                state.add_dialogue(f"D20 {skill}", target_npc or "Groupe", f"{player}: {total} vs DD {dc} ({verdict}){intent_part}", player, event_id=data.get("event_id"))
                call_sntb_async(state.cfg, "UpdateSharedHistory", [state.format_history_block()])
                call_sntb_async(state.cfg, "RollD20Check", [player, target_npc, skill, total, verdict, narration, trigger_npc])
                if trigger_npc and target_npc:
                    threading.Timer(8.0, release_relay_npc_lock, args=(state.cfg, target_npc)).start()

                # Animation d20 3D par-dessus Skyrim (click-through, visible simultanement chez tous les joueurs !)
                if bool(state.cfg.get("show_dice_overlay", True)):
                    spawn_dice_overlay_async(
                        state.cfg,
                        {
                            "player": player,
                            "target_npc": target_npc,
                            "skill": skill,
                            "raw_roll": raw_roll,
                            "bonus": bonus,
                            "total": total,
                            "dc": dc,
                            "dc_reason": dc_reason,
                            "dc_auto": dc_auto,
                            "advantage_rolls": adv_rolls,
                            "awarded_xp": xp_res.get("awarded_xp", 0),
                            "verdict": verdict,
                            "intent": intent,
                        },
                    )

                if not is_forwarded:
                    fwd = {
                        "player": player,
                        "target_npc": target_npc,
                        "skill": skill,
                        "bonus": bonus,
                        "intent": intent,
                        "raw_roll": raw_roll,
                        "advantage_rolls": adv_rolls,
                        "dc": dc,
                        "dc_reason": dc_reason,
                        "dc_auto": dc_auto,
                        "dc_mode": "manual",
                        "trigger_npc": False,
                        "_forwarded": True,
                    }
                    send_to_peer_async(state.cfg, "/jdr-roll", fwd)
                    if xp_res.get("sheet"):
                        send_to_peer_async(state.cfg, "/jdr-sheet-sync", {"player": player, "sheet": xp_res["sheet"], "_forwarded": True})

                self._send_json(200, {
                    "ok": True,
                    "raw_roll": raw_roll,
                    "advantage_rolls": adv_rolls,
                    "bonus": bonus,
                    "total": total,
                    "dc": dc,
                    "dc_reason": dc_reason,
                    "dc_auto": dc_auto,
                    "verdict": verdict,
                    "awarded_xp": xp_res.get("awarded_xp", 0),
                    "leveled_up": xp_res.get("leveled_up", False),
                    "new_level": xp_res.get("new_level", 1),
                    "inspiration_gained": xp_res.get("inspiration_gained", False),
                    "cooldown_left": xp_res.get("cooldown_left", 0),
                    "narration": narration,
                })
                return

            if self.path == "/mj-narrate":
                text = str(data.get("text", "")).strip()
                add_to_lore = bool(data.get("add_to_lore", True))
                speak_tts = bool(data.get("speak_tts", True))
                mentioned = data.get("mentioned_npcs")
                if not isinstance(mentioned, list):
                    mentioned = find_mentioned_npcs_in_text(state.cfg, text) if text else []
                p1 = str(mentioned[0]) if len(mentioned) > 0 else ""
                p2 = str(mentioned[1]) if len(mentioned) > 1 else ""
                if text:
                    state.add_dialogue("Narrateur MJ", p1 or "Groupe", text, "MJ")
                    push_coop_subtitle(state.cfg, "Narrateur MJ", p1 or "Groupe", text, kind="mj")
                    call_sntb_async(state.cfg, "UpdateSharedHistory", [state.format_history_block()])
                    call_sntb_async(state.cfg, "NarrateScene", [text, add_to_lore, p1, p2])
                    if speak_tts and bool(state.cfg.get("send_network_audio", False)) and state.cfg.get("play_remote_audio", True):
                        play_narrator_tts_async(state.cfg, text)
                    if not data.get("_forwarded"):
                        send_to_peer_async(state.cfg, "/mj-narrate", {
                            "text": text,
                            "add_to_lore": add_to_lore,
                            "speak_tts": speak_tts,
                            "mentioned_npcs": mentioned,
                            "_forwarded": True,
                        })
                self._send_json(200, {"ok": True, "mentioned_npcs": mentioned})
                return

            if self.path == "/mj-whisper":
                target_player = str(data.get("target_player", "")).strip()
                text = str(data.get("text", "")).strip()
                sender = str(data.get("sender") or state.cfg.get("player_name") or "MJ").strip()
                cfg_me = str(state.cfg.get("player_name", "")).strip().lower()
                live_me = str(read_live_strings(state.cfg).get("local_player", "")).strip().lower()
                tgt_low = target_player.lower()
                is_for_me = bool(tgt_low) and tgt_low in {n for n in (cfg_me, live_me) if n}
                if text and is_for_me:
                    print(f"[SECRET MJ RECU] Pour {target_player} : {text}")
                    push_coop_subtitle(state.cfg, "Secret MJ", target_player, text, kind="whisper")
                    call_sntb_async(state.cfg, "ShowHudNotification", [f"[Secret MJ] {text}"])
                if text and target_player and not data.get("_forwarded"):
                    print(f"[SECRET MJ ENVOYE] -> {target_player} : {text}")
                    send_to_peer_async(state.cfg, "/mj-whisper", {
                        "target_player": target_player,
                        "text": text,
                        "sender": sender,
                        "_forwarded": True,
                    })
                self._send_json(200, {"ok": True, "delivered_locally": is_for_me, "target_player": target_player})
                return

            if self.path == "/mj-ai":
                order = str(data.get("order", "")).strip()
                no_spoiler = bool(data.get("no_spoiler", True))
                speak_narrator = bool(data.get("speak_narrator", True))
                notify_hud = bool(data.get("notify_hud", False))
                req_model = str(data.get("model", "")).strip()
                if req_model:
                    state.cfg["mj_model"] = req_model
                if not order:
                    self._send_json(400, {"ok": False, "error": "missing order"})
                    return
                # Idempotence AVANT le rate-limit : un rejeu du cache ne doit pas consommer de quota
                request_id = str(data.get("request_id") or hashlib.sha256(order.encode("utf-8")).hexdigest()[:16])
                cached = _mj_cache_get(request_id)
                if cached is not None:
                    print(f"[MJ] requete deja traitee ({request_id}) -> retour du cache (aucun nouvel appel LLM)")
                    self._send_json(200, dict(cached, cached_replay=True))
                    return
                # Protege la cle OpenRouter : plafond d'appels LLM par minute par adresse
                if _rate_limited(state.cfg, "mj-ai", self.client_address[0], 10):
                    self._send_json(429, {"ok": False, "error": "trop de requetes /mj-ai (limite par minute atteinte)"})
                    return
                if notify_hud:
                    call_sntb_async(state.cfg, "ShowHudNotification", ["[MJ IA] Orchestration de la scène en cours..."])
                res = run_mj_ai_order(state, order, no_spoiler=no_spoiler, speak_narrator=speak_narrator)
                if res.get("ok"):
                    _mj_cache_put(request_id, res)
                    if notify_hud and not res.get("applied", {}).get("narrator"):
                        summary = str(res.get("public_summary") or "Scène mise à jour en coulisses !").strip()
                        call_sntb_async(state.cfg, "ShowHudNotification", [f"[MJ IA] {summary[:95]}"])
                elif notify_hud:
                    err_s = str(res.get("error") or "Erreur OpenRouter").strip()
                    call_sntb_async(state.cfg, "ShowHudNotification", [f"[MJ IA] Erreur : {err_s[:80]}"])
                self._send_json(200 if res.get("ok") else 500, res)
                return

            if self.path == "/mj-context":
                self._send_json(200, {"ok": True, "context": gather_live_mj_context(state)})
                return

            if self.path == "/sync-voice":
                player = str(data.get("player", "")).strip()
                aliases = data.get("aliases") if isinstance(data.get("aliases"), list) else [player]
                kind = str(data.get("kind", "")).strip()
                ok = False
                if kind == "wav" and data.get("wav_b64"):
                    try:
                        wb = base64.b64decode(data["wav_b64"])
                    except Exception:
                        self._send_json(400, {"ok": False, "error": "invalid wav_b64"})
                        return
                    ok = apply_friend_voice_locally(state.cfg, aliases, "wav", wav_bytes=wb, sha256_hex=str(data.get("sha256", "")))
                elif kind == "preset" and data.get("voice_id"):
                    ok = apply_friend_voice_locally(state.cfg, aliases, "preset", voice_id=str(data["voice_id"]))
                else:
                    self._send_json(400, {"ok": False, "error": "invalid voice payload"})
                    return
                # Echange bidirectionnel auto : si un ami vient de se connecter et nous envoie sa voix, on lui renvoie la notre !
                if ok and not data.get("_is_reply"):
                    broadcast_my_voice_async(state.cfg, is_reply=True)
                self._send_json(200, {"ok": ok})
                return

            if self.path == "/broadcast-my-voice":
                try:
                    fresh = load_config()
                    state.cfg.update(fresh)
                except Exception:
                    pass
                broadcast_my_voice_async(state.cfg)
                self._send_json(200, {"ok": True})
                return

            if self.path == "/test-voice":
                sample_txt = str(data.get("text") or "Salut ! Voici ma voix personnalisée pour notre aventure dans Skyrim.").strip()
                prof = data.get("profile") if isinstance(data.get("profile"), dict) else (state.cfg.get("my_voice") or {})
                pname = str(state.cfg.get("player_name") or "Moi")
                threading.Thread(
                    target=lambda: synthesize_custom_voice_profile(state.cfg, prof, pname, sample_txt)
                    or play_pockettts_for_speaker_async(state.cfg, pname, sample_txt),
                    daemon=True,
                ).start()
                self._send_json(200, {"ok": True})
                return

            if self.path == "/mj-freecam":
                enable = bool(data.get("enable", False))
                speed = float(data.get("speed", 6.0))
                call_sntb_async(state.cfg, "ToggleGmFreeCam", [enable, speed])
                self._send_json(200, {"ok": True})
                return

            if self.path == "/reload-config":
                try:
                    fresh = load_config()
                    state.cfg.update(fresh)
                except Exception as e:
                    self._send_json(500, {"ok": False, "error": str(e)})
                    return
                self._send_json(200, {"ok": True})
                return

            self._send_json(404, {"error": "not_found"})

    return BridgeHandler


# ---------------- OVERLAY 3D D20 ANIME EN JEU (CLICK-THROUGH WIN32 + SFX) ----------------
def _generate_dice_sfx_wav(dest_path: str, raw_roll: int, verdict: str):
    """Synthetise en pur Python (0 pip) un bruitage realiste de de qui rebondit sur du bois + accord final."""
    rate = 22050
    dur = 2.4
    n_samples = int(rate * dur)
    buf = [0.0] * n_samples

    # 7 rebonds de de sur bois qui se rapprochent (0.03s -> 1.26s)
    rng = random.Random(raw_roll * 97 + 13)
    tap_times = [0.03, 0.21, 0.38, 0.56, 0.74, 0.93, 1.11, 1.26]
    for idx, t0 in enumerate(tap_times):
        s0 = int(t0 * rate)
        amp = 0.52 * (0.88 ** idx)
        body_freq = 310.0 + (idx * 26.0) + rng.uniform(-18, 18)
        tap_len = int(0.055 * rate)
        for k in range(min(tap_len, n_samples - s0)):
            dt = k / float(rate)
            env = math.exp(-dt * 75.0)
            click = rng.uniform(-1.0, 1.0) * math.exp(-dt * 190.0) * 0.75
            wood = math.sin(2.0 * math.pi * body_freq * dt) * env * 0.65
            buf[s0 + k] += amp * (click + wood)

    # Accord / fanfare au verrouillage du resultat (t = 1.35s)
    chime_start = int(1.35 * rate)
    if raw_roll == 20:
        freqs = [523.25, 659.25, 783.99, 1046.50]  # Do majeur heroique
        decay = 3.2
        c_amp = 0.22
    elif raw_roll == 1:
        freqs = [130.81, 185.00, 98.00]  # Accord sombre dissonant
        decay = 3.6
        c_amp = 0.28
    elif "REUSSITE" in verdict:
        freqs = [587.33, 880.00]  # Quinte claire (Re - La)
        decay = 4.5
        c_amp = 0.20
    else:
        freqs = [220.00, 164.81]  # Quarte sourde
        decay = 5.5
        c_amp = 0.20

    for k in range(n_samples - chime_start):
        dt = k / float(rate)
        env = min(1.0, dt * 60.0) * math.exp(-dt * decay)
        val = sum(math.sin(2.0 * math.pi * f * dt) for f in freqs)
        buf[chime_start + k] += c_amp * env * val

    pcm = array.array("h", (max(-32767, min(32767, int(v * 13500.0))) for v in buf))
    with wave.open(dest_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


_SUBTITLE_LOCK = threading.Lock()
_SUBTITLE_PROC = None
_SUBTITLE_FILE = os.path.join(BASE_DIR, "subtitles_live.json")


def push_coop_subtitle(cfg: dict, speaker: str, listener: str, text: str, kind: str = "dialogue"):
    """Ajoute un sous-titre JDR multi-lignes (accents complets, sans troncature Skyrim) et ouvre
    au besoin la fenetre click-through en bas de l'ecran Skyrim."""
    global _SUBTITLE_PROC
    if sys.platform != "win32" or not bool(cfg.get("show_coop_subtitles", True)):
        return
    clean_txt = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean_txt:
        return
    if len(clean_txt) > 340:
        clean_txt = clean_txt[:337] + "..."
    now = time.time()
    base_dur = float(cfg.get("coop_subtitle_seconds", 0) or 0)
    dur_s = base_dur if base_dur > 0 else min(26.0, max(16.5, 12.5 + len(clean_txt) * 0.06))
    entry = {
        "speaker": str(speaker or "?").strip(),
        "listener": str(listener or "").strip(),
        "text": clean_txt,
        "kind": kind,
        "expires_at": now + dur_s,
    }
    with _SUBTITLE_LOCK:
        items = []
        if os.path.exists(_SUBTITLE_FILE):
            try:
                with open(_SUBTITLE_FILE, "r", encoding="utf-8") as f:
                    items = json.load(f)
            except Exception:
                items = []
        items = [it for it in (items or []) if isinstance(it, dict) and float(it.get("expires_at", 0)) > now][-2:]
        items.append(entry)
        try:
            tmp = _SUBTITLE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False)
            os.replace(tmp, _SUBTITLE_FILE)
        except Exception:
            return
        if _SUBTITLE_PROC is None or _SUBTITLE_PROC.poll() is not None:
            try:
                _SUBTITLE_PROC = subprocess.Popen(
                    _build_self_daemon_cmd("--subtitle-overlay", str(os.getpid())),
                    cwd=BASE_DIR,
                    creationflags=0x08000000,
                )
            except Exception as e:
                print(f"[SUBTITLE OVERLAY ERR] {e}")


def run_subtitle_overlay_window(parent_pid: int = 0, auto_close_ms: int = 0):
    """Affiche les sous-titres Coop centres dans la zone centrale-basse de Skyrim (100% click-through, sans voler le focus)."""
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    CHROMA = "#010203"
    W, H = 820, 225
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=CHROMA)
    root.wm_attributes("-topmost", True)
    root.wm_attributes("-transparentcolor", CHROMA)

    def _compute_overlay_xy():
        rx, ry, rw, rh = 0, 0, root.winfo_screenwidth(), root.winfo_screenheight()
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                fg = user32.GetForegroundWindow()
                if fg and _is_skyrim_foreground():
                    rc = ctypes.wintypes.RECT()
                    if user32.GetWindowRect(fg, ctypes.byref(rc)):
                        fw, fh = rc.right - rc.left, rc.bottom - rc.top
                        if fw >= 640 and fh >= 480:
                            rx, ry, rw, rh = rc.left, rc.top, fw, fh
            except Exception:
                pass
        # Centre horizontalement, et place vers le centre de l'ecran (~66% de hauteur, juste sous le viseur)
        px = rx + (rw - W) // 2
        py = ry + max(40, int(rh * 0.66) - (H // 2))
        return px, py

    pos_x, pos_y = _compute_overlay_xy()
    root.geometry(f"{W}x{H}+{pos_x}+{pos_y}")
    root.update_idletasks()

    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        ex = get_long(hwnd, -20)
        set_long(hwnd, -20, ex | 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000)
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
    except Exception:
        pass

    cv = tk.Canvas(root, width=W, height=H, bg=CHROMA, highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)
    sub_font = ("Segoe UI", 13, "bold")
    shadow_col = "#080b10"

    last_sig = None
    last_xy = (pos_x, pos_y)

    def _is_parent_alive() -> bool:
        if not parent_pid or sys.platform != "win32":
            return True
        try:
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, parent_pid)
            if not h:
                return False
            code = ctypes.c_ulong(0)
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            return code.value == 259  # STILL_ACTIVE
        except Exception:
            return True

    def _tick():
        nonlocal last_sig, last_xy
        if not _is_parent_alive():
            root.destroy()
            return
        now = time.time()
        active = []
        if os.path.exists(_SUBTITLE_FILE):
            try:
                with open(_SUBTITLE_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                active = [it for it in (raw or []) if isinstance(it, dict) and float(it.get("expires_at", 0)) > now][-3:]
            except Exception:
                active = []

        if active:
            new_xy = _compute_overlay_xy()
            if new_xy != last_xy:
                last_xy = new_xy
                root.geometry(f"{W}x{H}+{new_xy[0]}+{new_xy[1]}")

        sig = json.dumps(active, ensure_ascii=False)
        if sig != last_sig:
            last_sig = sig
            cv.delete("all")
            if active:
                cur_y = 0
                cx = W // 2
                max_tw = W - 48
                for it in active:
                    spk = it.get("speaker", "?")
                    lst = it.get("listener", "")
                    txt = it.get("text", "")
                    knd = it.get("kind", "dialogue")
                    col = "#fbbf24" if knd in ("mj", "whisper") else ("#93c5fd" if lst and spk != "Narrateur MJ" else "#6ee7b7")
                    prefix = f"[{spk} → {lst}] " if lst and knd == "dialogue" else f"[{spk}] "
                    full_line = prefix + txt
                    # Contour sombre fin pour rester ultra-lisible meme sur la neige blanche, sur fond 100% transparent
                    sh_ids = []
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (0, 2)):
                        sid = cv.create_text(
                            cx + dx, cur_y + dy, text=full_line, fill=shadow_col,
                            font=sub_font, width=max_tw, justify="center", anchor="n",
                        )
                        sh_ids.append(sid)
                    mid = cv.create_text(
                        cx, cur_y, text=full_line, fill=col,
                        font=sub_font, width=max_tw, justify="center", anchor="n",
                    )
                    bb = cv.bbox(mid)
                    line_h = (bb[3] - bb[1]) if bb else 24
                    cur_y += line_h + 8
                total_h = max(1, cur_y - 8)
                offset_y = max(4, (H - total_h) // 2)
                cv.move("all", 0, offset_y)
                try:
                    user32 = ctypes.windll.user32
                    hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
                    user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
                except Exception:
                    pass
        root.after(180, _tick)

    if auto_close_ms > 0:
        root.after(auto_close_ms, root.destroy)
    _tick()
    root.mainloop()


def spawn_dice_overlay_async(cfg: dict, roll_info: dict):
    """Lance l'animation d20 3D click-through dans un sous-processus GUI isole (4.4 s) sans bloquer Skyrim."""
    if sys.platform != "win32":
        return
    try:
        b64 = base64.b64encode(json.dumps(roll_info, ensure_ascii=False).encode("utf-8")).decode("ascii")
        cmd = _build_self_daemon_cmd("--dice-overlay", b64)
        if not bool(cfg.get("play_remote_audio", True)):
            cmd.append("--mute")
        subprocess.Popen(cmd, cwd=BASE_DIR, creationflags=0x08000000)
    except Exception as e:
        print(f"[D20 OVERLAY ERR] {e}")


def run_dice_overlay_window(b64_payload: str, mute_sfx: bool = False):
    """Affiche un vrai icosaedre 3D (d20) anime a 60 FPS par-dessus Skyrim sans voler la souris/clavier."""
    import tkinter as tk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    info = json.loads(base64.b64decode(b64_payload.encode("ascii")).decode("utf-8"))
    player = str(info.get("player", "Aventurier"))
    target_npc = str(info.get("target_npc", "")).strip()
    skill = str(info.get("skill", "Persuasion"))
    raw_roll = int(info.get("raw_roll", 10))
    bonus = int(info.get("bonus", 0))
    total = int(info.get("total", raw_roll + bonus))
    dc = int(info.get("dc", 12) or 12)
    dc_reason = str(info.get("dc_reason", "") or "").strip()
    dc_auto = bool(info.get("dc_auto", False))
    adv_rolls = info.get("advantage_rolls") if isinstance(info.get("advantage_rolls"), list) else None
    awarded_xp = int(info.get("awarded_xp", 0) or 0)
    verdict = str(info.get("verdict", "REUSSITE"))

    # Palette selon le resultat final
    if raw_roll == 20:
        base_rgb = (245, 178, 35)     # Or critique
        edge_hex = "#fef08a"
        accent_hex = "#fbbf24"
        num_hex = "#ffffff"
    elif raw_roll == 1:
        base_rgb = (185, 32, 38)      # Cramoisi echec critique
        edge_hex = "#fca5a5"
        accent_hex = "#ef4444"
        num_hex = "#fee2e2"
    elif "REUSSITE" in verdict:
        base_rgb = (24, 145, 108)     # Emeraude nordique
        edge_hex = "#6ee7b7"
        accent_hex = "#10b981"
        num_hex = "#ecfdf5"
    else:
        base_rgb = (75, 92, 120)      # Acier sombre
        edge_hex = "#cbd5e1"
        accent_hex = "#f59e0b"
        num_hex = "#f8fafc"

    neutral_rgb = (52, 74, 112)       # Bleu acier pendant que le de roule

    # Lance le bruitage de de en arriere-plan
    if winsound and not mute_sfx:
        try:
            sfx_fp = os.path.join(BASE_DIR, "_dice_sfx.wav")
            _generate_dice_sfx_wav(sfx_fp, raw_roll, verdict)
            winsound.PlaySound(sfx_fp, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass

    CHROMA = "#010203"
    W, H = 440, 320
    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg=CHROMA)
    root.wm_attributes("-topmost", True)
    root.wm_attributes("-transparentcolor", CHROMA)

    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    pos_x = (sw - W) // 2
    pos_y = max(36, int(sh * 0.11))
    root.geometry(f"{W}x{H}+{pos_x}+{pos_y}")
    root.update_idletasks()

    # Rend la fenetre 100% click-through et sans prise de focus (Skyrim garde souris + clavier !)
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_NOACTIVATE = 0x08000000
        get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        ex = get_long(hwnd, GWL_EXSTYLE)
        set_long(hwnd, GWL_EXSTYLE, ex | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        # Force HWND_TOPMOST par-dessus Skyrim Borderless 1080p sans prendre le focus (SWP_NOACTIVATE)
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0040)
    except Exception:
        pass

    cv = tk.Canvas(root, width=W, height=H, bg=CHROMA, highlightthickness=0, bd=0)
    cv.pack(fill="both", expand=True)

    # Geometrie exacte d'un icosaedre regulier (12 sommets, 20 faces triangulaires)
    phi = (1.0 + math.sqrt(5.0)) / 2.0
    raw_verts = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    norm = math.sqrt(1.0 + phi * phi)
    verts = [(x / norm, y / norm, z / norm) for x, y, z in raw_verts]
    faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]

    # Orientation finale : aligne la normale de la face 15 (4, 9, 5) exactement face camera (0, 0, +1)
    fx = (verts[4][0] + verts[9][0] + verts[5][0]) / 3.0
    fy = (verts[4][1] + verts[9][1] + verts[5][1]) / 3.0
    fz = (verts[4][2] + verts[9][2] + verts[5][2]) / 3.0
    target_ry = -math.atan2(fx, fz)
    fz1 = fx * math.sin(target_ry) + fz * math.cos(target_ry)
    target_rx = math.atan2(fy, fz1)

    def rot3d(pt, rx, ry, rz):
        x, y, z = pt
        cy, sy = math.cos(ry), math.sin(ry)
        x, z = x * cy + z * sy, -x * sy + z * cy
        cx, sx = math.cos(rx), math.sin(rx)
        y, z = y * cx - z * sx, y * sx + z * cx
        cz, sz = math.cos(rz), math.sin(rz)
        x, y = x * cz - y * sz, x * sz + y * cz
        return x, y, z

    t_start = time.perf_counter()
    ROLL_DUR = 1.35
    TOTAL_DUR = 4.50
    cx_base, cy_base = W // 2, 118
    RADIUS = 74.0
    rng = random.Random(raw_roll * 31 + 7)
    sparks = [(rng.uniform(0, 2 * math.pi), rng.uniform(82, 116), rng.uniform(2, 4)) for _ in range(18)]

    def render_frame():
        t = time.perf_counter() - t_start
        if t >= TOTAL_DUR:
            root.destroy()
            return

        cv.delete("all")
        rolling = t < ROLL_DUR
        if rolling:
            u = 1.0 - (t / ROLL_DUR)
            ease = u ** 2.35
            rx = target_rx + ease * 11.5
            ry = target_ry + ease * 14.2
            rz = ease * 7.8
            bounce_y = -abs(math.sin(t * 9.8)) * 22.0 * u
            rgb = neutral_rgb
            border_c = "#93c5fd"
            shown_num = str(((int(t * 24) * 7 + raw_roll) % 20) + 1)
        else:
            settled_t = t - ROLL_DUR
            pulse = math.exp(-settled_t * 4.5) * math.sin(settled_t * 22.0) * 0.06
            rx, ry, rz = target_rx + pulse, target_ry, 0.0
            bounce_y = 0.0
            rgb = base_rgb
            border_c = edge_hex
            shown_num = str(raw_roll)

            # Halo lumineux lors de l'arret du de
            halo_r = int(RADIUS + 12 + min(18.0, settled_t * 26.0))
            cv.create_oval(
                cx_base - halo_r, cy_base - halo_r, cx_base + halo_r, cy_base + halo_r,
                outline=accent_hex, width=2 if raw_roll not in (1, 20) else 3,
            )
            if raw_roll == 20:
                for ang, dist, sr in sparks:
                    a = ang + settled_t * 1.4
                    sx = cx_base + math.cos(a) * (dist + math.sin(settled_t * 5 + ang) * 6)
                    sy = cy_base + math.sin(a) * (dist * 0.85)
                    cv.create_oval(sx - sr, sy - sr, sx + sr, sy + sr, fill="#fef08a", outline="")

        # Ombre portee sous le de
        sh_w = int(56 - bounce_y * 0.5)
        cv.create_oval(cx_base - sh_w, cy_base + 74, cx_base + sh_w, cy_base + 88, fill="#06090f", outline="")

        # Projection 3D + tri des 20 faces (algorithme du peintre)
        rverts = [rot3d(v, rx, ry, rz) for v in verts]
        draw_faces = []
        lx, ly, lz = -0.38, -0.52, 0.76
        for i0, i1, i2 in faces:
            v0, v1, v2 = rverts[i0], rverts[i1], rverts[i2]
            ux, uy, uz = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
            vx, vy, vz = v2[0] - v0[0], v2[1] - v0[1], v2[2] - v0[2]
            nx = uy * vz - uz * vy
            ny = uz * vx - ux * vz
            nz = ux * vy - uy * vx
            # Oriente la normale vers l'exterieur (produit scalaire avec le centre de la face)
            mx, my, mz = (v0[0] + v1[0] + v2[0]) / 3.0, (v0[1] + v1[1] + v2[1]) / 3.0, (v0[2] + v1[2] + v2[2]) / 3.0
            if nx * mx + ny * my + nz * mz < 0:
                nx, ny, nz = -nx, -ny, -nz
            if nz <= -0.05:
                continue  # Back-face culling
            nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            nx, ny, nz = nx / nl, ny / nl, nz / nl
            light = max(0.28, min(1.18, 0.35 + 0.82 * max(0.0, nx * lx + ny * ly + nz * lz)))
            cr = max(0, min(255, int(rgb[0] * light)))
            cg = max(0, min(255, int(rgb[1] * light)))
            cb = max(0, min(255, int(rgb[2] * light)))
            fill_hex = f"#{cr:02x}{cg:02x}{cb:02x}"
            pts = []
            for vx3, vy3, vz3 in (v0, v1, v2):
                persp = 3.4 / (3.4 - vz3)
                px = cx_base + vx3 * RADIUS * persp
                py = (cy_base + bounce_y) + vy3 * RADIUS * persp
                pts.extend((px, py))
            draw_faces.append((mz, pts, fill_hex))

        draw_faces.sort(key=lambda item: item[0])
        for _mz, pts, fill_hex in draw_faces:
            cv.create_polygon(pts, fill=fill_hex, outline=border_c, width=1.5)

        # Chiffre au centre du de
        num_y = int(cy_base + bounce_y)
        cv.create_text(cx_base + 1, num_y + 2, text=shown_num, fill="#05070c", font=("Segoe UI", 26 if not rolling else 21, "bold"))
        cv.create_text(cx_base, num_y, text=shown_num, fill=num_hex if not rolling else "#e2e8f0", font=("Segoe UI", 26 if not rolling else 21, "bold"))

        # Banniere JDR style Skyrim en bas
        bx0, by0, bx1, by1 = 22, 214, W - 22, 304
        cv.create_rectangle(bx0, by0, bx1, by1, fill="#0d131f", outline=accent_hex if not rolling else "#3b82f6", width=2)
        cv.create_rectangle(bx0 + 4, by0 + 4, bx1 - 4, by1 - 4, fill="", outline="#1e293b", width=1)

        target_lbl = f"  →  {target_npc}" if target_npc else ""
        dc_badge = f"  •  DD {dc}{' (IA)' if dc_auto else ''}"
        hdr_txt = f"🎲  {player.upper()}  •  {skill.upper()}{target_lbl}{dc_badge}"
        hdr_sz = 9 if len(hdr_txt) > 44 else 10
        cv.create_text(W // 2, by0 + 24, text=hdr_txt, fill="#cbd5e1", font=("Segoe UI", hdr_sz, "bold"))

        if rolling:
            sub_txt = f"Objectif : DD {dc} ({dc_reason})" if dc_reason else f"Le dé roule...  (Objectif : DD {dc})"
            sub_col = "#93c5fd"
        else:
            b_str = f"+{bonus}" if bonus > 0 else (f"-{abs(bonus)}" if bonus < 0 else "")
            adv_str = f" [2d20:{adv_rolls[0]}/{adv_rolls[1]}]" if adv_rolls and len(adv_rolls) == 2 else ""
            xp_str = f"  (+{awarded_xp} XP)" if awarded_xp > 0 else ""
            roll_expr = f"d20({raw_roll}){b_str} = {total}" if b_str else f"d20 = {total}"
            sub_txt = f"{roll_expr}{adv_str} vs DD {dc}  •  {verdict}{xp_str}"
            sub_col = accent_hex
        sub_sz = 10 if len(sub_txt) > 42 else (11 if len(sub_txt) > 34 else 12)
        cv.create_text(W // 2, by0 + 58, text=sub_txt, fill=sub_col, font=("Segoe UI", sub_sz, "bold"))

        root.after(16, render_frame)

    render_frame()
    root.mainloop()


# ---------------- RACCOURCIS CLAVIER EN JEU (SHIFT+G -> D20 / SHIFT+H -> MENU MJ) ----------------
BASE_KEY_VK_MAP = {
    "G": 0x47,
    "H": 0x48,
    "J": 0x4A,
    "K": 0x4B,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
}

_DICE_DIALOG_PROC = None
_MJ_DIALOG_PROC = None
_SKYRIM_EXES = {"skyrimtogether.exe", "skyrimse.exe", "skyrimvr.exe", "tesv.exe"}


def parse_hotkey_spec(raw_spec: str):
    """Analyse un raccourci comme 'Shift+G', 'Shift+H', 'Alt+G', 'G', 'F9' -> (vk, need_shift, need_alt) ou None."""
    s = str(raw_spec or "").strip().upper().replace(" ", "")
    if not s or s in ("AUCUNE", "NONE", "OFF", "DESACTIVE"):
        return None
    parts = [p for p in s.split("+") if p]
    need_shift = False
    need_alt = False
    base_key = ""
    for p in parts:
        if p in ("SHIFT", "MAJ"):
            need_shift = True
        elif p == "ALT":
            need_alt = True
        else:
            base_key = p
    vk = BASE_KEY_VK_MAP.get(base_key)
    if not vk:
        return None
    return (vk, need_shift, need_alt)


def _is_hotkey_pressed(user32, spec) -> bool:
    """True uniquement si la touche principale ET les modificateurs exacts (Shift/Alt, sans Ctrl) sont enfonces."""
    if not spec:
        return False
    vk, need_shift, need_alt = spec
    if not (user32.GetAsyncKeyState(vk) & 0x8000):
        return False
    if user32.GetAsyncKeyState(0x11) & 0x8000:  # VK_CONTROL
        return False
    shift_down = bool(user32.GetAsyncKeyState(0x10) & 0x8000)  # VK_SHIFT
    alt_down = bool(user32.GetAsyncKeyState(0x12) & 0x8000)    # VK_MENU
    return (shift_down == need_shift) and (alt_down == need_alt)


def _is_skyrim_foreground() -> bool:
    """Verifie par le nom exact de l'executable (SkyrimTogether.exe / SkyrimSE.exe) que le jeu
    est bien au premier plan (evite les faux positifs sur un dossier Explorer 'mod skyrim' ou MO2)."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
            if hproc:
                try:
                    exe_buf = ctypes.create_unicode_buffer(512)
                    size = ctypes.c_ulong(512)
                    if kernel32.QueryFullProcessImageNameW(hproc, 0, exe_buf, ctypes.byref(size)):
                        exe_name = os.path.basename(exe_buf.value or "").lower()
                        return exe_name in _SKYRIM_EXES
                finally:
                    kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return False


def _detect_nearest_npc_15m(cfg: dict) -> str:
    try:
        chars = fetch_skyrimnet_nearby_characters(cfg.get("skyrimnet_url", ""), timeout=1.2)
        valid = [
            c for c in (chars or [])
            if not c.get("isPlayer") and not c.get("isVirtual") and not is_known_human_name(cfg, c.get("name"))
        ]
        if valid:
            valid.sort(key=lambda c: float(c.get("distance", 999999) or 999999))
            if _api_distance_to_meters(cfg, valid[0].get("distance", 0)) <= 15.0:
                return str(valid[0].get("name") or "").strip()
    except Exception:
        pass
    return ""


def _collect_known_players_for_mj(state: CoopState) -> list:
    """Liste les joueurs connus (amis en priorite, puis joueur local) pour l'aparte secret MJ."""
    cfg_me = str(state.cfg.get("player_name", "")).strip()
    live_strs = read_live_strings(state.cfg)
    live_me = str(live_strs.get("local_player", "")).strip()
    me_low = {n.lower() for n in (cfg_me, live_me) if n}

    friends = []
    seen = set()

    def _add(nm: str, target_list: list):
        clean = str(nm or "").strip()
        if not clean or clean.lower() in seen:
            return
        seen.add(clean.lower())
        target_list.append(clean)

    for m in (RELAY_STATUS.get("online_members") or []):
        if isinstance(m, dict):
            p = str(m.get("player", "")).strip()
            if p and p.lower() not in me_low:
                _add(p, friends)

    live_pl = str(live_strs.get("live_players", ""))
    for m in re.finditer(r"-\s+([^\(\n]+?)\s+\([^)]*compagnon humain", live_pl):
        p = m.group(1).strip()
        if p and p.lower() not in me_low:
            _add(p, friends)

    with state.lock:
        for p in state.players.keys():
            if str(p).strip().lower() not in me_low:
                _add(p, friends)

    result = list(friends)
    for me in (live_me, cfg_me):
        _add(me, result)
    return result


def spawn_dice_dialog_async(cfg: dict, nearest_npc: str, default_skill: str, default_bonus: int, sheet: dict = None):
    """Ouvre la fenetre de jet de de JDR par-dessus Skyrim (Shift+G par defaut)."""
    global _DICE_DIALOG_PROC
    if sys.platform != "win32":
        return
    if _DICE_DIALOG_PROC is not None and _DICE_DIALOG_PROC.poll() is None:
        return  # deja ouverte
    try:
        sh = sheet if isinstance(sheet, dict) else {}
        payload = {
            "port": int(cfg.get("listen_port", 8765)),
            "token": _auth_token(cfg),
            "target_npc": nearest_npc,
            "skill": default_skill,
            "bonus": default_bonus,
            "dc_choice": str(cfg.get("dice_hotkey_dc", "Normal (12)") or "Normal (12)"),
            "sheet_skills": sh.get("skills") or {},
            "inspiration": int(sh.get("inspiration", 0) or 0),
            "jdr_level": int(sh.get("level", 1) or 1),
        }
        b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
        _DICE_DIALOG_PROC = subprocess.Popen(
            _build_self_daemon_cmd("--dice-dialog", b64),
            cwd=BASE_DIR,
            creationflags=0x08000000,
        )
    except Exception as e:
        print(f"[D20 DIALOG ERR] {e}")


def spawn_mj_dialog_async(state: CoopState, nearest_npc: str):
    """Ouvre le Menu Rapide Maitre du Jeu par-dessus Skyrim (Shift+H par defaut)."""
    global _MJ_DIALOG_PROC
    if sys.platform != "win32":
        return
    if _MJ_DIALOG_PROC is not None and _MJ_DIALOG_PROC.poll() is None:
        return  # deja ouvert
    try:
        cfg = state.cfg
        payload = {
            "port": int(cfg.get("listen_port", 8765)),
            "token": _auth_token(cfg),
            "target_npc": nearest_npc,
            "known_players": _collect_known_players_for_mj(state),
            "mj_model": str(cfg.get("mj_model", "deepseek/deepseek-v3.2") or "deepseek/deepseek-v3.2"),
        }
        b64 = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
        _MJ_DIALOG_PROC = subprocess.Popen(
            _build_self_daemon_cmd("--mj-dialog", b64),
            cwd=BASE_DIR,
            creationflags=0x08000000,
        )
    except Exception as e:
        print(f"[MJ DIALOG ERR] {e}")


def _install_hotkey_bleed_guard(root, blocked_keys=("G", "H"), guard_sec: float = 0.25):
    """Empeche le maintien initial de Shift+G / Shift+H d'ecrire 'G' ou 'H' dans le champ texte a l'ouverture."""
    t_open = time.perf_counter()
    blocked = {k.upper() for k in blocked_keys}

    def _on_key(ev):
        if (time.perf_counter() - t_open) < guard_sec:
            ks = str(getattr(ev, "keysym", "") or "").upper()
            ch = str(getattr(ev, "char", "") or "").upper()
            if ks in blocked or ch in blocked:
                return "break"
        return None

    root.bind_all("<KeyPress>", _on_key, add="+")


def _bring_popup_over_skyrim(root, focus_widget=None):
    """Force l'affichage et le focus clavier par-dessus Skyrim DX11 Borderless."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 0x0002, 0)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
        user32.SwitchToThisWindow(hwnd, True)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass
    try:
        root.lift()
        root.focus_force()
        if focus_widget is not None:
            focus_widget.focus_set()
    except Exception:
        pass


def run_dice_dialog_window(b64_payload: str, auto_close_ms: int = 0):
    """Fenetre flottante sombre & or pour lancer un jet d20 directement depuis Skyrim (Entree = lancer, Echap = fermer)."""
    import tkinter as tk
    from tkinter import ttk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    info = json.loads(base64.b64decode(b64_payload.encode("ascii")).decode("utf-8"))
    port = int(info.get("port", 8765))
    token = str(info.get("token", "") or "")
    default_npc = str(info.get("target_npc", "") or "Gerdur")
    default_skill = str(info.get("skill", "") or "Persuasion")
    sheet_skills = info.get("sheet_skills") if isinstance(info.get("sheet_skills"), dict) else {}
    inspiration = int(info.get("inspiration", 0) or 0)
    jdr_level = int(info.get("jdr_level", 1) or 1)
    if default_skill in sheet_skills:
        default_bonus = str(int(sheet_skills.get(default_skill, 0) or 0))
    else:
        default_bonus = str(info.get("bonus", 0))
    default_dc_choice = str(info.get("dc_choice", "") or "Normal (12)")
    if default_dc_choice not in DICE_DC_CHOICES:
        default_dc_choice = "Normal (12)"

    BG_D = "#0f172a"
    CARD_D = "#162033"
    INP_D = "#0b1120"
    BORDER_D = "#fbbf24"
    FG_D = "#f8fafc"
    MUTED_D = "#94a3b8"

    sky_hwnd = 0
    if not auto_close_ms:
        try:
            sky_hwnd = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            pass

    root = tk.Tk()
    root.title("🎲 Jet de Dés JDR (d20)")
    root.resizable(False, False)
    root.configure(bg=BORDER_D)
    root.wm_attributes("-topmost", True)
    try:
        root.wm_attributes("-toolwindow", True)
    except Exception:
        pass

    W, H = 610, 275
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{W}x{H}+{(sw - W)//2}+{(sh - H)//2 - 40}")

    inner = tk.Frame(root, bg=BG_D, padx=18, pady=14)
    inner.pack(fill="both", expand=True, padx=2, pady=2)

    hdr = tk.Frame(inner, bg=BG_D)
    hdr.pack(fill="x", pady=(0, 10))
    tk.Label(hdr, text=f"🎲  JET DE DÉS JDR (d20)  •  Niv.{jdr_level}", bg=BG_D, fg="#fbbf24", font=("Segoe UI", 12, "bold")).pack(side="left")
    tk.Label(hdr, text="Entrée = Lancer  •  Échap = Fermer", bg=BG_D, fg=MUTED_D, font=("Segoe UI", 8)).pack(side="right")

    r1 = tk.Frame(inner, bg=BG_D)
    r1.pack(fill="x", pady=(0, 10))

    def _mk_col(parent, lbl_txt, side="left", padx=(0, 10), expand=False):
        c = tk.Frame(parent, bg=BG_D)
        c.pack(side=side, padx=padx, expand=expand, fill="x" if expand else "none")
        tk.Label(c, text=lbl_txt, bg=BG_D, fg=MUTED_D, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 2))
        return c

    def _mk_entry(parent, w=16):
        return tk.Entry(
            parent, bg=INP_D, fg=FG_D, insertbackground=FG_D, relief="flat", bd=5,
            highlightthickness=1, highlightbackground="#334155", highlightcolor="#3b82f6",
            font=("Segoe UI", 10), width=w,
        )

    c_sk = _mk_col(r1, "COMPÉTENCE")
    var_sk = tk.StringVar(value=default_skill)
    cmb_sk = ttk.Combobox(
        c_sk, textvariable=var_sk, width=12, state="readonly",
        values=["Persuasion", "Intimidation", "Mensonge", "Charme", "Perception", "Discrétion"],
    )
    cmb_sk.pack(anchor="w")

    c_dc = _mk_col(r1, "DIFFICULTÉ (DD)")
    var_dc = tk.StringVar(value=default_dc_choice)
    cmb_dc = ttk.Combobox(
        c_dc, textvariable=var_dc, width=13, state="readonly",
        values=DICE_DC_CHOICES,
    )
    cmb_dc.pack(anchor="w")

    c_npc = _mk_col(r1, "PNJ CIBLE", expand=True)
    ent_npc = _mk_entry(c_npc, 13)
    ent_npc.insert(0, default_npc)
    ent_npc.pack(fill="x")

    c_bon = _mk_col(r1, "BONUS", padx=(0, 0))
    ent_bon = _mk_entry(c_bon, 4)
    ent_bon.insert(0, default_bonus)
    ent_bon.pack(anchor="w")

    def _on_skill_change(_ev=None):
        sk = var_sk.get()
        if sk in sheet_skills:
            ent_bon.delete(0, "end")
            ent_bon.insert(0, str(int(sheet_skills.get(sk, 0) or 0)))

    cmb_sk.bind("<<ComboboxSelected>>", _on_skill_change)

    r2 = tk.Frame(inner, bg=BG_D)
    r2.pack(fill="x", pady=(0, 12))
    c_int = _mk_col(r2, "INTENTION RP (CE QUE TU TENTES D'OBTENIR)", padx=(0, 0), expand=True)
    ent_int = _mk_entry(c_int, 34)
    ent_int.pack(fill="x")

    r3 = tk.Frame(inner, bg=BG_D)
    r3.pack(fill="x")
    var_react = tk.BooleanVar(value=True)
    tk.Checkbutton(
        r3, text="Réaction PNJ", variable=var_react,
        bg=BG_D, fg=FG_D, selectcolor=INP_D, activebackground=BG_D, font=("Segoe UI", 9),
    ).pack(side="left")
    var_adv = tk.BooleanVar(value=False)
    chk_adv = tk.Checkbutton(
        r3, text=f"✨ Avantage 2d20 ({inspiration})", variable=var_adv,
        bg=BG_D, fg="#fbbf24" if inspiration > 0 else MUTED_D, selectcolor=INP_D,
        activebackground=BG_D, font=("Segoe UI", 9, "bold" if inspiration > 0 else "normal"),
        state="normal" if inspiration > 0 else "disabled",
    )
    chk_adv.pack(side="left", padx=(8, 0))

    def _restore_skyrim_focus():
        if sky_hwnd:
            try:
                ctypes.windll.user32.SetForegroundWindow(sky_hwnd)
            except Exception:
                pass

    def _close_and_restore(_ev=None):
        try:
            root.destroy()
        finally:
            _restore_skyrim_focus()

    def _submit(_ev=None):
        npc_val = ent_npc.get().strip()
        sk_val = var_sk.get().strip() or "Persuasion"
        int_val = ent_int.get().strip()
        try:
            bon_val = int(ent_bon.get().strip().replace("+", "") or "0")
        except ValueError:
            bon_val = 0
        react_val = bool(var_react.get())
        try:
            root.withdraw()
        except Exception:
            pass
        _restore_skyrim_focus()

        dc_mode, dc_val = parse_dice_dc_choice(var_dc.get())
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Coop-Token"] = token
        body = json.dumps({
            "target_npc": npc_val,
            "skill": sk_val,
            "bonus": bon_val,
            "dc": dc_val,
            "dc_mode": dc_mode,
            "use_advantage": bool(var_adv.get()),
            "intent": int_val,
            "trigger_npc": react_val,
        }).encode("utf-8")
        req = urllib.request.Request(f"http://127.0.0.1:{port}/jdr-roll", data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    tk.Button(
        r3, text="🎲  Lancer d20", command=_submit, bg="#7c3aed", fg="#ffffff",
        relief="flat", font=("Segoe UI", 10, "bold"), padx=14, pady=6, cursor="hand2",
    ).pack(side="right")
    tk.Button(
        r3, text="Annuler", command=_close_and_restore, bg=CARD_D, fg=MUTED_D,
        relief="flat", font=("Segoe UI", 9), padx=10, pady=6, cursor="hand2",
    ).pack(side="right", padx=(0, 8))

    root.bind("<Return>", _submit)
    root.bind("<Escape>", _close_and_restore)
    _install_hotkey_bleed_guard(root, ("G",))

    root.update_idletasks()
    if auto_close_ms > 0:
        req_w, req_h = inner.winfo_reqwidth() + 4, inner.winfo_reqheight() + 4
        if req_w > W or req_h > H:
            print(f"[GEOM ERR] dice_dialog overflow: req={req_w}x{req_h} > {W}x{H}")
            sys.exit(2)
        root.after(auto_close_ms, root.destroy)
    else:
        _bring_popup_over_skyrim(root, ent_int)
        root.after(60, lambda: _bring_popup_over_skyrim(root, ent_int))
    root.mainloop()


def run_mj_dialog_window(b64_payload: str, auto_close_ms: int = 0):
    """Menu Rapide Maitre du Jeu en jeu (Shift+H) : MJ IA, Narrateur, Pensee PNJ & Secret a 1 joueur."""
    import tkinter as tk
    from tkinter import ttk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    info = json.loads(base64.b64decode(b64_payload.encode("ascii")).decode("utf-8"))
    port = int(info.get("port", 8765))
    token = str(info.get("token", "") or "")
    default_npc = str(info.get("target_npc", "") or "Gerdur")
    known_players = [str(p).strip() for p in (info.get("known_players") or []) if str(p).strip()]
    mj_model = str(info.get("mj_model", "deepseek/deepseek-v3.2") or "deepseek/deepseek-v3.2")

    BG_M = "#0f172a"
    CARD_M = "#162033"
    INP_M = "#0b1120"
    BORDER_M = "#38bdf8"
    FG_M = "#f8fafc"
    MUTED_M = "#94a3b8"

    sky_hwnd = 0
    if not auto_close_ms:
        try:
            sky_hwnd = ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            pass

    root = tk.Tk()
    root.title("🧙 Menu Rapide Maître du Jeu")
    root.resizable(False, False)
    root.configure(bg=BORDER_M)
    root.wm_attributes("-topmost", True)
    try:
        root.wm_attributes("-toolwindow", True)
    except Exception:
        pass

    W, H = 625, 290
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{W}x{H}+{(sw - W)//2}+{(sh - H)//2 - 40}")

    inner = tk.Frame(root, bg=BG_M, padx=18, pady=14)
    inner.pack(fill="both", expand=True, padx=2, pady=2)

    hdr = tk.Frame(inner, bg=BG_M)
    hdr.pack(fill="x", pady=(0, 8))
    tk.Label(hdr, text="🧙  MENU RAPIDE MAÎTRE DU JEU", bg=BG_M, fg=BORDER_M, font=("Segoe UI", 12, "bold")).pack(side="left")
    tk.Label(hdr, text="Entrée = Envoyer  •  Échap = Fermer", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8)).pack(side="right")

    # Barre de choix du mode (4 modes JDR)
    mode_bar = tk.Frame(inner, bg=CARD_M, padx=8, pady=6, highlightthickness=1, highlightbackground="#263349")
    mode_bar.pack(fill="x", pady=(0, 10))
    var_mode = tk.StringVar(value="ai")

    def _mk_entry(parent, w=20):
        return tk.Entry(
            parent, bg=INP_M, fg=FG_M, insertbackground=FG_M, relief="flat", bd=5,
            highlightthickness=1, highlightbackground="#334155", highlightcolor="#38bdf8",
            font=("Segoe UI", 10), width=w,
        )

    # Conteneur dynamique pour la ligne d'options / cible
    ctx_holder = tk.Frame(inner, bg=BG_M)
    ctx_holder.pack(fill="x", pady=(0, 8))

    # Sous-ligne Mode 1 : MJ IA (options + boutons rapides)
    row_ai = tk.Frame(ctx_holder, bg=BG_M)
    var_nospoiler = tk.BooleanVar(value=True)
    var_ai_voice = tk.BooleanVar(value=True)
    tk.Checkbutton(
        row_ai, text="🙈 Sans Spoiler", variable=var_nospoiler,
        bg=BG_M, fg=FG_M, selectcolor=INP_M, activebackground=BG_M, font=("Segoe UI", 9),
    ).pack(side="left", padx=(0, 10))
    tk.Checkbutton(
        row_ai, text="🎙 Voix Narratrice", variable=var_ai_voice,
        bg=BG_M, fg=FG_M, selectcolor=INP_M, activebackground=BG_M, font=("Segoe UI", 9),
    ).pack(side="left", padx=(0, 12))

    # Sous-ligne Mode 2 : Narrateur / Lore
    row_narr = tk.Frame(ctx_holder, bg=BG_M)
    var_narr_tts = tk.BooleanVar(value=True)
    var_narr_lore = tk.BooleanVar(value=True)
    tk.Checkbutton(
        row_narr, text="🔊 Lire avec la voix Narratrice", variable=var_narr_tts,
        bg=BG_M, fg=FG_M, selectcolor=INP_M, activebackground=BG_M, font=("Segoe UI", 9),
    ).pack(side="left", padx=(0, 14))
    tk.Checkbutton(
        row_narr, text="📜 Graver dans le Lore Mondial", variable=var_narr_lore,
        bg=BG_M, fg=FG_M, selectcolor=INP_M, activebackground=BG_M, font=("Segoe UI", 9),
    ).pack(side="left")

    # Sous-ligne Mode 3 : Pensee PNJ
    row_th = tk.Frame(ctx_holder, bg=BG_M)
    tk.Label(row_th, text="PNJ CIBLE :", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
    ent_th_npc = _mk_entry(row_th, 22)
    ent_th_npc.insert(0, default_npc)
    ent_th_npc.pack(side="left")

    # Sous-ligne Mode 4 : Secret a 1 seul joueur
    row_wh = tk.Frame(ctx_holder, bg=BG_M)
    tk.Label(row_wh, text="JOUEUR CIBLE :", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8, "bold")).pack(side="left", padx=(0, 8))
    var_wh_player = tk.StringVar(value=known_players[0] if known_players else "")
    cmb_wh_player = ttk.Combobox(row_wh, textvariable=var_wh_player, width=20, values=known_players)
    cmb_wh_player.pack(side="left", padx=(0, 10))
    tk.Label(row_wh, text="(affiché sur son seul écran)", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8)).pack(side="left")

    # Champ texte principal
    lbl_prompt = tk.Label(inner, text="CONSIGNE AU MAÎTRE DU JEU IA", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8, "bold"))
    lbl_prompt.pack(anchor="w", pady=(0, 3))
    ent_main = _mk_entry(inner, 44)
    ent_main.pack(fill="x", pady=(0, 12))

    def _preset_ai(txt: str):
        ent_main.delete(0, "end")
        ent_main.insert(0, txt)
        ent_main.focus_set()

    tk.Button(
        row_ai, text="⚡ Événement", bg=CARD_M, fg="#7dd3fc", relief="flat", font=("Segoe UI", 8, "bold"),
        padx=7, pady=2, cursor="hand2",
        command=lambda: _preset_ai("Déclenche un événement imprévu immédiat impliquant un PNJ proche."),
    ).pack(side="right")
    tk.Button(
        row_ai, text="🎭 Intrigues", bg=CARD_M, fg="#c4b5fd", relief="flat", font=("Segoe UI", 8, "bold"),
        padx=7, pady=2, cursor="hand2",
        command=lambda: _preset_ai("Donne des secrets, alliances ou soupçons cachés aux PNJ proches."),
    ).pack(side="right", padx=(0, 5))
    tk.Button(
        row_ai, text="🗺 Quête", bg=CARD_M, fg="#fde68a", relief="flat", font=("Segoe UI", 8, "bold"),
        padx=7, pady=2, cursor="hand2",
        command=lambda: _preset_ai("Crée une quête locale captivante adaptée au lieu et aux PNJ présents."),
    ).pack(side="right", padx=(0, 5))

    ftr = tk.Frame(inner, bg=BG_M)
    ftr.pack(fill="x")
    lbl_hint = tk.Label(ftr, text="", bg=BG_M, fg=MUTED_M, font=("Segoe UI", 8), anchor="w")
    lbl_hint.pack(side="left")

    def _refresh_mode():
        for r in (row_ai, row_narr, row_th, row_wh):
            r.pack_forget()
        m = var_mode.get()
        if m == "ai":
            row_ai.pack(fill="x")
            lbl_prompt.configure(text="CONSIGNE AU MAÎTRE DU JEU IA (QUÊTE, ÉVÉNEMENT, REBONDISSEMENT)")
            lbl_hint.configure(text="Le jeu reprend tout de suite pendant que l'IA orchestre en coulisses.")
        elif m == "narrate":
            row_narr.pack(fill="x")
            lbl_prompt.configure(text="TEXTE À NARRER SUR TOUS LES PC (LES PNJ CITÉS RÉAGIRONT)")
            lbl_hint.configure(text="Diffusé instantanément à tout le salon avec la voix Narratrice.")
        elif m == "thought":
            row_th.pack(fill="x")
            lbl_prompt.configure(text="PENSÉE OU INTENTION SECRÈTE À SOUFFLER AU PNJ")
            lbl_hint.configure(text="Oriente immédiatement le comportement IA du PNJ sur tous les PC.")
        else:
            row_wh.pack(fill="x")
            lbl_prompt.configure(text="MESSAGE SECRET ([Secret MJ] ...) POUR CE SEUL JOUEUR")
            lbl_hint.configure(text="Seul le joueur choisi verra ce message s'afficher dans Skyrim.")
        ent_main.focus_set()

    for val, lbl in (
        ("ai", "🧙 MJ IA"),
        ("narrate", "🎙 Narrateur"),
        ("thought", "✨ Pensée PNJ"),
        ("whisper", "👁 Secret Joueur"),
    ):
        tk.Radiobutton(
            mode_bar, text=lbl, variable=var_mode, value=val, command=_refresh_mode,
            bg=CARD_M, fg=FG_M, selectcolor=INP_M, activebackground=CARD_M, activeforeground=BORDER_M,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", padx=(0, 14))

    def _restore_skyrim_focus():
        if sky_hwnd:
            try:
                ctypes.windll.user32.SetForegroundWindow(sky_hwnd)
            except Exception:
                pass

    def _close_and_restore(_ev=None):
        try:
            root.destroy()
        finally:
            _restore_skyrim_focus()

    def _submit(_ev=None):
        txt = ent_main.get().strip()
        if not txt:
            return
        m = var_mode.get()
        npc_t = ent_th_npc.get().strip()
        pl_w = var_wh_player.get().strip()
        if m == "thought" and not npc_t:
            ent_th_npc.focus_set()
            return
        if m == "whisper" and not pl_w:
            cmb_wh_player.focus_set()
            return

        if m == "ai":
            ep = "/mj-ai"
            payload = {
                "order": txt,
                "no_spoiler": bool(var_nospoiler.get()),
                "speak_narrator": bool(var_ai_voice.get()),
                "notify_hud": True,
                "model": mj_model,
            }
            req_timeout = 65
        elif m == "narrate":
            ep = "/mj-narrate"
            payload = {
                "text": txt,
                "speak_tts": bool(var_narr_tts.get()),
                "add_to_lore": bool(var_narr_lore.get()),
            }
            req_timeout = 8
        elif m == "thought":
            ep = "/mj-thought"
            payload = {"npc": npc_t, "thought": txt}
            req_timeout = 6
        else:
            ep = "/mj-whisper"
            payload = {"target_player": pl_w, "text": txt}
            req_timeout = 6

        # Redonne immediatement le focus a Skyrim AVANT l'appel reseau/OpenRouter (0 gel en jeu !)
        try:
            root.withdraw()
        except Exception:
            pass
        _restore_skyrim_focus()

        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Coop-Token"] = token
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}{ep}",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as r:
                r.read()
        except Exception:
            pass
        try:
            root.destroy()
        except Exception:
            pass

    tk.Button(
        ftr, text="✨  Envoyer", command=_submit, bg="#0284c7", fg="#ffffff",
        relief="flat", font=("Segoe UI", 10, "bold"), padx=16, pady=6, cursor="hand2",
    ).pack(side="right")
    tk.Button(
        ftr, text="Annuler", command=_close_and_restore, bg=CARD_M, fg=MUTED_M,
        relief="flat", font=("Segoe UI", 9), padx=10, pady=6, cursor="hand2",
    ).pack(side="right", padx=(0, 8))

    root.bind("<Return>", _submit)
    root.bind("<Escape>", _close_and_restore)
    _install_hotkey_bleed_guard(root, ("H",))
    _refresh_mode()

    root.update_idletasks()
    if auto_close_ms > 0:
        for test_m in ("ai", "narrate", "thought", "whisper"):
            var_mode.set(test_m)
            _refresh_mode()
            root.update_idletasks()
            req_w, req_h = inner.winfo_reqwidth() + 4, inner.winfo_reqheight() + 4
            if req_w > W or req_h > H:
                print(f"[GEOM ERR] mj_dialog ({test_m}) overflow: req={req_w}x{req_h} > {W}x{H}")
                sys.exit(2)
        root.after(auto_close_ms, root.destroy)
    else:
        _bring_popup_over_skyrim(root, ent_main)
        root.after(60, lambda: _bring_popup_over_skyrim(root, ent_main))
    root.mainloop()


def hotkey_watcher_loop(state: CoopState, stop_event: threading.Event):
    """Surveille Shift+G (jet de d20) et Shift+H (Menu Rapide MJ) directement depuis Skyrim."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    try:
        if not ctypes.windll.shell32.IsUserAnAdmin():
            print("[HOTKEY WARN] Le demon ne tourne PAS en Administrateur : si Skyrim Together tourne en Admin, Windows (UIPI) bloquera Shift+G / Shift+H par-dessus le jeu !")
    except Exception:
        pass
    was_dice_down = False
    was_mj_down = False
    last_trigger_ts = 0.0
    while not stop_event.is_set():
        try:
            dice_hk_raw = str(state.cfg.get("dice_hotkey", "Shift+G") or "Shift+G").strip()
            mj_hk_raw = str(state.cfg.get("mj_hotkey", "Shift+H") or "Shift+H").strip()
            dice_spec = parse_hotkey_spec(dice_hk_raw)
            mj_spec = parse_hotkey_spec(mj_hk_raw)
            if not dice_spec and not mj_spec:
                was_dice_down = False
                was_mj_down = False
                time.sleep(0.25)
                continue

            dice_down = _is_hotkey_pressed(user32, dice_spec) if dice_spec else False
            mj_down = _is_hotkey_pressed(user32, mj_spec) if mj_spec else False

            now = time.time()
            if dice_down and not was_dice_down and (now - last_trigger_ts > 0.7):
                if _is_skyrim_foreground():
                    last_trigger_ts = now
                    nearest_npc = _detect_nearest_npc_15m(state.cfg)
                    skill = str(state.cfg.get("dice_hotkey_skill", "Persuasion") or "Persuasion")
                    me_p = str(read_live_strings(state.cfg).get("local_player") or state.cfg.get("player_name") or "Aventurier").strip()
                    my_sh = state.get_jdr_sheet(me_p)
                    bonus = int((my_sh.get("skills") or {}).get(skill, state.cfg.get("dice_hotkey_bonus", 0)) or 0)
                    print(f"[HOTKEY {dice_hk_raw}] Ouverture fenetre d20 en jeu (cible={nearest_npc or 'aucune'})")
                    spawn_dice_dialog_async(state.cfg, nearest_npc, skill, bonus, sheet=my_sh)

            elif mj_down and not was_mj_down and (now - last_trigger_ts > 0.7):
                if _is_skyrim_foreground():
                    last_trigger_ts = now
                    nearest_npc = _detect_nearest_npc_15m(state.cfg)
                    print(f"[HOTKEY {mj_hk_raw}] Ouverture Menu Rapide MJ en jeu (PNJ proche={nearest_npc or 'aucun'})")
                    spawn_mj_dialog_async(state, nearest_npc)

            was_dice_down = dice_down
            was_mj_down = mj_down
        except Exception:
            pass
        time.sleep(0.04)


def main():
    _setup_file_logging()
    cfg = load_config()
    state = CoopState(cfg)
    stop_event = threading.Event()

    listen_host = str(cfg.get("listen_host", "127.0.0.1") or "127.0.0.1")
    if is_relay_mode(cfg) and listen_host in ("0.0.0.0", "::") and not _auth_token(cfg):
        listen_host = "127.0.0.1"
        print("[SECURITE] Mode Salon V2 actif sans auth_token : ecoute restreinte a 127.0.0.1 (port ferme au reseau)")
    elif listen_host in ("0.0.0.0", "::") and not _auth_token(cfg):
        print("[SECURITE] Ecoute sur toutes les interfaces SANS auth_token : le port 8765 est ouvert a tous")
        print("          -> definis 'auth_token' dans config.json (identique sur tous les PC) ou 'listen_host' = 127.0.0.1")
    # Lie le socket HTTP local AVANT de lancer les threads relais/watchers pour eviter toute course au demarrage
    server = http.server.ThreadingHTTPServer(
        (listen_host, int(cfg.get("listen_port", 8765))),
        make_handler(state),
    )

    t_outbox = threading.Thread(target=outbox_worker_loop, args=(state, stop_event), daemon=True)
    t_outbox.start()
    t = threading.Thread(target=db_watcher_loop, args=(state, stop_event), daemon=True)
    t.start()
    t2 = threading.Thread(target=overlay_watcher_loop, args=(state, stop_event), daemon=True)
    t2.start()
    t_hk = threading.Thread(target=hotkey_watcher_loop, args=(state, stop_event), daemon=True)
    t_hk.start()
    if is_relay_mode(state.cfg):
        t3 = threading.Thread(target=relay_poll_loop, args=(state, stop_event), daemon=True)
        t3.start()
    else:
        if bool(state.cfg.get("send_network_audio", False)):
            threading.Timer(2.0, lambda: broadcast_my_voice_async(state.cfg)).start()

    print(f"[READY] SkyrimNet Together Bridge actif sur http://127.0.0.1:{cfg.get('listen_port', 8765)}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop_event.set()
        server.shutdown()


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--subtitle-overlay":
        p_pid = int(sys.argv[2]) if len(sys.argv) >= 3 and sys.argv[2].isdigit() else 0
        auto_ms = int(sys.argv[4]) if len(sys.argv) >= 5 and sys.argv[3] == "--auto-close-ms" else 0
        run_subtitle_overlay_window(parent_pid=p_pid, auto_close_ms=auto_ms)
        sys.exit(0)
    if len(sys.argv) >= 3 and sys.argv[1] == "--dice-overlay":
        run_dice_overlay_window(sys.argv[2], mute_sfx=("--mute" in sys.argv[3:]))
        sys.exit(0)
    if len(sys.argv) >= 3 and sys.argv[1] == "--dice-dialog":
        auto_ms = int(sys.argv[4]) if len(sys.argv) >= 5 and sys.argv[3] == "--auto-close-ms" else 0
        run_dice_dialog_window(sys.argv[2], auto_close_ms=auto_ms)
        sys.exit(0)
    if len(sys.argv) >= 3 and sys.argv[1] == "--mj-dialog":
        auto_ms = int(sys.argv[4]) if len(sys.argv) >= 5 and sys.argv[3] == "--auto-close-ms" else 0
        run_mj_dialog_window(sys.argv[2], auto_close_ms=auto_ms)
        sys.exit(0)
    main()
