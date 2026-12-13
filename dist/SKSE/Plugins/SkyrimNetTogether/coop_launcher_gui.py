"""
SkyrimNet Together Bridge - Logiciel Lanceur & Configurateur Coop JDR (v1.2)
Interface graphique autonome (tkinter + stdlib, zero dependance externe) :
  - Configuration visuelle de config.json (plus besoin d'editer du JSON)
  - Detection auto IP LAN & Tailscale + test de connexion vers les amis (multi-joueurs)
  - Selecteur de dossier MO2 overwrite + ouverture Pare-feu Windows en 1 clic
  - Demarrage / Arret integre de bridge_daemon.py + statut temps reel (:8765 / :8080 / joueurs)
  - Fil de discussion JDR en direct + Lore mondial + Relais Option B + Outils MJ
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DAEMON_SCRIPT = os.path.join(BASE_DIR, "bridge_daemon.py")

BG = "#0f1218"
CARD = "#191e29"
INPUT_BG = "#10141d"
FG = "#e5e7eb"
MUTED = "#9ca3af"
ACCENT = "#2563eb"
GREEN = "#10b981"
RED = "#ef4444"
AMBER = "#f59e0b"


def detect_local_ips():
    lan_ip = "Introuvable"
    tailscale_ip = "Non installe"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        lan_ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["ipconfig"], text=True, errors="ignore", creationflags=0x08000000
        )
        for m in re.finditer(r"100\.\d{1,3}\.\d{1,3}\.\d{1,3}", out):
            tailscale_ip = m.group(0)
            break
    except Exception:
        pass
    return lan_ip, tailscale_ip


def normalize_peer_url(raw):
    s = raw.strip()
    if not s:
        return ""
    if not s.startswith("http://") and not s.startswith("https://"):
        s = "http://" + s
    # Ajoute :8765 si aucun port n'est specifie
    after_scheme = s.split("://", 1)[1].rstrip("/")
    if ":" not in after_scheme:
        s = s.rstrip("/") + ":8765"
    return s.rstrip("/")


AUTH_TOKEN = ""  # renseigne par le GUI apres chargement de config.json


def _auth_headers(extra=None):
    h = dict(extra or {})
    if AUTH_TOKEN:
        h["X-Coop-Token"] = AUTH_TOKEN
    return h


def http_get_json(url, timeout=1.5):
    req = urllib.request.Request(url, headers=_auth_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def http_post_json(url, payload, timeout=3.0):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers=_auth_headers({"Content-Type": "application/json"}), method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", errors="ignore"))


def load_config():
    default = {
        "role": "host",
        "sync_mode": "option_a",
        "player_name": "Aventurier",
        "player_description": "Aventurier voyageant avec son groupe.",
        "peer_url": "",
        "peer_urls": [],
        "listen_host": "0.0.0.0",
        "listen_port": 8765,
        "skyrimnet_url": "http://127.0.0.1:8080",
        "skyrimnet_overwrite_dir": "",
        "storage_util_dir": "",
        "play_remote_audio": True,
        "poll_interval_sec": 0.6,
        "max_shared_history": 15,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            default.update(loaded)
        except Exception:
            pass
    return default


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


class CoopLauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SkyrimNet Together — Lanceur Coop JDR")
        self.root.geometry("940x760")
        self.root.minsize(840, 680)
        self.root.configure(bg=BG)

        self.cfg = load_config()
        global AUTH_TOKEN
        AUTH_TOKEN = str(self.cfg.get("auth_token", "") or "").strip()
        self.daemon_proc = None
        self.running = True
        self.last_detected_remote = ""

        self._setup_styles()
        self._build_ui()
        self._load_cfg_into_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        threading.Thread(target=self._poll_status_loop, daemon=True).start()
        self._prewarm_relay_async()

    def _prewarm_relay_async(self):
        """Reveille silencieusement le serveur V2 (ex: Render.com gratuit en veille) des l'ouverture
        du lanceur, pour qu'il soit deja chaud (< 20 ms) avant meme le lancement de Skyrim."""
        if str(self.cfg.get("transport_mode", "p2p")) != "relay":
            return
        rurl = str(self.cfg.get("relay_url", "")).strip().rstrip("/")
        if not rurl:
            return

        def _wake():
            try:
                req = urllib.request.Request(f"{rurl}/health")
                with urllib.request.urlopen(req, timeout=45.0) as r:
                    r.read()
            except Exception:
                pass

        threading.Thread(target=_wake, daemon=True).start()

    def _setup_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=CARD,
            foreground=MUTED,
            padding=(16, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT)],
            foreground=[("selected", "#ffffff")],
        )
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TLabel", background=CARD, foreground=FG, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=BG, foreground="#93c5fd", font=("Segoe UI", 16, "bold"))
        style.configure("H2.TLabel", background=CARD, foreground="#bfdbfe", font=("Segoe UI", 11, "bold"))
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))

    def _make_btn(self, parent, text, cmd, bg=ACCENT, fg="#ffffff", width=None):
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=bg,
            activeforeground=fg,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=6,
            cursor="hand2",
        )
        if width:
            b.configure(width=width)
        return b

    def _make_entry(self, parent, width=40):
        return tk.Entry(
            parent,
            bg=INPUT_BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#374151",
            highlightcolor=ACCENT,
            font=("Segoe UI", 10),
            width=width,
        )

    def _build_ui(self):
        # Header
        hdr = tk.Frame(self.root, bg=BG, padx=16, pady=12)
        hdr.pack(fill="x")
        tk.Label(
            hdr,
            text="SkyrimNet Together — Lanceur Coop JDR",
            bg=BG,
            fg="#93c5fd",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")

        badges = tk.Frame(hdr, bg=BG)
        badges.pack(side="right")
        self.badge_bridge = self._make_badge(badges, "Passerelle :8765", RED)
        self.badge_sn = self._make_badge(badges, "SkyrimNet :8080", RED)
        self.badge_players = self._make_badge(badges, "Joueurs: 0", MUTED)

        # Tabs
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=14, pady=(0, 14))

        self.tab_dash = tk.Frame(self.nb, bg=BG)
        self.tab_cfg = tk.Frame(self.nb, bg=BG)
        self.tab_jdr = tk.Frame(self.nb, bg=BG)
        self.tab_mj = tk.Frame(self.nb, bg=BG)

        self.nb.add(self.tab_dash, text="  Tableau de Bord  ")
        self.nb.add(self.tab_cfg, text="  Configuration & Réseau  ")
        self.nb.add(self.tab_jdr, text="  JDR & Dés  ")
        self.nb.add(self.tab_mj, text="  🧙 Maître du Jeu IA  ")

        self._build_tab_dashboard()
        self._build_tab_config()
        self._build_tab_jdr()
        self._build_tab_mj_ai()

    def _make_badge(self, parent, text, color):
        lbl = tk.Label(
            parent,
            text="● " + text,
            bg=CARD,
            fg=color,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
        )
        lbl.pack(side="left", padx=4)
        return lbl

    # ---------------- TAB 1 : DASHBOARD ----------------
    def _build_tab_dashboard(self):
        p = self.tab_dash
        top = tk.Frame(p, bg=CARD, padx=16, pady=14)
        top.pack(fill="x", padx=8, pady=8)

        tk.Label(top, text="Contrôle de la Passerelle", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 12, "bold")).pack(anchor="w")
        btn_row = tk.Frame(top, bg=CARD)
        btn_row.pack(fill="x", pady=(10, 4))

        self.btn_toggle_daemon = self._make_btn(btn_row, "▶  DÉMARRER LA PASSERELLE", self.toggle_daemon, bg=GREEN)
        self.btn_toggle_daemon.pack(side="left", padx=(0, 8))

        self._make_btn(btn_row, "🌐 Dashboard (:8765)", lambda: webbrowser.open(f"http://127.0.0.1:{self.cfg.get('listen_port', 8765)}"), bg="#374151").pack(side="left", padx=4)
        self._make_btn(btn_row, "🧠 SkyrimNet (:8080)", lambda: webbrowser.open(self.cfg.get("skyrimnet_url", "http://127.0.0.1:8080")), bg="#374151").pack(side="left", padx=4)
        self._make_btn(btn_row, "🔌 Tester amis", self.test_peers_async, bg=ACCENT).pack(side="left", padx=4)
        self._make_btn(btn_row, "🔄 MAJ GitHub", self.update_from_github_async, bg="#0891b2").pack(side="left", padx=4)

        self.lbl_peer_test = tk.Label(top, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 9))
        self.lbl_peer_test.pack(anchor="w", pady=(6, 0))

        # Live players card
        pl_card = tk.Frame(p, bg=CARD, padx=16, pady=12)
        pl_card.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(pl_card, text="Joueurs détectés en jeu (Skyrim Together)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.lbl_live_players = tk.Label(
            pl_card,
            text="En attente du jeu...",
            bg=INPUT_BG,
            fg=FG,
            justify="left",
            anchor="w",
            font=("Consolas", 10),
            padx=10,
            pady=8,
        )
        self.lbl_live_players.pack(fill="x", pady=(6, 0))

        # Logs card
        log_card = tk.Frame(p, bg=CARD, padx=16, pady=12)
        log_card.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tk.Label(log_card, text="Journal de la Passerelle en direct", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.log_box = scrolledtext.ScrolledText(
            log_card, bg=INPUT_BG, fg="#d1d5db", font=("Consolas", 9), relief="flat", height=12
        )
        self.log_box.pack(fill="both", expand=True, pady=(6, 0))
        self._log("Lanceur prêt. Clique sur 'DÉMARRER LA PASSERELLE' (ou configure tes IP dans l'onglet Configuration).")

    # ---------------- TAB 2 : CONFIG & RESEAU ----------------
    def _build_tab_config(self):
        p = self.tab_cfg

        # IPs card
        ip_card = tk.Frame(p, bg=CARD, padx=16, pady=12)
        ip_card.pack(fill="x", padx=8, pady=8)
        tk.Label(ip_card, text="Tes adresses IP (à donner à tes amis)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        lan_ip, ts_ip = detect_local_ips()
        ip_row = tk.Frame(ip_card, bg=CARD)
        ip_row.pack(fill="x", pady=(6, 0))

        tk.Label(ip_row, text=f"IP Locale (LAN) : {lan_ip}", bg=CARD, fg=FG, font=("Consolas", 10)).pack(side="left", padx=(0, 8))
        self._make_btn(ip_row, "Copier", lambda: self._copy_text(lan_ip), bg="#374151").pack(side="left", padx=(0, 20))

        tk.Label(ip_row, text=f"IP Tailscale : {ts_ip}", bg=CARD, fg=GREEN if ts_ip != "Non installe" else AMBER, font=("Consolas", 10)).pack(side="left", padx=(0, 8))
        if ts_ip != "Non installe":
            self._make_btn(ip_row, "Copier", lambda: self._copy_text(ts_ip), bg="#374151").pack(side="left")

        # Main settings form
        form = tk.Frame(p, bg=CARD, padx=16, pady=12)
        form.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        tk.Label(form, text="Paramètres Coop & JDR", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))

        tk.Label(form, text="Mode de transport :", bg=CARD, fg=FG).grid(row=1, column=0, sticky="w", pady=3)
        self.var_transport = tk.StringVar(value="p2p")
        t_frame = tk.Frame(form, bg=CARD)
        t_frame.grid(row=1, column=1, sticky="w", pady=3)
        tk.Radiobutton(t_frame, text="🌐 V2 Serveur Salon JDR (0 IP, 0 Pare-feu, rattrapage auto)", variable=self.var_transport, value="relay", bg=CARD, fg="#93c5fd", selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 10))
        tk.Radiobutton(t_frame, text="🔗 V1 P2P Direct (Tailscale/LAN)", variable=self.var_transport, value="p2p", bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 9)).pack(side="left")

        # Ligne V2 Serveur Salon
        rel_frame = tk.Frame(form, bg=INPUT_BG, padx=8, pady=5, highlightthickness=1, highlightbackground="#2b3345")
        rel_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(2, 4))
        tk.Label(rel_frame, text="URL Serveur V2 :", bg=INPUT_BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_relay_url = self._make_entry(rel_frame, width=30)
        self.ent_relay_url.pack(side="left", padx=(4, 10))
        tk.Label(rel_frame, text="Salon :", bg=INPUT_BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_relay_room = self._make_entry(rel_frame, width=14)
        self.ent_relay_room.pack(side="left", padx=(4, 10))
        tk.Label(rel_frame, text="Mdp :", bg=INPUT_BG, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_relay_tok = self._make_entry(rel_frame, width=12)
        self.ent_relay_tok.pack(side="left", padx=(4, 0))

        # Role & Mode (compact sur 1 ligne)
        tk.Label(form, text="Rôle & Mode IA :", bg=CARD, fg=FG).grid(row=3, column=0, sticky="w", pady=3)
        self.var_role = tk.StringVar(value="host")
        self.var_mode = tk.StringVar(value="option_a")
        rm_frame = tk.Frame(form, bg=CARD)
        rm_frame.grid(row=3, column=1, sticky="w", pady=3)
        tk.Radiobutton(rm_frame, text="Hôte", variable=self.var_role, value="host", bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD).pack(side="left", padx=(0, 6))
        tk.Radiobutton(rm_frame, text="Client", variable=self.var_role, value="client", bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD).pack(side="left", padx=(0, 14))
        tk.Radiobutton(rm_frame, text="Option A (Chacun SkyrimNet)", variable=self.var_mode, value="option_a", bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD).pack(side="left", padx=(0, 8))
        tk.Radiobutton(rm_frame, text="Option B (Cerveau Unique)", variable=self.var_mode, value="option_b", bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD).pack(side="left")

        tk.Label(form, text="Nom de ton perso :", bg=CARD, fg=FG).grid(row=4, column=0, sticky="w", pady=3)
        self.ent_name = self._make_entry(form, width=36)
        self.ent_name.grid(row=4, column=1, sticky="w", pady=3)

        tk.Label(form, text="IP(s) amis (V1 P2P) :", bg=CARD, fg=FG, justify="left").grid(row=5, column=0, sticky="nw", pady=3)
        self.txt_peers = tk.Text(form, bg=INPUT_BG, fg=FG, insertbackground=FG, height=2, width=48, relief="flat", highlightthickness=1, highlightbackground="#374151", font=("Consolas", 10))
        self.txt_peers.grid(row=5, column=1, sticky="w", pady=3)

        tk.Label(form, text="Dossier MO2 overwrite :", bg=CARD, fg=FG).grid(row=6, column=0, sticky="w", pady=3)
        ov_frame = tk.Frame(form, bg=CARD)
        ov_frame.grid(row=6, column=1, sticky="ew", pady=3)
        self.ent_overwrite = self._make_entry(ov_frame, width=46)
        self.ent_overwrite.pack(side="left", padx=(0, 6))
        self._make_btn(ov_frame, "Parcourir...", self.browse_overwrite, bg="#374151").pack(side="left")

        self.var_pockettts = tk.BooleanVar(value=True)
        tk.Checkbutton(
            form,
            text="Relais vocal PocketTTS automatique (voix PNJ + voix custom amis sans Discord)",
            variable=self.var_pockettts,
            bg=CARD,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD,
            font=("Segoe UI", 9),
        ).grid(row=7, column=0, columnspan=2, sticky="w", pady=3)

        hear_frame = tk.Frame(form, bg=CARD)
        hear_frame.grid(row=8, column=0, columnspan=2, sticky="w", pady=2)
        tk.Label(hear_frame, text="Portée d'écoute (m, 0=illimité) :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.ent_hear = self._make_entry(hear_frame, width=6)
        self.ent_hear.pack(side="left", padx=(0, 14))
        tk.Label(hear_frame, text="Token P2P :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.ent_token = self._make_entry(hear_frame, width=18)
        self.ent_token.pack(side="left")

        # --- Bloc Voix Custom (synchronisee automatiquement a tous les amis !) ---
        v_box = tk.Frame(form, bg=INPUT_BG, padx=10, pady=6, highlightthickness=1, highlightbackground="#2b3345")
        v_box.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(4, 4))
        tk.Label(v_box, text="🎙 Ma Voix Custom (envoyée automatiquement à tous mes amis)", bg=INPUT_BG, fg="#93c5fd", font=("Segoe UI", 10, "bold")).pack(anchor="w")

        v_r1 = tk.Frame(v_box, bg=INPUT_BG)
        v_r1.pack(fill="x", pady=(4, 2))
        self.var_vkind = tk.StringVar(value="none")
        tk.Radiobutton(v_r1, text="Par défaut", variable=self.var_vkind, value="none", bg=INPUT_BG, fg=FG, selectcolor=CARD, activebackground=INPUT_BG).pack(side="left", padx=(0, 10))
        tk.Radiobutton(v_r1, text="Voix Skyrim :", variable=self.var_vkind, value="preset", bg=INPUT_BG, fg=FG, selectcolor=CARD, activebackground=INPUT_BG).pack(side="left")
        self.var_vpreset = tk.StringVar(value="maleeventoned")
        ttk.Combobox(
            v_r1,
            textvariable=self.var_vpreset,
            width=18,
            values=[
                "maleeventoned", "maleyoungeager", "malebrute", "malekhajiit", "maleargonian",
                "maleelfhaughty", "maleslycynical", "malecommander", "malenord",
                "femaleyoungeager", "femaleeventoned", "femalenord", "femalesultry", "dlc1seranavoice",
            ],
        ).pack(side="left", padx=(4, 14))
        tk.Radiobutton(v_r1, text="Fichier .wav cloné (5-15 s) :", variable=self.var_vkind, value="wav", bg=INPUT_BG, fg=FG, selectcolor=CARD, activebackground=INPUT_BG).pack(side="left")

        v_r2 = tk.Frame(v_box, bg=INPUT_BG)
        v_r2.pack(fill="x", pady=(2, 0))
        self.ent_vwav = self._make_entry(v_r2, width=42)
        self.ent_vwav.pack(side="left", padx=(0, 6))
        self._make_btn(v_r2, "📂 Choisir .wav", self.browse_voice_wav, bg="#374151").pack(side="left", padx=(0, 6))
        self._make_btn(v_r2, "🔊 Tester", self.test_my_voice_ui, bg="#7c3aed").pack(side="left", padx=(0, 6))
        self._make_btn(v_r2, "📡 Envoyer aux amis", self.broadcast_my_voice_ui, bg="#0891b2").pack(side="left")

        act_row = tk.Frame(form, bg=CARD)
        act_row.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self._make_btn(act_row, "💾 Sauvegarder la configuration", self.save_ui_config, bg=GREEN).pack(side="left", padx=(0, 8))
        self._make_btn(act_row, "🛡 Ouvrir le Pare-feu Windows (port 8765)", self.open_firewall, bg="#4b5563").pack(side="left", padx=4)

    # ---------------- TAB 3 : JDR & MJ ----------------
    def _build_tab_jdr(self):
        p = self.tab_jdr

        # Live chat feed
        chat_card = tk.Frame(p, bg=CARD, padx=16, pady=8)
        chat_card.pack(fill="both", expand=True, padx=8, pady=(8, 6))
        tk.Label(chat_card, text="Fil de discussion du groupe en direct", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.chat_box = scrolledtext.ScrolledText(
            chat_card, bg=INPUT_BG, fg=FG, font=("Segoe UI", 9), relief="flat", height=7
        )
        self.chat_box.pack(fill="both", expand=True, pady=(4, 0))

        # Optional JDR Dice (d20) card
        dice_card = tk.Frame(p, bg=CARD, padx=14, pady=8)
        dice_card.pack(fill="x", padx=8, pady=(0, 6))
        dhdr = tk.Frame(dice_card, bg=CARD)
        dhdr.pack(fill="x")
        tk.Label(dhdr, text="🎲 Jets de dés JDR (facultatif)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.var_dice_react = tk.BooleanVar(value=True)
        tk.Checkbutton(
            dhdr, text="Faire réagir le PNJ au jet", variable=self.var_dice_react,
            bg=CARD, fg=MUTED, selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 9)
        ).pack(side="right")

        drow = tk.Frame(dice_card, bg=CARD)
        drow.pack(fill="x", pady=(6, 0))
        self.var_skill = tk.StringVar(value="Persuasion")
        ttk.Combobox(
            drow, textvariable=self.var_skill, width=13, state="readonly",
            values=["Persuasion", "Intimidation", "Mensonge", "Charme", "Perception", "Discrétion"]
        ).pack(side="left", padx=(0, 6))
        self.ent_dice_npc = self._make_entry(drow, width=15)
        self.ent_dice_npc.insert(0, "Frodnar")
        self.ent_dice_npc.pack(side="left", padx=(0, 6))
        tk.Label(drow, text="Bonus:", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_dice_bonus = self._make_entry(drow, width=4)
        self.ent_dice_bonus.insert(0, "0")
        self.ent_dice_bonus.pack(side="left", padx=(2, 6))
        self.ent_dice_intent = self._make_entry(drow, width=28)
        self.ent_dice_intent.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._make_btn(drow, "🎲 Lancer d20", self.roll_jdr_d20, bg="#7c3aed").pack(side="left")
        self.lbl_dice_res = tk.Label(dice_card, text="", bg=CARD, fg=AMBER, font=("Segoe UI", 9, "bold"))
        self.lbl_dice_res.pack(anchor="w", pady=(4, 0))

        # Opinions PNJ par joueur (memes champs que le tableau de bord web)
        op_card = tk.Frame(p, bg=CARD, padx=14, pady=8)
        op_card.pack(fill="x", padx=8, pady=(0, 6))
        tk.Label(op_card, text="⚖ Opinion d'un PNJ par joueur (clé stable UUID)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        orow = tk.Frame(op_card, bg=CARD)
        orow.pack(fill="x", pady=(6, 0))
        self.ent_op_npc = self._make_entry(orow, width=14)
        self.ent_op_npc.insert(0, "Hulda")
        self.ent_op_npc.pack(side="left", padx=(0, 6))
        self.ent_op_player = self._make_entry(orow, width=12)
        self.ent_op_player.insert(0, self.cfg.get("player_name", ""))
        self.ent_op_player.pack(side="left", padx=(0, 6))
        tk.Label(orow, text="Δ:", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_op_delta = self._make_entry(orow, width=4)
        self.ent_op_delta.insert(0, "10")
        self.ent_op_delta.pack(side="left", padx=(2, 6))
        self.ent_op_note = self._make_entry(orow, width=26)
        self.ent_op_note.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._make_btn(orow, "⚖ Appliquer", self.send_opinion, bg="#b45309").pack(side="left")
        self.lbl_op_res = tk.Label(op_card, text="", bg=CARD, fg=AMBER, font=("Segoe UI", 9, "bold"))
        self.lbl_op_res.pack(anchor="w", pady=(4, 0))

        # World Lore + MJ Narrator + MJ Thought row
        tools = tk.Frame(p, bg=BG)
        tools.pack(fill="x", padx=8, pady=(0, 6))

        # Narrator & Lore card
        lore_card = tk.Frame(tools, bg=CARD, padx=14, pady=8)
        lore_card.pack(side="left", fill="both", expand=True, padx=(0, 6))
        tk.Label(lore_card, text="🎙 Voix du Narrateur MJ / Lore Mondial (tous les PC)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.ent_lore = self._make_entry(lore_card, width=40)
        self.ent_lore.pack(fill="x", pady=5)
        lbtns = tk.Frame(lore_card, bg=CARD)
        lbtns.pack(fill="x")
        self._make_btn(lbtns, "🎙 Narrateur (Voix + HUD)", self.send_mj_narrate, bg="#0891b2").pack(side="left", padx=(0, 6))
        self._make_btn(lbtns, "📜 Lore seul", self.send_world_lore, bg=GREEN).pack(side="left")

        # MJ Thought card
        mj_card = tk.Frame(tools, bg=CARD, padx=14, pady=8)
        mj_card.pack(side="left", fill="both", expand=True, padx=(6, 0))
        tk.Label(mj_card, text="✨ Maître du Jeu — Pensée secrète PNJ", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        mrow = tk.Frame(mj_card, bg=CARD)
        mrow.pack(fill="x", pady=5)
        self.ent_mj_npc = self._make_entry(mrow, width=14)
        self.ent_mj_npc.insert(0, "Frodnar")
        self.ent_mj_npc.pack(side="left", padx=(0, 6))
        self.ent_mj_thought = self._make_entry(mrow, width=26)
        self.ent_mj_thought.pack(side="left", fill="x", expand=True)
        self._make_btn(mj_card, "✨ Injecter pensée IA", self.send_mj_thought, bg=ACCENT).pack(anchor="w")

        # Option B talk bar
        optb = tk.Frame(p, bg=CARD, padx=14, pady=10)
        optb.pack(fill="x", padx=8, pady=(0, 8))
        tk.Label(optb, text="Parler à un PNJ (Relais Option B)", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        row = tk.Frame(optb, bg=CARD)
        row.pack(fill="x", pady=(6, 0))
        self.ent_b_sender = self._make_entry(row, width=16)
        self.ent_b_sender.pack(side="left", padx=(0, 6))
        self.ent_b_npc = self._make_entry(row, width=16)
        self.ent_b_npc.insert(0, "Frodnar")
        self.ent_b_npc.pack(side="left", padx=(0, 6))
        self.ent_b_msg = self._make_entry(row, width=44)
        self.ent_b_msg.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._make_btn(row, "Envoyer", self.send_optb_talk, bg=ACCENT).pack(side="left")

    # ---------------- TAB 4 : MAITRE DU JEU IA ----------------
    def _build_tab_mj_ai(self):
        p = self.tab_mj

        top = tk.Frame(p, bg=CARD, padx=14, pady=10)
        top.pack(fill="x", padx=8, pady=(8, 6))
        tk.Label(
            top,
            text="🧙 Maître du Jeu IA autonome (lit ta partie, influence les PNJ, crée quêtes & secrets sur tous les PC)",
            bg=CARD,
            fg="#bfdbfe",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")

        qrow = tk.Frame(top, bg=CARD)
        qrow.pack(fill="x", pady=(8, 4))
        self._make_btn(qrow, "🔍 Analyser la partie", self.mj_analyze_game, bg="#374151").pack(side="left", padx=(0, 6))
        self._make_btn(
            qrow,
            "🗺 Créer une quête locale",
            lambda: self._mj_quick_order("Crée une quête d'enquête ou d'aventure captivante adaptée au lieu actuel et aux PNJ proches, avec des secrets cachés."),
            bg=ACCENT,
        ).pack(side="left", padx=4)
        self._make_btn(
            qrow,
            "🎭 Intentions secrètes PNJ",
            lambda: self._mj_quick_order("Mets à jour les PNJ proches : donne-leur des intentions secrètes, alliances ou trahisons possibles selon ce qui vient de se passer."),
            bg="#7c3aed",
        ).pack(side="left", padx=4)
        self._make_btn(
            qrow,
            "⚡ Déclencher un événement",
            lambda: self._mj_quick_order("Déclenche un événement imprévu immédiat : pousse un PNJ proche à venir aborder le groupe avec une urgence ou une révélation."),
            bg="#0891b2",
        ).pack(side="left", padx=4)

        opt_row = tk.Frame(top, bg=CARD)
        opt_row.pack(fill="x", pady=(6, 0))
        tk.Label(opt_row, text="Modèle MJ (OpenRouter) :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.var_mj_model = tk.StringVar(value=self.cfg.get("mj_model", "deepseek/deepseek-v3.2"))
        ttk.Combobox(
            opt_row,
            textvariable=self.var_mj_model,
            width=30,
            values=[
                "anthropic/claude-sonnet-4",
                "anthropic/claude-3.7-sonnet",
                "deepseek/deepseek-v3.2",
                "google/gemini-2.5-pro",
                "google/gemma-4-31b-it",
                "openai/gpt-4.1",
            ],
        ).pack(side="left", padx=(0, 14))
        self.var_mj_nospoiler = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_row,
            text="🙈 Sans Spoiler",
            variable=self.var_mj_nospoiler,
            bg=CARD,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 10))
        self.var_mj_voice = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_row,
            text="🎙 Voix Narrateur",
            variable=self.var_mj_voice,
            bg=CARD,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD,
            font=("Segoe UI", 9),
        ).pack(side="left")

        # Conversation / Journal MJ
        out_card = tk.Frame(p, bg=CARD, padx=14, pady=10)
        out_card.pack(fill="both", expand=True, padx=8, pady=(0, 6))
        tk.Label(out_card, text="Réponses & Actions du Maître du Jeu IA", bg=CARD, fg="#bfdbfe", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.mj_out_box = scrolledtext.ScrolledText(
            out_card, bg=INPUT_BG, fg=FG, font=("Segoe UI", 10), relief="flat", wrap="word", height=12
        )
        self.mj_out_box.pack(fill="both", expand=True, pady=(6, 0))
        self.mj_out_box.insert("end", "🧙 MJ IA prêt. Donne-moi un ordre ci-dessous (ex: 'Crée une intrigue à Rivebois, certains habitants cachent un secret, ne me spoil pas').\n\n")

        # Input bar
        inp = tk.Frame(p, bg=CARD, padx=14, pady=10)
        inp.pack(fill="x", padx=8, pady=(0, 8))
        self.ent_mj_order = self._make_entry(inp, width=65)
        self.ent_mj_order.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.ent_mj_order.bind("<Return>", lambda e: self.send_mj_ai_order())
        self.btn_mj_send = self._make_btn(inp, "▶ Envoyer au MJ IA", self.send_mj_ai_order, bg=GREEN)
        self.btn_mj_send.pack(side="left")

    def _mj_append(self, text):
        self.mj_out_box.insert("end", text + "\n")
        self.mj_out_box.see("end")

    def _mj_quick_order(self, prompt):
        self.ent_mj_order.delete(0, "end")
        self.ent_mj_order.insert(0, prompt)
        self.send_mj_ai_order()

    def mj_analyze_game(self):
        port = self.cfg.get("listen_port", 8765)
        def _w():
            try:
                res = http_post_json(f"http://127.0.0.1:{port}/mj-context", {}, timeout=5.0)
                c = res.get("context", {})
                npcs = ", ".join(n["name"] for n in c.get("nearby_npcs", [])[:12]) or "Aucun détecté"
                bios = ", ".join(c.get("existing_bio_files", [])[:10]) or "Aucune"
                txt = (
                    f"🔍 ÉTAT EN DIRECT DE LA PARTIE :\n"
                    f"  • Joueurs : {c.get('players_live') or 'Jeu non lancé'}\n"
                    f"  • PNJ proches : {npcs}\n"
                    f"  • Dialogues récents en base : {len(c.get('recent_dialogues', []))} | Souvenirs : {len(c.get('recent_memories', []))}\n"
                    f"  • Bios MJ actives : {bios}\n"
                )
                self.root.after(0, self._mj_append, txt)
            except Exception as e:
                self.root.after(0, self._mj_append, f"❌ Démarre d'abord la passerelle ({e})\n")
        threading.Thread(target=_w, daemon=True).start()

    def send_mj_ai_order(self):
        order = self.ent_mj_order.get().strip()
        if not order:
            return
        self.ent_mj_order.delete(0, "end")
        self._mj_append(f"🧑 Toi : {order}")
        self._mj_append("⏳ Le Maître du Jeu IA analyse la partie et prépare la suite en coulisses...")
        self.btn_mj_send.configure(state="disabled")

        port = self.cfg.get("listen_port", 8765)
        no_spoiler = bool(self.var_mj_nospoiler.get())
        speak_narr = bool(self.var_mj_voice.get())
        mj_model = self.var_mj_model.get().strip() or "deepseek/deepseek-v3.2"
        if mj_model != self.cfg.get("mj_model"):
            self.cfg["mj_model"] = mj_model
            save_config(self.cfg)

        def _w():
            try:
                res = http_post_json(
                    f"http://127.0.0.1:{port}/mj-ai",
                    {"order": order, "no_spoiler": no_spoiler, "speak_narrator": speak_narr, "model": mj_model},
                    timeout=60.0,
                )
                if not res.get("ok"):
                    msg = f"❌ Erreur MJ IA : {res.get('error', 'Inconnue')}\n"
                else:
                    ap = res.get("applied", {})
                    stats = f"[Appliqué sur tous les PC : {ap.get('lore',0)} lore, {ap.get('thoughts',0)} pensées PNJ, {ap.get('bios',0)} bios, quête={'OUI' if ap.get('quest') else 'non'}, narrateur={'OUI' if ap.get('narrator') else 'non'}]"
                    msg = f"🧙 MJ IA : {res.get('public_summary', '')}\n{stats}\n"
                    if res.get("gm_notes"):
                        msg += f"📋 Notes MJ (spoilers) :\n{res['gm_notes']}\n"
                self.root.after(0, self._mj_append, msg)
            except Exception as e:
                self.root.after(0, self._mj_append, f"❌ Erreur connexion passerelle : {e}\n")
            finally:
                self.root.after(0, lambda: self.btn_mj_send.configure(state="normal"))

        threading.Thread(target=_w, daemon=True).start()

    # ---------------- LOGIC ----------------
    def _log(self, msg):
        ts = time.strftime("%H:%M:%S")
        self.log_box.insert("end", f"[{ts}] {msg}\n")
        self.log_box.see("end")

    def _copy_text(self, txt):
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self._log(f"Copié dans le presse-papiers : {txt}")

    def _load_cfg_into_ui(self):
        if hasattr(self, "var_transport"):
            self.var_transport.set(str(self.cfg.get("transport_mode", "p2p")))
            self.ent_relay_url.delete(0, "end")
            self.ent_relay_url.insert(0, str(self.cfg.get("relay_url", "http://127.0.0.1:8770")))
            self.ent_relay_room.delete(0, "end")
            self.ent_relay_room.insert(0, str(self.cfg.get("relay_room", "tamriel-coop")))
            self.ent_relay_tok.delete(0, "end")
            self.ent_relay_tok.insert(0, str(self.cfg.get("relay_token", self.cfg.get("auth_token", ""))))
        self.var_role.set(self.cfg.get("role", "host"))
        self.var_mode.set(self.cfg.get("sync_mode", "option_a"))
        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, self.cfg.get("player_name", "Maxence"))

        peers = []
        for u in self.cfg.get("peer_urls", []):
            if u and u not in peers:
                peers.append(u)
        single = self.cfg.get("peer_url", "")
        if single and single not in peers:
            peers.append(single)
        self.txt_peers.delete("1.0", "end")
        self.txt_peers.insert("1.0", "\n".join(peers))

        ov = self.cfg.get("skyrimnet_overwrite_dir", "")
        # Remonte jusqu'au dossier "overwrite" parent pour simplifier l'affichage
        m = re.split(r"\\SKSE\\Plugins\\SkyrimNet$", ov, flags=re.IGNORECASE)
        base_ov = m[0] if len(m) > 1 else ov
        self.ent_overwrite.delete(0, "end")
        self.ent_overwrite.insert(0, base_ov)
        self.var_pockettts.set(bool(self.cfg.get("play_remote_audio", True)))
        if hasattr(self, "ent_hear"):
            self.ent_hear.delete(0, "end")
            self.ent_hear.insert(0, str(self.cfg.get("hear_distance_m", 20)))
        if hasattr(self, "ent_token"):
            self.ent_token.delete(0, "end")
            self.ent_token.insert(0, str(self.cfg.get("auth_token", "")))
        if hasattr(self, "ent_op_player"):
            self.ent_op_player.delete(0, "end")
            self.ent_op_player.insert(0, str(self.cfg.get("player_name", "")))
        my_v = self.cfg.get("my_voice") or {}
        if hasattr(self, "var_vkind"):
            k = my_v.get("kind", "none")
            self.var_vkind.set(k if k in ("preset", "wav") else "none")
            if my_v.get("voice_id"):
                self.var_vpreset.set(my_v["voice_id"])
            self.ent_vwav.delete(0, "end")
            if my_v.get("wav_path"):
                self.ent_vwav.insert(0, my_v["wav_path"])

    def browse_voice_wav(self):
        fp = filedialog.askopenfilename(
            title="Choisis un extrait vocal .wav (5 à 15 secondes de voix claire, <= 4 Mo)",
            filetypes=[("Fichier audio WAV", "*.wav")],
        )
        if fp:
            fp = os.path.normpath(fp)
            self.ent_vwav.delete(0, "end")
            self.ent_vwav.insert(0, fp)
            self.var_vkind.set("wav")

    def _current_ui_voice_profile(self) -> dict:
        k = self.var_vkind.get() if hasattr(self, "var_vkind") else "none"
        if k == "preset":
            return {"kind": "preset", "voice_id": self.var_vpreset.get().strip() or "maleeventoned"}
        if k == "wav":
            return {"kind": "wav", "wav_path": self.ent_vwav.get().strip()}
        return {"kind": "none"}

    def test_my_voice_ui(self):
        prof = self._current_ui_voice_profile()
        if prof.get("kind") == "wav" and not os.path.isfile(prof.get("wav_path", "")):
            messagebox.showwarning("Fichier .wav manquant", "Sélectionne d'abord un fichier .wav valide.")
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(f"http://127.0.0.1:{port}/test-voice", {"profile": prof})
            self._log(f"[VOIX CUSTOM] Test PocketTTS lancé ({prof.get('kind')}) — Skyrim doit être lancé pour entendre.")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle (et Skyrim).\n({e})")

    def broadcast_my_voice_ui(self):
        self.cfg["my_voice"] = self._current_ui_voice_profile()
        save_config(self.cfg)
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(f"http://127.0.0.1:{port}/broadcast-my-voice", {})
            self._log("[VOIX CUSTOM] Ta voix a été envoyée à tous tes amis connectés !")
            messagebox.showinfo("Voix partagée", "Ta voix custom a été envoyée à tous tes amis !")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Sauvegardé localement. Démarre la passerelle pour l'envoyer aux amis.\n({e})")

    def browse_overwrite(self):
        d = filedialog.askdirectory(title="Sélectionne le dossier 'overwrite' de ton Mod Organizer 2")
        if d:
            d = os.path.normpath(d)
            self.ent_overwrite.delete(0, "end")
            self.ent_overwrite.insert(0, d)

    def save_ui_config(self):
        raw_peers = self.txt_peers.get("1.0", "end").splitlines()
        peers = [normalize_peer_url(x) for x in raw_peers if x.strip()]
        peers = [p for p in peers if p]

        base_ov = self.ent_overwrite.get().strip().rstrip("\\/")
        if base_ov and os.path.isdir(os.path.join(base_ov, "overwrite")) and not base_ov.lower().endswith("overwrite"):
            base_ov = os.path.join(base_ov, "overwrite")
        if base_ov.lower().endswith("\\skse\\plugins\\skyrimnet"):
            sn_ov = base_ov
            su_ov = re.sub(r"\\SkyrimNet$", r"\\StorageUtilData", base_ov, flags=re.IGNORECASE)
        elif base_ov:
            # L'utilisateur choisit souvent la racine MO2 au lieu du dossier "overwrite".
            # On detecte automatiquement : si <base>\SKSE\Plugins\SkyrimNet n'existe pas mais
            # <base>\overwrite\SKSE\Plugins\SkyrimNet existe, on ajoute "overwrite".
            cand = os.path.join(base_ov, "SKSE", "Plugins", "SkyrimNet")
            if not os.path.isdir(cand):
                alt_base = os.path.join(base_ov, "overwrite")
                alt = os.path.join(alt_base, "SKSE", "Plugins", "SkyrimNet")
                if os.path.isdir(alt):
                    self._log("Dossier 'overwrite' detecte automatiquement : " + alt_base)
                    base_ov = alt_base
                    cand = alt
            sn_ov = cand
            su_ov = os.path.join(base_ov, "SKSE", "Plugins", "StorageUtilData")
        else:
            sn_ov = self.cfg.get("skyrimnet_overwrite_dir", "")
            su_ov = self.cfg.get("storage_util_dir", "")

        if hasattr(self, "var_transport"):
            self.cfg["transport_mode"] = self.var_transport.get()
            self.cfg["relay_url"] = self.ent_relay_url.get().strip().rstrip("/")
            self.cfg["relay_room"] = self.ent_relay_room.get().strip().lower()
            self.cfg["relay_token"] = self.ent_relay_tok.get().strip()
        self.cfg["role"] = self.var_role.get()
        self.cfg["sync_mode"] = self.var_mode.get()
        self.cfg["player_name"] = self.ent_name.get().strip() or "Aventurier"
        self.cfg["peer_urls"] = peers
        self.cfg["peer_url"] = peers[0] if peers else ""
        self.cfg["skyrimnet_overwrite_dir"] = sn_ov
        self.cfg["storage_util_dir"] = su_ov
        self.cfg["play_remote_audio"] = bool(self.var_pockettts.get())
        if hasattr(self, "ent_hear"):
            try:
                self.cfg["hear_distance_m"] = max(0.0, float(self.ent_hear.get().strip() or 20))
            except ValueError:
                self.cfg["hear_distance_m"] = 20.0
        if hasattr(self, "ent_token"):
            self.cfg["auth_token"] = self.ent_token.get().strip()
        if hasattr(self, "var_vkind"):
            self.cfg["my_voice"] = self._current_ui_voice_profile()
        global AUTH_TOKEN
        AUTH_TOKEN = str(self.cfg.get("auth_token", "") or "").strip()

        save_config(self.cfg)
        self._load_cfg_into_ui()
        self._log(f"Configuration sauvegardée ({len(peers)} ami(s), mode {self.cfg['sync_mode']}).")
        if self.daemon_proc and self.daemon_proc.poll() is None:
            self._log("Redémarrage automatique de la passerelle pour appliquer les changements...")
            self.stop_daemon()
            self.start_daemon()
        else:
            messagebox.showinfo("Sauvegardé", "Configuration enregistrée avec succès !")

    def open_firewall(self):
        import base64
        port = int(self.cfg.get("listen_port", 8765))
        rule_name = f"SkyrimNet_Together_Bridge_{port}"
        ps_script = (
            f"Remove-NetFirewallRule -DisplayName '{rule_name}' -ErrorAction SilentlyContinue; "
            f"New-NetFirewallRule -DisplayName '{rule_name}' -Direction Inbound -Protocol TCP -LocalPort {port} -Action Allow -Profile Any | Out-Null; "
            f"Write-Host 'OK: Port TCP {port} ouvert dans le Pare-feu Windows.'"
        )
        enc = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
        try:
            subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", f"Start-Process powershell -ArgumentList '-NoProfile -EncodedCommand {enc}' -Verb RunAs"],
                creationflags=0x08000000,
            )
            self._log(f"Ouverture du port TCP {port} dans le Pare-feu Windows demandée (valide la fenêtre UAC).")
        except Exception as e:
            messagebox.showerror("Erreur Pare-feu", str(e))

    def toggle_daemon(self):
        if self.daemon_proc and self.daemon_proc.poll() is None:
            self.stop_daemon()
        else:
            self.start_daemon()

    def start_daemon(self):
        if self.daemon_proc and self.daemon_proc.poll() is None:
            return
        try:
            self.daemon_proc = subprocess.Popen(
                [sys.executable, "-u", DAEMON_SCRIPT],
                cwd=BASE_DIR,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=0x08000000,
            )
            self.btn_toggle_daemon.configure(text="⏹  ARRÊTER LA PASSERELLE", bg=RED)
            self._log("Démarrage de bridge_daemon.py...")
            threading.Thread(target=self._read_daemon_output, daemon=True).start()
        except Exception as e:
            self._log(f"Erreur démarrage : {e}")

    def stop_daemon(self):
        if self.daemon_proc and self.daemon_proc.poll() is None:
            self.daemon_proc.terminate()
            try:
                self.daemon_proc.wait(timeout=3)
            except Exception:
                self.daemon_proc.kill()
        self.daemon_proc = None
        self.btn_toggle_daemon.configure(text="▶  DÉMARRER LA PASSERELLE", bg=GREEN)
        self._log("Passerelle arrêtée.")

    def _read_daemon_output(self):
        proc = self.daemon_proc
        if not proc or not proc.stdout:
            return
        for line in proc.stdout:
            if not self.running:
                break
            line = line.rstrip()
            if line:
                self.root.after(0, self._log, line)

    def test_peers_async(self):
        self.lbl_peer_test.configure(text="Test en cours...", fg=AMBER)
        threading.Thread(target=self._test_peers_worker, daemon=True).start()

    def update_from_github_async(self):
        self.lbl_peer_test.configure(text="Téléchargement des mises à jour depuis GitHub...", fg=AMBER)
        threading.Thread(target=self._update_from_github_worker, daemon=True).start()

    def _update_from_github_worker(self):
        base_url = "https://raw.githubusercontent.com/maxigusto/skyrimnet-coop/main"
        targets = [
            ("src/daemon/bridge_daemon.py", os.path.join(BASE_DIR, "bridge_daemon.py"), "py"),
            ("src/daemon/coop_launcher_gui.py", os.path.join(BASE_DIR, "coop_launcher_gui.py"), "py"),
        ]
        # Si le lanceur est dans le mod MO2, met aussi a jour SNTB_Controller.pex automatiquement !
        mo2_scripts = os.path.normpath(os.path.join(BASE_DIR, "..", "..", "..", "Scripts"))
        if os.path.isdir(mo2_scripts):
            targets.append(("dist/Scripts/SNTB_Controller.pex", os.path.join(mo2_scripts, "SNTB_Controller.pex"), "pex"))

        updated = []
        errors = []
        for rel_url, dest_path, kind in targets:
            try:
                req = urllib.request.Request(f"{base_url}/{rel_url}", headers={"Cache-Control": "no-cache"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    raw = r.read()
                if kind == "py":
                    txt = raw.decode("utf-8")
                    compile(txt, os.path.basename(dest_path), "exec")
                elif kind == "pex":
                    if len(raw) < 16 or raw[:4] != b"\xFA\x57\xC0\xDE":
                        raise ValueError("Magic PEX invalide")
                old = open(dest_path, "rb").read() if os.path.exists(dest_path) else b""
                if raw != old:
                    with open(dest_path, "wb") as f:
                        f.write(raw)
                    updated.append(os.path.basename(dest_path))
            except Exception as e:
                errors.append(f"{os.path.basename(dest_path)}: {e}")

        def _done():
            if errors:
                self.lbl_peer_test.configure(text="⚠ MAJ partielle : " + " | ".join(errors), fg=RED)
                self._log("[MAJ GITHUB] Erreurs : " + "; ".join(errors))
            elif updated:
                msg = f"✅ Mis à jour depuis GitHub : {', '.join(updated)} (relance le lanceur pour appliquer)."
                self.lbl_peer_test.configure(text=msg, fg=GREEN)
                self._log("[MAJ GITHUB] " + msg)
                messagebox.showinfo("Mise à jour terminée", msg + "\n\nTon config.json n'a pas été modifié.")
            else:
                self.lbl_peer_test.configure(text="✅ Déjà à la toute dernière version de GitHub !", fg=GREEN)
                self._log("[MAJ GITHUB] Déjà à jour.")

        self.root.after(0, _done)

    def _test_peers_worker(self):
        if str(self.cfg.get("transport_mode", "p2p")) == "relay":
            rurl = str(self.cfg.get("relay_url", "")).strip().rstrip("/")
            rroom = str(self.cfg.get("relay_room", "")).strip().lower()
            rtok = str(self.cfg.get("relay_token") or self.cfg.get("auth_token") or "").strip()
            if not rurl or not rroom:
                self.root.after(0, lambda: self.lbl_peer_test.configure(text="Renseigne l'URL du Serveur V2 et le nom du Salon.", fg=AMBER))
                return
            self.root.after(0, lambda: self.lbl_peer_test.configure(text=f"⏳ Connexion au salon '{rroom}' (réveil auto cloud jusqu'à 40s si en veille)...", fg=AMBER))
            try:
                req = urllib.request.Request(f"{rurl}/room/{rroom}/status", headers={"X-Room-Token": rtok} if rtok else {})
                with urllib.request.urlopen(req, timeout=45.0) as r:
                    j = json.loads(r.read().decode("utf-8", errors="ignore"))
                members = ", ".join(m.get("player", "?") for m in j.get("online_members", [])) or "aucun autre connecté"
                txt = f"✅ Salon V2 '{rroom}' OK | En ligne : {members} | {j.get('voices_count',0)} voix, {j.get('overlays_count',0)} bios"
                self.root.after(0, lambda: self.lbl_peer_test.configure(text=txt, fg=GREEN))
            except Exception as e:
                self.root.after(0, lambda err=str(e): self.lbl_peer_test.configure(text=f"❌ Serveur V2 injoignable : {err}", fg=RED))
            return

        peers = self.cfg.get("peer_urls") or ([self.cfg["peer_url"]] if self.cfg.get("peer_url") else [])
        if not peers:
            self.root.after(0, lambda: self.lbl_peer_test.configure(text="Aucune IP d'ami configurée (onglet Configuration).", fg=AMBER))
            return
        results = []
        all_ok = True
        for p in peers:
            try:
                j = http_get_json(f"{p}/status", timeout=2.0)
                results.append(f"✅ {p} ({j.get('player', '?')})")
            except Exception:
                all_ok = False
                results.append(f"❌ {p} (injoignable)")
        txt = "  |  ".join(results)
        col = GREEN if all_ok else RED
        self.root.after(0, lambda: self.lbl_peer_test.configure(text=txt, fg=col))

    def send_world_lore(self):
        txt = self.ent_lore.get().strip()
        if not txt:
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(f"http://127.0.0.1:{port}/world-lore", {"content": txt})
            self.ent_lore.delete(0, "end")
            self._log(f"[LORE MONDIAL] Gravé sur tous les PC : {txt}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def send_mj_narrate(self):
        txt = self.ent_lore.get().strip()
        if not txt:
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(f"http://127.0.0.1:{port}/mj-narrate", {"text": txt, "add_to_lore": True, "speak_tts": True})
            self.ent_lore.delete(0, "end")
            self._log(f"[NARRATEUR MJ] Diffusé (voix + HUD) sur tous les PC : {txt}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def roll_jdr_d20(self):
        port = self.cfg.get("listen_port", 8765)
        skill = self.var_skill.get()
        npc = self.ent_dice_npc.get().strip()
        intent = self.ent_dice_intent.get().strip()
        try:
            bonus = int(self.ent_dice_bonus.get().strip() or "0")
        except ValueError:
            bonus = 0
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-roll", {
                "target_npc": npc,
                "skill": skill,
                "bonus": bonus,
                "intent": intent,
                "trigger_npc": bool(self.var_dice_react.get()),
            })
            self.ent_dice_intent.delete(0, "end")
            v = res.get("verdict", "")
            tot = res.get("total", "?")
            raw = res.get("raw_roll", "?")
            col = GREEN if "REUSSITE" in v else RED
            self.lbl_dice_res.configure(text=f"Résultat ({skill}) : d20={raw} ({'+'+str(bonus) if bonus>=0 else bonus}) → {tot}/20 — {v}", fg=col)
            self._log(f"[D20 {skill}] {tot}/20 ({v}) sur {npc or 'Groupe'}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def send_opinion(self):
        npc = self.ent_op_npc.get().strip()
        player = self.ent_op_player.get().strip()
        if not npc or not player:
            messagebox.showwarning("Champs manquants", "Renseigne le nom du PNJ et celui du joueur.")
            return
        try:
            delta = int(self.ent_op_delta.get().strip() or 0)
        except ValueError:
            delta = 0
        note = self.ent_op_note.get().strip()
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(
                f"http://127.0.0.1:{port}/opinion",
                {"npc": npc, "player": player, "delta": delta, "note": note},
            )
            self.ent_op_note.delete(0, "end")
            lbl = "Amical" if delta >= 20 else ("Hostile/Mefiant" if delta <= -20 else "ajustee")
            self.lbl_op_res.configure(text=f"✔ Opinion de {npc} sur {player} {lbl} ({delta:+d})")
            self._log(f"[OPINION] {npc} -> {player} : {delta:+d} ({note or 'sans raison'})")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def send_mj_thought(self):
        npc = self.ent_mj_npc.get().strip()
        th = self.ent_mj_thought.get().strip()
        if not npc or not th:
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(f"http://127.0.0.1:{port}/mj-thought", {"npc": npc, "thought": th})
            self.ent_mj_thought.delete(0, "end")
            self._log(f"[MJ] Pensée injectée dans {npc} : {th}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def send_optb_talk(self):
        sender = self.ent_b_sender.get().strip() or self.cfg.get("player_name", "Compagnon")
        npc = self.ent_b_npc.get().strip()
        msg = self.ent_b_msg.get().strip()
        if not npc or not msg:
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            http_post_json(
                f"http://127.0.0.1:{port}/remote-talk",
                {"source_player": sender, "target_npc": npc, "message": msg},
            )
            self.ent_b_msg.delete(0, "end")
            self._log(f"[OPTION B] {sender} -> {npc} : {msg}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def _poll_status_loop(self):
        while self.running:
            port = self.cfg.get("listen_port", 8765)
            sn_url = self.cfg.get("skyrimnet_url", "http://127.0.0.1:8080").rstrip("/")
            bridge_ok = False
            sn_ok = False
            status_data = None

            try:
                status_data = http_get_json(f"http://127.0.0.1:{port}/status", timeout=1.2)
                bridge_ok = True
            except Exception:
                pass

            for check_ep in ("/config?api=nearby-characters", "/test?api=nearby-characters", "/"):
                try:
                    req = urllib.request.Request(f"{sn_url}{check_ep}")
                    with urllib.request.urlopen(req, timeout=1.0) as r:
                        if r.status == 200:
                            sn_ok = True
                            break
                except Exception:
                    continue

            self.root.after(0, self._update_live_ui, bridge_ok, sn_ok, status_data)
            time.sleep(2.0)

    def _update_live_ui(self, bridge_ok, sn_ok, status_data):
        self.badge_bridge.configure(fg=GREEN if bridge_ok else RED)
        self.badge_sn.configure(fg=GREEN if sn_ok else RED)

        if status_data:
            if not sn_ok:
                self.badge_players.configure(text="● Joueurs: 0", fg=MUTED)
                self.lbl_live_players.configure(text="Skyrim n'est pas lancé (en attente de SkyrimNet :8080)...")
            else:
                pstate = status_data.get("papyrus_live_state", {})
                live_txt = pstate.get("string", {}).get("live_players", "")
                rcount = pstate.get("int", {}).get("remote_count", 0)
                total = (1 if live_txt else 0) + rcount
                self.badge_players.configure(text=f"● Joueurs: {total}", fg=GREEN if rcount > 0 else AMBER)
                self.lbl_live_players.configure(text=live_txt if live_txt else "Aucun joueur détecté (charge une partie).")

                # Auto-fill Option B sender with detected remote player
                m = re.search(r"-\s+([^\(\n]+?)\s+\([^)]*compagnon humain", live_txt)
                if m and not self.ent_b_sender.get().strip():
                    self.ent_b_sender.insert(0, m.group(1).strip())

            # Update chat feed
            hist = status_data.get("recent_history", [])
            lines = [f"[{h.get('ts','')}] {h.get('speaker','?')} → {h.get('listener','?')} : {h.get('text','')}" for h in hist]
            new_chat = "\n".join(lines) if lines else "En attente de dialogues..."
            if self.chat_box.get("1.0", "end").strip() != new_chat.strip():
                self.chat_box.delete("1.0", "end")
                self.chat_box.insert("1.0", new_chat)
                self.chat_box.see("end")
        else:
            self.badge_players.configure(text="● Joueurs: —", fg=MUTED)

    def _on_close(self):
        self.running = False
        self.stop_daemon()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = CoopLauncherApp(root)
    root.mainloop()
