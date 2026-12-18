# Consulta externa - desliga a pagina (porta 5056) e o banco consulta-banco (dados ficam guardados)
# Uso (na pasta do projeto):
#   .\stop-consulta.ps1
#   ou: powershell -ExecutionPolicy Bypass -File .\stop-consulta.ps1

$pasta = Split-Path -Parent $MyInvocation.MyCommand.Path
$porta = "5056"
$linha = Get-Content (Join-Path $pasta ".env") -ErrorAction SilentlyContinue |
  Where-Object { $_ -match "^\s*WEB_PORTA\s*=" } | Select-Object -First 1
if ($linha) { $porta = ($linha -split "=", 2)[1].Trim() }

$conexoes = Get-NetTCPConnection -LocalPort $porta -State Listen -ErrorAction SilentlyContinue
if ($conexoes) {
  $conexoes | Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
    Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
    Write-Host "Pagina na porta $porta encerrada (PID $_)." -ForegroundColor Green
  }
} else {
  Write-Host "Nenhuma pagina rodando na porta $porta."
}

Push-Location $pasta
docker compose stop consulta-banco
Pop-Location
Write-Host "Banco consulta-banco parado. Para ligar de novo: docker compose up -d consulta-banco" -ForegroundColor Green
