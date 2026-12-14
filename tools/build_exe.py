"""
Construit l'executable unique autonome SkyrimNet_Coop_Launcher.exe (0 Python requis chez les amis).
Genere aussi une icone .ico d20 nordique doree sans dependance externe.
"""
import math
import os
import shutil
import struct
import subprocess
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DAEMON_DIR = os.path.join(REPO_ROOT, "src", "daemon")
ENTRY_PY = os.path.join(DAEMON_DIR, "launcher_exe_entry.py")
BUILD_WORK = os.path.join(REPO_ROOT, "build_pyinstaller")
ICON_PATH = os.path.join(REPO_ROOT, "tools", "sntb_icon.ico")


def generate_d20_ico(dest_path: str):
    """Genere une icone Windows .ico 64x64 32-bit BGRA (hexagone d20 or & bleu nuit)."""
    w = h = 64
    cx, cy = (w - 1) / 2.0, (h - 1) / 2.0
    r_outer = 28.5
    pixels = bytearray()

    def in_hex(px, py, rad):
        dx, dy = abs(px - cx), abs(py - cy)
        return dx <= rad * 0.866 and (dx * 0.5 + dy * 0.866) <= rad * 0.866

    # DIB est stocke de bas en haut
    for row in range(h - 1, -1, -1):
        for col in range(w):
            if not in_hex(col, row, r_outer):
                pixels.extend((0, 0, 0, 0))
                continue
            border = not in_hex(col, row, r_outer - 2.6)
            dx, dy = col - cx, row - cy
            # Aretes internes du d20
            inner_tri = abs(abs(dx) * 0.85 + dy * 0.5 - 8.5) < 1.15 or (abs(dx) < 1.1 and dy < -4) or (abs(dy - 7.5) < 1.15 and abs(dx) < 15.5)
            if border:
                r, g, b, a = (251, 191, 36, 255)   # Or #fbbf24
            elif inner_tri and in_hex(col, row, r_outer - 5.0):
                r, g, b, a = (253, 224, 71, 235)   # Aretes dorees claires
            else:
                shade = max(0.55, min(1.25, 1.0 - (dx * 0.012 + dy * 0.015)))
                r = min(255, int(26 * shade))
                g = min(255, int(44 * shade))
                b = min(255, int(82 * shade))
                a = 255
            pixels.extend((b, g, r, a))

    and_mask = bytes(((w + 31) // 32) * 4 * h)
    bih = struct.pack("<IIIHHIIIIII", 40, w, h * 2, 1, 32, 0, len(pixels) + len(and_mask), 0, 0, 0, 0)
    img_data = bih + bytes(pixels) + and_mask
    ico_hdr = struct.pack("<HHH", 0, 1, 1)
    ico_dir = struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(img_data), 6 + 16)
    with open(dest_path, "wb") as f:
        f.write(ico_hdr + ico_dir + img_data)


def main():
    generate_d20_ico(ICON_PATH)
    print(f"[ICO OK] {ICON_PATH}")

    out_dir = os.path.join(BUILD_WORK, "dist")
    work_dir = os.path.join(BUILD_WORK, "work")
    os.makedirs(out_dir, exist_ok=True)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name", "SkyrimNet_Coop_Launcher",
        "--icon", ICON_PATH,
        "--paths", DAEMON_DIR,
        "--hidden-import", "bridge_daemon",
        "--hidden-import", "coop_launcher_gui",
        "--hidden-import", "sqlite3",
        "--hidden-import", "http.server",
        "--hidden-import", "tkinter",
        "--hidden-import", "tkinter.ttk",
        "--hidden-import", "tkinter.scrolledtext",
        "--hidden-import", "tkinter.filedialog",
        "--hidden-import", "tkinter.messagebox",
        "--distpath", out_dir,
        "--workpath", work_dir,
        "--specpath", BUILD_WORK,
        ENTRY_PY,
    ]
    print("[BUILD] Compilation PyInstaller en cours...")
    subprocess.check_call(cmd, cwd=REPO_ROOT)

    built_exe = os.path.join(out_dir, "SkyrimNet_Coop_Launcher.exe")
    if not os.path.isfile(built_exe):
        raise RuntimeError(f"Executable introuvable: {built_exe}")
    sz_mb = os.path.getsize(built_exe) / (1024 * 1024)
    print(f"[BUILD OK] {built_exe} ({sz_mb:.1f} Mo)")

    targets = [
        os.path.join(REPO_ROOT, "release_amis", "SkyrimNet_Coop_Launcher.exe"),
        r"D:\Games\Pack_Coop_Pote\02_Logiciel_Lanceur_Coop_JDR\SkyrimNet_Coop_Launcher.exe",
        r"D:\Games\mod skyrim\mods\SkyrimNet Together Bridge\SKSE\Plugins\SkyrimNetTogether\SkyrimNet_Coop_Launcher.exe",
    ]
    for tgt in targets:
        parent = os.path.dirname(tgt)
        if os.path.isdir(parent):
            shutil.copy2(built_exe, tgt)
            print(f"[COPY EXE OK] {tgt}")

    # Nettoyage du dossier temporaire de build
    shutil.rmtree(BUILD_WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
