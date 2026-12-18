# Contexto: `docker/`

Arquivos usados pelo `../docker-compose.yml` dentro do container `consulta-banco` (postgres:17).
Hoje só contém `initdb/`.

## Ligações
- `../docker-compose.yml` monta `./docker/initdb` em `/docker-entrypoint-initdb.d` (somente leitura).
- A imagem oficial do Postgres executa os `*.sh` e `*.sql` dessa pasta **só na primeira subida**
  (volume `consulta_banco_dados` vazio). Outros arquivos (como este `.md`) são ignorados.
- Para rodar de novo: `docker compose down -v` (apaga o banco importado) e
  `docker compose up -d consulta-banco`.

## Ao alterar
- Nova pasta aqui precisa de novo volume no `docker-compose.yml` e de um `CONTEXTO.md` próprio.
- Não colocar dumps nem senhas nesta pasta (ela é versionada).
