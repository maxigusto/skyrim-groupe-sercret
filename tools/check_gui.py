"""Test de construction du GUI (sans afficher la fenetre) : verifie que les widgets existent.
Usage : python -B tools\\check_gui.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src", "daemon"))

# Le GUI lit config.json a cote de lui : on travaille dans un dossier temporaire
tmp = tempfile.mkdtemp(prefix="sntb_gui_")
import shutil

for f in ("coop_launcher_gui.py",):
    shutil.copy(os.path.join(HERE, "..", "src", "daemon", f), tmp)

os.chdir(tmp)
sys.path.insert(0, tmp)

import tkinter as tk  # noqa: E402
import coop_launcher_gui as gui  # noqa: E402

fail = []


def check(label, cond):
    print(f"  [{'OK  ' if cond else 'FAIL'}] {label}")
    if not cond:
        fail.append(label)


def main():
    root = tk.Tk()
    root.withdraw()  # pas d'affichage
    app = gui.CoopLauncherApp(root)
    app.running = False

    print("Widgets de l'onglet JDR :")
    check("onglet JDR existe", app.nb.index("end") == 4)
    check("champ opinion PNJ", hasattr(app, "ent_op_npc"))
    check("champ opinion joueur", hasattr(app, "ent_op_player"))
    check("champ variation", hasattr(app, "ent_op_delta"))
    check("champ raison", hasattr(app, "ent_op_note"))
    check("bouton/label resultat", hasattr(app, "lbl_op_res"))
    check("methode send_opinion", callable(getattr(app, "send_opinion", None)))

    print("\nAutres champs attendus :")
    for attr in ("ent_hear", "ent_token", "ent_lore", "ent_mj_npc", "ent_b_npc", "ent_dice_npc"):
        check(attr, hasattr(app, attr))

    print("\nValeurs par defaut :")
    check("joueur pre-rempli", app.ent_op_player.get() == app.cfg.get("player_name", ""))
    check("variation = 10", app.ent_op_delta.get() == "10")

    print("\nValidation sans passerelle (doit afficher une erreur, pas planter) :")
    try:
        app.ent_op_npc.delete(0, "end")
        app.ent_op_npc.insert(0, "Hulda")
        app.cfg["listen_port"] = 18799  # port ferme
        root.option_add("*messagebox*", "none")
        # On empeche le messagebox bloquant en monkeypatchant
        gui.messagebox.showerror = lambda *a, **k: None
        app.send_opinion()
        check("send_opinion ne plante pas hors ligne", True)
    except Exception as e:
        check(f"send_opinion ne plante pas hors ligne ({e})", False)

    root.destroy()
    print()
    if fail:
        print(f"ECHEC : {fail}")
        return 1
    print("SUCCES : GUI construit, champ Opinion present.")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
