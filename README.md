# Consulta externa

Ferramenta local para **visualizar o diagrama (ERD) e executar consultas SQL somente leitura** em um
banco PostgreSQL restaurado a partir de um dump `.sql`. Tudo roda na sua máquina: o banco fica num
container Docker e a página é servida por um servidor Python local em `http://127.0.0.1:5056`.

- **Diagrama**: tabelas, chaves primárias (PK) e estrangeiras (FK) em notação crow's foot.
- **Consulta SQL**: editor com autocomplete (`esquema.` lista tabelas; `FROM esquema.tabela t WHERE t.` lista colunas),
  grade de resultado com cabeçalho estilo DBeaver (tipo, `NOT NULL`, PK/FK), exportação para Excel (.xlsx) e cópia em CSV.
  Somente leitura por padrão: `SELECT`, `WITH` e `EXPLAIN` funcionam; `UPDATE`, `DELETE`, `INSERT` e DDL são recusados pelo Postgres.
- **Detalhe**: clique em uma tabela para ver colunas, PK e FK, e o botão **Ver dados** (primeiras 100 linhas).

## Requisitos

| Item | Versão / observação |
|------|---------------------|
| Sistema | Windows 10/11 com PowerShell (os scripts são `.ps1` e `.bat`) |
| Python | **3.9 ou superior** (testado com 3.9.13). Não precisa de Node.js |
| Docker Desktop | Com Docker Compose v2 (`docker compose version` deve funcionar) |
| Imagem do banco | `postgres:17` (baixada automaticamente pelo Docker) |
| Banco de dados | **Somente PostgreSQL**. O dump precisa ser SQL texto (`.sql`), não o formato binário do `pg_dump` |
| Navegador | Chrome, Edge ou Firefox (versões atuais) |
| Internet | Necessária na primeira abertura da página: os componentes visuais (CodeMirror, Cytoscape) carregam de CDN |

Dependências Python (em `requirements.txt`): `psycopg2-binary==2.9.6` (conexão com o Postgres) e `openpyxl==3.1.5` (exportar Excel).

## 1. Instalação (uma vez)

Abra o PowerShell na pasta do projeto:

```powershell
cd caminho\para\consulta-externa
python --version
docker compose version
```

Crie o ambiente virtual e instale as dependências:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Crie o arquivo de configuração a partir do modelo:

```powershell
copy .env.example .env
```

Não precisa ativar o `.venv` para usar o projeto: os scripts chamam o Python dele diretamente.

## 2. Colocar o dump (uma vez)

1. Copie o arquivo `.sql` para a pasta `dump\` do projeto. Exemplo: `dump\meu_banco.sql`.
2. No arquivo `.env`, troque a linha:
   `DUMP_ARQUIVO=COLOQUE_AQUI_O_NOME.sql` → `DUMP_ARQUIVO=meu_banco.sql` (só o nome, sem a pasta).

Se o dump criar um banco com outro nome, ajuste `BANCO_CONSULTA` no `.env` com o nome que aparece no fim do log de restauração (ver seção de variáveis).

## 3. Ligar

Suba o banco no Docker (na primeira vez ele restaura o dump automaticamente):

```powershell
docker compose up -d consulta-banco
docker compose logs -f consulta-banco
```

Espere aparecer `RESTAURACAO CONCLUIDA` e depois `database system is ready to accept connections`.
Saia do log com **Ctrl+C** (o banco continua ligado). O log completo fica em `logs\restauracao.log`.

Depois, suba a página:

```powershell
.\start-consulta
```

Se o PowerShell bloquear o script, use:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-consulta.ps1
```

No cmd, use `start-consulta.bat`. O navegador abre em http://127.0.0.1:5056.

Nas próximas vezes não há restauração: os dados ficam no volume do Docker e a subida é imediata.

## 4. Desligar

- Só a página: **Ctrl+C** no terminal do `start-consulta`.
- Página e banco: `.\stop-consulta.ps1` (ou `powershell -ExecutionPolicy Bypass -File .\stop-consulta.ps1`).
- Só o banco: `docker compose stop consulta-banco` (os dados ficam guardados).

## 5. Trocar o dump

Para importar outro dump, apague o banco atual (isso remove os dados do volume) e suba de novo:

```powershell
docker compose down -v
```

Troque `DUMP_ARQUIVO` no `.env` e rode `docker compose up -d consulta-banco`.

## Variáveis (`.env`)

| Variável | Para quê |
|----------|----------|
| `DUMP_ARQUIVO` | Nome do `.sql` dentro de `dump\` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Banco criado no container (padrão `banco` / `postgres` / `consulta_local`) |
| `BANCO_CONSULTA` | Banco que a página consulta. Igual ao `POSTGRES_DB`; só troque se o dump criar outro banco |
| `CONTAINER` | Nome do container (padrão `consulta-banco`) |
| `BANCO_PORTA` / `WEB_PORTA` | 5436 (Postgres) / 5056 (página) |
| `LIMITE_LINHAS` / `TIMEOUT_CONSULTA_MS` | Teto de linhas por consulta (500) e tempo máximo (30 s) |
| `PERMITIR_ESCRITA` | `false` = somente leitura (padrão). `true` libera alterações no banco local |

Trocar `BANCO_CONSULTA` vale no botão **Atualizar**, sem reiniciar a página. Trocar portas ou
`POSTGRES_*` exige `docker compose down` e `docker compose up -d consulta-banco`.

## Acesso por outro cliente (DBeaver, pgAdmin), opcional

Host `localhost` · porta `5436` · banco `banco` · usuário `postgres` · senha `consulta_local`.

## Problemas comuns

- **"Container ... não está rodando"**: rode `docker compose up -d consulta-banco`.
- **"dependências ausentes no .venv"** ou erro de `psycopg2`: rode `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
- **Banco subiu vazio**: o log mostra `AVISO: dump nao encontrado`. Confira `DUMP_ARQUIVO` no `.env` e o arquivo em `dump\`; depois rode `docker compose down -v` e `docker compose up -d consulta-banco`.
- **Muitas linhas `ERROR` no log**: erros de `role ... does not exist` ou `OWNER TO` são esperados quando o dump veio de outro servidor; as tabelas e os dados entram mesmo assim.
- **Porta 5056 ocupada**: troque `WEB_PORTA` no `.env`.
- **Página sem cores ou diagrama vazio**: confira a internet (os componentes vêm de CDN) e atualize com Ctrl+F5.

## Estrutura

```
backend/            servidor Python (catálogo, consulta SQL, Excel e tradução de erros)
static/             página (HTML, CSS e JavaScript)
docker/initdb/      script que restaura o dump na primeira subida
dump/               coloque aqui o arquivo .sql
logs/               log da restauração
docker-compose.yml  serviço do banco
requirements.txt    dependências Python
.env.example        modelo de configuração
```
