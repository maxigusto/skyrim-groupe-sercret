"""Verification hors-ligne des fonctions de proximite (aucun socket, aucun jeu).
Usage : python -B tools\\check_proximity_offline.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src", "daemon"))
import bridge_daemon as b  # noqa: E402

FAILS = []


def check(label, got, expected):
    ok = got == expected
    if not ok:
        FAILS.append(label)
    print(f"  [{'OK  ' if ok else 'FAIL'}] {label} : {got} (attendu {expected})")


def main():
    tmp = tempfile.mkdtemp(prefix="sntb_off_")
    su = os.path.join(tmp, "su")
    os.makedirs(su, exist_ok=True)
    state_fp = os.path.join(su, "SkyrimNetTogetherState.json")
    with open(state_fp, "w", encoding="utf-8") as f:
        json.dump({"int": {"remote_count": 1},
                   "string": {"local_player": "Maxence", "live_players": "- Maxence (Nord)"}}, f)
    cfg = {"storage_util_dir": su, "skyrimnet_url": "http://127.0.0.1:9", "hear_distance_m": 20}
    # Etat realiste en co-op : l'avatar distant du pote apparait dans live_players
    with open(state_fp, "w", encoding="utf-8") as f:
        json.dump({"int": {"remote_count": 1},
                   "string": {"local_player": "Maxence",
                              "live_players": "- Maxence (Nord, joueur local)\n- joueur1 (KhajiitRace, compagnon humain a 12m)"}}, f)

    print("A) Lecture de l'etat Papyrus imbrique")
    check("read_live_strings.local_player", b.read_live_strings(cfg).get("local_player"), "Maxence")
    check("read_live_papyrus_state.remote_count", b.read_live_papyrus_state(cfg)["int"]["remote_count"], 1)

    print("B) Resolution du PNJ concerne")
    check("ami parle (speaker=Alice)", b.resolve_heard_npc_name("Alice", "Hulda", "Alice", cfg), "Hulda")
    check("PNJ repond", b.resolve_heard_npc_name("Hulda", "Alice", "Alice", cfg), "Hulda")
    check("avatar STR en speaker", b.resolve_heard_npc_name("joueur1", "Hulda", "Alice", cfg), "Hulda")
    check("avatar STR local en speaker", b.resolve_heard_npc_name("Maxence", "Hulda", "Alice", cfg), "Hulda")
    check("joueur humain detecte", b.is_known_human_name(cfg, "joueur1"), True)
    check("joueur Maxence detecte", b.is_known_human_name(cfg, "maxence"), True)

    print("C) Filtre de distance (nearby-characters mocke)")
    original = b.fetch_skyrimnet_nearby_characters
    try:
        for label, chars, name, dist, expected in [
            ("PNJ a 6.11 m (428 unites)", [{"name": "Hulda", "distance": 428.0}], "Hulda", 20, True),
            ("PNJ a 45 m (3150 unites)", [{"name": "Hulda", "distance": 3150.0}], "Hulda", 20, False),
            ("PNJ a 22.9 m (1603 unites)", [{"name": "Hulda", "distance": 1603.0}], "Hulda", 20, False),
            ("PNJ a 19 m (1330 unites)", [{"name": "Hulda", "distance": 1330.0}], "Hulda", 20, True),
            ("PNJ inconnu (fail-open)", [{"name": "Autre", "distance": 210.0}], "Garde X", 20, True),
            ("liste vide (fail-open)", [], "Hulda", 20, True),
            ("filtre desactive", [{"name": "Hulda", "distance": 69930.0}], "Hulda", 0, True),
            ("insensible a la casse", [{"name": "HULDA", "distance": 560.0}], "hulda", 20, True),
        ]:
            b.fetch_skyrimnet_nearby_characters = (lambda u, timeout=2.5, c=chars: c)
            check(label, b.is_actor_near(cfg, name, dist), expected)

        print("D) Ami dans une autre cellule (remote_count = 0)")
        with open(state_fp, "w", encoding="utf-8") as f:
            json.dump({"int": {"remote_count": 0}, "string": {"local_player": "Maxence"}}, f)
        b.fetch_skyrimnet_nearby_characters = (lambda u, timeout=2.5: [{"name": "Hulda", "distance": 1.0}])
        check("remote_count=0 -> non audible", b.is_actor_near(cfg, "Hulda", 20), False)
    finally:
        b.fetch_skyrimnet_nearby_characters = original

    print("E) storage_util_dir vide ne lit pas le dossier courant")
    check("etat vide -> {}", b.read_live_papyrus_state({"storage_util_dir": ""}), {})

    print()
    if FAILS:
        print(f"ECHEC : {FAILS}")
        return 1
    print("SUCCES : logique de proximite validee.")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
