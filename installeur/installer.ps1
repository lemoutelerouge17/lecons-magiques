# Installation de Lecons Magiques (Windows 10/11, 64 bits)
# Lance par Installer.bat. Peut etre relance sans risque : il reprend ou il s'etait arrete.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Racine = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Racine ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"
$Journal = Join-Path $Racine "donnees\installation.log"
New-Item -ItemType Directory -Force -Path (Join-Path $Racine "donnees") | Out-Null
Start-Transcript -Path $Journal -Append | Out-Null

function Titre($t) { Write-Host ""; Write-Host "=== $t ===" -ForegroundColor Cyan }
function Ok($t) { Write-Host "  [OK] $t" -ForegroundColor Green }
function Info($t) { Write-Host "  $t" }
function Stop-Erreur($t) {
    Write-Host ""; Write-Host "  [ERREUR] $t" -ForegroundColor Red
    Write-Host "  Journal detaille : $Journal"
    Stop-Transcript | Out-Null; Read-Host "Appuie sur Entree pour fermer"; exit 1
}

Write-Host ""
Write-Host "  ****************************************************" -ForegroundColor Yellow
Write-Host "        LECONS MAGIQUES - Installation" -ForegroundColor Yellow
Write-Host "  ****************************************************" -ForegroundColor Yellow

# 1. Verifications ------------------------------------------------------------
Titre "1/6 Verification du PC"
if (-not [Environment]::Is64BitOperatingSystem) { Stop-Erreur "Windows 64 bits obligatoire." }
$Gpu = $null; $VramGo = 0
try {
    $ligne = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
    if ($ligne) { $p = $ligne -split ","; $Gpu = $p[0].Trim(); $VramGo = [math]::Round([int]$p[1].Trim() / 1024) }
} catch {}
if ($Gpu) { Ok "Carte graphique : $Gpu ($VramGo Go)" } else { Info "Pas de carte NVIDIA : la voix marchera (plus lentement), avec des dessins simplifies." }
$Images = ($Gpu -and $VramGo -ge 12)
$Besoin = if ($Images) { 50 } else { 12 }
$Libre = [math]::Floor((Get-PSDrive ([IO.Path]::GetPathRoot($Racine).Substring(0,1))).Free / 1GB)
if ($Libre -lt $Besoin) { Stop-Erreur "Pas assez de place : $Libre Go libres, il en faut $Besoin." }
Ok "Espace disque : $Libre Go libres"
if ($Images) { Ok "Belles illustrations : OUI (dessinees par la carte graphique)" }
elseif ($Gpu) { Info "Carte graphique < 12 Go : dessins simplifies (les belles illustrations demandent 12 Go)." }

# 2. uv (gestionnaire Python) -----------------------------------------------------
Titre "2/6 Outil d'installation Python (uv)"
$Uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $Uv) {
    $UvLocal = Join-Path $env:USERPROFILE ".local\bin\uv.exe"
    if (-not (Test-Path $UvLocal)) {
        Info "Telechargement de uv (Astral)..."
        try { Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression } catch { Stop-Erreur "Impossible d'installer uv : verifie la connexion Internet." }
    }
    $Uv = $UvLocal
}
if (-not (Test-Path $Uv)) { Stop-Erreur "uv introuvable apres installation." }
Ok "uv pret"

# 3. Python ---------------------------------------------------------------------
Titre "3/6 Python 3.12 (64 bits) dans le dossier de l'application"
if (-not (Test-Path $Py)) {
    & $Uv venv $Venv --python cpython-3.12-windows-x86_64 --python-preference only-managed
    if ($LASTEXITCODE -ne 0) { Stop-Erreur "Creation de l'environnement Python impossible." }
}
Ok "Python pret"

# 4. Bibliotheques ------------------------------------------------------------------
Titre "4/6 Bibliotheques (plusieurs Go la premiere fois : 10 a 20 minutes)"
$IndexTorch = if ($Gpu) { "https://download.pytorch.org/whl/cu124" } else { "https://download.pytorch.org/whl/cpu" }
& $Uv pip install --python $Py "torch==2.6.0" "torchaudio==2.6.0" --index-url $IndexTorch
if ($LASTEXITCODE -ne 0) { Stop-Erreur "Installation de PyTorch impossible." }
& $Uv pip install --python $Py -r (Join-Path $PSScriptRoot "requirements.txt")
if ($LASTEXITCODE -ne 0) { Stop-Erreur "Installation des bibliotheques impossible." }
& $Uv pip install --python $Py --no-deps "chatterbox-tts==0.1.7"
if ($LASTEXITCODE -ne 0) { Stop-Erreur "Installation du moteur de voix impossible." }
Ok "Bibliotheques installees"

# 5. Modeles d'IA ---------------------------------------------------------------------
Titre "5/6 Modeles d'IA (voix, verification$(if ($Images) {', illustrations'}))"
$env:PYTHONIOENCODING = "utf-8"
$arguments = @((Join-Path $PSScriptRoot "telecharger_modeles.py"))
if ($Images) { $arguments += "--images" }
& $Py @arguments
if ($LASTEXITCODE -ne 0) { Stop-Erreur "Telechargement des modeles incomplet : relance Installer.bat (il reprendra)." }
Ok "Modeles telecharges"

# 6. Raccourci ------------------------------------------------------------------------
Titre "6/6 Raccourci sur le Bureau"
try {
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Lecons Magiques.lnk"))
    $lnk.TargetPath = Join-Path $Racine "Lancer Lecons Magiques.bat"
    $lnk.WorkingDirectory = $Racine
    $lnk.IconLocation = "$env:SystemRoot\System32\imageres.dll,186"
    $lnk.Save()
    Ok "Raccourci « Lecons Magiques » cree sur le Bureau"
} catch { Info "Raccourci non cree (lance « Lancer Lecons Magiques.bat » a la main)." }

Write-Host ""
Write-Host "  INSTALLATION TERMINEE !" -ForegroundColor Green
Write-Host "  Double-clique sur « Lecons Magiques » (Bureau) pour commencer."
Write-Host "  A la premiere ouverture, va dans l'onglet Reglages pour mettre ta cle Gemini gratuite."
Stop-Transcript | Out-Null
Read-Host "Appuie sur Entree pour fermer"
