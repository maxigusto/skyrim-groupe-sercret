# Verification de la securite reseau du bridge (token partage + rate-limit).
# Usage : powershell -File tools\check_security.ps1
$ErrorActionPreference = 'Continue'
$dir = Join-Path $env:TEMP 'sntb_sec'
Remove-Item -LiteralPath $dir -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $dir -Force | Out-Null
Copy-Item 'D:\Games\SkyrimNet_Together_Bridge_Mod\src\daemon\bridge_daemon.py' $dir

$ov = ($dir -replace '\\', '/')
$cfg = [ordered]@{
    player_name            = 'Maxence'
    role                   = 'host'
    peer_urls              = @()
    listen_host            = '127.0.0.1'
    listen_port            = 18771
    auth_token             = 'secret123'
    rate_limit_per_min     = 3
    skyrimnet_url          = 'http://127.0.0.1:9'
    skyrimnet_overwrite_dir = "$ov/ov"
    storage_util_dir       = ''
} | ConvertTo-Json -Depth 4
[System.IO.File]::WriteAllText((Join-Path $dir 'config.json'), $cfg, (New-Object System.Text.UTF8Encoding($false)))

$proc = Start-Process python -ArgumentList '-B', 'bridge_daemon.py' -WorkingDirectory $dir -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 4

function Test-Route($label, $uri, $headers, $method = 'GET', $body = $null) {
    try {
        $params = @{ Uri = $uri; UseBasicParsing = $true; Headers = $headers; TimeoutSec = 10; Method = $method }
        if ($body) { $params.ContentType = 'application/json'; $params.Body = $body }
        $r = Invoke-WebRequest @params
        "{0,-38} -> {1}" -f $label, $r.StatusCode
    } catch {
        "{0,-38} -> HTTP {1}" -f $label, [int]$_.Exception.Response.StatusCode
    }
}

$base = 'http://127.0.0.1:18771'
Test-Route '/status SANS token'        "$base/status"      @{}
Test-Route '/status AVEC token'        "$base/status"      @{ 'X-Coop-Token' = 'secret123' }
Test-Route '/status MAUVAIS token'     "$base/status"      @{ 'X-Coop-Token' = 'nope' }
Test-Route 'dashboard / depuis local'  "$base/"            @{}
Test-Route '/mj-context sans token'    "$base/mj-context"  @{}
Test-Route 'POST /sync-dialogue sans token' "$base/sync-dialogue" @{} 'POST' '{"speaker":"a","listener":"b","text":"x"}'
Test-Route 'POST /sync-dialogue avec token' "$base/sync-dialogue" @{ 'X-Coop-Token' = 'secret123' } 'POST' '{"speaker":"a","listener":"b","text":"x"}'

Write-Host '--- rate-limit /mj-ai (limite = 3/min) ---'
1..5 | ForEach-Object {
    Test-Route "  appel $_/5" "$base/mj-ai" @{ 'X-Coop-Token' = 'secret123' } 'POST' '{"order":"test"}'
}

Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
