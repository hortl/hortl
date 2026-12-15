<#
Einmalige Einrichtung: Updates von filebox per Git ueber SSH auf den Pi.

Aufruf (im Projektordner):
    .\setup-pi.ps1 -User <benutzername-auf-dem-pi>
    .\setup-pi.ps1 -User <name> -PiHost raspberrypi.local

Was passiert:
  1. SSH-Schluessel auf diesem PC anlegen (falls noch keiner da ist)
  2. Schluessel auf den Pi uebertragen -> danach Anmeldung ohne Passwort
  3. Auf dem Pi: git installieren (falls noetig), Repository ~/filebox anlegen
  4. Hier: Ziel "pi" eintragen und den aktuellen Stand uebertragen
Danach genuegt fuer jedes Update:  .\deploy.ps1
#>
param(
    [Parameter(Mandatory = $true)][string]$User,
    [string]$PiHost = "raspberrypi.local",
    [string]$Dir = "filebox"
)
# Fehler werden ueber $LASTEXITCODE geprueft ("Stop" wuerde in PowerShell 5.1
# schon bei harmlosen Meldungen von ssh/git auf stderr abbrechen).
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { $git = "$env:ProgramFiles\Git\cmd\git.exe" }
$target = "$User@$PiHost"
$key = "$env:USERPROFILE\.ssh\id_ed25519"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "FEHLER: $text" -ForegroundColor Red; exit 1 }

# ---- 1. Schluessel ------------------------------------------------------------
Step "1/4 SSH-Schluessel auf diesem PC"
if (Test-Path $key) {
    Write-Host "Vorhanden: $key"
} else {
    Write-Host "Es wird ein neuer Schluessel angelegt."
    Write-Host "Passphrase: leer lassen (Enter) = Updates ganz ohne Passworteingabe."
    Write-Host "Mit Passphrase ist der Schluessel geschuetzt, falls jemand den PC kopiert;"
    Write-Host "sie wird dann bei jeder Verbindung abgefragt."
    New-Item -ItemType Directory -Force "$env:USERPROFILE\.ssh" | Out-Null
    ssh-keygen -t ed25519 -f $key -C "filebox@$env:COMPUTERNAME"
    if ($LASTEXITCODE -ne 0) { Fail "ssh-keygen ist fehlgeschlagen." }
}

# ---- 2. Schluessel auf den Pi ---------------------------------------------------
Step "2/4 Schluessel auf den Pi uebertragen"
$pub = (Get-Content "$key.pub" -Raw).Trim()
ssh -o BatchMode=yes -o ConnectTimeout=5 $target true 2>$null
if ($LASTEXITCODE -eq 0) {
    Write-Host "Anmeldung per Schluessel klappt bereits."
} else {
    Write-Host "Bitte EINMAL das Passwort von $target eingeben:"
    ssh -o StrictHostKeyChecking=accept-new $target "umask 077; mkdir -p ~/.ssh; touch ~/.ssh/authorized_keys; grep -qxF '$pub' ~/.ssh/authorized_keys || echo '$pub' >> ~/.ssh/authorized_keys"
    if ($LASTEXITCODE -ne 0) { Fail "Verbindung zu $target fehlgeschlagen (Adresse, Name, Passwort?)." }
}

# ---- 3. Repository auf dem Pi ---------------------------------------------------
Step "3/4 Repository auf dem Pi anlegen (~/$Dir)"
Write-Host "Falls git auf dem Pi fehlt, wird es installiert (sudo-Passwort des Pi)."
$remote = "command -v git >/dev/null || sudo apt-get install -y git || exit 1; " +
          "if [ ! -d ~/$Dir/.git ]; then git init -q -b main ~/$Dir || exit 1; fi; " +
          "git -C ~/$Dir config receive.denyCurrentBranch updateInstead"
ssh -t $target $remote
if ($LASTEXITCODE -ne 0) { Fail "Einrichtung auf dem Pi fehlgeschlagen." }

# ---- 4. Ziel eintragen und uebertragen ------------------------------------------
Step "4/4 Aktuellen Stand uebertragen"
$url = "${target}:$Dir"
& $git remote get-url pi 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) { & $git remote set-url pi $url } else { & $git remote add pi $url }
& $git push pi main --tags
if ($LASTEXITCODE -ne 0) { Fail "git push ist fehlgeschlagen." }

Write-Host "`nFertig. Der Pi hat jetzt den Stand in ~/$Dir." -ForegroundColor Green
Write-Host "Ein aelterer, per scp kopierter Ordner (z. B. ~/smb-config) wird nicht mehr gebraucht."
$answer = Read-Host "Jetzt auf dem Pi installieren (sudo ./install.sh)? [j/N]"
if ($answer -match '^[jJyY]') { & "$PSScriptRoot\deploy.ps1" -SkipPush }
else { Write-Host "Spaeter mit:  .\deploy.ps1" }
