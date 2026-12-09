# Audit 1.11 — version portable d'Archipel41 sur un vrai Windows.
#   pwsh -File test_windows_portable.ps1 -Portable <Archipel41-Portable-x.y.z-x64.exe>
# La version portable range ses données dans « Archipel41-data » à côté de l'exécutable quand ce dossier existe :
# l'essai crée ce dossier dans un répertoire jetable, lance la version portable et vérifie que le moteur démarre,
# que ses données y sont écrites et qu'il n'écoute que sur 127.0.0.1.
param([Parameter(Mandatory)][string]$Portable)
$ErrorActionPreference = "Stop"
$work = Join-Path $env:RUNNER_TEMP "a41-portable"
New-Item -ItemType Directory -Force -Path "$work\Archipel41-data" | Out-Null
$copy = Join-Path $work (Split-Path $Portable -Leaf)
Copy-Item $Portable $copy
$log = "$work\Archipel41-data\data\logs\desktop.log"
$app = Start-Process $copy -PassThru
try {
  $ready = $false
  for ($i = 0; $i -lt 180; $i++) { if ((Test-Path $log) -and ((Get-Content $log) -match "Moteur prêt")) { $ready = $true; break }; Start-Sleep 1 }
  Get-Content $log -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  journal : $_" }
  if (-not $ready) { throw "La version portable n'a pas démarré son moteur en 180 s." }
  $port = [int](([regex]::Match((Get-Content $log -Raw), "port (\d+)")).Groups[1].Value)
  $listen = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
  foreach ($c in $listen) { Write-Host "  écoute : $($c.LocalAddress):$($c.LocalPort)" }
  if (-not $listen -or @($listen | Where-Object { $_.LocalAddress -notin @("127.0.0.1", "::1") })) { throw "Écoute inattendue du moteur portable." }
  if (-not (Test-Path "$work\Archipel41-data\data\archipel41.db")) { throw "Base de la version portable absente de Archipel41-data." }
  Write-Host "✓ Version portable : moteur prêt, données à côté de l'exécutable, écoute 127.0.0.1"
} finally {
  Stop-Process -Id $app.Id -Force -ErrorAction SilentlyContinue
  Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and ($_.ExecutablePath -like "*Archipel41*" -or $_.CommandLine -like "*$work*") } |
    Where-Object { $_.ExecutablePath -notlike "$env:LOCALAPPDATA\Programs\Archipel41\*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
