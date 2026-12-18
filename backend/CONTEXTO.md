# Contexto: `backend/`

Servidor HTTP local em Python (biblioteca padrão `http.server`) que entrega a página de `../static/`
e responde as rotas `/api/...`. Iniciado por `../start-consulta.ps1` com `cd backend` e
`python server.py` (o Python do `../.venv`). Os imports são locais (`from catalog import ...`), por isso
o diretório atual precisa ser `backend/`.

## Arquivos

### `server.py` (entrada)
- `ManipuladorConsulta(SimpleHTTPRequestHandler)`: serve `ESTATICOS` (`../static`) com `Cache-Control: no-store`.
- `principal()`: lê `WEB_PORTA` via `carregar_env()`, chama `nuvem.restaurar_ultima()` (reabre a última
  conexão usada; se falhar, fica no banco local) e sobe `ThreadingHTTPServer` em `127.0.0.1`.
- Rotas (contrato com `static/app.js`, **não renomear**):

| Método | Rota | Chama | Resposta |
|---|---|---|---|
| GET | `/api/meta[?refresh=1]` | `catalog.obter_meta` + estado do `nuvem` | `{ok, meta}` (inclui `conexao` local/nuvem, `escrita_ativa`, `escrita_permitida`; `permite_escrita` = `escrita_ativa`) |
| GET | `/api/nuvem/status` | `nuvem.status` | `{ok, data}` (`ativa`, `conexao_ativa`, `ativa_dados`, `conexoes` sem senha, `escrita_ativa`, `escrita_permitida`, `aviso` entregue uma única vez) |
| POST | `/api/nuvem/testar` corpo `{id?, nome, host, porta, banco, usuario, senha, sslmode}` | `nuvem.testar_conexao` | `{ok, data}` (`banco`, `usuario`, `versao`); senha vazia com `id` = usa a salva |
| POST | `/api/nuvem/salvar` (mesmo corpo) | `nuvem.salvar_conexao` | `{ok, data}` (status); sem `id` cria, com `id` edita; recusa a conexão em uso |
| POST | `/api/nuvem/excluir` corpo `{id}` | `nuvem.excluir_conexao` | `{ok, data}` (status); recusa a conexão em uso |
| POST | `/api/nuvem/ativar` corpo `{id}` (`"local"` volta ao local) | `nuvem.ativar` + `catalog.invalidar_cache` | `{ok, data}` (status); testa a conexão antes de trocar |
| POST | `/api/escrita` corpo `{ativa}` | `nuvem.definir_escrita` | `{ok, data}` (status); 400 se `PERMITIR_ESCRITA` não for `true` |
| GET | `/api/schemas[?refresh=1]` | `catalog.listar_esquemas` | `{ok, schemas}` |
| GET | `/api/schema?schemas=a,b` | `catalog.obter_esquema` | `{ok, data}` (nós e arestas do diagrama) |
| GET | `/api/autocomplete` | `consulta.obter_autocomplete` + `catalog.listar_funcoes` + `consulta.obter_tipos_objetos` | `{ok, data, funcoes, tipos}` (`funcoes`: `[[esquema, nome, argumentos, retorno, tipo]]`, vazio se falhar; `tipos`: `{esquema: {nome: "v"|"m"}}`) |
| GET | `/api/objeto?schema=esq&nome=obj` | `catalog.obter_objeto` | `{ok, data}` (`tipo`: `tabela`, `view` ou `view_materializada`; `columns`; `definicao`) |
| GET | `/api/preview?tabela=esq.tab&limite=100` | `consulta.pre_visualizar_tabela` | `{ok, data}` (tabela ou view) |
| POST | `/api/query` corpo `{sql}` | `consulta.executar_sql` | `{ok, data}` (`columns`, `rows`, `truncated`...) |
| POST | `/api/export-xlsx` corpo `{columns, rows}` | `export_xlsx.gerar_xlsx` | arquivo `.xlsx` |

- Erros viram `{ok: false, error: "..."}` via `_enviar_erro_json` (400 para erro do usuário/SQL, 500 para o resto).
- Limites: `TAMANHO_MAX_CORPO` (1 MB no `/api/query`), `TAMANHO_MAX_EXPORTACAO` (15 MB no Excel),
  `TAMANHO_MAX_NUVEM` (10 KB nas rotas `/api/nuvem/*` e `/api/escrita`, lidas por `_ler_corpo_json` e
  tratadas em `_tratar_rota_nuvem`).

### `config.py`
- `carregar_env()`: lê `../.env` a cada chamada, aplica `PADROES` e usa `POSTGRES_DB` se `BANCO_CONSULTA` vier vazio.
- Usado por `catalog.py`, `consulta.py` e `server.py`.

### `catalog.py` (diagrama e lista de tabelas)
- Lê o catálogo com `docker exec <CONTAINER> psql` e `PGOPTIONS=-c default_transaction_read_only=on`.
  **Não lê linhas de dados**, só `pg_namespace`, `pg_class`, `pg_attribute`, `pg_constraint`.
- Cache em memória de `VALIDADE_CACHE_SEG` (60 s); `invalidar_cache()` é chamado com `?refresh=1`.
- Funções: `carregar_config_banco`, `_config_ativa` (local ou nuvem), `_chave_cache` (o cache é
  separado por conexão), `_psql`, `_consultar_json`, `_consultar_remoto` (nuvem ativa: as mesmas
  consultas por psycopg2 numa conexão com `default_transaction_read_only=on`), `_ler_catalogo_bruto`, `obter_meta`,
  `listar_esquemas` (tabelas, views e views materializadas por esquema), `_montar_resposta_esquema`
  (monta nós, PK/FK e cardinalidade; só tabelas), `obter_esquema`, `obter_objeto` (colunas e, para views,
  a definição por `pg_get_viewdef` com o oid do catálogo; `SQL_VIEWS`, e `SQL_COLUNAS` inclui as views),
  `listar_funcoes` (`SQL_FUNCOES` no `pg_proc`: só funções chamáveis em SELECT, cache próprio de 60 s).
- Erro "No such container" vira mensagem amigável pedindo `docker compose up -d consulta-banco`.

### `consulta.py` (aba Consulta SQL e Ver dados)
- `_parametros_locais()`: `localhost:BANCO_PORTA` com usuário/senha do `.env`; `_parametros_conexao()`
  devolve o banco ativo (`nuvem.parametros_ativos()`: local ou nuvem). Registra tudo com `nuvem.configurar(...)`.
- `_permite_escrita()`: `PERMITIR_ESCRITA` do `.env` (padrão falso) é o teto do botão Ativar escrita.
  A sessão é readonly enquanto `nuvem.escrita_ativa()` for falso (sempre ao iniciar e a cada troca de banco).
- `_limites()`: `LIMITE_LINHAS` e `TIMEOUT_CONSULTA_MS` do `.env`.
- `executar_sql`: roda o SQL, busca até `limite + 1` linhas para saber se truncou, monta os metadados
  das colunas (`_metadados`: tabela de origem, tipo, PK, FK, `NOT NULL`) e converte valores (`_valor`).
- `pre_visualizar_tabela`: `SELECT * ... LIMIT` com nome citado por `_citar_identificador` (só tabelas e views do catálogo).
- `obter_autocomplete`: esquemas → tabelas e views → colunas, a partir de `catalog._ler_catalogo_bruto`;
  `obter_tipos_objetos`: quais nomes são view (`v`) ou view materializada (`m`).
- Abaixo da linha `# ---------- daqui para baixo o código é igual no consulta-externa ----------`
  o código é idêntico ao do ERD local, exceto `application_name="consulta-externa"`; acima ficam
  configuração e conexão.

### `nuvem.py` (Consulta Nuvem e escrita)
- Arquivo **idêntico** ao do ERD local. Conexões salvas em `../nuvem.json` (no `.gitignore`):
  `conexoes` (`id`, `nome`, `host`, `porta`, `banco`, `usuario`, `senha`, `sslmode`) e `ultima`
  (`local` ou id). Em memória: banco ativo e escrita ligada (começa desligada e desliga a cada troca).
- `configurar(arquivo_legado, parametros_locais, escrita_permitida, preenchimento=None)`: chamado no
  `consulta.py` com o caminho do `nuvem.env`; o `nuvem.json` fica ao lado. Um `nuvem.env` antigo vira a
  primeira conexão na primeira leitura e fica intacto.
- `_ler_dados`/`_gravar_dados` (gravação atômica; json corrompido não é sobrescrito); `_validar` confere
  campos, nome, porta, modo SSL e reaproveita a senha salva quando o formulário vem com senha vazia.
- `testar_conexao`, `salvar_conexao`, `excluir_conexao`, `ativar(id ou "local")` (testa antes e grava
  `ultima`), `restaurar_ultima` (no início do servidor; se falhar guarda um aviso), `parametros_ativos`,
  `conectar_ativa` (usado pelo catálogo), `definir_escrita`/`escrita_ativa`/`escrita_permitida`,
  `status` (nunca devolve a senha).
- `_mensagem_erro_conexao`: tempo esgotado (IP não liberado), senha errada, host inválido, SSL.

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
