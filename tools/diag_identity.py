"""Diagnostic en lecture seule : comment SkyrimNet identifie les acteurs (clé stable ?).
Usage : python -B tools\\diag_identity.py "<chemin SkyrimNet-*.db>"
"""
import sqlite3
import sys

path = sys.argv[1].replace("\\", "/")
con = sqlite3.connect(f"file:///{path}?mode=ro", uri=True)
cur = con.cursor()

total = cur.execute("SELECT COUNT(*) FROM uuid_mappings").fetchone()[0]
print(f"Lignes uuid_mappings : {total}")

rows = cur.execute(
    "SELECT uuid, actor_name, form_id, local_form_id, mod_file FROM uuid_mappings ORDER BY id"
).fetchall()

empty = [r for r in rows if not (r[1] or "").strip()]
print(f"Lignes SANS actor_name (GetDisplayName vide ?) : {len(empty)}")
for r in empty[:10]:
    print("  ", r)

names = {}
for r in rows:
    names.setdefault((r[1] or "").strip().lower(), []).append(r)
dupes = {k: v for k, v in names.items() if k and len(v) > 1}
print(f"Noms en doublon (collision de cle 'par nom') : {len(dupes)}")
for k, v in list(dupes.items())[:5]:
    print(f"  '{k}' -> {len(v)} acteurs : " + ", ".join(f"form={x[2]}" for x in v))

uuids = [r[0] for r in rows]
print(f"UUID distincts : {len(set(uuids))} / {len(uuids)}  (unicite = {len(set(uuids)) == len(uuids)})")
print("Exemple d'UUID (hex) :", str(uuids[0]))
con.close()
