# Consulta externa - sobe a pagina (front + back) em http://127.0.0.1:5056
# Uso (na pasta do projeto):
#   .\start-consulta
#   ou: powershell -ExecutionPolicy Bypass -File .\start-consulta.ps1

$ErrorActionPreference = "Stop"
$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path

function Ler-Env([string]$chave, [string]$padrao) {
  $linha = Get-Content (Join-Path $pasta ".env") -ErrorAction SilentlyContinue |
    Where-Object { $_ -match "^\s*$chave\s*=" } | Select-Object -First 1
  if ($linha) { return ($linha -split "=", 2)[1].Trim().Trim('"').Trim("'") }
  return $padrao
}

$porta = Ler-Env "WEB_PORTA" "5056"
$container = Ler-Env "CONTAINER" "consulta-banco"
$url = "http://127.0.0.1:$porta"

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Consulta externa"
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Usa somente o .venv do proprio projeto (criado com requirements.txt)
$py = Join-Path $pasta ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
  Write-Host "ERRO: .venv do projeto nao encontrado." -ForegroundColor Red
  Write-Host "      Crie e instale uma vez (na pasta do projeto):" -ForegroundColor Yellow
  Write-Host "        python -m venv .venv" -ForegroundColor Yellow
  Write-Host "        .\.venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Yellow
  exit 1
}
$eapAnterior = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $py -c "import psycopg2, openpyxl" 2>$null | Out-Null
$dependenciasOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $eapAnterior
if (-not $dependenciasOk) {
  Write-Host "ERRO: dependencias ausentes no .venv (psycopg2 / openpyxl)." -ForegroundColor Red
  Write-Host "      Rode: .\.venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Yellow
  exit 1
}

Write-Host "Python:    $py"
Write-Host "Pasta:     $pasta"
Write-Host "Container: $container"
Write-Host ""

$containerAtivo = cmd /c "docker ps --filter name=^$container$ --format {{.Names}} 2>nul"
if (-not $containerAtivo) {
  Write-Host "AVISO: container $container nao esta rodando." -ForegroundColor Yellow
  Write-Host "       Rode antes:  docker compose up -d consulta-banco" -ForegroundColor Yellow
  Write-Host ""
} else {
  $logs = (cmd /c "docker logs $container 2>&1") -join "`n"
  if ($logs -notmatch "init process complete|Skipping initialization") {
    Write-Host "AVISO: o banco ainda esta restaurando o dump." -ForegroundColor Yellow
    Write-Host "       Acompanhe:  docker compose logs -f consulta-banco  (espere RESTAURACAO CONCLUIDA)" -ForegroundColor Yellow
    Write-Host ""
  }
}

$escutando = Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue
if ($escutando) {
  Write-Host "Porta $porta ja em uso - abrindo o navegador na instancia existente." -ForegroundColor Yellow
  Start-Process $url
  exit 0
}

Write-Host "Subindo servidor em $url ..." -ForegroundColor Green
Write-Host "Ctrl+C neste terminal encerra a pagina (o banco continua no Docker)."
Write-Host ""

Start-Process $url
Set-Location (Join-Path $pasta "backend")
& $py server.py
