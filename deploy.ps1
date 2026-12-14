<#
Update auf den Pi bringen: committeten Stand per Git uebertragen und installieren.

Aufruf (im Projektordner):
    .\deploy.ps1              uebertragen + sudo ./install.sh auf dem Pi
    .\deploy.ps1 -NoInstall   nur uebertragen

Voraussetzung: einmal .\setup-pi.ps1 ausgefuehrt.
Uebertragen wird nur, was committet ist (git commit).
#>
param(
    [switch]$NoInstall,
    [switch]$SkipPush
)
# Fehler werden ueber $LASTEXITCODE geprueft ("Stop" wuerde in PowerShell 5.1
# schon bei harmlosen Meldungen von ssh/git auf stderr abbrechen).
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { $git = "$env:ProgramFiles\Git\cmd\git.exe" }

$url = & $git remote get-url pi 2>$null
if ($LASTEXITCODE -ne 0 -or -not $url) {
    Write-Host "Kein Ziel 'pi' eingerichtet. Zuerst:  .\setup-pi.ps1 -User <name>" -ForegroundColor Red
    exit 1
}
$target, $dir = $url -split ':', 2

if (-not $SkipPush) {
    if (& $git status --porcelain) {
        Write-Host "Hinweis: Es gibt Aenderungen, die noch nicht committet sind." -ForegroundColor Yellow
        Write-Host "Sie werden NICHT uebertragen (git status zeigt sie)."
        if ((Read-Host "Trotzdem den letzten Commit uebertragen? [j/N]") -notmatch '^[jJyY]') { exit 1 }
    }
    $version = (Select-String -Path smb_config\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
    Write-Host "Uebertrage Version $version ($(& $git log -1 --format='%h %s')) nach $target ..." -ForegroundColor Cyan
    & $git push pi main --tags
    if ($LASTEXITCODE -ne 0) {
        Write-Host "git push ist fehlgeschlagen." -ForegroundColor Red
        Write-Host "Wurde auf dem Pi in ~/$dir etwas von Hand geaendert? Dann dort pruefen mit: git status"
        exit 1
    }
}

if (-not $NoInstall) {
    Write-Host "Installiere auf dem Pi (sudo-Passwort des Pi) ..." -ForegroundColor Cyan
    ssh -t $target "cd ~/$dir && sudo ./install.sh"
    if ($LASTEXITCODE -ne 0) { Write-Host "install.sh meldete einen Fehler." -ForegroundColor Red; exit 1 }
}
Write-Host "Fertig." -ForegroundColor Green
