# Synthèse & Modlist Coop JDR (`Skyrim Together` + `SkyrimNet`)

Document synchronisé avec [ta discussion de configuration](conversation://ea9fcc60-1a8f-4706-8663-a9354cdf39c4) et l'état en direct de tes dossiers à 19h13.

---

## 1. Ce qui a été pris en note (Contexte & Objectif JDR Coop)

* **Dossier du jeu actif :** `D:\Games\skyrim SE` (`SkyrimSE.exe` **`v1.7.104.0`**) avec **`SKSE64 2.3.1`** (`skse64_1_7_104.dll`) installé et les clés Registre `TiltedEvolution` (`TitlePath` / `TitleExe`) bien pointées dessus.
* **Instance MO2 Coop dédiée (Portable & Isolée) :** `D:\Games\mod skyrim` ([ModOrganizer.ini](file:///D:/Games/mod%20skyrim/ModOrganizer.ini)), séparée de ton ancienne instance Solo `AppData` pour éviter tout conflit avec tes vieux mods `1.5.97` et faciliter le partage du dossier `mods` avec ton ami.
* **Configuration IA déjà migrée dans `D:\Games\mod skyrim\overwrite` :** Tes modèles vocaux français (**PocketTTS** / `voices`) et ta config **OpenRouter** optimisée à bas coût sont déjà copiés.
* **Objectif final (JDR à 2 PC avec un pote via Radmin VPN / Tailscale) :**
  1. Avoir une **modlist identique, légère et ultra-stable** que ton pote pourra installer en un clin d'œil.
  2. Coder une **Passerelle Coop `Skyrim Together` ↔ `SkyrimNet`** pour que :
     * Les PNJ partagent **une seule mémoire commune du monde** (pas d'univers parallèles entre vos deux PC),
     * Chaque PNJ puisse avoir **une opinion / relation différente envers toi vs envers ton pote** (selon qui l'insulte, l'aide ou le paie),
     * **Vous entendiez tous les deux la voix TTS française et voyiez la même réplique** en temps réel, avec la possibilité que chacun utilise sa propre clé API OpenRouter (celui qui parle au PNJ paie l'appel LLM, puis diffuse la réponse à l'autre !).

---

## 2. Alerte Immédiate sur ton Instance Portable `D:\Games\mod skyrim`

Actuellement, [D:\Games\mod skyrim\profiles\Default\modlist.txt](file:///D:/Games/mod%20skyrim/profiles/Default/modlist.txt) contient **6 mods** :
`Address Library All in One` • `Skyrim Together Reborn 1.8.4` • `SkyUI` • `JContainers SE 4.3.4` • `Prisma UI` • `SkyrimNet 1.3.1`.

> [!WARNING]
> **Il manque 4 dépendances obligatoires de `SkyrimNet` et `Prisma UI`** dans `D:\Games\mod skyrim\mods\` (sans elles, l'UI de SkyrimNet ou ses scripts Papyrus ne fonctionneront pas en jeu) :

1. **`Media Keys Fix` (`1.0.2`)** — requis par *Prisma UI* ➜ **Déjà présent** dans ton ancien MO2, prêt à copier !
2. **`powerofthree's Tweaks` (`1.17.1`)** — requis par *Papyrus Extender* ➜ **Déjà présent** dans ton ancien MO2, prêt à copier !
3. **`powerofthree's Papyrus Extender` (`6.5.2`)** — requis par *SkyrimNet* ➜ **Déjà présent** dans ton ancien MO2, prêt à copier !
4. **`PapyrusUtil AE SE`** (pour `1.6.1170+ / 1.7.104`) — requis par *SkyrimNet* ➜ *(Attention : ne copie **pas** celui de ton ancien MO2 qui date de 2020 pour `1.5.97` ; télécharge la dernière version AE sur Nexus Mods).*

> [!TIP]
> Dans ton ancien MO2, tu as aussi **`SkyrimNet14`** (build du `30/11/2026`, plus récent que `SkyrimNet 1.3.1` du `21/11/2026`). Une fois le lancement de base validé, on pourra basculer sur `SkyrimNet14` si tu préfères ses dernières nouveautés.

---

## 3. La Modlist Coop JDR Finale (À partager à l'identique avec ton pote)

Voici la liste exacte, ordonnée et épurée à mettre dans `D:\Games\mod skyrim` (zéro désynchro réseau, prête pour la passerelle) :

### Niveau 1 — Le Socle Indispensable (À valider en premier en jeu avec `F2`)
1. `Address Library All in One` *(v13 — `1.7.104.0`)* — ✅ Déjà dans l'instance portable
2. `SSE Engine Fixes` *(version AE `1.6.1170+ / 1.7.x`)* — 📥 À télécharger *(fortement conseillé pour éviter les crashs moteur)*
3. `powerofthree's Tweaks` (`1.17.1`) — 📦 À copier depuis ton ancien MO2
4. `powerofthree's Papyrus Extender` (`6.5.2`) — 📦 À copier depuis ton ancien MO2
5. `PapyrusUtil AE SE` *(version `1.7.104`)* — 📥 À télécharger
6. `JContainers SE` (`4.3.4`) — ✅ Déjà dans l'instance portable
7. `SkyUI` + `MCM Helper` (`1.6.3`) — ✅ `SkyUI` déjà là / 📦 `MCM Helper` à copier depuis ton ancien MO2
8. `Media Keys Fix` (`1.0.2`) + `Prisma UI` (`1.5.1`) — ✅ `Prisma UI` déjà là / 📦 `Media Keys Fix` à copier
9. `Skyrim Together Reborn` (`1.8.4`) — ✅ Déjà dans l'instance portable

### Niveau 2 — La Couche JDR IA (À activer une fois la connexion à 2 testée)
10. `SkyrimNet` (`1.3.1` ou `SkyrimNet14`) — ✅ Déjà dans l'instance portable
11. `SeverActions - SkyrimNet Action Pack` (`4.9.2`) — 📦 Déjà dans ton ancien MO2 *(permet aux PNJ de donner de l'or, suivre, attaquer, envoyer des coursiers — la passerelle veillera à ne déclencher l'action que sur le PC maître de cellule !)*
12. `Relationships` (`SkyrimNetRelationships.dll`) — 📦 Déjà dans ton ancien MO2 *(excellent support pour gérer les affinités, qu'on étendra par joueur dans la passerelle)*
13. `Better Facial Animations` + `BodyLanguage` (`2.2.2`) — 📦 Déjà dans ton ancien MO2 *(purement visuel/expressif pendant que les PNJ parlent, sans casser STR)*
14. `Configurable Commentary Rate` + `STFU` — 📦 Déjà dans ton ancien MO2 *(évite que les PNJ vanilla coupent la parole au TTS IA quand vous êtes deux à marcher à côté d'eux !)*

### Niveau 3 — Confort JDR & Immersion Coop (Optionnels, 100% sûrs en multi)
15. `CrashLogger` (`1.27.0`) — 📦 Déjà dans ton ancien MO2 *(indispensable pour diagnostiquer le moindre crash pendant le dev de la passerelle)*
16. `Better Third Person Selection (BTPS)` & `QuickLoot IE` — 📥 Optionnels *(fouille et ciblage sans pause)*
17. `Adamant` + `Mysticism` + `Aetherius` + `Mundus` *(Suite Simonrim)* — 📥 Optionnels si vous voulez des arbres de talents JDR plus riches que le vanilla sans aucun bug réseau.
18. Visuels déjà en ta possession *(optionnels selon le PC de ton pote)* : `Cathedral - 3D Landscapes`, `Vanaheimr - Landscapes`, `Simple Lighting Overhaul`, `Enhanced Blood Textures`, `Common Clothing Expansion`.

---

## 4. Architecture retenue pour ta Passerelle Coop (2 PC • Clés API individuelles • Opinions par joueur)

D'après tes critères dans l'autre discussion, l'architecture **Pair-à-Pair + Module Lua `STServer`** est la plus maligne :

```mermaid
flowchart LR
    subgraph PC1["Ton PC (Maxence + STServer)"]
        STR1["Skyrim Together Client 1"]
        SN1["SkyrimNet (:8080) + Ta Clé OpenRouter"]
        Bridge1["Agent Passerelle Local (Python)"]
        Lua["STServer + Module Lua (Positions & Groupe)"]
    end

    subgraph PC2["PC de ton Pote (Radmin VPN / Tailscale)"]
        STR2["Skyrim Together Client 2"]
        SN2["SkyrimNet (:8080) + Sa Clé OpenRouter"]
        Bridge2["Agent Passerelle Local (Python)"]
    end

    Lua <-->|"Positions 3D & Noms des 2 Persos"| Bridge1
    Bridge1 <-->|"Sync WebSocket LAN (VPN)"| Bridge2
    Bridge1 <-->|"HTTP :8080 + SQLite + .prompt"| SN1
    Bridge2 <-->|"HTTP :8080 + SQLite + .prompt"| SN2
```

1. **Chacun sa clé API OpenRouter :** Quand **tu** parles à un PNJ, c'est **ton** `SkyrimNet` qui génère la réponse et le `.wav` PocketTTS avec ta clé ; quand **ton pote** parle à un PNJ, c'est **son** `SkyrimNet` qui génère avec sa clé (pendant que l'autre `SkyrimNet` est mis en écoute passive pour ne jamais répondre en double !).
2. **Diffusion Voix + Mémoire Partagée :** Dès qu'un des deux PC génère une réplique IA + son fichier `.wav`, l'agent passerelle l'envoie instantanément via votre VPN local à l'autre PC pour :
   * Jouer la voix française du PNJ et afficher le sous-titre chez le second joueur,
   * Insérer l'événement dans la mémoire SQLite / fiche `.prompt` des deux côtés (`"Alex a dit à Hulda : ..."` vs `"Maxence a dit à Hulda : ..."`).
3. **Opinions distinctes par joueur :** Le sous-module Jinja2 injecté par la passerelle maintiendra deux jauges/notes distinctes dans la bio de chaque PNJ rencontré :
   * `Opinion sur Maxence (Nordique) : Confiant (+25) — lui a payé une tournée.`
   * `Opinion sur [Nom du Pote] (Khajiit) : Méfiant (-15) — a essayé de crocheter sa porte.`
