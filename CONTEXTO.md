# Contexto: raiz do projeto `consulta-externa`

Ferramenta local para ver o diagrama (ERD) e rodar SQL somente leitura num PostgreSQL restaurado de um
dump. Tudo roda na máquina do usuário.

## Fluxo geral

```
navegador (static/)  --HTTP-->  backend/server.py (127.0.0.1:WEB_PORTA, padrão 5056)
                                   |-- catálogo (diagrama/autocomplete): docker exec <CONTAINER> psql (read only)
                                   |-- consulta SQL / Ver dados: psycopg2 -> localhost:BANCO_PORTA (padrão 5436)
                                   |-- Consulta Nuvem (opcional): psycopg2 -> PostgreSQL externo salvo no nuvem.json
                                   |     (catálogo read only; a tela inteira troca para ele)
                                   |-- resultados em blocos de 50 mil (cursor no banco, sem teto total)
                                   |-- uma consulta por vez: fase ao vivo (e bloqueio no banco), Cancelar, total sem LIMIT
                                   |-- Exportar Excel: openpyxl (todas as linhas, gravadas em disco)
container Docker <CONTAINER> (postgres:17, docker-compose.yml)
   |-- na 1ª subida restaura dump/<DUMP_ARQUIVO> via docker/initdb/01-restaurar-dump.sh
```

## Arquivos da raiz

| Arquivo | Papel | Conecta com |
|---|---|---|
| `.env` (não versionado) | Configuração real do usuário | lido por `backend/config.py`, `docker-compose.yml` (`env_file`), `start-consulta.ps1`, `stop-consulta.ps1` |
| `.env.example` | Modelo do `.env` (sem dados reais) | copiado pelo usuário para `.env` |
| `docker-compose.yml` | Serviço `consulta-banco` (postgres:17), volume `consulta_banco_dados`, monta `dump/`, `logs/` e `docker/initdb/` | `.env`, `docker/initdb/` |
| `start-consulta.ps1` | Confere `.venv`, dependências (`psycopg2`, `openpyxl`), container e porta; abre o navegador e roda `backend/server.py` | `.env` (`WEB_PORTA`, `CONTAINER`), `.venv`, `backend/server.py` |
| `start-consulta.bat` | Atalho para o `.ps1` no cmd | `start-consulta.ps1` |
| `stop-consulta.ps1` | Mata o processo que escuta em `WEB_PORTA` e faz `docker compose stop consulta-banco` | `.env`, `docker-compose.yml` |
| `requirements.txt` | `psycopg2-binary`, `openpyxl`, `lxml` (acelera o Excel) | `.venv` |
| `README.md` | Manual do usuário | — |
| `AGENTS.md` | Regras para IA | — |
| `nuvem.json` (não versionado, criado pelo botão Salvar da Consulta Nuvem) | Conexões salvas do PostgreSQL externo, com senha, e a última usada (reaberta ao iniciar) | `backend/nuvem.py` |
| `nuvem.env` (formato antigo, não versionado) | Se existir sem `nuvem.json`, vira a primeira conexão dele; fica intacto | `backend/nuvem.py` |
| `.gitignore` | Exclui `.env`, `nuvem.env`, `nuvem.json`, `.venv/`, dumps, logs, `info.txt` | — |
| `info.txt` | Anotações locais do usuário (ignorado) | não alterar |

## Pastas

- `backend/`: servidor HTTP e lógica (ver `backend/CONTEXTO.md`).
- `static/`: página (ver `static/CONTEXTO.md`).
- `docker/` e `docker/initdb/`: restauração do dump (ver os `CONTEXTO.md` de lá).
- `dump/`: onde fica o `.sql` (ver `dump/CONTEXTO.md`).
- `logs/`: `restauracao.log` gerado pelo script de restauração (ignorado pelo Git).

## Variáveis do `.env` (nomes fixos, não renomear)

`DUMP_ARQUIVO`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `BANCO_CONSULTA`, `BANCO_PORTA`,
`WEB_PORTA`, `CONTAINER`, `LIMITE_LINHAS`, `TIMEOUT_CONSULTA_MS`, `PERMITIR_ESCRITA`. Padrões em
`backend/config.py` (`PADROES`). O `.env` é relido a cada chamada: mudar vale no próximo Atualizar.
`LIMITE_LINHAS` ficou obsoleto (o resultado vem em blocos, sem teto): é lido e ignorado, para `.env`
antigos não quebrarem.

## Cuidados

- Mudou nome de arquivo? Atualize scripts, `docker-compose.yml`, `README.md` e estes `CONTEXTO.md`.
- Mudou porta/variável padrão? Atualize `backend/config.py`, `.env.example`, scripts `.ps1` e `README.md`.
