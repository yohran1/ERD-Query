# Contexto: `backend/`

Servidor HTTP local em Python (biblioteca padrão `http.server`) que entrega a página de `../static/`
e responde as rotas `/api/...`. Iniciado por `../start-consulta.ps1` com `cd backend` e
`python server.py` (o Python do `../.venv`). Os imports são locais (`from catalog import ...`), por isso
o diretório atual precisa ser `backend/`.

## Arquivos

### `server.py` (entrada)
- `ManipuladorConsulta(SimpleHTTPRequestHandler)`: serve `ESTATICOS` (`../static`) com `Cache-Control: no-store`.
- `principal()`: lê `WEB_PORTA` via `carregar_env()` e sobe `ThreadingHTTPServer` em `127.0.0.1`.
- Rotas (contrato com `static/app.js`, **não renomear**):

| Método | Rota | Chama | Resposta |
|---|---|---|---|
| GET | `/api/meta[?refresh=1]` | `catalog.obter_meta` + `consulta._permite_escrita` | `{ok, meta}` |
| GET | `/api/schemas[?refresh=1]` | `catalog.listar_esquemas` | `{ok, schemas}` |
| GET | `/api/schema?schemas=a,b` | `catalog.obter_esquema` | `{ok, data}` (nós e arestas do diagrama) |
| GET | `/api/autocomplete` | `consulta.obter_autocomplete` + `catalog.listar_funcoes` | `{ok, data, funcoes}` (`funcoes`: `[[esquema, nome, argumentos, retorno, tipo]]`; vazio se falhar) |
| GET | `/api/preview?tabela=esq.tab&limite=100` | `consulta.pre_visualizar_tabela` | `{ok, data}` |
| POST | `/api/query` corpo `{sql}` | `consulta.executar_sql` | `{ok, data}` (`columns`, `rows`, `truncated`...) |
| POST | `/api/export-xlsx` corpo `{columns, rows}` | `export_xlsx.gerar_xlsx` | arquivo `.xlsx` |

- Erros viram `{ok: false, error: "..."}` via `_enviar_erro_json` (400 para erro do usuário/SQL, 500 para o resto).
- Limites: `TAMANHO_MAX_CORPO` (1 MB no `/api/query`), `TAMANHO_MAX_EXPORTACAO` (15 MB no Excel).

### `config.py`
- `carregar_env()`: lê `../.env` a cada chamada, aplica `PADROES` e usa `POSTGRES_DB` se `BANCO_CONSULTA` vier vazio.
- Usado por `catalog.py`, `consulta.py` e `server.py`.

### `catalog.py` (diagrama e lista de tabelas)
- Lê o catálogo com `docker exec <CONTAINER> psql` e `PGOPTIONS=-c default_transaction_read_only=on`.
  **Não lê linhas de dados**, só `pg_namespace`, `pg_class`, `pg_attribute`, `pg_constraint`.
- Cache em memória de `VALIDADE_CACHE_SEG` (60 s); `invalidar_cache()` é chamado com `?refresh=1`.
- Funções: `carregar_config_banco`, `_psql`, `_consultar_json`, `_ler_catalogo_bruto`, `obter_meta`,
  `listar_esquemas`, `_montar_resposta_esquema` (monta nós, PK/FK e cardinalidade), `obter_esquema`,
  `listar_funcoes` (`SQL_FUNCOES` no `pg_proc`: só funções chamáveis em SELECT, cache próprio de 60 s).
- Erro "No such container" vira mensagem amigável pedindo `docker compose up -d consulta-banco`.

### `consulta.py` (aba Consulta SQL e Ver dados)
- Conexão psycopg2 em `localhost:BANCO_PORTA` com usuário/senha do `.env` (`_parametros_conexao`).
- `_permite_escrita()`: `PERMITIR_ESCRITA` do `.env`; padrão falso = sessão readonly.
- `_limites()`: `LIMITE_LINHAS` e `TIMEOUT_CONSULTA_MS` do `.env`.
- `executar_sql`: roda o SQL, busca até `limite + 1` linhas para saber se truncou, monta os metadados
  das colunas (`_metadados`: tabela de origem, tipo, PK, FK, `NOT NULL`) e converte valores (`_valor`).
- `pre_visualizar_tabela`: `SELECT * ... LIMIT` com nome citado por `_citar_identificador` (só tabelas do catálogo).
- `obter_autocomplete`: esquemas → tabelas → colunas, a partir de `catalog._ler_catalogo_bruto`.
- Abaixo da linha `# ---------- daqui para baixo o código é igual no consulta-externa ----------`
  o código é idêntico ao do ERD local, exceto `application_name="consulta-externa"` e
  `readonly=not _permite_escrita()` (no ERD: `PERMITE_ESCRITA`); acima ficam configuração e conexão.

### `erros_pg.py`
- `formatar_erro_pg(excecao, sql)`: traduz erros do PostgreSQL (por SQLSTATE e por texto) para
  português, com dica e posição do erro marcada no SQL.
- `formatar_erro_conexao(...)`: mensagem amigável quando o banco não responde.
- Arquivo **idêntico** ao do ERD local.

### `export_xlsx.py`
- `gerar_xlsx(colunas, linhas, nome_aba)`: planilha com cabeçalho, filtros, painel congelado,
  largura automática; remove caracteres ilegais no XML e corta texto acima de 32767 caracteres.
- Arquivo **idêntico** ao do ERD local.

## Ao alterar

- Nova rota: adicionar em `do_GET`/`do_POST` de `server.py`, chamar a função em `static/app.js`
  (`chamarApi` ou `fetch`), documentar aqui e no `static/CONTEXTO.md`.
- Mudou o formato do JSON? Atualize `static/app.js` junto (`renderizarResultado`, `montarGrafo`...).
- Validar: `python -m py_compile *.py` com o Python do `.venv`.
