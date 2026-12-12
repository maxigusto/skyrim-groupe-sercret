# ARCHITECTURE_POUR_IA.md — Spécification Technique Complète (AI-First Reference)

Ce document est conçu pour permettre à n'importe quel **agent IA** (Claude, GPT, Gemini, Cursor, Windsurf, Antigravity) de comprendre, auditer, déboguer ou étendre `SkyrimNet Together Bridge` immédiatement sans deviner le fonctionnement interne de **Skyrim Together Reborn (1.8.4)** ni de **SkyrimNet (1.3.1+)**.

---

## 1. Environnement cible & Contraintes moteur

- **Binaire jeu** : `SkyrimSE.exe v1.7.104.0` + `SKSE64 v2.3.1` + `Address Library v13` (`versionlib-1-7-104-0.bin`).
- **Attention aux plugins SKSE (`.dll`) sur `1.7.104`** :
  - `powerofthree's Tweaks` (`v1.18.0`) et `Papyrus Extender` (`v6.5.2`) : utiliser la branche **`AE/`** du FOMOD (conçue pour `1.7.99+`), **PAS** `AE1170/` (qui cible `1.6.1170`).
  - `Papyrus Tweaks 4.1.1` et `JContainers 4.3.4` ne chargent pas sur `1.7.104` → toute persistance JSON/clé-valeur passe par **`PapyrusUtil AE SE v4.8`** (`StorageUtil` + `JsonUtil`).
- **Police & Accents français** : `Skyrim.ini` doit avoir `sLanguage=FRENCH`, `Skyrim - Voices_fr0.bsa` et **`sFontConfigFile=Interface\FontConfig.txt`** (certains builds ont `FontConfig_ja.txt` par défaut, ce qui casse `é, à, ç`).

---

## 2. Architecture globale en 3 couches

```text
[Jeu Skyrim SE + STR 1.8.4 + SkyrimNet 1.3.1]
  ├── SkyrimNetTogetherBridge.esp (ESL, FormVersion 44)
  │     ├── FACT 0x000800 : SNTB_RemotePlayerFaction
  │     └── QUST 0x000801 : SNTB_BridgeQuest (StartGameEnabled)
  │           ├── SNTB_Controller.pex  <-- Pont Papyrus (STR <-> SkyrimNet <-> JsonUtil)
  │           └── SNTB_PlayerAlias.pex <-- Re-init sur OnPlayerLoadGame
  ├── SKSE/Plugins/SkyrimNet/external/maxence.skyrimnet_together/
  │     ├── filters/remote_players_dont_speak.yaml
  │     └── prompts/submodules/{character_bio,guidelines}/0140_together_coop*.prompt
  └── HTTP Local 127.0.0.1:8080 (API native C++ de SkyrimNet.dll)
        ▲
        │ Appels JSON (/debug?api=execute-quest-function, /test?api=tts, /test?api=audio)
        │ + Lecture SQLite RO (SkyrimNet-*.db) + Watch overlay/prompts/
        ▼
[bridge_daemon.py (:8765)]  ◄════ HTTP POST JSON (LAN / Tailscale / Port 8765) ════►  [bridge_daemon.py Amis (:8765)]
        ▲
        │ Contrôle local HTTP + Sous-processus
        ▼
[coop_launcher_gui.py] (Interface graphique Tkinter 4 onglets + MJ IA OpenRouter)
```

---

## 3. Détails internes critiques de SkyrimNet 1.3.1 (Pièges évités)

1. **Moteur de templates = C++ `Inja` (PAS Python Jinja2 !)** :
   - L'opérateur Jinja2 `{% if var is defined %}` **n'existe pas** dans Inja et provoque une erreur de parsing fatale.
   - Toujours utiliser : `{% if actorUUID and actorUUID != 0 %}` et filtrer `render_mode` (`full`, `thoughts`, `transform`).
2. **Signature obligatoire des Décorateurs Papyrus** :
   - Tout décorateur enregistré via `SkyrimNetApi.RegisterDecorator(id, script, func)` est appelé par SkyrimNet C++ avec **exactement 1 argument `Actor`** (résolu depuis l'UUID passé dans le template : `{{ sntb_coop_players(actorUUID) }}`).
   - Une fonction Papyrus `Global` à 0 argument échouera silencieusement. Signature requise :
     `String Function DecorateCoopPlayers(Actor akActor) Global`
3. **Anti-Hijack des avatars distants Skyrim Together** :
   - `SkyrimTogetherUtils.IsRemotePlayer(Actor)` est une fonction native exposée par STR 1.8.4.
   - Sur un avatar distant STR, **`akActor.GetDisplayName()` renvoie souvent `""` (chaîne vide)** ! Il faut impérativement une chaîne de fallback :
     `GetDisplayName()` → `GetLeveledActorBase().GetName()` → `GetActorBase().GetName()` → `SNTB_PeerName` → `"Compagnon"`.
   - Pour empêcher SkyrimNet de faire parler l'avatar d'un ami comme un PNJ, `SNTB_Controller` l'ajoute dynamiquement à :
     - `SNTB_RemotePlayerFaction` (`0x000800` dans `SkyrimNetTogetherBridge.esp`)
     - `SkyrimNet_ActorBlacklistFaction` (`0x0012DB` dans `SkyrimNet.esp`)
4. **Synthèse vocale PocketTTS native sans 2e appel LLM (`SkyrimNet 1.4.2` + fallback `1.3.1`)** :
   - PocketTTS streame l'audio en RAM sans écrire de `.wav` sur le disque lors des dialogues normaux.
   - **Important (`SkyrimNet 1.4.2` vs `1.3.1`)** : la version `1.4.2` a supprimé l'ancienne UI `web/` et remplacé les routes `/test?api=...` par `/config?api=...` et `/audio?api=...` (avec le champ `actorUUID` au lieu de `character_uuid`). `bridge_daemon.py` implémente les routes `1.4.2` en priorité avec fallback transparent sur `1.3.1` :
     1. `GET /config?api=nearby-characters` *(fallback `1.3.1`: `/test?api=nearby-characters`)* → récupère `actorUUID` (ou `uuid`) correspondant au `name` du PNJ.
     2. `POST /config?api=test-tts` *(fallback `1.3.1`: `/test?api=tts`)* avec `{"text": "...", "actorUUID": "<uuid>", "character_uuid": "<uuid>"}` → renvoie `{"audio_id": "tts_..."}`.
     3. `GET /audio?api=stream&id=tts_...` *(fallback `1.3.1`: `/test?api=audio&id=tts_...`, ou lecture directe `POST /audio?api=play`)* → renvoie un flux `audio/wav` (`RIFF`) pur, joué immédiatement via `winsound.PlaySound`.
5. **Proximité spatiale & Atténuation 3D du volume (`hear_distance_m`, défaut `20 m` = `1400` unités Skyrim, `1 m ≈ 70` unités)** :
   - **Important — unités** : l'API `nearby-characters` renvoie des **UNITÉS DE JEU** (`~70 unités = 1 m`). Exemple mesuré : `Gerdur distance=1608.89` alors que le prompt affiche `22.92 meters away` → `1608.89 / 70,19`. Les prompts affichés par SkyrimNet sont **déjà convertis en mètres** ; seule l'API brute est en unités.
   - `bridge_daemon._api_distance_to_meters()` divise donc par `skyrimnet_distance_divisor` (défaut `70`) **avant** de comparer à `hear_distance_m`. Ne jamais comparer directement `c["distance"]` à une valeur en mètres.
   - **Double filtre Python + Papyrus `GetDistance`** :
     - Dans `bridge_daemon.py` (`compute_audibility` / `is_actor_near`), le daemon croise `remote_count` de `SkyrimNetTogetherState.json` (0 = avatar de l'ami absent de la cellule) **et** la distance du PNJ via `fetch_skyrimnet_nearby_characters` (routes 1.4.2 + fallback 1.3.1). Les erreurs et noms introuvables sont **fail-open** (on entend), pour ne jamais couper un dialogue valide.
     - Le verdict est **propagé au pair** dans le payload `/sync-dialogue` (`audible`, `heard_npc`, `hear_distance_m`) : les deux PC appliquent la même décision, et aucun WAV n'est joint si personne n'entend.
     - Dans `SNTB_Controller.psc` (`IsConversationWithinHearRange`), `kPlayer.GetDistance(remoteActor)` revérifie nativement la distance avant tout `Debug.Notification` ou `RegisterDialogueToListener`.
6. **Identité des acteurs : cle STABLE inter-PC (jamais le `form_id` brut)** :
   - Le `form_id` dépend du load order : il **diffère entre le PC hôte et celui du pote**. Ne jamais l'utiliser comme cle de données partagées.
   - Utiliser `SkyrimNetApi.GetEntityUUID(Actor)` (hex majuscule, unique, stable, disponible dès SkyrimNet 1.3.1). Vérifié sur une base réelle : **25 UUID pour 25 acteurs, 0 doublon**.
   - `DecorateNpcOpinions` lit désormais `SNTB_Op_<UUID>` avec **repli** sur `SNTB_Op_<nom>` (rétrocompatibilité des données déjà écrites).
   - Raison mesurée (base réelle) : sans UUID, **3 collisions de noms** — `Garde de Blancherive` (2 acteurs : form 112451 / 112455), `Poulet` (3 acteurs), `Unknown` (3 acteurs) — qui fusionneraient les opinions de PNJ différents.

   - **La mémoire reste partagée** : un dialogue hors de portée n'est pas affiché ni joué, mais il est **toujours journalisé** (`add_dialogue` + `UpdateSharedHistory`) pour que le PNJ s'en souvienne si un autre joueur vient lui parler plus tard.
   - Mettre `hear_distance_m` à `0` désactive complètement le filtre de proximité.

---

## 4. Fonctions Papyrus exposées par `SNTB_Controller.psc`

Appelables à chaud depuis Python via `POST http://127.0.0.1:8080/debug?api=execute-quest-function` (`questEditorId: "SNTB_BridgeQuest"`, `scriptName: "SNTB_Controller"`) :

- `ScanRemotePlayers()` : boucle toutes les 3 s (`OnUpdate`), détecte les joueurs STR dans un rayon de `4000` unités (~57 m), blackliste leurs avatars, et écrit `StorageUtilData/SkyrimNetTogetherState.json`.
- `SyncRemotePlayerSpeech(remotePlayerName, targetNpcName, messageText, triggerAiReply)` :
  - `triggerAiReply=True` (**Option B**) : cible l'avatar STR distant via `FindRemotePlayerActor` (pour que le PNJ regarde physiquement l'ami et non le joueur local !) et appelle `SkyrimNetApi.DirectNarration`.
  - `triggerAiReply=False` (**Option A**) : affiche `[Ami -> PNJ] ...` en HUD (`Debug.Notification`) et appelle `RegisterPersistentEvent`.
- `RelayNpcReply(npcName, addressedPlayerName, replyText)` : affiche `[PNJ] ...` en HUD et enregistre la réplique dans la mémoire locale (`RegisterDialogueToListener`).
- `UpdateSharedHistory(historyBlock)` / `UpdateNpcOpinions(npcName, opinionsBlock)` : met à jour `StorageUtil` lu par les décorateurs Inja.
- `SyncSharedMemory(actorName, content, isWorldKnowledge)` : injecte souvenirs/journaux/lore mondial via `RegisterPersistentEvent` ou `SkyrimNetApi.AddWorldKnowledge`.
- `RollD20Check(playerName, targetNpcName, skillName, totalRoll, verdictLabel, narrationText, triggerNpcReaction)` : affiche le résultat `d20` en HUD sur tous les PC et déclenche `DirectNarration` côté lanceur.
- `NarrateScene(narrationText, addToLore)` : affiche `[Narrateur] ...` en HUD et l'ajoute au Lore.
- `InjectNpcThought(npcName, thoughtHint)` : déclenche `SkyrimNetApi.GenerateNPCThought`.
- `ToggleGmFreeCam(enableCam, camSpeed)` : mode caméra libre MJ.

---

## 5. Schéma SQLite SkyrimNet surveillé & Protocole Réseau (`:8765`)

`bridge_daemon.py` ouvre la dernière base `overwrite/SKSE/Plugins/SkyrimNet/data/SkyrimNet-*.db` en **lecture seule (`?mode=ro`)** toutes les `0.6 s` et surveille :
1. `events` (`dialogue` dans `event_data`) → `POST /sync-dialogue` vers tous les `peer_urls`.
2. `memories` (`JOIN uuid_mappings`) → `POST /sync-memory` (dédupliqué par hash SHA-256 `SEEN_MEM_HASHES` pour éviter toute boucle infinie A↔B).
3. `diary_entries` (`JOIN uuid_mappings`) → `POST /sync-memory`.
4. Dossier `overwrite/SKSE/Plugins/SkyrimNet/overlay/prompts/` (toutes les `3 s`) → `POST /sync-overlay` (réplique les bios dynamiques et quêtes MJ avec anti-boucle SHA-256 et protection anti path-traversal).

Autres endpoints `:8765` :
- `GET /status` : état complet JSON (Papyrus live, joueurs, opinions, historique).
- `POST /remote-talk` : relais Option B.
- `POST /world-lore` : grave un fait JDR via `AddWorldKnowledge` sur tous les PC.
- `POST /jdr-roll` : lance un `d20` avec bonus/compétence et diffuse le verdict à tous les pairs.
- `POST /mj-narrate` : narration MJ synchronisée (HUD + voix PocketTTS `Narrator`).
- `POST /mj-ai` & `POST /mj-context` : moteur **Maître du Jeu IA** autonome (appelle OpenRouter avec le modèle choisi `mj_model`, parse le plan JSON et applique automatiquement lore, pensées PNJ, bios `overlay/prompts/characters/` et quêtes `overlay/prompts/submodules/guidelines/` sur tous les PC).

---

## 6. Sécurité & Confidentialité

- **Aucune clé API** n'est stockée dans le code ni transmise entre pairs (`/sync-*` ne transporte que du texte de jeu).
- `read_openrouter_key_local()` lit la clé OpenRouter localement en RAM depuis `overwrite/SKSE/Plugins/SkyrimNet/config/Providers.yaml` uniquement pour les requêtes `/mj-ai` vers `https://openrouter.ai/api/v1/chat/completions`.
- `Providers.yaml` et `config.json` personnel sont exclus par `.gitignore` et exclus du pack partageable.
- **Token partagé (`auth_token`)** : s'il est renseigné dans `config.json` (valeur identique sur tous les PC), il est exigé sur **toutes** les routes via le header `X-Coop-Token`, sinon `401`. Le tableau de bord `GET /` reste accessible **uniquement depuis la machine locale** et y injecte le token.
- **Écoute par défaut sur `127.0.0.1`** : pour jouer en réseau, mettre `listen_host` à `0.0.0.0` **et** définir `auth_token` (un avertissement explicite s'affiche sinon).
- **Rate-limit** : `/mj-ai` est plafonné (`rate_limit_per_min`, défaut `10/min` par adresse) pour protéger la facture OpenRouter. Réponse `429` au-delà.
- `dist/` ne contient qu'un `config.json` **neutre** (`NomDeTonPerso`), jamais une configuration personnelle.
- **Identité des acteurs** : ne jamais partager un `form_id` brut entre PC (dépendant du load order) — utiliser `SkyrimNetApi.GetEntityUUID`. Voir §3.6.

---

## 7. Pistes d'évolution futures (V2)

- **Intégration C++ `STRPluginMessagingAPI` (`STRPM`, par Caelvanost)** : permettrait de faire transiter les paquets JSON `:8765` directement dans le canal réseau existant de Skyrim Together Reborn (zéro VPN / zéro port TCP `8765` à ouvrir).
- **Verrou distribué `npc_busy`** : empêcher deux joueurs en Option A de solliciter simultanément le même PNJ à la même seconde.
