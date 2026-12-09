# Audit 1.11 — contrôles de l'application installée sur un vrai Windows (après installation silencieuse).
#   pwsh -File test_windows_app.ps1
# 1. installation dans le profil de l'utilisateur, inscrite dans HKCU (aucun droit administrateur requis) ;
# 2. raccourcis Bureau et menu Démarrer pointant vers Archipel41.exe ;
# 3. version de l'exécutable ;
# 4. lancement de l'APPLICATION RÉELLE (Electron + moteur embarqué) : moteur prêt, et tous les ports en écoute de
#    l'application liés à 127.0.0.1 (jamais accessibles depuis le réseau).
param([string]$ExpectedVersion = "")
$ErrorActionPreference = "Stop"
$dir = "$env:LOCALAPPDATA\Programs\Archipel41"
$exe = "$dir\Archipel41.exe"
if (-not (Test-Path $exe)) { throw "Archipel41.exe absent de $dir" }

# 1. inscription par utilisateur
$keys = Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall" -ErrorAction SilentlyContinue |
  Where-Object { (Get-ItemProperty $_.PSPath).DisplayName -like "Archipel41*" }
$hklm = Get-ChildItem "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall" -ErrorAction SilentlyContinue |
  Where-Object { (Get-ItemProperty $_.PSPath).DisplayName -like "Archipel41*" }
if (-not $keys) { throw "Aucune inscription « Archipel41 » dans HKCU (programmes de l'utilisateur)." }
if ($hklm) { throw "Inscription trouvée dans HKLM : l'installation par défaut ne doit pas viser toute la machine." }
$k = Get-ItemProperty $keys[0].PSPath
Write-Host "Inscription HKCU : $($k.DisplayName) $($k.DisplayVersion) → $($k.InstallLocation)"

# 2. raccourcis
$wsh = New-Object -ComObject WScript.Shell
$desk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Archipel41.lnk"
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "Archipel41.lnk"
foreach ($l in @($desk, $menu)) {
  if (-not (Test-Path $l)) { throw "Raccourci absent : $l" }
  $t = $wsh.CreateShortcut($l).TargetPath
  if ($t -ne $exe) { throw "Raccourci $l → $t (attendu $exe)" }
  Write-Host "Raccourci : $l → $t"
}

# 3. version
$v = (Get-Item $exe).VersionInfo.ProductVersion
Write-Host "Version de l'exécutable : $v"
if ($ExpectedVersion -and $v -ne $ExpectedVersion) { throw "Version $v (attendue $ExpectedVersion)" }

# 4. application réelle
$log = "$env:APPDATA\Archipel41\data\logs\desktop.log"
$mark = if (Test-Path $log) { (Get-Content $log).Count } else { 0 }
$app = Start-Process $exe -PassThru
try {
  $ready = $false
  for ($i = 0; $i -lt 120; $i++) {
    if ((Test-Path $log) -and ((Get-Content $log | Select-Object -Skip $mark) -match "Moteur prêt")) { $ready = $true; break }
    Start-Sleep 1
  }
  Get-Content $log -ErrorAction SilentlyContinue | Select-Object -Skip $mark | ForEach-Object { Write-Host "  journal : $_" }
  if (-not $ready) { throw "L'application n'a pas démarré son moteur en 120 s." }
  Start-Sleep 5  # fenêtre principale chargée
  $procs = @(Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($dir, "OrdinalIgnoreCase") })
  $pids = $procs.ProcessId
  Write-Host "Processus de l'application : $($procs.Count) ($((($procs | ForEach-Object { Split-Path $_.ExecutablePath -Leaf }) | Sort-Object -Unique) -join ', '))"
  $listen = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $pids -contains $_.OwningProcess })
  if (-not $listen) { throw "Aucun port en écoute trouvé pour l'application (moteur introuvable)." }
  foreach ($c in $listen) { Write-Host "  écoute : $($c.LocalAddress):$($c.LocalPort) (processus $($c.OwningProcess))" }
  $open = @($listen | Where-Object { $_.LocalAddress -notin @("127.0.0.1", "::1") })
  if ($open) { throw "Port accessible depuis le réseau : $(($open | ForEach-Object { "$($_.LocalAddress):$($_.LocalPort)" }) -join ', ')" }
  $port = $listen[0].LocalPort
  $h = Invoke-RestMethod "http://127.0.0.1:$port/api/health"
  Write-Host "Moteur de l'application : $($h.status), version $($h.version)"
  if ($ExpectedVersion -and $h.version -ne $ExpectedVersion) { throw "Moteur en version $($h.version) (attendue $ExpectedVersion)" }
  Write-Host "✓ Application réelle : moteur prêt, écoute limitée à 127.0.0.1"
} finally {
  Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($dir, "OrdinalIgnoreCase") } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
