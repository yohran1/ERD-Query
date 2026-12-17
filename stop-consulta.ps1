# Consulta externa (SAJ) - desliga a pagina (porta 5056) e o banco-saj (dados ficam guardados)
# Uso:
#   cd C:\oregon\consulta-externa
#   powershell -ExecutionPolicy Bypass -File .\stop-consulta.ps1

$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$port = "5056"
$linha = Get-Content (Join-Path $dir ".env") -ErrorAction SilentlyContinue |
  Where-Object { $_ -match "^\s*WEB_PORTA\s*=" } | Select-Object -First 1
if ($linha) { $port = ($linha -split "=", 2)[1].Trim() }

$conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($conns) {
  $conns | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
    Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    Write-Host "Pagina na porta $port encerrada (PID $_)." -ForegroundColor Green
  }
} else {
  Write-Host "Nenhuma pagina rodando na porta $port."
}

Push-Location $dir
docker compose stop banco-saj
Pop-Location
Write-Host "Banco banco-saj parado. Para ligar de novo: docker compose up -d banco-saj" -ForegroundColor Green
