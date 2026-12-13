Scriptname SNTB_Controller extends Quest

; =============================================================================
; SkyrimNet Together Bridge - Controleur Papyrus Natif
; Fait le pont natif entre Skyrim Together Reborn (SkyrimTogetherUtils)
; et SkyrimNet (SkyrimNetApi + Decorateurs + Factions + JsonUtil/StorageUtil).
; =============================================================================

String Property STATE_JSON = "SkyrimNetTogetherState" AutoReadOnly
Float Property SCAN_INTERVAL = 3.0 AutoReadOnly

Faction _snBlacklistFaction = None
Faction _sntbRemoteFaction = None
Actor _pendingAnimResetActor = None
Bool _initialized = False

Event OnInit()
    InitializeBridge()
EndEvent

Function InitializeBridge()
    _snBlacklistFaction = Game.GetFormFromFile(0x0012DB, "SkyrimNet.esp") as Faction
    _sntbRemoteFaction = Game.GetFormFromFile(0x000800, "SkyrimNetTogetherBridge.esp") as Faction

    ; Enregistre les decorateurs natifs dans le moteur de prompts de SkyrimNet
    SkyrimNetApi.RegisterDecorator("sntb_coop_players", "SNTB_Controller", "DecorateCoopPlayers")
    SkyrimNetApi.RegisterDecorator("sntb_npc_opinions", "SNTB_Controller", "DecorateNpcOpinions")

    _initialized = True
    Debug.Trace("[SkyrimNetTogetherBridge] Initialise (BlacklistFaction=" + _snBlacklistFaction + ", RemoteFaction=" + _sntbRemoteFaction + ")")

    ; Premier scan immediat puis boucle legere toutes les 3 secondes
    ScanRemotePlayers()
    RegisterForSingleUpdate(SCAN_INTERVAL)
EndFunction

Event OnUpdate()
    If _pendingAnimResetActor
        Actor toReset = _pendingAnimResetActor
        _pendingAnimResetActor = None
        If !toReset.IsInCombat() && !toReset.IsWeaponDrawn()
            Debug.SendAnimationEvent(toReset, "IdleForceDefaultState")
        EndIf
    EndIf
    ScanRemotePlayers()
    RegisterForSingleUpdate(SCAN_INTERVAL)
EndEvent

; -----------------------------------------------------------------------------
; 1. Detection native des joueurs distants Skyrim Together + Anti-Hijack IA
; -----------------------------------------------------------------------------
Function ScanRemotePlayers()
    Actor kPlayer = Game.GetPlayer()
    If !kPlayer
        Return
    EndIf

    String localName = kPlayer.GetDisplayName()
    String localRace = MiscUtil.GetActorRaceEditorID(kPlayer)
    String summary = "- " + localName + " (" + localRace + ", joueur local)"
    Int remoteCount = 0

    Actor[] nearby = MiscUtil.ScanCellNPCs(kPlayer, 4000.0, None, True)
    Int i = 0
    While i < nearby.Length
        Actor akActor = nearby[i]
        If akActor && akActor != kPlayer
            If SkyrimTogetherUtils.IsRemotePlayer(akActor)
                remoteCount += 1

                ; Empeche SkyrimNet de confondre l'avatar du pote avec un PNJ IA
                If _sntbRemoteFaction && !akActor.IsInFaction(_sntbRemoteFaction)
                    akActor.AddToFaction(_sntbRemoteFaction)
                EndIf
                If _snBlacklistFaction && !akActor.IsInFaction(_snBlacklistFaction)
                    akActor.AddToFaction(_snBlacklistFaction)
                EndIf

                String rName = akActor.GetDisplayName()
                If rName == ""
                    ActorBase ab = akActor.GetLeveledActorBase()
                    If !ab
                        ab = akActor.GetActorBase()
                    EndIf
                    If ab
                        rName = ab.GetName()
                    EndIf
                EndIf
                If rName == ""
                    rName = StorageUtil.GetStringValue(None, "SNTB_PeerName", "")
                EndIf
                If rName == ""
                    rName = JsonUtil.GetStringValue(STATE_JSON, "peer_name", "")
                EndIf
                If rName == ""
                    rName = "Compagnon"
                EndIf
                String rRace = MiscUtil.GetActorRaceEditorID(akActor)
                Int distM = (kPlayer.GetDistance(akActor) / 70.0) as Int
                summary += "\n- " + rName + " (" + rRace + ", compagnon humain a " + distM + "m)"
            EndIf
        EndIf
        i += 1
    EndWhile

    StorageUtil.SetStringValue(None, "SNTB_LivePlayers", summary)
    StorageUtil.SetIntValue(None, "SNTB_RemoteCount", remoteCount)

    ; Expose aussi l'etat pour le demon reseau dans StorageUtilData/SkyrimNetTogetherState.json
    JsonUtil.SetStringValue(STATE_JSON, "local_player", localName)
    JsonUtil.SetStringValue(STATE_JSON, "live_players", summary)
    JsonUtil.SetIntValue(STATE_JSON, "remote_count", remoteCount)
    JsonUtil.Save(STATE_JSON, False)
EndFunction

; -----------------------------------------------------------------------------
; 2. Decorateurs Natifs SkyrimNet (appeles depuis les fichiers .prompt Jinja2)
; -----------------------------------------------------------------------------
String Function DecorateCoopPlayers(Actor akActor) Global
    String live = StorageUtil.GetStringValue(None, "SNTB_LivePlayers", "")
    String shared = StorageUtil.GetStringValue(None, "SNTB_SharedHistory", "")
    String result = ""

    If live != ""
        result = "Aventuriers humains presents dans la zone :\n" + live
    Else
        Actor kPlayer = Game.GetPlayer()
        If kPlayer
            result = "Aventurier humain present : " + kPlayer.GetDisplayName()
        EndIf
    EndIf

    If shared != ""
        result += "\n\nDerniers echanges partages du groupe (memoire commune) :\n" + shared
    EndIf

    Return result
EndFunction

String Function DecorateNpcOpinions(Actor akNpc) Global
    If !akNpc
        Return ""
    EndIf
    ; ATTENTION - NE JAMAIS appeler SkyrimNetApi.* ici.
    ; Ce decorateur est execute par SkyrimNet DEPUIS son moteur de rendu Inja, sur un thread de travail.
    ; Rappeler une fonction native de SkyrimNetApi depuis ce callback provoque une RE-ENTRANCE
    ; et un crash EXCEPTION_ACCESS_VIOLATION (lock inc sur un pointeur invalide) dans SkyrimNet.dll.
    ; On lit donc uniquement StorageUtil / JsonUtil, et la cle est resolue cote daemon
    ; (UpdateNpcOpinions ecrit a la fois la cle UUID et la cle nom).
    String npcName = akNpc.GetDisplayName()
    If npcName == ""
        ActorBase ab = akNpc.GetLeveledActorBase()
        If !ab
            ab = akNpc.GetActorBase()
        EndIf
        If ab
            npcName = ab.GetName()
        EndIf
    EndIf
    If npcName == ""
        Return ""
    EndIf
    String opText = StorageUtil.GetStringValue(None, "SNTB_Op_" + npcName, "")
    If opText == ""
        opText = JsonUtil.GetStringValue("SkyrimNetTogetherState", "op_" + npcName, "")
    EndIf
    Return opText
EndFunction

; -----------------------------------------------------------------------------
; 3. Pont de commandes en direct (appele via SkyrimNet HTTP :8080 execute-quest-function)
; -----------------------------------------------------------------------------

Actor Function FindRemotePlayerActor(String preferredName)
    Actor kPlayer = Game.GetPlayer()
    If !kPlayer
        Return None
    EndIf
    Actor[] nearby = MiscUtil.ScanCellNPCs(kPlayer, 4000.0, None, True)
    Actor closest = None
    Float bestDist = 999999.0
    Int i = 0
    While i < nearby.Length
        Actor akActor = nearby[i]
        If akActor && akActor != kPlayer && SkyrimTogetherUtils.IsRemotePlayer(akActor)
            String rName = akActor.GetDisplayName()
            If rName == ""
                ActorBase ab = akActor.GetLeveledActorBase()
                If !ab
                    ab = akActor.GetActorBase()
                EndIf
                If ab
                    rName = ab.GetName()
                EndIf
            EndIf
            If preferredName != "" && rName == preferredName
                Return akActor
            EndIf
            Float d = kPlayer.GetDistance(akActor)
            If d < bestDist
                bestDist = d
                closest = akActor
            EndIf
        EndIf
        i += 1
    EndWhile
    Return closest
EndFunction

; Regle la portee d'ecoute maximale en metres (0 ou negatif = illimite ; 1m = 70 unites Skyrim)
Int Function SetHearDistanceMeters(Float meters)
    If meters <= 0.0
        StorageUtil.SetFloatValue(None, "SNTB_MaxHearUnits", 0.0)
    Else
        StorageUtil.SetFloatValue(None, "SNTB_MaxHearUnits", meters * 70.0)
    EndIf
    Return 0
EndFunction

; Verification native Papyrus GetDistance : elimine aussi le piege de 2 gardes du meme nom dans 2 villes differentes
Bool Function IsConversationWithinHearRange(Actor remoteActor, Actor npcActor)
    Float maxUnits = StorageUtil.GetFloatValue(None, "SNTB_MaxHearUnits", 1400.0)
    If maxUnits <= 0.0
        Return True
    EndIf
    Actor kPlayer = Game.GetPlayer()
    If !kPlayer
        Return False
    EndIf
    ; Si l'avatar du pote n'est meme pas dans la zone locale (< 57m), la discussion a lieu ailleurs !
    If !remoteActor || remoteActor == kPlayer
        Return False
    EndIf
    If kPlayer.GetDistance(remoteActor) <= maxUnits
        Return True
    EndIf
    If npcActor && kPlayer.GetDistance(npcActor) <= maxUnits
        Return True
    EndIf
    Return False
EndFunction

; Appele quand un joueur distant parle a un PNJ.
; - triggerAiReply = True  (Option B - Cerveau Unique) : force le PNJ a repondre au pote !
; - triggerAiReply = False (Option A - Chacun sa cle)  : enregistre juste l'echange en memoire si a portee d'ecoute.
Int Function SyncRemotePlayerSpeech(String remotePlayerName, String targetNpcName, String messageText, Bool triggerAiReply)
    Actor targetNpc = SkyrimNetApi.FindActorByName(targetNpcName)
    Actor remoteActor = FindRemotePlayerActor(remotePlayerName)

    If triggerAiReply && targetNpc
        If !remoteActor
            remoteActor = SkyrimNetApi.FindActorByName(remotePlayerName)
        EndIf
        String localName = Game.GetPlayer().GetDisplayName()
        String narration = remotePlayerName + " s'adresse directement a " + targetNpcName + " et lui dit : \"" + messageText + "\""
        If remoteActor
            String rRace = MiscUtil.GetActorRaceEditorID(remoteActor)
            narration = remotePlayerName + " (" + rRace + ", et NON PAS " + localName + ") s'adresse directement a " + targetNpcName + " et lui dit : \"" + messageText + "\""
            SkyrimNetApi.RegisterDialogueToListener(remoteActor, targetNpc, messageText)
            Return SkyrimNetApi.DirectNarration(narration, targetNpc, remoteActor)
        Else
            Return SkyrimNetApi.DirectNarration(narration, targetNpc, Game.GetPlayer())
        EndIf
    Else
        If !IsConversationWithinHearRange(remoteActor, targetNpc)
            Return 0
        EndIf
        String persist = remotePlayerName + " a dit a " + targetNpcName + " : \"" + messageText + "\""
        Debug.Notification("[" + remotePlayerName + " -> " + targetNpcName + "] " + messageText)
        Return SkyrimNetApi.RegisterPersistentEvent(persist, remoteActor, targetNpc)
    EndIf
EndFunction

; Appele pour synchroniser une replique de PNJ generee sur l'autre PC dans la memoire locale (si a portee d'ecoute).
Int Function RelayNpcReply(String npcName, String addressedPlayerName, String replyText)
    Actor npcActor = SkyrimNetApi.FindActorByName(npcName)
    Actor remotePlayer = FindRemotePlayerActor(addressedPlayerName)
    If !IsConversationWithinHearRange(remotePlayer, npcActor)
        Return 0
    EndIf
    Actor listenerActor = remotePlayer
    If !listenerActor
        listenerActor = SkyrimNetApi.FindActorByName(addressedPlayerName)
    EndIf
    If !listenerActor
        listenerActor = Game.GetPlayer()
    EndIf

    Debug.Notification("[" + npcName + "] " + replyText)
    If npcActor
        SkyrimNetApi.RegisterDialogueToListener(npcActor, listenerActor, replyText)
    Else
        SkyrimNetApi.RegisterPersistentEvent(npcName + " a repondu a " + addressedPlayerName + " : \"" + replyText + "\"")
    EndIf
    Return 0
EndFunction

; Met a jour l'historique partage dans StorageUtil (lu instantanement par DecorateCoopPlayers)
Int Function UpdateSharedHistory(String historyBlock)
    StorageUtil.SetStringValue(None, "SNTB_SharedHistory", historyBlock)
    Return 0
EndFunction

; Met a jour le bloc d'opinions par joueur pour un PNJ donne.
; npcKey peut etre un UUID SkyrimNet (recommande, cle stable inter-PC) OU un nom de PNJ.
; Si un nom est fourni, on resout l'acteur pour ecrire aussi sous son UUID : le decorateur lit l'UUID en priorite.
Int Function UpdateNpcOpinions(String npcKey, String opinionsBlock)
    String keyUsed = npcKey
    Actor npcActor = SkyrimNetApi.FindActorByName(npcKey)
    If npcActor
        String uid = SkyrimNetApi.GetEntityUUID(npcActor)
        If uid != ""
            keyUsed = uid
        EndIf
    EndIf
    StorageUtil.SetStringValue(None, "SNTB_Op_" + keyUsed, opinionsBlock)
    JsonUtil.SetStringValue(STATE_JSON, "op_" + keyUsed, opinionsBlock)
    ; On ecrit aussi sous le nom quand il differe, pour les outils/UI qui listent par nom
    If npcKey != keyUsed
        StorageUtil.SetStringValue(None, "SNTB_Op_" + npcKey, opinionsBlock)
        JsonUtil.SetStringValue(STATE_JSON, "op_" + npcKey, opinionsBlock)
    EndIf
    JsonUtil.Save(STATE_JSON, False)
    Return 0
EndFunction

; Mode Maitre du Jeu : injecte une pensee secrete dans un PNJ proche
Int Function InjectNpcThought(String npcName, String thoughtHint)
    Actor npcActor = SkyrimNetApi.FindActorByName(npcName)
    If !npcActor
        Return 1
    EndIf
    Return SkyrimNetApi.GenerateNPCThought(npcActor, thoughtHint)
EndFunction

; Synchronise un souvenir long terme, un journal de PNJ ou un fait mondial JDR (ex: mariage, mort, quete)
Int Function SyncSharedMemory(String actorName, String content, Bool isWorldKnowledge)
    If content == ""
        Return 1
    EndIf
    If isWorldKnowledge || actorName == ""
        SkyrimNetApi.AddWorldKnowledge(content, "", True, 0.9, "CoopJDR")
        Debug.Notification("[JDR Monde] " + content)
        Return 0
    EndIf
    Actor npcActor = SkyrimNetApi.FindActorByName(actorName)
    If npcActor
        SkyrimNetApi.RegisterPersistentEvent(content, npcActor, None)
    Else
        SkyrimNetApi.AddWorldKnowledge("[" + actorName + "] " + content, "", True, 0.8, "CoopBio_" + actorName)
    EndIf
    Return 0
EndFunction

; Jet de des JDR facultatif (d20 Persuasion / Intimidation / Mensonge / Charme / Perception)
Int Function RollD20Check(String playerName, String targetNpcName, String skillName, Int totalRoll, String verdictLabel, String narrationText, Bool triggerNpcReaction)
    Debug.Notification("[D20 " + skillName + "] " + playerName + " : " + totalRoll + "/20 (" + verdictLabel + ")")
    Actor targetNpc = None
    If targetNpcName != ""
        targetNpc = SkyrimNetApi.FindActorByName(targetNpcName)
    EndIf

    Actor kLocal = Game.GetPlayer()
    String localName = ""
    If kLocal
        localName = kLocal.GetDisplayName()
    EndIf

    Actor animActor = None
    Actor rollerActor = FindRemotePlayerActor(playerName)
    If rollerActor
        animActor = rollerActor
    ElseIf kLocal && (playerName == "" || playerName == localName)
        rollerActor = kLocal
        animActor = kLocal
    Else
        rollerActor = kLocal
    EndIf

    ; Animation 3D visible en jeu sur l'avatar du lanceur (reinitialisee proprement au prochain OnUpdate)
    If animActor && !animActor.IsInCombat() && !animActor.IsWeaponDrawn()
        String animEv = "IdleSalute"
        If verdictLabel == "REUSSITE CRITIQUE"
            animEv = "IdleApplaud4"
        ElseIf verdictLabel == "ECHEC CRITIQUE" || verdictLabel == "ECHEC"
            animEv = "IdleWipeBrow"
        EndIf
        Debug.SendAnimationEvent(animActor, animEv)
        _pendingAnimResetActor = animActor
    EndIf

    If triggerNpcReaction && targetNpc
        Return SkyrimNetApi.DirectNarration(narrationText, targetNpc, rollerActor)
    Else
        Return SkyrimNetApi.RegisterPersistentEvent(narrationText, rollerActor, targetNpc)
    EndIf
EndFunction

; Voix / Texte du Narrateur MJ synchronise sur tous les PC + incidence directe sur les PNJ mentionnes
Int Function NarrateScene(String narrationText, Bool addToLore, String primaryNpc = "", String secondaryNpc = "")
    If narrationText == ""
        Return 1
    EndIf
    Debug.Notification("[Narrateur] " + narrationText)
    If addToLore
        SkyrimNetApi.AddWorldKnowledge("[Scene MJ] " + narrationText, "", True, 0.85, "CoopMJScene")
    EndIf

    Actor npc1 = None
    If primaryNpc != ""
        npc1 = SkyrimNetApi.FindActorByName(primaryNpc)
    EndIf
    Actor npc2 = None
    If secondaryNpc != ""
        npc2 = SkyrimNetApi.FindActorByName(secondaryNpc)
    EndIf

    Actor kPlayer = Game.GetPlayer()
    If npc1
        ; DirectNarration : le PNJ mentionne recoit le fait etabli ET peut reagir immediatement !
        SkyrimNetApi.DirectNarration("[Narrateur] " + narrationText, npc1, kPlayer)
    ElseIf !addToLore
        SkyrimNetApi.RegisterPersistentEvent("[Narrateur] " + narrationText, None, None)
    EndIf
    If npc2 && npc2 != npc1
        SkyrimNetApi.RegisterPersistentEvent("[Narrateur] " + narrationText, npc2, kPlayer)
    EndIf
    Return 0
EndFunction

; Affiche une notification HUD propre en haut a gauche (ex: dons d'or/objets SeverActions)
Int Function ShowHudNotification(String msg)
    If msg != ""
        Debug.Notification(msg)
    EndIf
    Return 0
EndFunction

; Mode Maitre du Jeu : active/desactive la camera libre
Int Function ToggleGmFreeCam(Bool enableCam, Float camSpeed)
    MiscUtil.SetFreeCameraState(enableCam, camSpeed)
    Return 0
EndFunction

; Enregistre ou met a jour un VirtualNPC dedie a la voix PocketTTS custom d'un ami
Int Function RegisterFriendVoice(String friendName, String voiceId)
    If friendName == "" || voiceId == ""
        Return 1
    EndIf
    String vKey = "sntb_voice_" + friendName
    SkyrimNetApi.RegisterVirtualNPC(vKey, "Voix_" + friendName, voiceId, "private", "fr")
    SkyrimNetApi.UpdateVirtualNPC(vKey, "Voix_" + friendName, voiceId, "private", "fr")
    SkyrimNetApi.EnableVirtualNPC(vKey)
    String vuuid = SkyrimNetApi.GetVirtualNPCUUID(vKey)
    If vuuid != ""
        JsonUtil.SetStringValue(STATE_JSON, "vvoice_" + friendName, vuuid)
        JsonUtil.Save(STATE_JSON, False)
    EndIf
    Return 0
EndFunction
