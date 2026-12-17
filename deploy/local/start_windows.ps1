# Start the API + web app on Windows, using the WSL GPU model servers (deploy/local/start_wsl.sh) for live inference,
# and optionally a public Cloudflare Quick Tunnel link.  Run from technical_mvp/:
#   powershell -ExecutionPolicy Bypass -File deploy\local\start_windows.ps1 [-Tunnel]
# Sample pages are still served instantly from the stored Kaggle results; every other upload runs live on the GPU.
# Logs: var\live_api.log, var\live_web.log, var\tunnel.log.  Stop: close the windows / Stop-Process on the PIDs printed.
param([switch]$Tunnel)
$ErrorActionPreference = "Stop"
$root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $root

$tokenFile = "var\local_remote_token.txt"
if (-not (Test-Path $tokenFile)) {
    $bytes = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [IO.File]::WriteAllText("$root\$tokenFile", [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_'))
}
try { $h = Invoke-RestMethod -Uri http://127.0.0.1:8102/health -Headers @{Authorization = "Bearer $(Get-Content $tokenFile)"} -TimeoutSec 5 }
catch { Write-Warning "WSL model servers not reachable on 127.0.0.1:8102 -- run deploy/local/start_wsl.sh first"; $h = $null }
if ($h) { "model servers: $($h.status) (translator on $($h.translator_device))" }

$env:PYTHONPATH = "src"
$env:TECHDOC_PROVIDERS = "batch,remote"
$env:TECHDOC_REMOTE_URL = "http://127.0.0.1:8102"
$env:TECHDOC_REMOTE_TOKEN = (Get-Content $tokenFile)
$env:TECHDOC_BATCH_QUEUE = "0"
$env:TECHDOC_BATCH_RUN_DIR = "runs/reconstruction/v2/output"
$env:TECHDOC_BATCH_INPUT_DIRS = "samples/real;samples/synthetic"
$env:TECHDOC_DATA_DIR = "var/live-data"
$api = Start-Process -PassThru -WindowStyle Hidden -FilePath "var\venv-api\Scripts\python.exe" `
    -ArgumentList "-m uvicorn techdoc_api.app:app --host 127.0.0.1 --port 8000" `
    -RedirectStandardOutput var\live_api.log -RedirectStandardError var\live_api.err.log
$web = Start-Process -PassThru -WindowStyle Hidden -FilePath "npm.cmd" -ArgumentList "start" -WorkingDirectory frontend `
    -RedirectStandardOutput var\live_web.log -RedirectStandardError var\live_web.err.log
"API pid $($api.Id), web pid $($web.Id) -> http://127.0.0.1:3000"

if ($Tunnel) {
    $cf = Get-Command cloudflared -ErrorAction SilentlyContinue
    if (-not $cf) { $cf = Get-Command "${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe" -ErrorAction SilentlyContinue }
    if (-not $cf) { Write-Warning "cloudflared not installed: winget install --id Cloudflare.cloudflared"; exit 1 }
    $t = Start-Process -PassThru -WindowStyle Hidden -FilePath $cf.Source -ArgumentList "tunnel --no-autoupdate --protocol http2 --edge-ip-version 4 --url http://127.0.0.1:3000" `
        -RedirectStandardError var\tunnel.log -RedirectStandardOutput var\tunnel.out.log
    "tunnel pid $($t.Id); waiting for the public link..."
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep 2
        $m = Select-String -Path var\tunnel.log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($m) { "PUBLIC LINK: $($m.Matches[0].Value)"; break }
    }
}
