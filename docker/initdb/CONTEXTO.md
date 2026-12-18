# Contexto: `docker/initdb/`

Montada em `/docker-entrypoint-initdb.d` no container. Executada pela imagem do Postgres **apenas
quando o volume do banco está vazio** (primeira subida ou depois de `docker compose down -v`).

## `01-restaurar-dump.sh`
- Lê `DUMP_ARQUIVO` (vem do `.env` via `env_file` do `docker-compose.yml`) e procura `/dump/$DUMP_ARQUIVO`
  (pasta `../../dump/` montada somente leitura).
- Sem arquivo: imprime aviso e sai com 0 (o banco sobe vazio, o container não falha).
- Com arquivo: `psql -v ON_ERROR_STOP=0 -U $POSTGRES_USER -d $POSTGRES_DB -f <dump>`, saída em
  `/logs/restauracao.log` (pasta `../../logs/`), conta linhas `ERROR:` e lista os bancos existentes.
- Erros de role/OWNER inexistente são esperados e não atrapalham a consulta.
- `../../start-consulta.ps1` procura nos logs do container `init process complete` ou
  `Skipping initialization` para saber se a restauração terminou.

## Ao alterar
- Precisa continuar com fim de linha LF (o `.gitattributes` garante) e executável pelo `bash` da imagem.
- O prefixo numérico define a ordem de execução; novos scripts seguem `02-...sh`.
- Mudou o nome do log ou as mensagens finais? Atualize `start-consulta.ps1` e o `README.md`.
- Nunca colocar `.sql` com dados nesta pasta: ela é versionada e os `.sql` daqui seriam executados.
