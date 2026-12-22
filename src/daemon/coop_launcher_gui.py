"""
SkyrimNet Together Bridge - Logiciel Lanceur & Configurateur Coop JDR (v2.2 UI)
Interface graphique autonome (tkinter + stdlib, zero dependance externe) :
  - Mise en page claire en cartes bordees, support High-DPI Windows, defilement fluide
  - Bascule dynamique V2 Serveur Salon JDR / V1 P2P Direct (masque les champs inutiles)
  - Detection auto IP LAN & Tailscale + test de connexion vers le Salon V2 ou les amis
  - Selecteur de dossier MO2 overwrite + voix custom (.wav / Skyrim) + Pare-feu 1 clic
  - Demarrage / Arret integre de bridge_daemon.py + statut temps reel (Passerelle / SkyrimNet / Salon / Joueurs)
  - Fil de discussion JDR colorise + Des d20 + Opinions + Lore/Narrateur + Maitre du Jeu IA
"""
import array
import ctypes
from ctypes import wintypes
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import wave
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    import winsound
except ImportError:
    winsound = None

# Nettete Haute-DPI sous Windows 10/11 (evite le flou a 125% / 150%)
if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
DAEMON_SCRIPT = os.path.join(BASE_DIR, "bridge_daemon.py")

# Palette sombre haute-lisibilite
BG = "#0b0f17"
HEADER_BG = "#101724"
CARD = "#151d2b"
CARD_SUB = "#101622"
BORDER = "#263349"
BORDER_ACCENT = "#3b82f6"
INPUT_BG = "#0c111b"
FG = "#f1f5f9"
MUTED = "#94a3b8"
TITLE_FG = "#93c5fd"
SECTION_FG = "#bfdbfe"

ACCENT = "#2563eb"
ACCENT_HOVER = "#1d4ed8"
BTN_DARK = "#283447"
BTN_DARK_HOVER = "#36465e"
GREEN = "#10b981"
GREEN_HOVER = "#059669"
RED = "#ef4444"
RED_HOVER = "#dc2626"
AMBER = "#f59e0b"
PURPLE = "#7c3aed"
PURPLE_HOVER = "#6d28d9"
CYAN = "#0891b2"
CYAN_HOVER = "#0e7490"
BRONZE = "#b45309"
BRONZE_HOVER = "#92400e"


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


def auto_detect_mo2_overwrite_base(current_base_dir: str) -> str:
    import glob as _glob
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
    for cand in candidates:
        if _glob.glob(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet", "data", "SkyrimNet-*.db")):
            return os.path.normpath(cand)
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet", "config")):
            return os.path.normpath(cand)
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "SKSE", "Plugins", "SkyrimNet")):
            return os.path.normpath(cand)
    return ""


def load_config():
    import glob as _glob
    default = {
        "role": "host",
        "sync_mode": "option_a",
        "transport_mode": "relay",
        "relay_url": "https://skyrimnet-coop-relay-v2.onrender.com",
        "relay_room": "tamriel-coop",
        "relay_token": "",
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
        "show_dice_overlay": True,
        "dice_hotkey": "Shift+G",
        "mj_hotkey": "Shift+H",
        "hear_distance_m": 20,
        "poll_interval_sec": 0.6,
        "max_shared_history": 15,
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
                loaded = json.load(f)
            default.update(loaded)
        except Exception:
            pass
    sn_ov = str(default.get("skyrimnet_overwrite_dir", "") or "").strip()
    has_db = bool(sn_ov and _glob.glob(os.path.join(sn_ov, "data", "SkyrimNet-*.db")))
    if not has_db:
        ov_base = auto_detect_mo2_overwrite_base(BASE_DIR)
        if ov_base:
            cand_sn = os.path.normpath(os.path.join(ov_base, "SKSE", "Plugins", "SkyrimNet"))
            if _glob.glob(os.path.join(cand_sn, "data", "SkyrimNet-*.db")) or not sn_ov or not os.path.isdir(sn_ov):
                default["skyrimnet_overwrite_dir"] = cand_sn
                default["storage_util_dir"] = os.path.normpath(os.path.join(ov_base, "SKSE", "Plugins", "StorageUtilData"))
                try:
                    save_config(default)
                except Exception:
                    pass
    return default


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


# ---------------- ENREGISTREUR VOCAL NATIF WIN32 (0 PIP) ----------------
class _WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_char_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


def list_winmm_microphones():
    """Renvoie [(device_id, label_affichable), ...] via winmm.dll (100% stdlib, compatible 64-bit)."""
    devices = [(-1, "🎤 Microphone par défaut de Windows")]
    if sys.platform != "win32":
        return devices
    try:
        winmm = ctypes.windll.winmm
        n = int(winmm.waveInGetNumDevs())
        for i in range(n):
            caps = _WAVEINCAPSW()
            if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
                nm = (caps.szPname or f"Microphone {i}").strip()
                devices.append((i, f"[{i}] {nm}"))
    except Exception:
        pass
    return devices


class WinmmVoiceRecorder:
    """Capture un extrait vocal PCM 24 kHz 16-bit Mono propre pour le clonage zero-shot PocketTTS."""
    SAMPLE_RATE = 24000
    CHANNELS = 1
    BITS = 16

    def __init__(self):
        self.hwi = None
        self.buf = None
        self.hdr = None
        self.active = False
        self.start_ts = 0.0
        self.max_sec = 10.0

    def start(self, device_id: int = -1, max_sec: float = 10.0):
        if sys.platform != "win32":
            raise RuntimeError("Enregistrement direct supporté uniquement sous Windows.")
        if self.active:
            return
        winmm = ctypes.windll.winmm
        block_align = self.CHANNELS * (self.BITS // 8)
        wfx = _WAVEFORMATEX(
            1,
            self.CHANNELS,
            self.SAMPLE_RATE,
            self.SAMPLE_RATE * block_align,
            block_align,
            self.BITS,
            0,
        )
        # WAVE_MAPPER = 0xFFFFFFFF (-1 en uint32)
        dev_u32 = 0xFFFFFFFF if int(device_id) < 0 else int(device_id)
        hwi = ctypes.c_void_p()
        rc = winmm.waveInOpen(ctypes.byref(hwi), wintypes.UINT(dev_u32), ctypes.byref(wfx), 0, 0, 0)
        if rc != 0:
            raise RuntimeError(f"Impossible d'ouvrir ce microphone (code winmm={rc}). Vérifie qu'il est branché.")

        buf_len = int(self.SAMPLE_RATE * block_align * (max_sec + 0.5))
        buf = ctypes.create_string_buffer(buf_len)
        hdr = _WAVEHDR()
        hdr.lpData = ctypes.cast(buf, ctypes.c_char_p)
        hdr.dwBufferLength = buf_len

        if winmm.waveInPrepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
            winmm.waveInClose(hwi)
            raise RuntimeError("Erreur waveInPrepareHeader")
        if winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
            winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
            winmm.waveInClose(hwi)
            raise RuntimeError("Erreur waveInAddBuffer")
        if winmm.waveInStart(hwi) != 0:
            winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
            winmm.waveInClose(hwi)
            raise RuntimeError("Erreur waveInStart")

        self.hwi = hwi
        self.buf = buf
        self.hdr = hdr
        self.max_sec = max_sec
        self.start_ts = time.time()
        self.active = True

    def poll_status(self):
        """Renvoie (elapsed_sec, peak_level_0_to_1, auto_finished)."""
        if not self.active or not self.hdr or not self.buf:
            return 0.0, 0.0, True
        elapsed = time.time() - self.start_ts
        recorded = int(self.hdr.dwBytesRecorded)
        # Analyse les derniers 100 ms pour le VU-metre en direct
        window_bytes = min(recorded, self.SAMPLE_RATE * 2 // 10)
        window_bytes -= (window_bytes % 2)
        level = 0.0
        if window_bytes >= 64:
            start_off = recorded - window_bytes
            chunk = self.buf.raw[start_off:recorded]
            samples = array.array("h")
            samples.frombytes(chunk)
            peak = max((abs(s) for s in samples), default=0)
            level = min(1.0, (peak / 18000.0) ** 0.65)
        done = (elapsed >= self.max_sec) or bool(self.hdr.dwFlags & 0x00000001)  # WHDR_DONE
        return elapsed, level, done

    def stop_and_save(self, dest_wav_path: str) -> tuple[float, float]:
        """Arrete la capture, nettoie les silences debut/fin, normalise le volume et sauve en .wav.
        Renvoie (duree_sec, pic_avant_normalisation_0_1)."""
        if not self.active:
            return 0.0, 0.0
        winmm = ctypes.windll.winmm
        try:
            winmm.waveInStop(self.hwi)
            winmm.waveInReset(self.hwi)
            recorded = int(self.hdr.dwBytesRecorded)
            recorded -= (recorded % 2)
            raw_pcm = self.buf.raw[:recorded] if recorded > 0 else b""
            winmm.waveInUnprepareHeader(self.hwi, ctypes.byref(self.hdr), ctypes.sizeof(self.hdr))
            winmm.waveInClose(self.hwi)
        finally:
            self.active = False
            self.hwi = None
            self.buf = None
            self.hdr = None

        if len(raw_pcm) < self.SAMPLE_RATE * 2:  # < 1.0 seconde
            raise RuntimeError("Enregistrement trop court (< 1 s). Parle au moins 4 à 10 secondes.")

        samples = array.array("h")
        samples.frombytes(raw_pcm)
        max_peak = max((abs(s) for s in samples), default=0)
        raw_peak_ratio = max_peak / 32767.0
        if max_peak < 250:
            raise RuntimeError(
                "Aucun son capté par ce micro (signal quasi nul).\n"
                "Sélectionne ton vrai casque/micro dans la liste déroulante « Périphérique Micro » !"
            )

        # Coupe le silence mort au debut et a la fin (garde une marge naturelle de 180 ms)
        thresh = max(220, int(max_peak * 0.045))
        first_idx = 0
        last_idx = len(samples) - 1
        for idx, val in enumerate(samples):
            if abs(val) >= thresh:
                first_idx = idx
                break
        for idx in range(len(samples) - 1, -1, -1):
            if abs(samples[idx]) >= thresh:
                last_idx = idx
                break
        pad = int(self.SAMPLE_RATE * 0.18)
        first_idx = max(0, first_idx - pad)
        last_idx = min(len(samples), last_idx + pad)
        trimmed = samples[first_idx:last_idx]
        if len(trimmed) < int(self.SAMPLE_RATE * 1.5):
            trimmed = samples  # si trop court apres coupe, garde tout

        # Normalisation douce vers ~88% (-1.1 dBFS) pour une voix claire dans PocketTTS
        t_peak = max((abs(s) for s in trimmed), default=1)
        gain = min(6.0, 28800.0 / float(t_peak))
        if abs(gain - 1.0) > 0.08:
            for i in range(len(trimmed)):
                v = int(trimmed[i] * gain)
                trimmed[i] = 32767 if v > 32767 else (-32768 if v < -32768 else v)

        os.makedirs(os.path.dirname(os.path.abspath(dest_wav_path)), exist_ok=True)
        with wave.open(dest_wav_path, "wb") as wf:
            wf.setnchannels(self.CHANNELS)
            wf.setsampwidth(self.BITS // 8)
            wf.setframerate(self.SAMPLE_RATE)
            wf.writeframes(trimmed.tobytes())

        dur_sec = len(trimmed) / float(self.SAMPLE_RATE)
        return dur_sec, raw_peak_ratio


class ScrollableFrame(tk.Frame):
    """Conteneur vertical defilable a la molette pour eviter tout ecrasement sur petit ecran."""
    def __init__(self, parent, bg=BG):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)

        self.inner.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")),
        )
        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.bind(
            "<Configure>",
            lambda e: self.canvas.itemconfigure(self._win_id, width=e.width),
        )

        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")

        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _bind_wheel(self, _event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

    def _unbind_wheel(self, _event=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_mousewheel(self, event):
        # Ne pas voler la molette si le curseur survole une zone de texte autonome
        w = event.widget
        if isinstance(w, tk.Text):
            return
        bbox = self.canvas.bbox("all")
        if bbox and (bbox[3] - bbox[1]) > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class CoopLauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SkyrimNet Together — Lanceur Coop JDR")
        self.root.geometry("1040x820")
        self.root.minsize(920, 700)
        self.root.configure(bg=BG)

        self.cfg = load_config()
        global AUTH_TOKEN
        AUTH_TOKEN = str(self.cfg.get("auth_token", "") or "").strip()
        self.daemon_proc = None
        self.running = True
        self.last_detected_remote = ""
        self.voice_recorder = WinmmVoiceRecorder()
        self.mic_devices = []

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
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(2, 6, 2, 0))
        style.configure(
            "TNotebook.Tab",
            background=CARD,
            foreground=MUTED,
            padding=(18, 10),
            borderwidth=0,
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", ACCENT), ("active", BTN_DARK)],
            foreground=[("selected", "#ffffff"), ("active", FG)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=INPUT_BG,
            background=BTN_DARK,
            foreground=FG,
            arrowcolor=FG,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=5,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", INPUT_BG)],
            foreground=[("readonly", FG)],
            selectbackground=[("readonly", ACCENT)],
            selectforeground=[("readonly", "#ffffff")],
        )
        style.configure(
            "Vertical.TScrollbar",
            background=BTN_DARK,
            troughcolor=BG,
            bordercolor=BG,
            arrowcolor=MUTED,
        )
        self.root.option_add("*TCombobox*Listbox.background", INPUT_BG)
        self.root.option_add("*TCombobox*Listbox.foreground", FG)
        self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    # ---------------- UI HELPERS ----------------
    def _make_card(self, parent, title=None, subtitle=None, bg=CARD, border=BORDER, padx=16, pady=14):
        card = tk.Frame(
            parent,
            bg=bg,
            padx=padx,
            pady=pady,
            highlightthickness=1,
            highlightbackground=border,
        )
        if title:
            hdr = tk.Frame(card, bg=bg)
            hdr.pack(fill="x", pady=(0, 8 if not subtitle else 2))
            tk.Label(
                hdr,
                text=title,
                bg=bg,
                fg=SECTION_FG,
                font=("Segoe UI", 11, "bold"),
            ).pack(side="left")
            if subtitle:
                tk.Label(
                    card,
                    text=subtitle,
                    bg=bg,
                    fg=MUTED,
                    font=("Segoe UI", 9),
                    anchor="w",
                    justify="left",
                ).pack(fill="x", pady=(0, 8))
        return card

    def _make_btn(self, parent, text, cmd, bg=ACCENT, hover=None, fg="#ffffff", width=None, pady=7, padx=13, font_size=10):
        hover_map = {
            ACCENT: ACCENT_HOVER,
            BTN_DARK: BTN_DARK_HOVER,
            GREEN: GREEN_HOVER,
            RED: RED_HOVER,
            PURPLE: PURPLE_HOVER,
            CYAN: CYAN_HOVER,
            BRONZE: BRONZE_HOVER,
        }
        hcol = hover or hover_map.get(bg, bg)
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=bg,
            fg=fg,
            activebackground=hcol,
            activeforeground=fg,
            relief="flat",
            bd=0,
            font=("Segoe UI", font_size, "bold"),
            padx=padx,
            pady=pady,
            cursor="hand2",
        )
        if width:
            b.configure(width=width)

        def _on_enter(_e):
            if str(b.cget("state")) != "disabled":
                b._base_bg = b.cget("bg")
                b.configure(bg=hover_map.get(b._base_bg, hcol))

        def _on_leave(_e):
            if hasattr(b, "_base_bg") and str(b.cget("state")) != "disabled":
                # Preserve dynamic state changes (e.g. Start/Stop button)
                if b.cget("bg") in (hcol, hover_map.get(b._base_bg, hcol)):
                    b.configure(bg=b._base_bg)

        b.bind("<Enter>", _on_enter)
        b.bind("<Leave>", _on_leave)
        return b

    def _make_entry(self, parent, width=40, show=None):
        kw = dict(
            bg=INPUT_BG,
            fg=FG,
            insertbackground=FG,
            relief="flat",
            bd=4,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER_ACCENT,
            font=("Segoe UI", 10),
            width=width,
        )
        if show:
            kw["show"] = show
        return tk.Entry(parent, **kw)

    def _labeled_field(self, parent, label_text, bg=CARD, side="left", padx=(0, 10), expand=False, fill=None):
        col = tk.Frame(parent, bg=bg)
        col.pack(side=side, padx=padx, expand=expand, fill=fill or ("x" if expand else "none"))
        tk.Label(col, text=label_text, bg=bg, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 2))
        return col

    def _make_badge(self, parent, text, color):
        lbl = tk.Label(
            parent,
            text="●  " + text,
            bg=CARD,
            fg=color,
            font=("Segoe UI", 9, "bold"),
            padx=11,
            pady=5,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        lbl.pack(side="left", padx=4)
        return lbl

    # ---------------- ROOT LAYOUT ----------------
    def _build_ui(self):
        # Bandeau superieur avec titre + pastilles d'etat en direct
        hdr_wrap = tk.Frame(self.root, bg=HEADER_BG, highlightthickness=1, highlightbackground=BORDER)
        hdr_wrap.pack(fill="x")
        hdr = tk.Frame(hdr_wrap, bg=HEADER_BG, padx=20, pady=12)
        hdr.pack(fill="x")

        title_col = tk.Frame(hdr, bg=HEADER_BG)
        title_col.pack(side="left")
        tk.Label(
            title_col,
            text="🐉  SkyrimNet Together — Coop JDR",
            bg=HEADER_BG,
            fg=TITLE_FG,
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Pont vocal PocketTTS, mémoire IA partagée, dés d20 & Maître du Jeu",
            bg=HEADER_BG,
            fg=MUTED,
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        badges = tk.Frame(hdr, bg=HEADER_BG)
        badges.pack(side="right")
        self.badge_bridge = self._make_badge(badges, "Passerelle :8765", RED)
        self.badge_relay = self._make_badge(badges, "Salon V2 : —", MUTED)
        self.badge_sn = self._make_badge(badges, "SkyrimNet :8080", RED)
        self.badge_players = self._make_badge(badges, "Joueurs : 0", MUTED)

        # Onglets principaux
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=16, pady=(6, 14))

        self.tab_dash = tk.Frame(self.nb, bg=BG)
        self.tab_cfg = tk.Frame(self.nb, bg=BG)
        self.tab_jdr = tk.Frame(self.nb, bg=BG)
        self.tab_sheet = tk.Frame(self.nb, bg=BG)
        self.tab_mj = tk.Frame(self.nb, bg=BG)

        self.nb.add(self.tab_dash, text="  🏠 Tableau de Bord  ")
        self.nb.add(self.tab_cfg, text="  ⚙ Configuration & Voix  ")
        self.nb.add(self.tab_jdr, text="  🎲 Table JDR & Dés  ")
        self.nb.add(self.tab_sheet, text="  📜 Fiche Perso JDR  ")
        self.nb.add(self.tab_mj, text="  🧙 Maître du Jeu IA  ")

        self._build_tab_dashboard()
        self._build_tab_config()
        self._build_tab_jdr()
        self._build_tab_sheet()
        self._build_tab_mj_ai()

    # ---------------- TAB 1 : DASHBOARD ----------------
    def _build_tab_dashboard(self):
        p = self.tab_dash

        # 1. Carte Hero : Controle principal + actions rapides bien separees
        top = self._make_card(p, padx=18, pady=14)
        top.pack(fill="x", padx=6, pady=(10, 8))

        ctrl_row = tk.Frame(top, bg=CARD)
        ctrl_row.pack(fill="x")

        left_hero = tk.Frame(ctrl_row, bg=CARD)
        left_hero.pack(side="left")
        self.btn_toggle_daemon = self._make_btn(
            left_hero,
            "▶   DÉMARRER LA PASSERELLE",
            self.toggle_daemon,
            bg=GREEN,
            padx=20,
            pady=10,
            font_size=11,
        )
        self.btn_toggle_daemon.pack(side="left", padx=(0, 12))
        self._make_btn(left_hero, "🔌 Tester Salon / Amis", self.test_peers_async, bg=ACCENT, pady=9).pack(side="left", padx=4)
        self._make_btn(left_hero, "🔄 MAJ GitHub", self.update_from_github_async, bg=CYAN, pady=9).pack(side="left", padx=4)

        right_links = tk.Frame(ctrl_row, bg=CARD)
        right_links.pack(side="right")
        self._make_btn(
            right_links,
            "🌐 Web :8765",
            lambda: webbrowser.open(f"http://127.0.0.1:{self.cfg.get('listen_port', 8765)}"),
            bg=BTN_DARK,
            pady=8,
            padx=10,
            font_size=9,
        ).pack(side="left", padx=3)
        self._make_btn(
            right_links,
            "🧠 SkyrimNet",
            lambda: webbrowser.open(self.cfg.get("skyrimnet_url", "http://127.0.0.1:8080")),
            bg=BTN_DARK,
            pady=8,
            padx=10,
            font_size=9,
        ).pack(side="left", padx=(3, 0))

        self.lbl_peer_test = tk.Label(
            top,
            text="Astuce : vérifie tes réglages dans « Configuration & Voix », puis démarre la passerelle avant ou pendant le jeu.",
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.lbl_peer_test.pack(fill="x", pady=(10, 0))

        # 2. Grille 2 colonnes : Joueurs en jeu | Etat du Salon & Voix recues
        mid = tk.Frame(p, bg=BG)
        mid.pack(fill="x", padx=6, pady=(0, 8))
        mid.columnconfigure(0, weight=1, uniform="dash_cols")
        mid.columnconfigure(1, weight=1, uniform="dash_cols")

        pl_card = self._make_card(mid, title="👥  Joueurs détectés dans Skyrim Together", padx=16, pady=12)
        pl_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        self.lbl_live_players = tk.Label(
            pl_card,
            text="En attente du lancement de Skyrim...",
            bg=INPUT_BG,
            fg=FG,
            justify="left",
            anchor="nw",
            font=("Consolas", 10),
            padx=12,
            pady=10,
            height=3,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.lbl_live_players.pack(fill="both", expand=True)

        net_card = self._make_card(mid, title="🌐  Salon Coop & Voix Custom actives", padx=16, pady=12)
        net_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        self.lbl_network_summary = tk.Label(
            net_card,
            text="Passerelle arrêtée.",
            bg=INPUT_BG,
            fg=FG,
            justify="left",
            anchor="nw",
            font=("Consolas", 10),
            padx=12,
            pady=10,
            height=3,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.lbl_network_summary.pack(fill="both", expand=True)

        # 3. Journal en direct colorise + bouton Effacer
        log_card = self._make_card(p, padx=16, pady=12)
        log_card.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        log_hdr = tk.Frame(log_card, bg=CARD)
        log_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            log_hdr,
            text="📜  Journal d'activité en direct",
            bg=CARD,
            fg=SECTION_FG,
            font=("Segoe UI", 11, "bold"),
        ).pack(side="left")
        self._make_btn(
            log_hdr,
            "🧹 Effacer",
            lambda: self.log_box.delete("1.0", "end"),
            bg=BTN_DARK,
            pady=3,
            padx=10,
            font_size=9,
        ).pack(side="right")

        self.log_box = scrolledtext.ScrolledText(
            log_card,
            bg=INPUT_BG,
            fg="#cbd5e1",
            font=("Consolas", 9),
            relief="flat",
            padx=10,
            pady=8,
            height=12,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.tag_config("ts", foreground="#64748b")
        self.log_box.tag_config("ok", foreground="#34d399")
        self.log_box.tag_config("err", foreground="#f87171")
        self.log_box.tag_config("chat", foreground="#93c5fd")
        self.log_box.tag_config("warn", foreground="#fbbf24")
        self._log("Lanceur prêt. Clique sur « DÉMARRER LA PASSERELLE » pour rejoindre ton salon JDR.")

    # ---------------- TAB 2 : CONFIG & VOIX ----------------
    def _build_tab_config(self):
        p = self.tab_cfg

        # Barre de sauvegarde fixe en bas (toujours visible sans scroller !)
        footer = tk.Frame(p, bg=HEADER_BG, padx=16, pady=10, highlightthickness=1, highlightbackground=BORDER)
        footer.pack(side="bottom", fill="x", padx=6, pady=(4, 6))
        self._make_btn(
            footer,
            "💾   ENREGISTRER & APPLIQUER LA CONFIGURATION",
            self.save_ui_config,
            bg=GREEN,
            padx=20,
            pady=8,
            font_size=10,
        ).pack(side="left")
        self.lbl_save_hint = tk.Label(
            footer,
            text="Redémarre automatiquement la passerelle si elle est déjà en cours.",
            bg=HEADER_BG,
            fg=MUTED,
            font=("Segoe UI", 9),
        )
        self.lbl_save_hint.pack(side="left", padx=14)

        # Zone defilable contenant les 3 cartes de configuration claires
        scroll = ScrollableFrame(p, bg=BG)
        scroll.pack(side="top", fill="both", expand=True, padx=6, pady=(10, 4))
        body = scroll.inner

        # --- CARTE 1 : IDENTITE & JEU ---
        c_id = self._make_card(
            body,
            title="1.  👤  Ton Personnage & Dossier Mod Organizer 2",
            subtitle="Utilise le même prénom que ton personnage dans Skyrim pour que les PNJ et tes amis t'identifient.",
        )
        c_id.pack(fill="x", pady=(0, 10))

        r_id1 = tk.Frame(c_id, bg=CARD)
        r_id1.pack(fill="x", pady=(0, 10))

        f_name = self._labeled_field(r_id1, "NOM DU PERSONNAGE EN JEU", padx=(0, 14))
        self.ent_name = self._make_entry(f_name, width=24)
        self.ent_name.pack(anchor="w")

        f_ov = self._labeled_field(r_id1, "DOSSIER « OVERWRITE » DE MOD ORGANIZER 2", padx=(0, 0), expand=True, fill="x")
        ov_row = tk.Frame(f_ov, bg=CARD)
        ov_row.pack(fill="x")
        self.ent_overwrite = self._make_entry(ov_row, width=28)
        self.ent_overwrite.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._make_btn(ov_row, "📂 Parcourir...", self.browse_overwrite, bg=BTN_DARK, pady=6, font_size=9).pack(side="left")

        r_id2 = tk.Frame(c_id, bg=CARD)
        r_id2.pack(fill="x")

        self.var_role = tk.StringVar(value="host")
        self.var_mode = tk.StringVar(value="option_a")

        f_role = self._labeled_field(r_id2, "RÔLE DANS LE GROUPE", padx=(0, 28))
        rr = tk.Frame(f_role, bg=CARD)
        rr.pack(anchor="w")
        tk.Radiobutton(
            rr, text="👑 Hôte", variable=self.var_role, value="host",
            bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 10))
        tk.Radiobutton(
            rr, text="🗡 Client", variable=self.var_role, value="client",
            bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left")

        f_mode = self._labeled_field(r_id2, "ARCHITECTURE IA SKYRIMNET", padx=(0, 0))
        mr = tk.Frame(f_mode, bg=CARD)
        mr.pack(anchor="w")
        tk.Radiobutton(
            mr, text="⚡ Option A — Chacun SkyrimNet (Recommandé)", variable=self.var_mode, value="option_a",
            bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 12))
        tk.Radiobutton(
            mr, text="🧠 Option B — Cerveau unique Hôte", variable=self.var_mode, value="option_b",
            bg=CARD, fg=FG, selectcolor=INPUT_BG, activebackground=CARD, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left")

        # --- CARTE 2 : CONNEXION RESEAU (DYNAMIQUE V2 vs V1) ---
        c_net = self._make_card(
            body,
            title="2.  🌐  Connexion Multijoueur entre Amis",
            subtitle="Choisis comment vos dialogues, voix et souvenirs transitent entre vos PC.",
        )
        c_net.pack(fill="x", pady=(0, 10))

        self.var_transport = tk.StringVar(value="relay")
        mode_bar = tk.Frame(c_net, bg=CARD_SUB, padx=10, pady=8, highlightthickness=1, highlightbackground=BORDER)
        mode_bar.pack(fill="x", pady=(0, 10))
        tk.Radiobutton(
            mode_bar,
            text="🌐  V2 — Serveur Salon JDR (Recommandé : 0 IP, 0 pare-feu, rattrapage auto)",
            variable=self.var_transport,
            value="relay",
            command=self._refresh_transport_visibility,
            bg=CARD_SUB,
            fg=TITLE_FG,
            selectcolor=INPUT_BG,
            activebackground=CARD_SUB,
            activeforeground=TITLE_FG,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left", padx=(0, 20))
        tk.Radiobutton(
            mode_bar,
            text="🔗  V1 — P2P Direct (Tailscale / LAN local)",
            variable=self.var_transport,
            value="p2p",
            command=self._refresh_transport_visibility,
            bg=CARD_SUB,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD_SUB,
            activeforeground=FG,
            font=("Segoe UI", 9),
        ).pack(side="left")

        # Conteneur dynamique pour afficher UNIQUEMENT le panneau du mode choisi
        self.transport_holder = tk.Frame(c_net, bg=CARD)
        self.transport_holder.pack(fill="x")

        # Panneau V2 Serveur Salon
        self.panel_v2 = tk.Frame(
            self.transport_holder,
            bg=CARD_SUB,
            padx=14,
            pady=12,
            highlightthickness=1,
            highlightbackground="#1e3a5f",
        )
        v2_row = tk.Frame(self.panel_v2, bg=CARD_SUB)
        v2_row.pack(fill="x")

        f_rurl = self._labeled_field(v2_row, "URL DU SERVEUR V2 (RENDER OU LOCAL)", bg=CARD_SUB, padx=(0, 10), expand=True, fill="x")
        self.ent_relay_url = self._make_entry(f_rurl, width=26)
        self.ent_relay_url.pack(fill="x")

        f_rroom = self._labeled_field(v2_row, "NOM DU SALON COMMUN", bg=CARD_SUB, padx=(0, 10))
        self.ent_relay_room = self._make_entry(f_rroom, width=18)
        self.ent_relay_room.pack(anchor="w")

        f_rtok = self._labeled_field(v2_row, "MOT DE PASSE DU SALON", bg=CARD_SUB, padx=(0, 0))
        self.ent_relay_tok = self._make_entry(f_rtok, width=18)
        self.ent_relay_tok.pack(anchor="w")

        tk.Label(
            self.panel_v2,
            text="✔  Tous les joueurs entrent simplement ces 3 mêmes valeurs. Aucune ouverture de port ni VPN requis.",
            bg=CARD_SUB,
            fg=GREEN,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(8, 0))

        # Panneau V1 P2P Direct
        self.panel_v1 = tk.Frame(
            self.transport_holder,
            bg=CARD_SUB,
            padx=14,
            pady=12,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        lan_ip, ts_ip = detect_local_ips()
        ip_bar = tk.Frame(self.panel_v1, bg=CARD_SUB)
        ip_bar.pack(fill="x", pady=(0, 8))
        tk.Label(ip_bar, text=f"Ton IP LAN : {lan_ip}", bg=CARD_SUB, fg=FG, font=("Consolas", 10)).pack(side="left", padx=(0, 6))
        self._make_btn(ip_bar, "Copier", lambda: self._copy_text(lan_ip), bg=BTN_DARK, pady=3, padx=8, font_size=8).pack(side="left", padx=(0, 18))
        tk.Label(
            ip_bar,
            text=f"Ton IP Tailscale : {ts_ip}",
            bg=CARD_SUB,
            fg=GREEN if ts_ip != "Non installe" else AMBER,
            font=("Consolas", 10),
        ).pack(side="left", padx=(0, 6))
        if ts_ip != "Non installe":
            self._make_btn(ip_bar, "Copier", lambda: self._copy_text(ts_ip), bg=BTN_DARK, pady=3, padx=8, font_size=8).pack(side="left", padx=(0, 18))
        self._make_btn(
            ip_bar,
            "🛡 Ouvrir Pare-feu Windows (:8765)",
            self.open_firewall,
            bg=BTN_DARK,
            pady=4,
            padx=10,
            font_size=9,
        ).pack(side="right")

        p2p_row = tk.Frame(self.panel_v1, bg=CARD_SUB)
        p2p_row.pack(fill="x")
        f_peers = self._labeled_field(p2p_row, "IP(S) DE TES AMIS (UNE PAR LIGNE, EX: 100.64.0.10:8765)", bg=CARD_SUB, padx=(0, 12), expand=True, fill="x")
        self.txt_peers = tk.Text(
            f_peers,
            bg=INPUT_BG,
            fg=FG,
            insertbackground=FG,
            height=2,
            width=42,
            relief="flat",
            padx=6,
            pady=4,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Consolas", 10),
        )
        self.txt_peers.pack(fill="x")

        f_ptok = self._labeled_field(p2p_row, "JETON DE SÉCURITÉ P2P", bg=CARD_SUB, padx=(0, 0))
        self.ent_token = self._make_entry(f_ptok, width=20)
        self.ent_token.pack(anchor="w")

        # --- CARTE 3 : AUDIO POCKETTTS & VOIX CUSTOM ---
        c_aud = self._make_card(
            body,
            title="3.  🎙  Relais Vocal PocketTTS & Ma Voix Custom",
            subtitle="Écoute en jeu les discussions PNJ de tes amis avec les vraies voix + ta propre voix personnalisée.",
        )
        c_aud.pack(fill="x", pady=(0, 6))

        aud_top = tk.Frame(c_aud, bg=CARD)
        aud_top.pack(fill="x", pady=(0, 10))
        self.var_pockettts = tk.BooleanVar(value=True)
        tk.Checkbutton(
            aud_top,
            text="🔊  Activer l'écoute vocale PocketTTS en jeu (PNJ + amis sans Discord)",
            variable=self.var_pockettts,
            bg=CARD,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD,
            activeforeground=FG,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")

        hear_box = tk.Frame(aud_top, bg=CARD)
        hear_box.pack(side="right")
        tk.Label(hear_box, text="Portée (m, 0=partout) :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.ent_hear = self._make_entry(hear_box, width=6)
        self.ent_hear.pack(side="left")

        # Sous-panneau Ma Voix Custom
        v_box = tk.Frame(c_aud, bg=CARD_SUB, padx=14, pady=10, highlightthickness=1, highlightbackground=BORDER)
        v_box.pack(fill="x")

        v_hdr = tk.Frame(v_box, bg=CARD_SUB)
        v_hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            v_hdr,
            text="Ma Voix Custom (synchronisée automatiquement chez tous les membres du salon) :",
            bg=CARD_SUB,
            fg=SECTION_FG,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left")
        v_btns = tk.Frame(v_hdr, bg=CARD_SUB)
        v_btns.pack(side="right")
        self._make_btn(v_btns, "🔊 Tester ma voix", self.test_my_voice_ui, bg=PURPLE, pady=4, padx=10, font_size=9).pack(side="left", padx=(0, 6))
        self._make_btn(v_btns, "📡 Renvoyer aux amis", self.broadcast_my_voice_ui, bg=CYAN, pady=4, padx=10, font_size=9).pack(side="left")

        v_modes = tk.Frame(v_box, bg=CARD_SUB)
        v_modes.pack(fill="x")
        self.var_vkind = tk.StringVar(value="none")
        tk.Radiobutton(
            v_modes, text="Voix par défaut", variable=self.var_vkind, value="none",
            command=self._refresh_voice_visibility,
            bg=CARD_SUB, fg=FG, selectcolor=INPUT_BG, activebackground=CARD_SUB, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 16))
        tk.Radiobutton(
            v_modes, text="Voix preset Skyrim", variable=self.var_vkind, value="preset",
            command=self._refresh_voice_visibility,
            bg=CARD_SUB, fg=FG, selectcolor=INPUT_BG, activebackground=CARD_SUB, activeforeground=FG, font=("Segoe UI", 9)
        ).pack(side="left", padx=(0, 16))
        tk.Radiobutton(
            v_modes, text="Clonage vocal fichier .wav (5–15 s)", variable=self.var_vkind, value="wav",
            command=self._refresh_voice_visibility,
            bg=CARD_SUB, fg=TITLE_FG, selectcolor=INPUT_BG, activebackground=CARD_SUB, activeforeground=TITLE_FG, font=("Segoe UI", 9, "bold")
        ).pack(side="left")

        self.voice_detail_holder = tk.Frame(v_box, bg=CARD_SUB)
        self.voice_detail_holder.pack(fill="x", pady=(6, 0))

        self.panel_v_preset = tk.Frame(self.voice_detail_holder, bg=CARD_SUB)
        tk.Label(self.panel_v_preset, text="Type de voix Skyrim :", bg=CARD_SUB, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        self.var_vpreset = tk.StringVar(value="maleeventoned")
        ttk.Combobox(
            self.panel_v_preset,
            textvariable=self.var_vpreset,
            width=22,
            values=[
                "maleeventoned", "maleyoungeager", "malebrute", "malekhajiit", "maleargonian",
                "maleelfhaughty", "maleslycynical", "malecommander", "malenord",
                "femaleyoungeager", "femaleeventoned", "femalenord", "femalesultry", "dlc1seranavoice",
            ],
        ).pack(side="left")

        self.panel_v_wav = tk.Frame(self.voice_detail_holder, bg=CARD_SUB)

        # Ligne A : Selection du peripherique Micro + Bouton Enregistrer en direct + Reecouter
        mic_row = tk.Frame(self.panel_v_wav, bg=CARD_SUB)
        mic_row.pack(fill="x", pady=(2, 6))
        tk.Label(mic_row, text="🎤 Micro :", bg=CARD_SUB, fg=SECTION_FG, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.var_mic_device = tk.StringVar(value="")
        self.cmb_mic = ttk.Combobox(mic_row, textvariable=self.var_mic_device, width=33, state="readonly")
        self.cmb_mic.pack(side="left", padx=(0, 4))
        self.cmb_mic.bind("<<ComboboxSelected>>", lambda _e: self._on_mic_selected())
        self._make_btn(mic_row, "🔄", self._refresh_mic_list, bg=BTN_DARK, pady=4, padx=7, font_size=9).pack(side="left", padx=(0, 10))

        self.btn_rec_voice = self._make_btn(
            mic_row, "⏺  Enregistrer (10 s)", self.toggle_voice_recording, bg=RED, pady=5, padx=12, font_size=9
        )
        self.btn_rec_voice.pack(side="left", padx=(0, 6))
        self._make_btn(
            mic_row, "▶ Réécouter", self.play_local_voice_wav, bg=BTN_DARK, pady=5, padx=10, font_size=9
        ).pack(side="left")

        # Ligne B : VU-metre en direct + phrase modele a lire
        vu_row = tk.Frame(self.panel_v_wav, bg=CARD_SUB)
        vu_row.pack(fill="x", pady=(0, 6))
        self.vu_canvas = tk.Canvas(vu_row, width=130, height=12, bg=INPUT_BG, highlightthickness=1, highlightbackground=BORDER)
        self.vu_canvas.pack(side="left", padx=(0, 10))
        self.vu_rect = self.vu_canvas.create_rectangle(0, 0, 0, 12, fill=GREEN, width=0)
        self.lbl_rec_status = tk.Label(
            vu_row,
            text="Phrase à lire : « Salut à tous ! On part à l'aventure sur les routes de Bordeciel, préparez vos épées ! »",
            bg=CARD_SUB,
            fg=MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_rec_status.pack(side="left", fill="x", expand=True)

        # Ligne C : Chemin du fichier .wav (rempli auto apres enregistrement ou via Importer)
        file_row = tk.Frame(self.panel_v_wav, bg=CARD_SUB)
        file_row.pack(fill="x")
        tk.Label(file_row, text="Fichier .wav :", bg=CARD_SUB, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        self.ent_vwav = self._make_entry(file_row, width=28)
        self.ent_vwav.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._make_btn(file_row, "📂 Importer un .wav...", self.browse_voice_wav, bg=BTN_DARK, pady=5, padx=10, font_size=9).pack(side="left")

        self._refresh_mic_list()

        self._refresh_transport_visibility()
        self._refresh_voice_visibility()

    def _refresh_transport_visibility(self):
        if not hasattr(self, "panel_v2"):
            return
        self.panel_v2.pack_forget()
        self.panel_v1.pack_forget()
        if self.var_transport.get() == "relay":
            self.panel_v2.pack(fill="x")
        else:
            self.panel_v1.pack(fill="x")

    def _refresh_voice_visibility(self):
        if not hasattr(self, "panel_v_preset"):
            return
        self.panel_v_preset.pack_forget()
        self.panel_v_wav.pack_forget()
        k = self.var_vkind.get()
        if k == "preset":
            self.panel_v_preset.pack(fill="x")
        elif k == "wav":
            self.panel_v_wav.pack(fill="x")

    # ---------------- TAB 3 : TABLE JDR & DES ----------------
    def _build_tab_jdr(self):
        p = self.tab_jdr

        # 1. Fil de discussion JDR en haut (avec couleurs locuteurs)
        chat_card = self._make_card(
            p,
            title="💬  Fil des Dialogues du Groupe en Direct",
            padx=16,
            pady=12,
        )
        chat_card.pack(fill="both", expand=True, padx=6, pady=(10, 8))
        self.chat_box = scrolledtext.ScrolledText(
            chat_card,
            bg=INPUT_BG,
            fg=FG,
            font=("Segoe UI", 10),
            relief="flat",
            padx=10,
            pady=8,
            wrap="word",
            height=4,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.chat_box.pack(fill="both", expand=True)
        self.chat_box.tag_config("ts", foreground="#64748b", font=("Consolas", 9))
        self.chat_box.tag_config("spk", foreground="#60a5fa", font=("Segoe UI", 10, "bold"))
        self.chat_box.tag_config("arrow", foreground="#64748b")
        self.chat_box.tag_config("lst", foreground="#fbbf24", font=("Segoe UI", 9, "bold"))
        self.chat_box.tag_config("roll", foreground="#c084fc", font=("Segoe UI", 10, "bold"))

        # 2. Grille 2x2 claire pour les 4 outils JDR (chaque champ a son libelle explicite !)
        grid = tk.Frame(p, bg=BG)
        grid.pack(fill="x", padx=6, pady=(0, 8))
        grid.columnconfigure(0, weight=1, uniform="jdr_cols")
        grid.columnconfigure(1, weight=1, uniform="jdr_cols")

        # (0,0) Jets de des d20
        dice_card = self._make_card(grid, padx=14, pady=10)
        dice_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=(0, 8))
        dhdr = tk.Frame(dice_card, bg=CARD)
        dhdr.pack(fill="x", pady=(0, 6))
        tk.Label(dhdr, text="🎲  Jet de Dés JDR (d20)", bg=CARD, fg=SECTION_FG, font=("Segoe UI", 10, "bold")).pack(side="left")

        d_opts = tk.Frame(dhdr, bg=CARD)
        d_opts.pack(side="right")
        self.var_dice_anim = tk.BooleanVar(value=bool(self.cfg.get("show_dice_overlay", True)))
        tk.Checkbutton(
            d_opts, text="🎬 Dé 3D en jeu", variable=self.var_dice_anim,
            command=self._save_dice_prefs_quick,
            bg=CARD, fg=TITLE_FG, selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 8, "bold")
        ).pack(side="left", padx=(0, 6))
        self.var_dice_react = tk.BooleanVar(value=True)
        tk.Checkbutton(
            d_opts, text="Réaction PNJ", variable=self.var_dice_react,
            bg=CARD, fg=MUTED, selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 8)
        ).pack(side="left")

        dr1 = tk.Frame(dice_card, bg=CARD)
        dr1.pack(fill="x", pady=(0, 6))
        f_sk = self._labeled_field(dr1, "COMPÉTENCE", padx=(0, 8))
        self.var_skill = tk.StringVar(value="Persuasion")
        cmb_sk = ttk.Combobox(
            f_sk, textvariable=self.var_skill, width=12, state="readonly",
            values=["Persuasion", "Intimidation", "Mensonge", "Charme", "Perception", "Discrétion"]
        )
        cmb_sk.pack(anchor="w")
        cmb_sk.bind("<<ComboboxSelected>>", lambda _e: self._sync_dice_bonus_from_sheet())

        f_dnpc = self._labeled_field(dr1, "PNJ CIBLE", padx=(0, 8), expand=True, fill="x")
        self.ent_dice_npc = self._make_entry(f_dnpc, width=8)
        self.ent_dice_npc.insert(0, "Gerdur")
        self.ent_dice_npc.pack(fill="x")

        f_dbon = self._labeled_field(dr1, "BONUS", padx=(0, 6))
        self.ent_dice_bonus = self._make_entry(f_dbon, width=4)
        self.ent_dice_bonus.insert(0, "0")
        self.ent_dice_bonus.pack(anchor="w")

        f_dhk = self._labeled_field(dr1, "TOUCHE EN JEU", padx=(0, 0))
        self.var_dice_hotkey = tk.StringVar(value=str(self.cfg.get("dice_hotkey", "Shift+G") or "Shift+G"))
        hk_cmb = ttk.Combobox(
            f_dhk, textvariable=self.var_dice_hotkey, width=8, state="readonly",
            values=["Shift+G", "Alt+G", "G", "F9", "Aucune"]
        )
        hk_cmb.pack(anchor="w")
        hk_cmb.bind("<<ComboboxSelected>>", lambda _e: self._save_dice_prefs_quick())

        dr2 = tk.Frame(dice_card, bg=CARD)
        dr2.pack(fill="x")
        f_ddc = self._labeled_field(dr2, "DIFFICULTÉ (DD)", padx=(0, 8))
        init_dc = str(self.cfg.get("dice_hotkey_dc", "Normal (12)") or "Normal (12)")
        dc_choices = ["Facile (8)", "Normal (12)", "Difficile (15)", "Héroïque (18)", "Auto (MJ IA)"]
        if init_dc not in dc_choices:
            init_dc = "Normal (12)"
        self.var_dice_dc = tk.StringVar(value=init_dc)
        dc_cmb = ttk.Combobox(
            f_ddc, textvariable=self.var_dice_dc, width=12, state="readonly",
            values=dc_choices,
        )
        dc_cmb.pack(anchor="w")
        dc_cmb.bind("<<ComboboxSelected>>", lambda _e: self._save_dice_prefs_quick())

        f_dint = self._labeled_field(dr2, "INTENTION RP (OPTIONNEL)", padx=(0, 8), expand=True, fill="x")
        self.ent_dice_intent = self._make_entry(f_dint, width=10)
        self.ent_dice_intent.pack(fill="x")
        btn_d = tk.Frame(dr2, bg=CARD)
        btn_d.pack(side="left", anchor="s")
        self._make_btn(btn_d, "🎲 Lancer d20", self.roll_jdr_d20, bg=PURPLE, pady=5, padx=11, font_size=9).pack()

        self.var_dice_adv = tk.BooleanVar(value=False)
        d_adv_row = tk.Frame(dice_card, bg=CARD)
        d_adv_row.pack(fill="x", pady=(4, 0))
        self.chk_dice_adv = tk.Checkbutton(
            d_adv_row, text="✨ Avantage 2d20 (0)", variable=self.var_dice_adv,
            bg=CARD, fg=MUTED, selectcolor=INPUT_BG, activebackground=CARD, font=("Segoe UI", 8), state="disabled"
        )
        self.chk_dice_adv.pack(side="left")
        self.lbl_dice_res = tk.Label(d_adv_row, text="", bg=CARD, fg=AMBER, font=("Segoe UI", 9, "bold"), anchor="w")
        self.lbl_dice_res.pack(side="left", fill="x", expand=True, padx=(8, 0))

        # (0,1) Opinion PNJ par joueur
        op_card = self._make_card(grid, padx=14, pady=10)
        op_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=(0, 8))
        tk.Label(op_card, text="⚖  Opinion d'un PNJ envers un Joueur", bg=CARD, fg=SECTION_FG, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))

        or1 = tk.Frame(op_card, bg=CARD)
        or1.pack(fill="x", pady=(0, 6))
        f_onpc = self._labeled_field(or1, "PNJ", padx=(0, 8), expand=True, fill="x")
        self.ent_op_npc = self._make_entry(f_onpc, width=10)
        self.ent_op_npc.insert(0, "Gerdur")
        self.ent_op_npc.pack(fill="x")

        f_opl = self._labeled_field(or1, "JOUEUR", padx=(0, 8), expand=True, fill="x")
        self.ent_op_player = self._make_entry(f_opl, width=10)
        self.ent_op_player.insert(0, self.cfg.get("player_name", ""))
        self.ent_op_player.pack(fill="x")

        f_odel = self._labeled_field(or1, "DELTA", padx=(0, 0))
        self.ent_op_delta = self._make_entry(f_odel, width=4)
        self.ent_op_delta.insert(0, "+10")
        self.ent_op_delta.pack(anchor="w")

        or2 = tk.Frame(op_card, bg=CARD)
        or2.pack(fill="x")
        f_onote = self._labeled_field(or2, "RAISON (EX: TOURNÉE PAYÉE)", padx=(0, 8), expand=True, fill="x")
        self.ent_op_note = self._make_entry(f_onote, width=12)
        self.ent_op_note.pack(fill="x")
        btn_o = tk.Frame(or2, bg=CARD)
        btn_o.pack(side="left", anchor="s")
        self._make_btn(btn_o, "⚖ Appliquer", self.send_opinion, bg=BRONZE, pady=5, padx=11, font_size=9).pack()

        self.lbl_op_res = tk.Label(op_card, text="", bg=CARD, fg=AMBER, font=("Segoe UI", 9, "bold"), anchor="w")
        self.lbl_op_res.pack(fill="x", pady=(4, 0))

        # (1,0) Narrateur & Lore Mondial
        lore_card = self._make_card(grid, padx=14, pady=10)
        lore_card.grid(row=1, column=0, sticky="nsew", padx=(0, 5))
        tk.Label(lore_card, text="🎙  Narrateur MJ / Lore Mondial (tous les PC)", bg=CARD, fg=SECTION_FG, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        f_lore = self._labeled_field(lore_card, "ÉVÉNEMENT OU NARRATION À DIFFUSER", side="top", padx=(0, 0), expand=False, fill="x")
        self.ent_lore = self._make_entry(f_lore, width=16)
        self.ent_lore.pack(fill="x")
        lbtns = tk.Frame(lore_card, bg=CARD)
        lbtns.pack(fill="x", pady=(8, 0))
        self._make_btn(lbtns, "🎙 Narrateur (Voix + Écran)", self.send_mj_narrate, bg=CYAN, pady=5, padx=10, font_size=9).pack(side="left", padx=(0, 6))
        self._make_btn(lbtns, "📜 Lore seul", self.send_world_lore, bg=GREEN, pady=5, padx=10, font_size=9).pack(side="left")

        # (1,1) Pensee secrete PNJ
        mj_card = self._make_card(grid, padx=14, pady=10)
        mj_card.grid(row=1, column=1, sticky="nsew", padx=(5, 0))
        tk.Label(mj_card, text="✨  Souffler une Pensée Secrète à un PNJ", bg=CARD, fg=SECTION_FG, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(0, 6))
        mrow = tk.Frame(mj_card, bg=CARD)
        mrow.pack(fill="x")
        f_mnpc = self._labeled_field(mrow, "PNJ CIBLE", padx=(0, 8))
        self.ent_mj_npc = self._make_entry(f_mnpc, width=11)
        self.ent_mj_npc.insert(0, "Gerdur")
        self.ent_mj_npc.pack(anchor="w")

        f_mth = self._labeled_field(mrow, "IDÉE OU INTENTION SECRÈTE", padx=(0, 0), expand=True, fill="x")
        self.ent_mj_thought = self._make_entry(f_mth, width=12)
        self.ent_mj_thought.pack(fill="x")

        mbtns = tk.Frame(mj_card, bg=CARD)
        mbtns.pack(fill="x", pady=(8, 0))
        self._make_btn(mbtns, "✨ Injecter la pensée dans le PNJ", self.send_mj_thought, bg=ACCENT, pady=5, padx=11, font_size=9).pack(side="left")

        # 3. Barre Option B discrete en bas (pack side=bottom pour ne jamais etre tronquee)
        optb = self._make_card(p, padx=14, pady=8)
        optb.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
        row = tk.Frame(optb, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text="🧠 Relais Option B :", bg=CARD, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(row, text="De :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_b_sender = self._make_entry(row, width=10)
        self.ent_b_sender.pack(side="left", padx=(4, 8))
        tk.Label(row, text="À PNJ :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.ent_b_npc = self._make_entry(row, width=10)
        self.ent_b_npc.insert(0, "Gerdur")
        self.ent_b_npc.pack(side="left", padx=(4, 8))
        self.ent_b_msg = self._make_entry(row, width=16)
        self.ent_b_msg.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self._make_btn(row, "Envoyer", self.send_optb_talk, bg=BTN_DARK, pady=4, padx=12, font_size=9).pack(side="left")

    # ---------------- TAB 3B : FICHE PERSO JDR ----------------
    def _build_tab_sheet(self):
        p = self.tab_sheet
        self._jdr_sheets_cache = {}
        self._jdr_level_xp = [0, 100, 250, 450, 700, 1000, 1350, 1750, 2200, 2700]

        top = self._make_card(
            p,
            title="📜  Fiche Personnage JDR (indépendante du niveau Skyrim vanilla)",
            subtitle="Gagne de l'XP en réussissant (ou ratant !) de vrais jets JDR. Tes compétences s'appliquent automatiquement dans Shift+G.",
            padx=16,
            pady=12,
        )
        top.pack(fill="x", padx=4, pady=(4, 8))

        r_id = tk.Frame(top, bg=CARD)
        r_id.pack(fill="x", pady=(0, 8))
        self.lbl_sheet_lvl = tk.Label(
            r_id, text="Niv. 1", bg=PURPLE, fg="#ffffff", font=("Segoe UI", 11, "bold"), padx=10, pady=3
        )
        self.lbl_sheet_lvl.pack(side="left", padx=(0, 10))
        self.lbl_sheet_name = tk.Label(
            r_id, text=self.cfg.get("player_name", "Aventurier"), bg=CARD, fg=FG, font=("Segoe UI", 12, "bold")
        )
        self.lbl_sheet_name.pack(side="left", padx=(0, 14))

        tk.Label(r_id, text="Archétype RP :", bg=CARD, fg=MUTED, font=("Segoe UI", 9)).pack(side="left", padx=(0, 6))
        self.ent_sheet_arch = self._make_entry(r_id, width=22)
        self.ent_sheet_arch.insert(0, "Aventurier")
        self.ent_sheet_arch.pack(side="left", padx=(0, 6))
        self._make_btn(r_id, "💾 Enregistrer", self._save_jdr_archetype, bg=ACCENT, pady=4, padx=10, font_size=9).pack(side="left", padx=(0, 10))
        self._make_btn(r_id, "↺ Réinitialiser points", self._reset_jdr_sheet, bg=BTN_DARK, pady=4, padx=10, font_size=9).pack(side="right")

        r_xp = tk.Frame(top, bg=CARD)
        r_xp.pack(fill="x", pady=(2, 0))
        self.cv_xp_bar = tk.Canvas(r_xp, height=14, bg=INPUT_BG, highlightthickness=1, highlightbackground=BORDER)
        self.cv_xp_bar.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.lbl_sheet_xp = tk.Label(r_xp, text="0 / 100 XP", bg=CARD, fg=AMBER, font=("Segoe UI", 9, "bold"))
        self.lbl_sheet_xp.pack(side="left", padx=(0, 14))
        self.lbl_sheet_pts = tk.Label(r_xp, text="Points dispo : 4", bg=CARD, fg=GREEN, font=("Segoe UI", 9, "bold"))
        self.lbl_sheet_pts.pack(side="left", padx=(0, 14))
        self.lbl_sheet_insp = tk.Label(r_xp, text="✨ Inspiration : 0/3", bg=CARD, fg="#fbbf24", font=("Segoe UI", 9, "bold"))
        self.lbl_sheet_insp.pack(side="left")

        grid = tk.Frame(p, bg=BG)
        grid.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        grid.columnconfigure(0, weight=3)
        grid.columnconfigure(1, weight=2)
        grid.rowconfigure(0, weight=1)

        sk_card = self._make_card(
            grid,
            title="🎯  Compétences JDR (-1 à +6)",
            subtitle="Niv.1 : 4 pts (max +2, ou -1 défaut = +1 pt). Dès +3, les PNJ SkyrimNet perçoivent ton talent !",
            padx=14,
            pady=10,
        )
        sk_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        skill_hints = {
            "Persuasion": "Convaincre, négocier une faveur, apaiser",
            "Intimidation": "Faire peur, soutirer un aveu, imposer le respect",
            "Mensonge": "Bluffer un garde, inventer un alibi crédible",
            "Charme": "Séduire, flatter, gagner la sympathie",
            "Perception": "Repérer un détail caché, sentir un piège ou mensonge",
            "Discrétion": "Passer inaperçu, agir sans éveiller les soupçons",
        }
        self._sheet_skill_labels = {}
        for sk_name, hint in skill_hints.items():
            row = tk.Frame(sk_card, bg=CARD)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=sk_name, bg=CARD, fg=FG, font=("Segoe UI", 10, "bold"), width=12, anchor="w").pack(side="left")
            tk.Label(row, text=hint, bg=CARD, fg=MUTED, font=("Segoe UI", 8), anchor="w").pack(side="left", fill="x", expand=True, padx=(4, 8))
            self._make_btn(row, "−", lambda s=sk_name: self._adjust_jdr_skill(s, -1), bg=BTN_DARK, pady=2, padx=8, font_size=9).pack(side="left", padx=(0, 4))
            lbl_v = tk.Label(row, text="+0", bg=INPUT_BG, fg=FG, font=("Consolas", 10, "bold"), width=4, anchor="center", pady=2)
            lbl_v.pack(side="left", padx=(0, 4))
            self._make_btn(row, "+", lambda s=sk_name: self._adjust_jdr_skill(s, 1), bg=PURPLE, pady=2, padx=8, font_size=9).pack(side="left")
            self._sheet_skill_labels[sk_name] = lbl_v

        grp_card = self._make_card(
            grid,
            title="👥  Fiches du Groupe (Salon V2)",
            subtitle="Synchronisées automatiquement entre tous les joueurs.",
            padx=14,
            pady=10,
        )
        grp_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        self.txt_group_sheets = scrolledtext.ScrolledText(
            grp_card, height=11, bg=INPUT_BG, fg=FG, font=("Consolas", 9),
            relief="flat", bd=6, state="disabled", wrap="word",
        )
        self.txt_group_sheets.pack(fill="both", expand=True, pady=(0, 8))

        g_foot = tk.Frame(grp_card, bg=CARD)
        g_foot.pack(fill="x")
        tk.Label(g_foot, text="MJ → Joueur :", bg=CARD, fg=MUTED, font=("Segoe UI", 8)).pack(side="left", padx=(0, 4))
        self.ent_insp_target = self._make_entry(g_foot, width=12)
        self.ent_insp_target.insert(0, self.cfg.get("player_name", ""))
        self.ent_insp_target.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self._make_btn(g_foot, "✨ +1 Inspiration", self._grant_jdr_inspiration, bg=AMBER, pady=4, padx=9, font_size=8).pack(side="left")

    def _sync_dice_bonus_from_sheet(self):
        me = self.cfg.get("player_name", "")
        sh = (getattr(self, "_jdr_sheets_cache", None) or {}).get(me)
        if not isinstance(sh, dict):
            return
        sk = self.var_skill.get()
        val = int((sh.get("skills") or {}).get(sk, 0) or 0)
        self.ent_dice_bonus.delete(0, "end")
        self.ent_dice_bonus.insert(0, str(val))

    def _handle_jdr_sheet_http_error(self, e):
        import urllib.error
        if isinstance(e, urllib.error.HTTPError):
            if e.code == 404:
                messagebox.showwarning(
                    "Redémarrage passerelle requis",
                    "La passerelle qui tourne actuellement est une ancienne version (route /jdr-sheet introuvable).\n\n"
                    "Clique sur « ⏹ ARRÊTER LA PASSERELLE » puis « ▶ DÉMARRER LA PASSERELLE » dans le Tableau de Bord.",
                )
                return
            try:
                body = json.loads(e.read().decode("utf-8", errors="ignore"))
                err_txt = body.get("error") or str(e)
            except Exception:
                err_txt = str(e)
            messagebox.showwarning("Fiche JDR", err_txt)
            return
        messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def _adjust_jdr_skill(self, skill: str, delta: int):
        port = self.cfg.get("listen_port", 8765)
        me = self.cfg.get("player_name", "")
        cur_sh = (getattr(self, "_jdr_sheets_cache", None) or {}).get(me) or {}
        cur_val = int((cur_sh.get("skills") or {}).get(skill, 0) or 0)
        new_val = cur_val + delta
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-sheet/update", {"skills": {skill: new_val}})
            if not res.get("ok"):
                messagebox.showwarning("Fiche JDR", res.get("error", "Impossible de modifier cette compétence."))
                return
            sh = res.get("sheet")
            if isinstance(sh, dict):
                self._jdr_sheets_cache[res.get("player", me)] = sh
                self._render_jdr_sheets({"player": res.get("player", me), "jdr_sheets": self._jdr_sheets_cache})
                self._sync_dice_bonus_from_sheet()
        except Exception as e:
            self._handle_jdr_sheet_http_error(e)

    def _save_jdr_archetype(self):
        port = self.cfg.get("listen_port", 8765)
        arch = self.ent_sheet_arch.get().strip() or "Aventurier"
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-sheet/update", {"archetype": arch})
            if res.get("ok") and isinstance(res.get("sheet"), dict):
                me = res.get("player", self.cfg.get("player_name", ""))
                self._jdr_sheets_cache[me] = res["sheet"]
                self._render_jdr_sheets({"player": me, "jdr_sheets": self._jdr_sheets_cache})
                self._log(f"[FICHE JDR] Archétype enregistré : {arch}")
        except Exception as e:
            self._handle_jdr_sheet_http_error(e)

    def _reset_jdr_sheet(self):
        if not messagebox.askyesno("Réinitialiser les compétences", "Remettre toutes tes compétences JDR à 0 et récupérer tous tes points ?"):
            return
        port = self.cfg.get("listen_port", 8765)
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-sheet/reset", {})
            if res.get("ok") and isinstance(res.get("sheet"), dict):
                me = res.get("player", self.cfg.get("player_name", ""))
                self._jdr_sheets_cache[me] = res["sheet"]
                self._render_jdr_sheets({"player": me, "jdr_sheets": self._jdr_sheets_cache})
                self._sync_dice_bonus_from_sheet()
        except Exception as e:
            self._handle_jdr_sheet_http_error(e)

    def _grant_jdr_inspiration(self):
        port = self.cfg.get("listen_port", 8765)
        tgt = self.ent_insp_target.get().strip() or self.cfg.get("player_name", "")
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-sheet/grant-inspiration", {"player": tgt, "amount": 1})
            if res.get("ok") and isinstance(res.get("sheet"), dict):
                self._jdr_sheets_cache[tgt] = res["sheet"]
                self._render_jdr_sheets({"player": self.cfg.get("player_name", ""), "jdr_sheets": self._jdr_sheets_cache})
                self._log(f"[JDR] +1 Jeton d'Inspiration accordé à {tgt}")
        except Exception as e:
            self._handle_jdr_sheet_http_error(e)

    def _render_jdr_sheets(self, status_data: dict):
        sheets = status_data.get("jdr_sheets")
        if not isinstance(sheets, dict):
            return
        self._jdr_sheets_cache = sheets
        if isinstance(status_data.get("jdr_level_xp"), list):
            self._jdr_level_xp = status_data["jdr_level_xp"]

        me = str(status_data.get("player") or self.cfg.get("player_name") or "").strip()
        my_sh = sheets.get(me)
        if not my_sh and sheets:
            me, my_sh = next(iter(sheets.items()))
        if isinstance(my_sh, dict):
            lvl = int(my_sh.get("level", 1) or 1)
            xp = int(my_sh.get("xp", 0) or 0)
            nxt = my_sh.get("next_level_xp")
            pts = int(my_sh.get("unspent_points", 0) or 0)
            insp = int(my_sh.get("inspiration", 0) or 0)
            arch = str(my_sh.get("archetype") or "Aventurier")

            self.lbl_sheet_lvl.configure(text=f"Niv. {lvl}")
            self.lbl_sheet_name.configure(text=me)
            if self.root.focus_get() != self.ent_sheet_arch and self.ent_sheet_arch.get().strip() != arch:
                self.ent_sheet_arch.delete(0, "end")
                self.ent_sheet_arch.insert(0, arch)
            self.lbl_sheet_xp.configure(text=f"{xp} / {nxt} XP" if nxt else f"{xp} XP (MAX)")
            self.lbl_sheet_pts.configure(text=f"Points dispo : {pts}", fg=GREEN if pts > 0 else MUTED)
            self.lbl_sheet_insp.configure(text=f"✨ Inspiration : {insp}/3")

            if hasattr(self, "chk_dice_adv"):
                self.chk_dice_adv.configure(
                    text=f"✨ Avantage 2d20 ({insp})",
                    fg=AMBER if insp > 0 else MUTED,
                    state="normal" if insp > 0 else "disabled",
                )
                if insp <= 0:
                    self.var_dice_adv.set(False)

            prev_xp = self._jdr_level_xp[lvl - 1] if (lvl - 1) < len(self._jdr_level_xp) else 0
            ratio = 1.0 if not nxt else max(0.0, min(1.0, (xp - prev_xp) / max(1, nxt - prev_xp)))
            self.cv_xp_bar.delete("all")
            w = max(120, self.cv_xp_bar.winfo_width())
            self.cv_xp_bar.create_rectangle(0, 0, int(w * ratio), 14, fill=PURPLE, outline="")

            sk_map = my_sh.get("skills") or {}
            for sk_name, lbl_v in self._sheet_skill_labels.items():
                v = int(sk_map.get(sk_name, 0) or 0)
                col = GREEN if v >= 3 else (FG if v > 0 else (RED if v < 0 else MUTED))
                lbl_v.configure(text=f"{v:+d}" if v != 0 else " 0", fg=col)

        lines = []
        for pname, sh in sorted(sheets.items(), key=lambda kv: (kv[0] != me, kv[0].lower())):
            if not isinstance(sh, dict):
                continue
            sk_s = ", ".join(f"{k[:4]} {int(v):+d}" for k, v in (sh.get("skills") or {}).items() if int(v or 0) != 0) or "Aucune spécialité"
            st = sh.get("stats") or {}
            tag = " (Toi)" if pname == me else ""
            lines.append(
                f"• {pname}{tag} — Niv.{sh.get('level', 1)} [{sh.get('archetype', 'Aventurier')}]\n"
                f"  XP: {sh.get('xp', 0)} | ✨ Insp: {sh.get('inspiration', 0)}/3 | Jets: {st.get('successes', 0)}/{st.get('rolls', 0)}\n"
                f"  Talents: {sk_s}\n"
            )
        sig = "\n".join(lines)
        if getattr(self, "_last_sheets_sig", None) != sig:
            self._last_sheets_sig = sig
            self.txt_group_sheets.configure(state="normal")
            self.txt_group_sheets.delete("1.0", "end")
            self.txt_group_sheets.insert("end", sig or "En attente des fiches du groupe...")
            self.txt_group_sheets.configure(state="disabled")

    # ---------------- TAB 4 : MAITRE DU JEU IA ----------------
    def _build_tab_mj_ai(self):
        p = self.tab_mj

        top = self._make_card(
            p,
            title="🧙  Maître du Jeu IA Autonome",
            subtitle="Lit les PNJ autour de vous et vos derniers dialogues pour orchestrer quêtes, secrets et événements sur tous les PC.",
            padx=16,
            pady=12,
        )
        top.pack(fill="x", padx=6, pady=(10, 8))

        qrow = tk.Frame(top, bg=CARD)
        qrow.pack(fill="x", pady=(0, 10))
        self._make_btn(qrow, "🔍 État de la scène", self.mj_analyze_game, bg=BTN_DARK, pady=6, font_size=9).pack(side="left", padx=(0, 6))
        self._make_btn(
            qrow,
            "🗺 Créer une quête locale",
            lambda: self._mj_quick_order("Crée une quête d'enquête ou d'aventure captivante adaptée au lieu actuel et aux PNJ proches, avec des secrets cachés."),
            bg=ACCENT,
            pady=6,
            font_size=9,
        ).pack(side="left", padx=4)
        self._make_btn(
            qrow,
            "🎭 Secrets & intrigues PNJ",
            lambda: self._mj_quick_order("Mets à jour les PNJ proches : donne-leur des intentions secrètes, alliances ou trahisons possibles selon ce qui vient de se passer."),
            bg=PURPLE,
            pady=6,
            font_size=9,
        ).pack(side="left", padx=4)
        self._make_btn(
            qrow,
            "⚡ Événement immédiat",
            lambda: self._mj_quick_order("Déclenche un événement imprévu immédiat : pousse un PNJ proche à venir aborder le groupe avec une urgence ou une révélation."),
            bg=CYAN,
            pady=6,
            font_size=9,
        ).pack(side="left", padx=4)

        opt_row = tk.Frame(top, bg=CARD_SUB, padx=12, pady=8, highlightthickness=1, highlightbackground=BORDER)
        opt_row.pack(fill="x")
        tk.Label(opt_row, text="Modèle :", bg=CARD_SUB, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.var_mj_model = tk.StringVar(value=self.cfg.get("mj_model", "deepseek/deepseek-v3.2"))
        ttk.Combobox(
            opt_row,
            textvariable=self.var_mj_model,
            width=22,
            values=[
                "anthropic/claude-sonnet-4",
                "anthropic/claude-3.7-sonnet",
                "deepseek/deepseek-v3.2",
                "google/gemini-2.5-pro",
                "google/gemma-4-31b-it",
                "openai/gpt-4.1",
            ],
        ).pack(side="left", padx=(0, 12))
        self.var_mj_nospoiler = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_row,
            text="🙈 Sans Spoiler",
            variable=self.var_mj_nospoiler,
            bg=CARD_SUB,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD_SUB,
            activeforeground=FG,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 10))
        self.var_mj_voice = tk.BooleanVar(value=True)
        tk.Checkbutton(
            opt_row,
            text="🎙 Voix Narrateur",
            variable=self.var_mj_voice,
            bg=CARD_SUB,
            fg=FG,
            selectcolor=INPUT_BG,
            activebackground=CARD_SUB,
            activeforeground=FG,
            font=("Segoe UI", 9),
        ).pack(side="left", padx=(0, 12))

        mj_hk_box = tk.Frame(opt_row, bg=CARD_SUB)
        mj_hk_box.pack(side="right")
        tk.Label(mj_hk_box, text="Touche MJ en jeu :", bg=CARD_SUB, fg=SECTION_FG, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.var_mj_hotkey = tk.StringVar(value=str(self.cfg.get("mj_hotkey", "Shift+H") or "Shift+H"))
        mj_hk_cmb = ttk.Combobox(
            mj_hk_box,
            textvariable=self.var_mj_hotkey,
            width=8,
            state="readonly",
            values=["Shift+H", "Alt+H", "H", "F10", "Aucune"],
        )
        mj_hk_cmb.pack(side="left")
        mj_hk_cmb.bind("<<ComboboxSelected>>", lambda _e: self._save_dice_prefs_quick())

        # Barre de saisie en bas (pack side=bottom pour rester toujours visible)
        inp = self._make_card(p, padx=16, pady=10)
        inp.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
        tk.Label(inp, text="CONSIGNE LIBRE AU MAÎTRE DU JEU IA", bg=CARD, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 4))
        inp_row = tk.Frame(inp, bg=CARD)
        inp_row.pack(fill="x")
        self.ent_mj_order = self._make_entry(inp_row, width=65)
        self.ent_mj_order.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.ent_mj_order.bind("<Return>", lambda e: self.send_mj_ai_order())
        self.btn_mj_send = self._make_btn(inp_row, "▶  Envoyer au MJ IA", self.send_mj_ai_order, bg=GREEN, padx=16, pady=7)
        self.btn_mj_send.pack(side="left")

        # Journal MJ au centre
        out_card = self._make_card(p, title="📖  Chronique & Réponses du Maître du Jeu", padx=16, pady=12)
        out_card.pack(side="top", fill="both", expand=True, padx=6, pady=(0, 8))
        self.mj_out_box = scrolledtext.ScrolledText(
            out_card,
            bg=INPUT_BG,
            fg=FG,
            font=("Segoe UI", 10),
            relief="flat",
            padx=12,
            pady=10,
            wrap="word",
            height=11,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.mj_out_box.pack(fill="both", expand=True)
        self.mj_out_box.tag_config("user", foreground="#93c5fd", font=("Segoe UI", 10, "bold"))
        self.mj_out_box.tag_config("mj", foreground="#34d399", font=("Segoe UI", 10, "bold"))
        self.mj_out_box.tag_config("err", foreground="#f87171")
        self.mj_out_box.tag_config("muted", foreground=MUTED)
        self.mj_out_box.insert(
            "end",
            "🧙 MJ IA prêt.\n"
            "• En jeu : appuie sur Shift+H pour ouvrir le Menu Rapide MJ par-dessus Skyrim (MJ IA, Narrateur, Pensée PNJ ou Secret à 1 joueur).\n"
            "• Ici : donne-lui une consigne en bas ou utilise un bouton rapide ci-dessus.\n\n",
            "muted",
        )

    # ---------------- MJ LOGIC ----------------
    def _mj_append(self, text):
        tag = None
        if text.startswith("🧑"):
            tag = "user"
        elif text.startswith("🧙"):
            tag = "mj"
        elif text.startswith("❌"):
            tag = "err"
        elif text.startswith("⏳"):
            tag = "muted"
        if tag:
            self.mj_out_box.insert("end", text + "\n", tag)
        else:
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
                    f"  • Dialogues RP récents : {len(c.get('recent_dialogues', []))} | Souvenirs : {len(c.get('recent_memories', []))}\n"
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
                    stats = (
                        f"   ↳ Appliqué sur tous les PC : {ap.get('lore',0)} lore, "
                        f"{ap.get('thoughts',0)} pensées PNJ, {ap.get('bios',0)} bios, "
                        f"quête={'OUI' if ap.get('quest') else 'non'}, narrateur={'OUI' if ap.get('narrator') else 'non'}"
                    )
                    msg = f"🧙 MJ IA : {res.get('public_summary', '')}\n{stats}\n"
                    if res.get("gm_notes"):
                        msg += f"📋 Notes MJ (spoilers) :\n{res['gm_notes']}\n"
                self.root.after(0, self._mj_append, msg)
            except Exception as e:
                self.root.after(0, self._mj_append, f"❌ Erreur connexion passerelle : {e}\n")
            finally:
                self.root.after(0, lambda: self.btn_mj_send.configure(state="normal"))

        threading.Thread(target=_w, daemon=True).start()

    # ---------------- CORE LOGIC ----------------
    def _log(self, msg):
        ts = time.strftime("%H:%M:%S")
        self.log_box.insert("end", f"[{ts}] ", "ts")
        tag = None
        low = msg.lower()
        if "erreur" in low or "[err" in low or "rejetee" in low or "❌" in msg:
            tag = "err"
        elif "connecte au salon" in low or "[ready]" in low or "✅" in msg or "sauvegardée" in low:
            tag = "ok"
        elif "->" in msg or "[peer" in low or "[local" in low:
            tag = "chat"
        elif "reconnexion" in low or "[securite]" in low or "⚠" in msg:
            tag = "warn"
        if tag:
            self.log_box.insert("end", msg + "\n", tag)
        else:
            self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")

    def _copy_text(self, txt):
        self.root.clipboard_clear()
        self.root.clipboard_append(txt)
        self._log(f"Copié dans le presse-papiers : {txt}")

    def _load_cfg_into_ui(self):
        if hasattr(self, "var_transport"):
            self.var_transport.set(str(self.cfg.get("transport_mode", "p2p")))
            self.ent_relay_url.delete(0, "end")
            self.ent_relay_url.insert(0, str(self.cfg.get("relay_url", "https://skyrimnet-coop-relay-v2.onrender.com")))
            self.ent_relay_room.delete(0, "end")
            self.ent_relay_room.insert(0, str(self.cfg.get("relay_room", "tamriel-coop")))
            self.ent_relay_tok.delete(0, "end")
            self.ent_relay_tok.insert(0, str(self.cfg.get("relay_token", self.cfg.get("auth_token", ""))))
            self._refresh_transport_visibility()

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
        if hasattr(self, "var_dice_anim"):
            self.var_dice_anim.set(bool(self.cfg.get("show_dice_overlay", True)))
        if hasattr(self, "var_dice_hotkey"):
            self.var_dice_hotkey.set(str(self.cfg.get("dice_hotkey", "Shift+G") or "Shift+G"))
        if hasattr(self, "var_mj_hotkey"):
            self.var_mj_hotkey.set(str(self.cfg.get("mj_hotkey", "Shift+H") or "Shift+H"))
        my_v = self.cfg.get("my_voice") or {}
        if hasattr(self, "var_vkind"):
            k = my_v.get("kind", "none")
            self.var_vkind.set(k if k in ("preset", "wav") else "none")
            if my_v.get("voice_id"):
                self.var_vpreset.set(my_v["voice_id"])
            self.ent_vwav.delete(0, "end")
            if my_v.get("wav_path"):
                self.ent_vwav.insert(0, my_v["wav_path"])
            self._refresh_voice_visibility()

    def _refresh_mic_list(self):
        self.mic_devices = list_winmm_microphones()
        labels = [lbl for _id, lbl in self.mic_devices]
        if hasattr(self, "cmb_mic"):
            self.cmb_mic.configure(values=labels)
            saved_name = str(self.cfg.get("mic_device_name", "")).strip()
            saved_id = int(self.cfg.get("mic_device_id", -1) if self.cfg.get("mic_device_id") is not None else -1)
            chosen_lbl = labels[0] if labels else ""
            # 1) Correspondance par nom de micro (stable meme si Windows reordonne les USB)
            if saved_name:
                for _id, lbl in self.mic_devices:
                    if saved_name.lower() in lbl.lower():
                        chosen_lbl = lbl
                        break
            else:
                for _id, lbl in self.mic_devices:
                    if _id == saved_id:
                        chosen_lbl = lbl
                        break
            self.var_mic_device.set(chosen_lbl)

    def _selected_mic_id_and_name(self) -> tuple[int, str]:
        cur = self.var_mic_device.get() if hasattr(self, "var_mic_device") else ""
        for dev_id, lbl in self.mic_devices:
            if lbl == cur:
                clean_nm = re.sub(r"^\[\d+\]\s*", "", lbl).strip()
                return dev_id, clean_nm
        return -1, ""

    def _on_mic_selected(self):
        dev_id, clean_nm = self._selected_mic_id_and_name()
        self.cfg["mic_device_id"] = dev_id
        self.cfg["mic_device_name"] = clean_nm if dev_id >= 0 else ""
        save_config(self.cfg)
        self._log(f"[MICRO] Périphérique sélectionné : {self.var_mic_device.get()}")

    def toggle_voice_recording(self):
        if self.voice_recorder.active:
            self._finish_voice_recording()
            return
        dev_id, clean_nm = self._selected_mic_id_and_name()
        self.cfg["mic_device_id"] = dev_id
        self.cfg["mic_device_name"] = clean_nm if dev_id >= 0 else ""
        try:
            self.voice_recorder.start(device_id=dev_id, max_sec=10.0)
        except Exception as e:
            messagebox.showerror("Erreur Microphone", str(e))
            return
        self.btn_rec_voice.configure(text="⏹  Terminer", bg=AMBER, activebackground=BRONZE_HOVER)
        self.btn_rec_voice._base_bg = AMBER
        self.lbl_rec_status.configure(
            text="⏺ Parle maintenant : « Salut à tous ! On part à l'aventure sur les routes de Bordeciel ! » (10.0 s)",
            fg=GREEN,
        )
        self._max_seen_vu = 0.0
        self._poll_voice_recording()

    def _poll_voice_recording(self):
        if not self.voice_recorder.active or not self.running:
            return
        elapsed, level, done = self.voice_recorder.poll_status()
        self._max_seen_vu = max(getattr(self, "_max_seen_vu", 0.0), level)
        w = int(130 * min(1.0, level))
        bar_col = GREEN if level < 0.85 else AMBER
        self.vu_canvas.coords(self.vu_rect, 0, 0, w, 12)
        self.vu_canvas.itemconfigure(self.vu_rect, fill=bar_col)
        rem = max(0.0, 10.0 - elapsed)
        if elapsed > 2.2 and self._max_seen_vu < 0.04:
            self.lbl_rec_status.configure(
                text=f"⚠ Aucun son capté ({rem:.1f} s) — vérifie le micro choisi dans la liste !",
                fg=AMBER,
            )
        else:
            self.lbl_rec_status.configure(
                text=f"⏺ Enregistrement en cours... {rem:.1f} s restantes (clique « Terminer » quand tu as fini)",
                fg=GREEN,
            )
        if done:
            self._finish_voice_recording()
        else:
            self.root.after(80, self._poll_voice_recording)

    def _finish_voice_recording(self):
        self.btn_rec_voice.configure(text="⏺  Enregistrer (10 s)", bg=RED, activebackground=RED_HOVER)
        self.btn_rec_voice._base_bg = RED
        self.vu_canvas.coords(self.vu_rect, 0, 0, 0, 12)
        pname = re.sub(r"[^a-zA-Z0-9_-]", "_", (self.ent_name.get().strip() or "joueur").lower()).strip("_") or "joueur"
        dest_wav = os.path.abspath(os.path.join(BASE_DIR, f"my_voice_{pname}.wav"))
        try:
            dur, _pk = self.voice_recorder.stop_and_save(dest_wav)
        except Exception as e:
            self.lbl_rec_status.configure(text=f"❌ {str(e).splitlines()[0]}", fg=RED)
            messagebox.showwarning("Enregistrement non retenu", str(e))
            return

        self.var_vkind.set("wav")
        self.ent_vwav.delete(0, "end")
        self.ent_vwav.insert(0, dest_wav)
        self.cfg["my_voice"] = {"kind": "wav", "wav_path": dest_wav}
        save_config(self.cfg)
        self.lbl_rec_status.configure(
            text=f"✅ Voix enregistrée ({dur:.1f} s, normalisée 24 kHz) → prête ! Clique « ▶ Réécouter ».",
            fg=GREEN,
        )
        self._log(f"[VOIX CUSTOM] Nouvel extrait enregistré au micro ({dur:.1f} s) : {os.path.basename(dest_wav)}")
        # Si la passerelle est active, envoie automatiquement la nouvelle voix au Salon V2 / amis !
        port = self.cfg.get("listen_port", 8765)
        threading.Thread(
            target=lambda: self._silent_autobroadcast_voice(port),
            daemon=True,
        ).start()

    def _silent_autobroadcast_voice(self, port: int):
        try:
            http_post_json(f"http://127.0.0.1:{port}/broadcast-my-voice", {}, timeout=4.0)
            self.root.after(0, self._log, "[VOIX CUSTOM] Nouvelle voix partagée automatiquement avec le salon !")
        except Exception:
            pass

    def play_local_voice_wav(self):
        fp = self.ent_vwav.get().strip()
        if not fp or not os.path.isfile(fp):
            messagebox.showwarning("Aucun extrait .wav", "Enregistre d'abord ta voix (ou importe un fichier .wav).")
            return
        if winsound:
            winsound.PlaySound(fp, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self._log(f"[AUDIO] Lecture locale de {os.path.basename(fp)}")

    def _save_dice_prefs_quick(self):
        if hasattr(self, "var_dice_anim"):
            self.cfg["show_dice_overlay"] = bool(self.var_dice_anim.get())
        if hasattr(self, "var_dice_hotkey"):
            self.cfg["dice_hotkey"] = self.var_dice_hotkey.get()
        if hasattr(self, "var_mj_hotkey"):
            self.cfg["mj_hotkey"] = self.var_mj_hotkey.get()
        if hasattr(self, "var_skill"):
            self.cfg["dice_hotkey_skill"] = self.var_skill.get()
        if hasattr(self, "var_dice_dc"):
            self.cfg["dice_hotkey_dc"] = self.var_dice_dc.get()
        try:
            self.cfg["dice_hotkey_bonus"] = int(self.ent_dice_bonus.get().strip().replace("+", "") or "0")
        except Exception:
            pass
        save_config(self.cfg)
        port = self.cfg.get("listen_port", 8765)
        threading.Thread(
            target=lambda: self._notify_daemon_reload_prefs(port),
            daemon=True,
        ).start()

    def _notify_daemon_reload_prefs(self, port: int):
        try:
            http_post_json(f"http://127.0.0.1:{port}/reload-config", {}, timeout=2.0)
        except Exception:
            pass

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
            self._refresh_voice_visibility()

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
            cand = os.path.join(base_ov, "SKSE", "Plugins", "SkyrimNet")
            if not os.path.isdir(cand):
                alt_base = os.path.join(base_ov, "overwrite")
                alt = os.path.join(alt_base, "SKSE", "Plugins", "SkyrimNet")
                if os.path.isdir(alt):
                    self._log("Dossier 'overwrite' détecté automatiquement : " + alt_base)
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
        if hasattr(self, "var_dice_anim"):
            self.cfg["show_dice_overlay"] = bool(self.var_dice_anim.get())
        if hasattr(self, "var_dice_hotkey"):
            self.cfg["dice_hotkey"] = self.var_dice_hotkey.get()
        if hasattr(self, "var_mj_hotkey"):
            self.cfg["mj_hotkey"] = self.var_mj_hotkey.get()
        if hasattr(self, "var_skill"):
            self.cfg["dice_hotkey_skill"] = self.var_skill.get()
        if hasattr(self, "var_dice_dc"):
            self.cfg["dice_hotkey_dc"] = self.var_dice_dc.get()
        dev_id, clean_nm = self._selected_mic_id_and_name()
        self.cfg["mic_device_id"] = dev_id
        self.cfg["mic_device_name"] = clean_nm if dev_id >= 0 else ""
        global AUTH_TOKEN
        AUTH_TOKEN = str(self.cfg.get("auth_token", "") or "").strip()

        save_config(self.cfg)
        self._load_cfg_into_ui()
        self._prewarm_relay_async()
        mode_lbl = f"Salon V2 '{self.cfg.get('relay_room')}'" if self.cfg.get("transport_mode") == "relay" else f"P2P ({len(peers)} ami(s))"
        self._log(f"Configuration sauvegardée ({mode_lbl}, {self.cfg['sync_mode']}).")
        if hasattr(self, "lbl_save_hint"):
            self.lbl_save_hint.configure(text=f"✅ Enregistré à {time.strftime('%H:%M:%S')} ({mode_lbl})", fg=GREEN)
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
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--daemon"]
            else:
                cmd = [sys.executable, "-u", DAEMON_SCRIPT]
            child_env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
            self.daemon_proc = subprocess.Popen(
                cmd,
                cwd=BASE_DIR,
                env=child_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="ignore",
                creationflags=0x08000000,
            )
            self.btn_toggle_daemon.configure(text="⏹   ARRÊTER LA PASSERELLE", bg=RED, activebackground=RED_HOVER)
            self.btn_toggle_daemon._base_bg = RED
            self._log("Démarrage de bridge_daemon.py...")
            threading.Thread(target=self._read_daemon_output, daemon=True).start()
        except Exception as e:
            self._log(f"Erreur démarrage : {e}")

    def stop_daemon(self):
        if self.daemon_proc and self.daemon_proc.poll() is None:
            pid = self.daemon_proc.pid
            if sys.platform == "win32" and pid:
                try:
                    subprocess.call(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=0x08000000,
                    )
                except Exception:
                    self.daemon_proc.terminate()
            else:
                self.daemon_proc.terminate()
            try:
                self.daemon_proc.wait(timeout=3)
            except Exception:
                try:
                    self.daemon_proc.kill()
                except Exception:
                    pass
        self.daemon_proc = None
        self.btn_toggle_daemon.configure(text="▶   DÉMARRER LA PASSERELLE", bg=GREEN, activebackground=GREEN_HOVER)
        self.btn_toggle_daemon._base_bg = GREEN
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
        self.lbl_peer_test.configure(text="⏳ Test de connexion en cours...", fg=AMBER)
        threading.Thread(target=self._test_peers_worker, daemon=True).start()

    def update_from_github_async(self):
        self.lbl_peer_test.configure(text="⏳ Téléchargement des mises à jour depuis GitHub...", fg=AMBER)
        threading.Thread(target=self._update_from_github_worker, daemon=True).start()

    def _update_from_github_worker(self):
        base_url = "https://raw.githubusercontent.com/maxigusto/skyrim-groupe-sercret/main"
        targets = [
            ("src/daemon/bridge_daemon.py", os.path.join(BASE_DIR, "bridge_daemon.py"), "py"),
            ("src/daemon/coop_launcher_gui.py", os.path.join(BASE_DIR, "coop_launcher_gui.py"), "py"),
        ]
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
                self.root.after(0, lambda: self.lbl_peer_test.configure(text="Renseigne l'URL du Serveur V2 et le nom du Salon dans Configuration.", fg=AMBER))
                return
            self.root.after(0, lambda: self.lbl_peer_test.configure(text=f"⏳ Connexion au salon '{rroom}' (réveil auto cloud jusqu'à 40s si en veille)...", fg=AMBER))
            try:
                req = urllib.request.Request(f"{rurl}/room/{rroom}/status", headers={"X-Room-Token": rtok} if rtok else {})
                with urllib.request.urlopen(req, timeout=45.0) as r:
                    j = json.loads(r.read().decode("utf-8", errors="ignore"))
                members = ", ".join(m.get("player", "?") for m in j.get("online_members", [])) or "aucun autre connecté"
                txt = f"✅ Salon V2 '{rroom}' actif  |  En ligne : {members}  |  {j.get('voices_count',0)} voix, {j.get('overlays_count',0)} bios"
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
        dc_choice = self.var_dice_dc.get() if hasattr(self, "var_dice_dc") else "Normal (12)"
        dc_mode = "auto" if "auto" in dc_choice.lower() else "manual"
        m_dc = re.search(r"(\d+)", dc_choice)
        dc_num = int(m_dc.group(1)) if m_dc else 12
        try:
            bonus = int(self.ent_dice_bonus.get().strip().replace("+", "") or "0")
        except ValueError:
            bonus = 0
        try:
            res = http_post_json(f"http://127.0.0.1:{port}/jdr-roll", {
                "target_npc": npc,
                "skill": skill,
                "bonus": bonus,
                "dc": dc_num,
                "dc_mode": dc_mode,
                "use_advantage": bool(getattr(self, "var_dice_adv", None) and self.var_dice_adv.get()),
                "intent": intent,
                "trigger_npc": bool(self.var_dice_react.get()),
            }, timeout=10.0)
            self.ent_dice_intent.delete(0, "end")
            v = res.get("verdict", "")
            tot = res.get("total", "?")
            raw = res.get("raw_roll", "?")
            used_dc = res.get("dc", dc_num)
            dc_rsn = str(res.get("dc_reason", "") or "").strip()
            dc_tag = f"DD {used_dc}" + (f" ({dc_rsn})" if dc_rsn else (" [IA]" if res.get("dc_auto") else ""))
            xp_add = int(res.get("awarded_xp", 0) or 0)
            xp_tag = f"  (+{xp_add} XP)" if xp_add > 0 else ""
            lvl_tag = f"  🎉 NIVEAU {res.get('new_level')} !" if res.get("leveled_up") else ""
            col = GREEN if "REUSSITE" in v else RED
            self.lbl_dice_res.configure(
                text=f"🎲 {skill} : d20={raw} ({'+'+str(bonus) if bonus>=0 else bonus}) → {tot} vs {dc_tag} — {v}{xp_tag}{lvl_tag}",
                fg=col,
            )
            self._log(f"[D20 {skill}] {tot} vs {dc_tag} ({v}){xp_tag} sur {npc or 'Groupe'}")
        except Exception as e:
            messagebox.showerror("Passerelle hors ligne", f"Démarre d'abord la passerelle.\n({e})")

    def send_opinion(self):
        npc = self.ent_op_npc.get().strip()
        player = self.ent_op_player.get().strip()
        if not npc or not player:
            messagebox.showwarning("Champs manquants", "Renseigne le nom du PNJ et celui du joueur.")
            return
        try:
            delta = int(self.ent_op_delta.get().strip().replace("+", "") or 0)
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
            lbl = "Amical" if delta >= 20 else ("Hostile/Méfiant" if delta <= -20 else "ajustée")
            self.lbl_op_res.configure(text=f"✔ Opinion de {npc} envers {player} {lbl} ({delta:+d})", fg=GREEN if delta >= 0 else AMBER)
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
            self._log(f"[MJ] Pensée secrète injectée dans {npc} : {th}")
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

    def _render_chat_history(self, hist: list):
        sig = json.dumps(hist, ensure_ascii=False)
        if getattr(self, "_last_chat_sig", None) == sig:
            return
        self._last_chat_sig = sig
        self.chat_box.delete("1.0", "end")
        if not hist:
            self.chat_box.insert("end", "En attente de dialogues en jeu...\n", "ts")
            return
        for h in hist:
            ts = h.get("ts", "")
            spk = str(h.get("speaker", "?"))
            lst = str(h.get("listener", "?"))
            txt = str(h.get("text", ""))
            self.chat_box.insert("end", f"[{ts}] ", "ts")
            if spk.startswith("D20 "):
                self.chat_box.insert("end", f"🎲 {spk} ({lst}) : {txt}\n", "roll")
            else:
                self.chat_box.insert("end", spk, "spk")
                self.chat_box.insert("end", " → ", "arrow")
                self.chat_box.insert("end", f"{lst} : ", "lst")
                self.chat_box.insert("end", txt + "\n")
        self.chat_box.see("end")

    def _update_live_ui(self, bridge_ok, sn_ok, status_data):
        self.badge_bridge.configure(fg=GREEN if bridge_ok else RED)
        self.badge_sn.configure(fg=GREEN if sn_ok else RED)

        if status_data:
            # Mise a jour pastille Salon V2 / P2P + carte resume reseau
            tmode = status_data.get("transport_mode", "p2p")
            rstat = status_data.get("relay_status") or {}
            fvoices = status_data.get("friend_voices") or {}
            v_names = sorted({v.get("player") or k for k, v in fvoices.items()})
            v_str = ", ".join(v_names) if v_names else "Aucune reçue pour l'instant"

            db_st = status_data.get("db_status") or {}
            db_txt = f"✅ {db_st.get('db_name')}" if db_st.get("connected") else "❌ Introuvable (vérifier dossier Overwrite MO2 !)"

            if tmode == "relay":
                room_nm = rstat.get("room") or self.cfg.get("relay_room", "salon")
                if rstat.get("connected"):
                    members = [m.get("player", "?") for m in (rstat.get("online_members") or [])]
                    m_unique = sorted(set(members))
                    self.badge_relay.configure(text=f"●  Salon : {room_nm} ({len(m_unique)})", fg=GREEN)
                    net_txt = (
                        f"Mode   : Serveur V2 — Salon « {room_nm} » (connecté)\n"
                        f"Membres: {', '.join(m_unique) if m_unique else status_data.get('player', 'Moi')}\n"
                        f"SQLite : {db_txt}  |  Écoute : {status_data.get('hear_distance_m', 20):g} m"
                    )
                else:
                    err = rstat.get("last_error") or "connexion / réveil en cours..."
                    self.badge_relay.configure(text=f"●  Salon : {room_nm} (attente)", fg=AMBER)
                    net_txt = (
                        f"Mode   : Serveur V2 — Salon « {room_nm} »\n"
                        f"Statut : {err[:58]}\n"
                        f"Voix   : {v_str}"
                    )
            else:
                peers = self.cfg.get("peer_urls") or []
                self.badge_relay.configure(text=f"●  Mode P2P ({len(peers)} IP)", fg=TITLE_FG)
                net_txt = (
                    f"Mode   : V1 P2P Direct ({len(peers)} ami(s) configuré(s))\n"
                    f"Rôle   : {status_data.get('role', 'host')} ({status_data.get('sync_mode', 'option_a')})\n"
                    f"Voix   : {v_str}  |  Écoute : {status_data.get('hear_distance_m', 20):g} m"
                )
            if hasattr(self, "lbl_network_summary"):
                self.lbl_network_summary.configure(text=net_txt)

            if not sn_ok:
                self.badge_players.configure(text="●  Joueurs : 0", fg=MUTED)
                self.lbl_live_players.configure(text="Skyrim n'est pas encore lancé\n(en attente de SkyrimNet sur :8080)...")
            else:
                pstate = status_data.get("papyrus_live_state", {})
                live_txt = pstate.get("string", {}).get("live_players", "")
                rcount = pstate.get("int", {}).get("remote_count", 0)
                total = (1 if live_txt else 0) + rcount
                self.badge_players.configure(text=f"●  Joueurs : {total}", fg=GREEN if rcount > 0 else AMBER)
                self.lbl_live_players.configure(text=live_txt if live_txt else "Aucun personnage chargé (charge ta sauvegarde).")

                m = re.search(r"-\s+([^\(\n]+?)\s+\([^)]*compagnon humain", live_txt)
                if m and not self.ent_b_sender.get().strip():
                    self.ent_b_sender.insert(0, m.group(1).strip())

            self._render_chat_history(status_data.get("recent_history", []))
            self._render_jdr_sheets(status_data)
        else:
            self.badge_players.configure(text="●  Joueurs : —", fg=MUTED)
            self.badge_relay.configure(text="●  Salon V2 : hors ligne", fg=MUTED)
            if hasattr(self, "lbl_network_summary"):
                self.lbl_network_summary.configure(text="Passerelle arrêtée.\nClique sur « DÉMARRER LA PASSERELLE » ci-dessus.")

    def _on_close(self):
        self.running = False
        if getattr(self, "voice_recorder", None) and self.voice_recorder.active:
            try:
                self.voice_recorder.stop_and_save(os.path.join(BASE_DIR, "_discard.wav"))
            except Exception:
                pass
            try:
                os.remove(os.path.join(BASE_DIR, "_discard.wav"))
            except Exception:
                pass
        self.stop_daemon()
        self.root.destroy()


def _ensure_admin_for_skyrim_uipi():
    """Skyrim Together / MO2 tourne en Administrateur : sous Windows (UIPI), un processus non-Admin
    a interdiction absolue de lire une touche clavier (GetAsyncKeyState=0) ou d'afficher un overlay
    TOPMOST par-dessus un jeu Admin. On relance donc automatiquement le lanceur en Admin."""
    if sys.platform != "win32" or "--no-elevate" in sys.argv or "--elevated" in sys.argv:
        return
    try:
        if ctypes.windll.shell32.IsUserAnAdmin():
            return
        if getattr(sys, "frozen", False):
            runner = sys.executable
            params = "--elevated"
        else:
            py_exe = sys.executable
            pyw = os.path.join(os.path.dirname(py_exe), "pythonw.exe")
            runner = pyw if os.path.isfile(pyw) else py_exe
            params = f'"{os.path.abspath(__file__)}" --elevated'
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", runner, params, BASE_DIR, 1)
        if int(rc) > 32:
            sys.exit(0)
    except Exception:
        pass


_SINGLE_INSTANCE_MUTEX = None


def _acquire_single_gui_mutex() -> bool:
    """Empeche l'ouverture accidentelle de 2 fenetres du Lanceur Coop en meme temps sous Windows."""
    global _SINGLE_INSTANCE_MUTEX
    if sys.platform != "win32":
        return True
    try:
        kernel32 = ctypes.windll.kernel32
        h = kernel32.CreateMutexW(None, False, "Local\\SkyrimNetCoopLauncherGUI_SingleInstance")
        if h and kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return False
        _SINGLE_INSTANCE_MUTEX = h
    except Exception:
        pass
    return True


if __name__ == "__main__":
    # Garde-fou retrocompatibilite : si un ancien .exe appelle coop_launcher_gui.py avec un flag d'overlay/daemon,
    # on redirige vers bridge_daemon.py au lieu d'ouvrir une 2e fenetre du lanceur !
    if len(sys.argv) >= 2 and sys.argv[1] in ("--daemon", "--subtitle-overlay", "--dice-overlay", "--dice-dialog", "--mj-dialog"):
        import runpy as _runpy
        if sys.argv[1] == "--daemon":
            sys.argv = [sys.argv[0], *sys.argv[2:]]
        _runpy.run_path(DAEMON_SCRIPT, run_name="__main__")
        sys.exit(0)
    _ensure_admin_for_skyrim_uipi()
    if not _acquire_single_gui_mutex():
        sys.exit(0)
    root = tk.Tk()
    app = CoopLauncherApp(root)
    try:
        if sys.platform == "win32" and not ctypes.windll.shell32.IsUserAnAdmin():
            app._log("⚠ Lanceur ouvert SANS droits Administrateur : si Skyrim Together tourne en Admin, Windows bloquera la touche G et le dé 3D en jeu.")
    except Exception:
        pass
    root.mainloop()
