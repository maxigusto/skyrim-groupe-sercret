# Tutoriel Complet d'Installation — Skyrim Together + SkyrimNet (JDR Coop)

> **Version requise du jeu :** `Skyrim Special Edition v1.7.104.0`  
> **SKSE requis :** `SKSE64 v2.3.1` (inclus dans `00_SKSE64_A_Extraire_Dans_Dossier_Jeu\`)  
> **Prérequis système :** **Python 3.10+** installé sur Windows (cocher *"Add Python to PATH"* à l'installation).

---

## Contenu de ce dossier

- `00_SKSE64_A_Extraire_Dans_Dossier_Jeu\` — SKSE64 2.3.1 exact pour Skyrim 1.7.104.
- `01_Archives_Mods_MO2\` — Les **23 mods** préconfigurés 1.7.104 (dont **STFU v1.3.0** et notre pont **SkyrimNet Together Bridge**).
- `02_Logiciel_Lanceur_Coop_JDR\` — Notre logiciel graphique complet (configuration réseau, relais vocal PocketTTS, jets de dés `d20`, Maître du Jeu IA).
- `03_Config_SkyrimNet_Sans_Cle_API\` — Pré-réglages de modèles OpenRouter économiques (sans clé API personnelle).
- `04_Ordre_MO2\` — Ordre exact des mods (`modlist.txt`, `plugins.txt`, `loadorder.txt`) + patch Français & Accents (`é, à, ç`).
- `05_Code_OpenSource_Pour_IA\` — Code source complet open-source (licence MIT) + documentation d'architecture pour vos agents IA.

---

## Étape 1 — Installer SKSE64 dans le dossier du jeu
1. Ouvre `00_SKSE64_A_Extraire_Dans_Dossier_Jeu\SKSE64_2.3.1_pour_Skyrim_1.7.104.7z`.
2. Extrais tout son contenu **directement à la racine de ton jeu Skyrim SE** (là où se trouve `SkyrimSE.exe`).

---

## Étape 2 — Installer les 23 mods dans Mod Organizer 2 (MO2)
Installe les **23 archives** de `01_Archives_Mods_MO2\` dans MO2 et coche-les toutes (aucun choix FOMOD compliqué, toutes les DLL sont déjà celles de la `1.7.104`) :

| # | Archive | Rôle dans le pack Coop JDR |
|---|---|---|
| `01` | `01_Address_Library_All_in_One.zip` | Base d'adresses mémoire SKSE (`versionlib-1-7-104-0.bin`) |
| `02` | `02_CrashLogger_59818_1.27.0_2026.zip` | Diagnostic en cas de crash |
| `03` | `03_powerofthree_s_Papyrus_Extender__AE_.zip` | Fonctions SKSE étendues (build `1.7.104`) |
| `04` | `04_SkyUI.zip` | Interface inventaire & menus MCM |
| `05` | `05_MCM_Helper.zip` | Sauvegarde automatique des réglages MCM |
| `06` | `06_Media_Keys_Fix.zip` | Correctif touches multimédia |
| `07` | `07_Prisma_UI.zip` | Moteur d'interface HTML/CSS en jeu (requis par STFU / Magelight) |
| `08` | `08_Skyrim_Together_Reborn_69993_1.8.4_2026.zip` | Multijoueur coopératif (STR 1.8.4) |
| `09` | `09_SkyrimNet_1.4.2_198346_1.4.2_2026.zip` | Moteur IA des PNJ (`SkyrimNet 1.4.2`) + voix locales PocketTTS |
| `10` | **`10_STFU.zip` (`STFU v1.3.0`)** | **Coupe les répliques vanilla répétitives des PNJ pour qu'ils ne coupent pas la parole à l'IA** *(menu en jeu via touche `Inser` ou MagelightUI)* |
| `11` | `11_Configurable_Commentary_Rate.zip` | Réduit la fréquence des commentaires aléatoires vanilla |
| `12` | `12_Better_Facial_Animations.zip` | Expressions faciales améliorées pendant les dialogues IA |
| `13` | `13_BodyLanguage_198353_2.2.2_2026.zip` | Langage corporel & postures des PNJ |
| `14` | `14_Relationships.zip` | Système de relations dynamiques SkyrimNet |
| `15` | `15_SeverActions_-_SkyrimNet_Action_Pack.zip` | Actions physiques déclenchables par les PNJ IA |
| `16` | `16_imGui_Icons.zip` | Icônes d'interface SKSE |
| `17` | `17_UIExtensions.zip` | Menus étendus en jeu |
| `18` | `18_MagelightUI_1.11.0_193303_1.11.0_2026.zip` | Hôte d'interface moderne pour mods PrismaUI (dont STFU) |
| `19` | `19_PapyrusUtil_AE_SE.zip` | Stockage JSON/mémoire partagée (`StorageUtil` / `JsonUtil`) |
| `20` | `20_SKSE_Menu_Framework_120352_3.24_2026.zip` | Framework de menus SKSE |
| `21` | `21_Phantasm_1.3.0_197470_1.3.0_2026.zip` | Intégration visuelle & effets SkyrimNet |
| `22` | `22_powerofthree_s_Tweaks_1.18.0__1.7.104_.zip` | Correctifs moteur indispensables (build `1.7.104`) |
| `23` | **`23_SkyrimNet_Together_Bridge.zip`** | **Notre pont natif STR ↔ SkyrimNet + Lanceur Coop JDR + MJ IA** |

### Ordre MO2 & Français / Accents (`é, à, ç`)
- Copie `modlist.txt`, `plugins.txt` et `loadorder.txt` depuis `04_Ordre_MO2\` dans le dossier de ton profil MO2 (`MO2\profiles\Default\`).
- Lance `04_Ordre_MO2\Patch_Skyrim_Francais_Et_Accents.bat` (et glisse ton `MO2\profiles\Default\skyrim.ini` dedans) pour activer le français **et** corriger la police d'accents (`Interface\FontConfig.txt`).

---

## Étape 3 — Configurer SkyrimNet & ta clé API OpenRouter
1. Lance le jeu une première fois depuis MO2 via **`Skyrim Together Reborn`** (`SkyrimTogether.exe`), puis quitte au menu principal (cela crée les dossiers dans `overwrite\`).
2. Copie le contenu de `03_Config_SkyrimNet_Sans_Cle_API\` dans :
   `MO2\overwrite\SKSE\Plugins\SkyrimNet\config\`
3. Ajoute la clé API OpenRouter (la tienne ou celle partagée en privé par Maxence) :
   - Soit en déposant le fichier `Providers.yaml` dans `MO2\overwrite\SKSE\Plugins\SkyrimNet\config\`,
   - Soit en ouvrant `http://127.0.0.1:8080` pendant que le jeu tourne → onglet **Providers** → colle la clé OpenRouter.

---

## Étape 4 — Configurer le Logiciel `SkyrimNet Coop Launcher` (zéro JSON à éditer)
1. Pour jouer à distance sur Internet sans toucher à ta box, installe **Tailscale** (gratuit, 2 min) et rejoins le même réseau que tes amis *(ou utilisez vos IP locales `192.168.x.x` en LAN / port TCP `8765` ouvert sur la box)*.
2. Double-clique sur **`02_Logiciel_Lanceur_Coop_JDR\SkyrimNet_Coop_Launcher.bat`** *(aussi présent dans `MO2\mods\SkyrimNet Together Bridge\SKSE\Plugins\SkyrimNetTogether\`)*.
3. Va dans l'onglet **`Configuration & Réseau`** :
   - **Rôle** : `Joueur (Client)` *(Maxence met `Hôte`)*
   - **Mode** : `Option A (Chacun son SkyrimNet + PocketTTS croisé)`
   - **Nom de ton perso** : le nom exact de ton personnage en jeu
   - **IP(s) des amis** : colle les IP de tes amis (1 par ligne, ex. `100.84.12.45`)
   - **Dossier MO2 overwrite** : clique sur **« Parcourir... »** et sélectionne le dossier `overwrite` de ton MO2
   - Laisse coché **« Relais vocal PocketTTS automatique »**
   - Clique sur **💾 Sauvegarder la configuration**, puis sur **🛡 Ouvrir le Pare-feu Windows (port 8765)**.
4. Clique sur **Copier** à côté de ton IP (en haut de l'onglet) et envoie-la à Maxence.

---

## Étape 5 — Lancer une session JDR !
1. Ouvre **`SkyrimNet_Coop_Launcher.bat`** → clique sur **▶ DÉMARRER LA PASSERELLE** (et **🔌 Tester connexion amis** pour vérifier que les pastilles sont vertes).
2. Dans **MO2**, ajoute `SkyrimTogether.exe` (situé dans `mods\Skyrim Together Reborn...\SkyrimTogetherReborn\SkyrimTogether.exe`) comme exécutable et clique sur **Run**.
3. Crée ton personnage **avant** de te connecter (évite `showracemenu` après connexion).
4. En jeu, appuie sur **`F2`** (ou **`Ctrl Droit`**) → **Connect** → entre l'adresse du serveur (ex. `de.playtogether.gg:10010` ou l'IP de l'hôte) → rejoignez tous la même **Party** dans *Player Manager*.
5. *(Astuce STFU)* : appuie sur **`Inser`** en jeu pour ouvrir le menu **STFU** et activer le blocage des salutations/commentaires vanilla si les PNJ parlent tout seuls.

### Règles d'or des sauvegardes en Coop
- Avant de quitter une session : regroupez-vous au même endroit (hors combat/dialogue) et faites chacun une **sauvegarde manuelle**.
- À la session suivante : rechargez cette sauvegarde, reconnectez-vous et reformez le groupe avec le **même chef de groupe**.
- Évitez le `F9` (chargement rapide) en pleine session.
