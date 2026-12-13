# SkyrimNet Together Bridge (Open-Source — MIT)

Pont multijoueur natif et boîte à outils JDR reliant **Skyrim Together Reborn (STR 1.8.4)** et **SkyrimNet (1.4.2+ / rétrocompatible 1.3.1)** sur **Skyrim Special Edition (`1.7.104.0` / SKSE `2.3.1`)**.

> **Pour les agents IA (Claude, ChatGPT, Gemini, Cursor, Antigravity...)** : lisez en priorité **[ARCHITECTURE_POUR_IA.md](./ARCHITECTURE_POUR_IA.md)** qui documente l'intégralité des flux binaires, scripts Papyrus, contraintes Inja, schémas SQLite et endpoints HTTP.

---

## Fonctionnalités principales

1. **Détection temps réel des joueurs humains en jeu (`SNTB_Controller.psc`)** :
   - Scanne les acteurs proches via `SkyrimTogetherUtils.IsRemotePlayer(Actor)`, résout leur vrai nom (`GetDisplayName` → `GetLeveledActorBase().GetName()`), leur race et leur distance en mètres.
   - **Anti-Hijack IA** : ajoute automatiquement les avatars des autres joueurs à `SNTB_RemotePlayerFaction` et `SkyrimNet_ActorBlacklistFaction` (`0x0012DB` dans `SkyrimNet.esp`) + filtre YAML `remote_players_dont_speak.yaml`.
2. **Injection native dans les prompts SkyrimNet (`maxence.skyrimnet_together`)** :
   - Décorateurs Papyrus `sntb_coop_players(actorUUID)` et `sntb_npc_opinions(actorUUID)` injectés dans les templates Inja des PNJ.
   - Règles de **débat de groupe** (`0140_together_coop_rules.prompt`) : les PNJ distinguent chaque joueur humain, arbitrent leurs arguments et respectent les jets de dés.
3. **Synchronisation bidirectionnelle multi-joueurs (`bridge_daemon.py`)** :
   - **Mode V2 — Serveur Salon JDR (`server/relay_server.py`)** *(Recommandé)* : serveur relais HTTP Long-Polling central (100 % Python standard, zéro `pip`, latence `< 20 ms`). Zéro échange d'IP, zéro port pare-feu à ouvrir chez les amis, **rattrapage automatique** après un crash ou une arrivée tardive (voix custom `.wav`, bios dynamiques, lore mondial), statut temps réel des membres du salon, et **verrou anti-collision PNJ** (`/lock-npc`).
   - **Mode V1 — P2P Direct** *(préservé dans l'interface et figé sur le tag `v1.0-p2p`)* : fonctionne toujours pour les parties en LAN ou via Tailscale (`peer_urls`).
   - **Dialogues + HUD in-game + Relais vocal PocketTTS natif (sans Discord, zéro double appel LLM)** : surveille SQLite `events`, affiche `[PNJ] ...` en jeu et génère la **vraie voix PocketTTS** de chaque PNJ (résolution UUID 3 niveaux compatible SkyrimNet 1.4.2) ainsi que la **voix custom `.wav` clonée** de chaque ami (partagée automatiquement).
   - **Persistance JDR longue durée** : synchronise automatiquement les souvenirs (`memories`), journaux PNJ (`diary_entries`), bios dynamiques & scénarios (`overlay/prompts/`) et le Lore Mondial (`AddWorldKnowledge`).
   - **Filtre de proximité (`hear_distance_m`, `20 m` par défaut)** : vous n'entendez (HUD + voix PocketTTS) que les dialogues qui se passent réellement à portée ; une conversation à l'autre bout de la ville reste silencieuse mais demeure dans la mémoire partagée des PNJ. `0` désactive le filtre.
4. **Logiciel Graphique Autonome (`coop_launcher_gui.py`)** :
   - 100 % bibliothèque standard Python (`tkinter`), zéro dépendance `pip`, **mise à jour 1 clic depuis GitHub** (`🔄 MAJ GitHub`).
   - 4 onglets : **Tableau de Bord**, **Configuration & Réseau** (bascule V2 Serveur Salon / V1 P2P Direct, choix de voix custom `.wav`, pare-feu 1 clic, portée d'écoute), **JDR & Dés (`d20`)** (fil de discussion, **opinions PNJ par joueur**, jets de dés, Lore/Narrateur, pensée secrète MJ), et **🧙 Maître du Jeu IA** (mode *Sans Spoiler*, multi-modèles OpenRouter).
   - Les mêmes outils sont aussi disponibles dans le **tableau de bord web** sur `http://127.0.0.1:8765/` (utile pour un second écran).

---

## Déployer le Serveur Salon V2 (au choix)

- **Option 1 — Cloud gratuit 1 clic (Render.com)** :
  1. Créez un compte gratuit sur [render.com](https://render.com) → **New** → **Blueprint**.
  2. Sélectionnez ce dépôt GitHub (`render.yaml` est détecté automatiquement).
  3. Copiez l'URL HTTPS générée (ex. `https://skyrimnet-jdr-relay.onrender.com`) dans l'onglet **Configuration & Réseau** du lanceur → choisissez un nom de **Salon** et un **Mot de passe** communs avec vos amis.
- **Option 2 — Local (PC de l'hôte)** :
  - Lancez `server/Lancer_Serveur_Salon_Local.bat` (écoute sur le port `8770`). Vos amis renseignent `http://<votre-IP-Tailscale-ou-LAN>:8770`.
- **Option 3 — Docker / VPS** :
  - `docker build -t skyrimnet-relay ./server && docker run -p 8770:8770 skyrimnet-relay`

---

## Structure du dépôt

```text
SkyrimNet_Together_Bridge_Mod/
├── LICENSE                          # Licence MIT (100 % open-source)
├── README.md                        # Présentation générale
├── ARCHITECTURE_POUR_IA.md          # Spécification technique complète pour agents IA
├── DOC_MODLIST_ET_ARCHITECTURE.md   # Modlist complète (23 mods) & notes de compatibilité
├── PROMPT_MJ_IA.md                  # Prompt système MJ autonome réutilisable
├── src/
│   ├── papyrus/
│   │   ├── SNTB_Controller.psc      # Quête contrôleur Papyrus (scan STR, décorateurs, pont HTTP)
│   │   └── SNTB_PlayerAlias.psc     # Alias joueur (recharge au chargement d'une sauvegarde)
│   ├── skyrimnet_external/
│   │   └── maxence.skyrimnet_together/
│   │       ├── manifest.json
│   │       ├── filters/remote_players_dont_speak.yaml
│   │       └── prompts/submodules/...
│   ├── daemon/
│   │   ├── bridge_daemon.py         # Démon HTTP/SQLite/Overlay/PocketTTS/MJ IA (:8765)
│   │   ├── coop_launcher_gui.py     # Interface graphique complète (tkinter)
│   │   ├── config.example.json      # Exemple de configuration sans données privées
│   │   └── SkyrimNet_Coop_Launcher.bat
│   └── stserver_lua/
│       └── SkyrimNetBridge/         # Module Lua optionnel pour SkyrimTogetherServer
├── tools/
│   ├── build_esp.py                 # Générateur Python pur de SkyrimNetTogetherBridge.esp (ESL)
│   ├── TESV_Papyrus_Flags.flg       # Flags compilateur Papyrus
│   ├── caprica/Caprica.exe          # Compilateur Papyrus open-source
│   └── vanilla_stubs/               # Stubs minimaux Skyrim SE pour compilation hors Creation Kit
└── dist/                            # Binaires compilés prêts pour MO2 (.esp + .pex)
```

---

## Recompiler le mod depuis les sources

1. **Régénérer `SkyrimNetTogetherBridge.esp`** (Python 3 standard uniquement) :
   ```powershell
   python tools\build_esp.py
   ```
2. **Recompiler les scripts Papyrus (`.psc` → `.pex`) avec Caprica** :

   > **Sources requises** : le `.psc` importe `MiscUtil` / `JsonUtil` / `StorageUtil` (PapyrusUtil AE SE), `SkyrimTogetherUtils` (STR) et `SkyrimNetApi` (SkyrimNet 1.4.2). Les stubs de `tools/vanilla_stubs/` ne couvrent que les types vanilla.
   > **Piège** : dans une fonction `Global`, les propriétés `AutoReadOnly` du script sont **inaccessibles** → utiliser des constantes littérales.

   ```powershell
   cd src\papyrus
   ..\..\tools\caprica\Caprica.exe --game skyrim --flags ..\..\tools\TESV_Papyrus_Flags.flg `
     --import "..\..\tools\vanilla_stubs;.;<PapyrusUtil>\Scripts\Source;<STR>\scripts\source;<SkyrimNet 1.4.2>\Source\Scripts" `
     --output ..\..\build\scripts SNTB_Controller.psc SNTB_PlayerAlias.psc
   ```
3. **Déployer** : copier `build\scripts\*.pex` → `dist\Scripts\`, puis `dist\` → `mods\SkyrimNet Together Bridge\`.

## Tests

- `python -B tools\check_proximity_offline.py` — logique du filtre de proximité (16 assertions, aucun socket).
- `powershell -File tools\check_security.ps1` — token partagé (401/200) + rate-limit `/mj-ai` (429).
- `powershell -File tools\check_solo.ps1` — **diagnostic complet sans second PC** : config, `.pex` vs dernier lancement, décorateurs dans `SkyrimNet.log`, état Papyrus, test décisif des opinions par UUID, passerelle + token.
- `python -B tools\diag_identity.py "<...>\SkyrimNet-*.db"` — diagnostic de la clé d'identité des acteurs (lecture seule).

## Licence
Distribué sous licence **MIT** — libre d'utilisation, d'audit, de modification et de redistribution.
