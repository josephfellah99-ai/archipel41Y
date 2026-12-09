# Audit 1.11 — mise à jour d'Archipel41 sur un vrai Windows : les données d'une installation existante sont conservées.
#   pwsh -File test_windows_update.ps1 -Phase avant   (après installation de l'ANCIENNE version)
#   pwsh -File test_windows_update.ps1 -Phase apres   (après installation de la NOUVELLE version par-dessus)
# Utilise le dossier de données réel de l'application (%APPDATA%\Archipel41\data), comme un poste d'agence : données
# fictives d'un poste d'essai jetable (machine du workflow). Ne jamais lancer ce script sur un poste en service.
param([Parameter(Mandatory)][ValidateSet("avant", "apres")][string]$Phase)
$ErrorActionPreference = "Stop"
$res = "$env:LOCALAPPDATA\Programs\Archipel41\resources"
$data = "$env:APPDATA\Archipel41\data"
$state = Join-Path $env:RUNNER_TEMP "a41-maj.json"
$port = "18042"
$base = "http://127.0.0.1:$port"
if ($Phase -eq "avant" -and (Test-Path "$data\archipel41.db")) { throw "Une base existe déjà dans $data : ce script ne s'exécute que sur un poste d'essai vierge." }

$env:ARCHIPEL_MODE = "desktop"; $env:ARCHIPEL_DATA_DIR = $data; $env:ARCHIPEL_PORT = $port; $env:ARCHIPEL_HOST = "127.0.0.1"
$env:ARCHIPEL_FRONTEND_DIST = "$res\backend\web\frontend\dist"
$env:PYTHONPATH = "$res\backend\web\backend;$res\backend"
$p = Start-Process "$res\python\python.exe" -ArgumentList "-m", "app" -WorkingDirectory "$res\backend\web\backend" -PassThru -WindowStyle Hidden `
  -RedirectStandardOutput (Join-Path $env:RUNNER_TEMP "a41-$Phase.out") -RedirectStandardError (Join-Path $env:RUNNER_TEMP "a41-$Phase.err")
try {
  $ok = $false
  for ($i = 0; $i -lt 90; $i++) { try { Invoke-RestMethod "$base/api/health" | Out-Null; $ok = $true; break } catch { Start-Sleep 1 } }
  if (-not $ok) { Get-Content (Join-Path $env:RUNNER_TEMP "a41-$Phase.err") -Tail 40; throw "Le moteur ne répond pas." }
  $h = Invoke-RestMethod "$base/api/health"
  Write-Host "Moteur : version $($h.version), mode $($h.mode)"
  if ($Phase -eq "avant") {
    $s = Invoke-RestMethod -Method Post -ContentType "application/json" -Uri "$base/api/setup" `
      -Body '{"agency_name":"Agence fictive mise a jour","admin_email":"admin@atelier-maj.fr","admin_name":"Admin","admin_password":"Maj#Archipel2026"}'
    $hdr = @{ Authorization = "Bearer $($s.token)" }
    $proj = Invoke-RestMethod -Method Post -ContentType "application/json" -Headers $hdr -Uri "$base/api/projects" -Body '{"code":"MAJ-01","name":"Operation fictive conservee"}'
    $f = Join-Path $env:RUNNER_TEMP "Note fictive MAJ.txt"
    Set-Content -Path $f -Value "Contenu fictif conserve a la mise a jour $(Get-Date -Format o)" -Encoding utf8
    $up = Invoke-RestMethod -Method Post -Headers $hdr -Uri "$base/api/documents/upload" -Form @{ files = Get-Item $f; project_id = $proj.id }
    $doc = $up.documents[0]
    $sha = (Get-FileHash $f -Algorithm SHA256).Hash
    $files = (Get-ChildItem $data -Recurse -File | Measure-Object).Count
    @{ version = $h.version; project_id = $proj.id; document_id = $doc.id; sha = $sha; files = $files } | ConvertTo-Json | Set-Content $state
    Write-Host "Avant : version $($h.version), opération $($proj.id), document $($doc.id), $files fichier(s) de données"
  } else {
    $before = Get-Content $state | ConvertFrom-Json
    $login = Invoke-RestMethod -Method Post -ContentType "application/json" -Uri "$base/api/auth/login" -Body '{"email":"admin@atelier-maj.fr","password":"Maj#Archipel2026"}'
    $hdr = @{ Authorization = "Bearer $($login.token)" }
    $proj = Invoke-RestMethod -Headers $hdr "$base/api/projects/$($before.project_id)"
    if ($proj.code -ne "MAJ-01") { throw "Opération perdue à la mise à jour." }
    $out = Join-Path $env:RUNNER_TEMP "maj-telecharge.txt"
    Invoke-WebRequest -Headers $hdr -Uri "$base/api/documents/$($before.document_id)/download" -OutFile $out
    $sha = (Get-FileHash $out -Algorithm SHA256).Hash
    if ($sha -ne $before.sha) { throw "Document modifié à la mise à jour ($sha ≠ $($before.sha))." }
    $files = (Get-ChildItem $data -Recurse -File | Measure-Object).Count
    if ($files -lt $before.files) { throw "Fichiers de données perdus : $files < $($before.files)." }
    if ($h.version -eq $before.version) { throw "La version n'a pas changé ($($h.version)) : la nouvelle version n'est pas celle qui tourne." }
    Write-Host "Après : version $($before.version) → $($h.version) ; opération, compte et document (SHA-256 identique) conservés ; $files fichier(s) de données"
    Write-Host "✓ Mise à jour sans perte de données"
  }
} finally { Stop-Process $p -Force -ErrorAction SilentlyContinue }
