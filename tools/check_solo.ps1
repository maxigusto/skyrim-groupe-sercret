# check_solo.ps1 - Verification complete EN SOLO (aucun second PC requis)
#
# Controle tout ce qui est verifiable sans ami connecte :
#   1. config.json du mod (token, bind, hear_distance_m)
#   2. Version du .pex installe vs dernier lancement du jeu
#   3. Decorateurs SNTB dans SkyrimNet.log (enregistres + executes, sans erreur)
#   4. Etat Papyrus ecrit par le mod (fraicheur)
#   5. TEST DECISIF : opinions par UUID presentes dans les prompts ?
#   6. Passerelle : demarrage + token 401/200 + dashboard
#
# Usage : powershell -NoProfile -ExecutionPolicy Bypass -File tools\check_solo.ps1
$ErrorActionPreference = 'Continue'

$ROOT   = 'D:\Games\SkyrimNet_Together_Bridge_Mod'
$MOD    = 'D:\Games\mod skyrim\mods\SkyrimNet Together Bridge'
$CFG    = Join-Path $MOD 'SKSE\Plugins\SkyrimNetTogether\config.json'
$COOP   = Join-Path $MOD 'SKSE\Plugins\SkyrimNetTogether\coop_state.json'
$PEX    = Join-Path $MOD 'Scripts\SNTB_Controller.pex'
$SN_LOG = Join-Path $env:USERPROFILE 'Documents\My Games\Skyrim Special Edition\SKSE\SkyrimNet.log'
$OR_LOG = 'D:\Games\mod skyrim\overwrite\SKSE\Plugins\SkyrimNet\logs\openrouter_input.log'
$STATE  = 'D:\Games\mod skyrim\overwrite\SKSE\Plugins\StorageUtilData\SkyrimNetTogetherState.json'

$script:fail = 0
$script:warn = 0
function Ok   ($m) { Write-Host "  [OK]   $m" -ForegroundColor Green }
function Ko   ($m) { Write-Host "  [FAIL] $m" -ForegroundColor Red;    $script:fail++ }
function Warn ($m) { Write-Host "  [WARN] $m" -ForegroundColor Yellow; $script:warn++ }
function Head ($m) { Write-Host ""; Write-Host "== $m ==" -ForegroundColor Cyan }
function Hint ($m) { Write-Host "         $m" -ForegroundColor Yellow }

# ---------------------------------------------------------------- 1. CONFIG
Head '1. CONFIGURATION DU MOD'
if (-not (Test-Path $CFG)) { Ko "config.json introuvable : $CFG" } else {
    $cfg = Get-Content -LiteralPath $CFG -Raw -Encoding UTF8 | ConvertFrom-Json
    Ok "config.json lisible (joueur '$($cfg.player_name)', port $($cfg.listen_port))"
    $tok = "$($cfg.auth_token)".Trim()
    if ($cfg.listen_host -in @('0.0.0.0', '::') -and -not $tok) {
        Ko "listen_host=$($cfg.listen_host) SANS auth_token : le port $($cfg.listen_port) est ouvert a tout le reseau"
        Hint "Definis 'auth_token' (identique sur tous les PC) dans l'onglet Configuration du lanceur"
    } elseif ($tok) {
        Ok "token partage defini (longueur $($tok.Length)) + listen_host=$($cfg.listen_host)"
    } else {
        Ok "listen_host=$($cfg.listen_host) (boucle locale, OK sans token)"
    }
    if ($null -eq $cfg.hear_distance_m) { Warn 'hear_distance_m absent (defaut 20 m)' }
    else { Ok "hear_distance_m = $($cfg.hear_distance_m) m" }
}

# -------------------------------------------------------- 2. VERSION DU PEX
Head '2. VERSION DU SCRIPT CHARGE PAR LE JEU'
if (-not (Test-Path $PEX)) { Ko "SNTB_Controller.pex introuvable : $PEX" } else {
    $pexTime = (Get-Item $PEX).LastWriteTime
    Ok "pex installe : $([math]::Round((Get-Item $PEX).Length/1024,1)) Ko, ecrit le $pexTime"
    if (Test-Path $SN_LOG) {
        $logTime = (Get-Item $SN_LOG).LastWriteTime
        if ($logTime -lt $pexTime) {
            Warn "dernier lancement du jeu ($logTime) ANTERIEUR au pex ($pexTime)"
            Hint "le nouveau script n'a pas encore tourne : lance une partie pour le tester"
        } else {
            Ok "le jeu a tourne apres compilation ($logTime) : nouveau script charge"
        }
    } else { Warn 'SkyrimNet.log absent : le jeu n''a pas encore demarre avec le mod' }
}


# ------------------------------------------------ 3. DECORATEURS DANS LES LOGS
Head '3. DECORATEURS SNTB DANS SkyrimNet.log'
if (-not (Test-Path $SN_LOG)) { Warn 'log absent, verification impossible' } else {
    $log = Get-Content -LiteralPath $SN_LOG -Raw
    foreach ($d in @('sntb_coop_players', 'sntb_npc_opinions')) {
        $reg = ([regex]::Matches($log, "Registered Papyrus decorator '$d'")).Count
        $exe = ([regex]::Matches($log, "Executing decorator: $d")).Count
        if ($reg -gt 0) { Ok "$d enregistre ($reg fois)" } else { Ko "$d JAMAIS enregistre (mod non charge ?)" }
        if ($exe -gt 0) { Ok "$d execute ($exe fois)" } else { Warn "$d jamais execute (normal si aucun PNJ n'a encore parle)" }
    }
    $notFound = ([regex]::Matches($log, "variable 'sntb_(coop_players|npc_opinions)' not found")).Count
    if ($notFound -gt 0) {
        Warn "$notFound avertissement(s) 'not found' au DEMARRAGE (course de chargement entre mods)"
        Hint "benin SI 'Registered Papyrus decorator' suit : c'est le cas dans le log actuel"
    } else { Ok "aucun avertissement 'not found' sur les decorateurs SNTB" }
    $err = ([regex]::Matches($log, "ExecuteDecorator\[sntb_\w+\][^\r\n]*(error|failed|cannot)", 'IgnoreCase')).Count
    if ($err -gt 0) { Ko "$err erreur(s) d'execution des decorateurs SNTB" } else { Ok "aucune erreur d'execution des decorateurs" }
    $no3d = ([regex]::Matches($log, "ExecuteDecorator\[sntb_\w+\]: Entity '[^']*' has no 3D loaded")).Count
    if ($no3d -gt 0) { Warn "$no3d appel(s) sur PNJ decharge (no 3D loaded) = normal hors champ" }
}

# ---------------------------------------------------- 4. ETAT PAPYRUS EN DIRECT
Head '4. ETAT PAPYRUS ECRIT PAR LE MOD'
if (-not (Test-Path $STATE)) { Warn 'SkyrimNetTogetherState.json absent (mod pas encore lance)' } else {
    $st  = Get-Content -LiteralPath $STATE -Raw -Encoding UTF8
    $age = [math]::Round(((Get-Date) - (Get-Item $STATE).LastWriteTime).TotalMinutes, 1)
    if ($st -match 'live_players' -and $st -match 'local_player') {
        Ok "JSON valide, local_player present (ecrit il y a $age min)"
        if ($age -gt 60) { Warn "fichier vieux de $age min : le jeu n'est pas lance actuellement" }
    } else { Ko "JSON present mais sans 'live_players'/'local_player'" }
}


# --------------------------------------------------- 5. TEST DECISIF : OPINIONS
Head '5. TEST DECISIF - OPINIONS PAR UUID'
$opSeen = $false
if (Test-Path $OR_LOG) { $opSeen = [bool](Select-String -LiteralPath $OR_LOG -Pattern 'Tes relations distinctes' -Quiet) }
$opinionsExist = $false
if (Test-Path $COOP) {
    try {
        $cj = Get-Content -LiteralPath $COOP -Raw -Encoding UTF8 | ConvertFrom-Json
        $opinionsExist = ($cj.opinions.PSObject.Properties | Measure-Object).Count -gt 0
    } catch { }
}
if ($opinionsExist) {
    Ok 'des opinions existent dans coop_state.json'
    $promptTime = if (Test-Path $OR_LOG) { (Get-Item $OR_LOG).LastWriteTime } else { $null }
    $opinionTime = if (Test-Path $COOP) { (Get-Item $COOP).LastWriteTime } else { $null }
    if ($opSeen) {
        Ok "'Tes relations distinctes' PRESENT dans les prompts => correctif UUID ACTIF"
    } elseif ($promptTime -and $opinionTime -and $opinionTime -gt $promptTime) {
        Warn "opinion creee APRES le dernier prompt envoye : test inconclusif"
        Hint "parle a ce PNJ en jeu, puis relance ce script"
    } else {
        Ko "'Tes relations distinctes' ABSENT alors que des opinions existent"
        Hint "le decorateur ne trouve pas la cle : verifie que le .pex installe est bien le nouveau"
    }
} else {
    Warn 'aucune opinion creee : test decisif impossible pour le moment'
    Hint 'Fais ceci, puis relance ce script :'
    Hint '  1. Lance une partie (le nouveau pex doit etre charge)'
    Hint '  2. Lanceur -> onglet JDR -> Opinion d un PNJ par joueur'
    Hint "     ex: Hulda / Maxence / +15 / m'a paye une tournee"
    Hint '  3. Parle a ce PNJ en jeu'
}


# ---------------------------------------------------------- 6. PASSERELLE
Head '6. PASSERELLE (demarrage + token + dashboard)'
$dir = Join-Path $env:TEMP 'sntb_solo'
Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Copy-Item (Join-Path $ROOT 'src\daemon\bridge_daemon.py') $dir
$ov = ($dir -replace '\\', '/')
$tToken = 'selftest-token'
$testCfg = [ordered]@{
    player_name='SoloTest'; role='host'; peer_urls=@(); listen_host='127.0.0.1'
    listen_port=18772; auth_token=$tToken; rate_limit_per_min=10
    skyrimnet_url='http://127.0.0.1:9'; skyrimnet_overwrite_dir="$ov/ov"
    storage_util_dir=''; hear_distance_m=20
} | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $dir 'config.json'), $testCfg, (New-Object System.Text.UTF8Encoding($false)))
$proc = Start-Process python -ArgumentList '-B', 'bridge_daemon.py' -WorkingDirectory $dir -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 4
function Probe ($uri, $headers) {
    try { return (Invoke-WebRequest $uri -UseBasicParsing -Headers $headers -TimeoutSec 8).StatusCode }
    catch { try { return [int]$_.Exception.Response.StatusCode } catch { return 'ERR' } }
}
if ($proc.HasExited) { Ko "la passerelle n'a pas demarre" } else {
    Ok 'la passerelle demarre'
    $base = 'http://127.0.0.1:18772'
    $r1 = Probe "$base/status" @{}
    $r2 = Probe "$base/status" @{ 'X-Coop-Token' = $tToken }
    $r3 = Probe "$base/status" @{ 'X-Coop-Token' = 'faux' }
    $r4 = Probe "$base/"       @{}
    if ($r1 -eq 401) { Ok '/status sans token -> 401' }    else { Ko "/status sans token -> $r1 (attendu 401)" }
    if ($r2 -eq 200) { Ok '/status avec token -> 200' }    else { Ko "/status avec token -> $r2 (attendu 200)" }
    if ($r3 -eq 401) { Ok '/status mauvais token -> 401' } else { Ko "/status mauvais token -> $r3" }
    if ($r4 -eq 200) { Ok 'tableau de bord local -> 200' } else { Ko "tableau de bord -> $r4" }
}
if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue

# ----------------------------------------------------------------- BILAN
Head 'BILAN'
if ($script:fail -eq 0) { Write-Host "  SUCCES : aucun echec bloquant ($($script:warn) avertissement(s))" -ForegroundColor Green }
else { Write-Host "  $($script:fail) ECHEC(S) bloquant(s), $($script:warn) avertissement(s)" -ForegroundColor Red }
Write-Host ''
