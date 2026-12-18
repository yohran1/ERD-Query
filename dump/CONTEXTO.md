# Contexto: `dump/`

Pasta onde o usuário coloca o dump `.sql` (texto do PostgreSQL) que será restaurado no container.

## Ligações
- `../docker-compose.yml` monta esta pasta em `/dump` (somente leitura).
- `../docker/initdb/01-restaurar-dump.sh` restaura `/dump/$DUMP_ARQUIVO` na primeira subida.
- `DUMP_ARQUIVO` no `../.env` tem só o **nome** do arquivo, sem a pasta.
- `LEIA-ME.txt`: instrução curta para o usuário.

## Regras
- `*.sql`, `*.dump` e `*.backup` desta pasta são ignorados pelo Git (`../.gitignore`) e **nunca**
  podem ser commitados, copiados para outro lugar ou lidos por IA: contêm dados reais.
- Não abrir o dump em editores ou ferramentas de IA (arquivos de vários GB, dados sensíveis).
- Trocar o dump: novo arquivo aqui, ajustar `DUMP_ARQUIVO`, `docker compose down -v` e
  `docker compose up -d consulta-banco`.
