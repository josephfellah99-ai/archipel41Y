# Audit 1.11 — installation silencieuse d'Archipel41 avec relevés de diagnostic.
#   pwsh -File install_silencieux.ps1 -Setup <Archipel41-Setup-x.y.z-x64.exe> [-ExpectedVersion x.y.z]
# Jusqu'à la 1.10, l'installation silencieuse du workflow échouait environ 2 fois sur 10 : l'installateur rendait la main
# en moins de 5 s sans avoir copié l'application, sans code de retour ni trace. Ce script relève le code de retour, la
# durée, les dossiers, les processus et les détections de Microsoft Defender, et vérifie après coup si l'application
# apparaît plus tard (l'installateur aurait alors rendu la main avant la fin). Un échec reste un échec : rien n'est relancé.
param([Parameter(Mandatory)][string]$Setup, [string]$ExpectedVersion = "")
$ErrorActionPreference = "Stop"
$exe = "$env:LOCALAPPDATA\Programs\Archipel41\Archipel41.exe"
Write-Host "Installateur : $(Split-Path $Setup -Leaf) — SHA-256 $((Get-FileHash $Setup -Algorithm SHA256).Hash) — $([math]::Round((Get-Item $Setup).Length / 1MB)) Mo"
$sig = Get-AuthenticodeSignature $Setup
Write-Host "Signature : $($sig.Status)"
$t = [Diagnostics.Stopwatch]::StartNew()
$p = Start-Process $Setup -ArgumentList "/S" -Wait -PassThru
$t.Stop()
Write-Host "Code de retour : $($p.ExitCode) — durée : $([math]::Round($t.Elapsed.TotalSeconds, 1)) s"
if (Test-Path $exe) {
  $v = (Get-Item $exe).VersionInfo.ProductVersion
  Write-Host "✓ Installé : $exe (version $v)"
  if ($ExpectedVersion -and $v -ne $ExpectedVersion) { throw "Version installée $v (attendue $ExpectedVersion)" }
  exit 0
}

Write-Host "::error::Archipel41.exe absent après l'installation silencieuse (code $($p.ExitCode), $([math]::Round($t.Elapsed.TotalSeconds, 1)) s)"
Write-Host "::group::Diagnostic de l'échec d'installation"
Write-Host "--- Dossier des programmes de l'utilisateur"
Get-ChildItem "$env:LOCALAPPDATA\Programs" -Force -ErrorAction SilentlyContinue | Format-Table Name, LastWriteTime -AutoSize | Out-String | Write-Host
Get-ChildItem "$env:LOCALAPPDATA\Programs\Archipel41" -Force -ErrorAction SilentlyContinue | Format-Table Name, Length -AutoSize | Out-String | Write-Host
Write-Host "--- Program Files"
Get-ChildItem "$env:ProgramFiles\Archipel41" -Force -ErrorAction SilentlyContinue | Format-Table Name -AutoSize | Out-String | Write-Host
Write-Host "--- Processus liés"
Get-CimInstance Win32_Process | Where-Object { $_.Name -match "Archipel|Setup|Un_A|Uninstall|nsis|\.tmp" } |
  Format-Table ProcessId, ParentProcessId, Name, CommandLine -AutoSize | Out-String -Width 300 | Write-Host
Write-Host "--- Fichiers temporaires de l'installateur"
Get-ChildItem $env:TEMP -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "^ns|^Archipel" } |
  Format-Table Name, LastWriteTime, Length -AutoSize | Out-String | Write-Host
Write-Host "--- Microsoft Defender"
try { Get-MpComputerStatus | Select-Object AMServiceEnabled, RealTimeProtectionEnabled, AntivirusSignatureVersion | Format-List | Out-String | Write-Host } catch { Write-Host "État indisponible : $_" }
try { Get-MpThreatDetection | Format-List | Out-String | Write-Host } catch { Write-Host "Détections indisponibles : $_" }
Write-Host "--- Journal Application (5 dernières minutes)"
Get-WinEvent -LogName Application -MaxEvents 50 -ErrorAction SilentlyContinue | Where-Object { $_.TimeCreated -gt (Get-Date).AddMinutes(-5) } |
  Format-List TimeCreated, ProviderName, Id, LevelDisplayName, Message | Out-String -Width 300 | Write-Host
Write-Host "--- L'application apparaît-elle plus tard ? (installateur rendu avant la fin)"
for ($i = 1; $i -le 60; $i++) {
  if (Test-Path $exe) { Write-Host "Archipel41.exe apparu $i s APRÈS le retour de l'installateur : l'attente du processus est insuffisante."; break }
  Start-Sleep 1
}
if (-not (Test-Path $exe)) { Write-Host "Archipel41.exe toujours absent 60 s après le retour de l'installateur." }
Write-Host "::endgroup::"
exit 1
