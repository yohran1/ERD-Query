#!/bin/bash
# Roda só na primeira subida do container (volume vazio).
# Para reimportar: docker compose down -v && docker compose up -d consulta-banco
set -u

ARQUIVO="/dump/${DUMP_ARQUIVO:-}"
LOG="/logs/restauracao.log"

if [ -z "${DUMP_ARQUIVO:-}" ] || [ ! -f "$ARQUIVO" ]; then
  echo "=================================================================="
  echo " AVISO: dump nao encontrado em $ARQUIVO"
  echo " Confira DUMP_ARQUIVO no .env e o arquivo na pasta dump/."
  echo " O banco '$POSTGRES_DB' subiu VAZIO. Para importar depois:"
  echo "   docker compose down -v ; docker compose up -d consulta-banco"
  echo "=================================================================="
  exit 0
fi

echo "=================================================================="
echo " Restaurando $ARQUIVO no banco '$POSTGRES_DB' (pode demorar)..."
echo " Log completo: logs/restauracao.log"
echo "=================================================================="

inicio=$(date +%s)
psql -v ON_ERROR_STOP=0 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$ARQUIVO" > "$LOG" 2>&1
fim=$(date +%s)

erros=$(grep -c "ERROR:" "$LOG" || true)
echo "=================================================================="
echo " RESTAURACAO CONCLUIDA em $((fim - inicio))s - $erros linha(s) ERROR no log."
echo " Erros de role/OWNER inexistente sao esperados e nao atrapalham a consulta."
echo " Bancos existentes no servidor:"
psql -U "$POSTGRES_USER" -d postgres -At -c "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY 1;"
echo "=================================================================="
