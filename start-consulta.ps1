# Consulta externa (SAJ) - sobe a pagina (front + back) em http://127.0.0.1:5056
# Uso:
#   cd C:\oregon\consulta-externa
#   powershell -ExecutionPolicy Bypass -File .\start-consulta.ps1

$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Ler-Env([string]$chave, [string]$padrao) {
  $linha = Get-Content (Join-Path $dir ".env") -ErrorAction SilentlyContinue |
    Where-Object { $_ -match "^\s*$chave\s*=" } | Select-Object -First 1
  if ($linha) { return ($linha -split "=", 2)[1].Trim().Trim('"').Trim("'") }
  return $padrao
}

$port = Ler-Env "WEB_PORTA" "5056"
$container = Ler-Env "CONTAINER" "consulta-externa-banco-saj"
$url = "http://127.0.0.1:$port"

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Consulta externa (SAJ)"
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Preferir o Python do .venv do backend (tem psycopg2, usado pela aba Consulta SQL)
$py = $null
$venvPy = "C:\oregon\oregon-online-backend\.venv\Scripts\python.exe"
if (Test-Path $venvPy) {
  $py = $venvPy
} else {
  $cmd = Get-Command python -ErrorAction SilentlyContinue
  if ($cmd) { $py = $cmd.Source }
  Write-Host "AVISO: .venv do backend nao encontrado; a aba Consulta SQL precisa de psycopg2." -ForegroundColor Yellow
}
if (-not $py) {
  Write-Host "ERRO: Python nao encontrado." -ForegroundColor Red
  exit 1
}

Write-Host "Python:    $py"
Write-Host "Pasta:     $dir"
Write-Host "Container: $container"
Write-Host ""

$db = cmd /c "docker ps --filter name=^$container$ --format {{.Names}} 2>nul"
if (-not $db) {
  Write-Host "AVISO: container $container nao esta rodando." -ForegroundColor Yellow
  Write-Host "       Rode antes:  docker compose up -d banco-saj" -ForegroundColor Yellow
  Write-Host ""
} else {
  $logs = (cmd /c "docker logs $container 2>&1") -join "`n"
  if ($logs -notmatch "init process complete|Skipping initialization") {
    Write-Host "AVISO: o banco ainda esta restaurando o dump." -ForegroundColor Yellow
    Write-Host "       Acompanhe:  docker compose logs -f banco-saj  (espere RESTAURACAO CONCLUIDA)" -ForegroundColor Yellow
    Write-Host ""
  }
}

$listening = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($listening) {
  Write-Host "Porta $port ja em uso - abrindo o browser na instancia existente." -ForegroundColor Yellow
  Start-Process $url
  exit 0
}

Write-Host "Subindo servidor em $url ..." -ForegroundColor Green
Write-Host "Ctrl+C neste terminal encerra a pagina (o banco continua no Docker)."
Write-Host ""

Start-Process $url
Set-Location (Join-Path $dir "backend")
& $py server.py
