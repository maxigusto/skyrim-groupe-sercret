"""
Point d'entree unifie pour l'executable autonome SkyrimNet_Coop_Launcher.exe (PyInstaller --onefile).
Embarque a la fois :
  - L'interface graphique du lanceur (coop_launcher_gui)
  - Le demon passerelle HTTP/SQLite/Relais V2 (bridge_daemon --daemon)
  - Les fenetres en jeu d20 3D, Shift+G et Shift+H (--dice-overlay, --dice-dialog, --mj-dialog)
Et supporte toujours le bouton 'MAJ GitHub' en 1 clic : si une version plus recente de
bridge_daemon.py / coop_launcher_gui.py a ete telechargee a cote du .exe, son moteur Python
integre l'execute automatiquement sans meme avoir Python installe sur le PC !
"""
# Imports explicites de la stdlib pour garantir leur inclusion par PyInstaller
import array  # noqa: F401
import base64  # noqa: F401
import ctypes
from ctypes import wintypes  # noqa: F401
import datetime  # noqa: F401
import glob  # noqa: F401
import hashlib  # noqa: F401
import hmac  # noqa: F401
import http.server  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import os
import queue  # noqa: F401
import random  # noqa: F401
import re  # noqa: F401
import runpy
import shutil  # noqa: F401
import socket  # noqa: F401
import sqlite3  # noqa: F401
import subprocess  # noqa: F401
import sys
import threading  # noqa: F401
import time  # noqa: F401
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk  # noqa: F401
import urllib.error  # noqa: F401
import urllib.parse  # noqa: F401
import urllib.request  # noqa: F401
import uuid  # noqa: F401
import wave  # noqa: F401
import webbrowser  # noqa: F401

try:
    import winsound  # noqa: F401
except ImportError:
    winsound = None

import bridge_daemon as _bundled_daemon
import coop_launcher_gui as _bundled_gui


def _exe_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _run_daemon_cli(args: list):
    base_dir = _exe_base_dir()
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)
    ext_daemon = os.path.join(base_dir, "bridge_daemon.py")
    sys.argv = [sys.executable, *args]
    if os.path.isfile(ext_daemon):
        try:
            runpy.run_path(ext_daemon, run_name="__main__")
            return
        except SystemExit:
            raise
        except Exception as e:
            print(f"[EXE FALLBACK] Erreur bridge_daemon.py externe ({e}), utilisation du module embarque.")

    if len(args) >= 1 and args[0] == "--subtitle-overlay":
        p_pid = int(args[1]) if len(args) >= 2 and args[1].isdigit() else 0
        auto_ms = int(args[3]) if len(args) >= 4 and args[2] == "--auto-close-ms" else 0
        _bundled_daemon.run_subtitle_overlay_window(parent_pid=p_pid, auto_close_ms=auto_ms)
        return
    if len(args) >= 2 and args[0] == "--dice-overlay":
        _bundled_daemon.run_dice_overlay_window(args[1], mute_sfx=("--mute" in args[2:]))
        return
    if len(args) >= 2 and args[0] == "--dice-dialog":
        auto_ms = int(args[3]) if len(args) >= 4 and args[2] == "--auto-close-ms" else 0
        _bundled_daemon.run_dice_dialog_window(args[1], auto_close_ms=auto_ms)
        return
    if len(args) >= 2 and args[0] == "--mj-dialog":
        auto_ms = int(args[3]) if len(args) >= 4 and args[2] == "--auto-close-ms" else 0
        _bundled_daemon.run_mj_dialog_window(args[1], auto_close_ms=auto_ms)
        return
    _bundled_daemon.main()


def _run_gui():
    base_dir = _exe_base_dir()
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)
    ext_gui = os.path.join(base_dir, "coop_launcher_gui.py")
    if os.path.isfile(ext_gui):
        try:
            runpy.run_path(ext_gui, run_name="__main__")
            return
        except SystemExit:
            raise
        except Exception:
            pass

    _bundled_gui._ensure_admin_for_skyrim_uipi()
    if hasattr(_bundled_gui, "_acquire_single_gui_mutex") and not _bundled_gui._acquire_single_gui_mutex():
        sys.exit(0)
    root = tk.Tk()
    app = _bundled_gui.CoopLauncherApp(root)
    try:
        if sys.platform == "win32" and not ctypes.windll.shell32.IsUserAnAdmin():
            app._log("⚠ Lanceur ouvert SANS droits Administrateur : si Skyrim Together tourne en Admin, Windows bloquera Shift+G/H et le dé 3D en jeu.")
    except Exception:
        pass
    root.mainloop()


def main():
    args = sys.argv[1:]
    if args and args[0] == "--daemon":
        _run_daemon_cli(args[1:])
        return
    if args and args[0] in ("--dice-overlay", "--dice-dialog", "--mj-dialog", "--subtitle-overlay"):
        _run_daemon_cli(args)
        return
    _run_gui()


if __name__ == "__main__":
    main()
