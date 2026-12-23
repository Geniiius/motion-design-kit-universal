<#
  Renderiza una o varias películas, las de la plantilla y las tuyas (src/proyectos/), y controla la calidad de cada una.
  El kit prepara el proyecto una sola vez para todas: es mucho más rápido que llamar a Remotion película por película.
  Ejemplos:
    .\scripts\render-all.ps1                          # todas las películas
    .\scripts\render-all.ps1 -Filtro Promo            # todas las Promo-*
    .\scripts\render-all.ps1 -Filtro Promo -Props props\cliente.json
    .\scripts\render-all.ps1 -Filtro Promo -Calidad draft
#>
param(
  [string]$Filtro = "",
  [string]$Props = "",
  [string]$Salida = "out",
  [ValidateSet("draft", "review", "final", "4k")][string]$Calidad = "final"
)
$ErrorActionPreference = "Continue"  # los programas externos escriben su progreso en stderr
Set-Location (Split-Path $PSScriptRoot -Parent)
New-Item -ItemType Directory -Force $Salida | Out-Null
$Salida = (Resolve-Path $Salida).Path
$ajustes = @()
if ($Props) { $ajustes = @("--props", (Resolve-Path $Props -ErrorAction Stop).Path) }
Set-Location ..

$lista = (python -m universal.cli creation list) -join "`n"
if ($LASTEXITCODE -ne 0) { throw "No se ha podido leer la lista de películas" }
$ids = @((ConvertFrom-Json $lista).PSObject.Properties.Name | Where-Object { $_ -match $Filtro })
if (-not $ids) { throw "Ninguna película coincide con '$Filtro'" }

$revisar = @()
foreach ($id in $ids) {
  Write-Host "> Renderizando $id" -ForegroundColor Cyan
  $informe = (python -m universal.cli creation render $id -o (Join-Path $Salida "$id.mp4") --profile $Calidad @ajustes) -join "`n"
  if ($LASTEXITCODE -gt 1 -or -not $informe) { throw "Error al renderizar $id" }
  $qc = (ConvertFrom-Json $informe).qc
  foreach ($aviso in @($qc.blocking) + @($qc.warnings)) { if ($aviso) { Write-Host "  - $aviso" -ForegroundColor Yellow } }
  if (-not $qc.pass) { $revisar += $id }
}
if ($revisar) { Write-Host "Para revisar: $($revisar -join ', ')" -ForegroundColor Yellow }
Write-Host "OK Terminado -> $Salida" -ForegroundColor Green
