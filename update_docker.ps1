# ---- Settings ----
param(
    [string]$Owner = "sireoh",
    [string]$Repo  = "beantrack",
    [ValidateSet("patch","minor","major","none")]
    [string]$Bump  = "patch"   # bump before building; "none" = just use current VERSION
)

$ErrorActionPreference = "Stop"

# ---- Paths (needed by the prompt below) ----
$Root        = $PSScriptRoot
$Backend     = Join-Path $Root "backend"
$Frontend    = Join-Path $Root "frontend"
$VersionFile = Join-Path $Root "VERSION"

# ---- Interactive prompt (blocking, runs first) ----
$answer = Read-Host "Run 'npm run build:docker' for the ./frontend before building images? [y/N]"
if ($answer -match '^(?i)y(es)?$') {
    Write-Host "==> Running frontend build..." -ForegroundColor Cyan
    npm run build:docker --prefix $Frontend
    if ($LASTEXITCODE -ne 0) { throw "Frontend build failed (npm run build:docker)" }
    Write-Host "==> Frontend build completed." -ForegroundColor Green
} else {
    Write-Host "==> Skipping frontend build." -ForegroundColor Yellow
}

# ---- Sanity checks ----
foreach ($p in @($Backend, $Frontend)) {
    if (-not (Test-Path $p)) { throw "Missing folder: $p" }
    if (-not (Test-Path (Join-Path $p "Dockerfile"))) {
        throw "Missing Dockerfile in: $p"
    }
}
if (-not (Test-Path $VersionFile)) {
    throw "VERSION file not found at $VersionFile. Create it with e.g. '0.4.0'."
}

# ---- Read + bump version ----
$current = (Get-Content $VersionFile -Raw).Trim()
if ($current -notmatch '^(\d+)\.(\d+)\.(\d+)$') {
    throw "VERSION must be X.Y.Z (got: '$current')"
}
$major = [int]$Matches[1]; $minor = [int]$Matches[2]; $patch = [int]$Matches[3]

switch ($Bump) {
    "major" { $major++; $minor = 0; $patch = 0 }
    "minor" { $minor++; $patch = 0 }
    "patch" { $patch++ }
    "none"  { }
}

$Version = "$major.$minor.$patch"
Write-Host "Version: $current -> $Version  (written to VERSION)" -ForegroundColor Yellow

$Image = "ghcr.io/$Owner/$Repo"

# ---- Build + push helper ----
function Build-And-Push {
    param(
        [string]$Name,
        [string]$Context,
        [string]$Version
    )

    $tagged = "${Image}:${Name}-${Version}"

    Write-Host "==> Building $tagged  (context: $Context)" -ForegroundColor Cyan
    docker build -f (Join-Path $Context "Dockerfile") -t $tagged $Context
    if ($LASTEXITCODE -ne 0) { throw "Build failed for $Name" }

    Write-Host "==> Pushing $tagged" -ForegroundColor Cyan
    docker push $tagged
    if ($LASTEXITCODE -ne 0) { throw "Push failed for $Name ($Version)" }

    $floating = "${Image}:${Name}"

    Write-Host "==> Tagging + pushing floating $floating" -ForegroundColor Cyan
    docker tag  $tagged $floating
    docker push $floating
    if ($LASTEXITCODE -ne 0) { throw "Push failed for $Name (floating)" }
}

# ---- Run ----
Build-And-Push -Name "backend"  -Context $Backend  -Version $Version
Build-And-Push -Name "frontend" -Context $Frontend -Version $Version

# ---- Persist version only after everything succeeded ----
Set-Content -Path $VersionFile -Value $Version -NoNewline -Encoding ascii

# --- Done ----
Write-Host "`nDone. Pushed:" -ForegroundColor Green
Write-Host "  $Image:backend-$Version"
Write-Host "  $Image:frontend-$Version"
Write-Host "  $Image:backend"
Write-Host "  $Image:frontend"