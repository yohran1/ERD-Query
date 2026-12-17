# Consulta externa (SAJ)

Ferramenta **pessoal e local**, cópia adaptada do ERD (`C:\oregon\.local-setup\erd`). Não faz parte
do produto, não versionar, não commitar.

- Banco próprio no Docker: serviço `banco-saj`, container `consulta-externa-banco-saj`, **localhost:5436**.
- Página (front + back no mesmo processo Python): **http://127.0.0.1:5056**.
  - Aba **Diagrama**: ERD crow's foot (tabelas, PK, FK).
  - Aba **Consulta SQL**: editor com autocomplete, grade de resultado e "Copiar CSV".
    Somente leitura por padrão (`PERMITIR_ESCRITA=false`): qualquer SELECT/WITH/EXPLAIN funciona,
    o Postgres recusa UPDATE/DELETE/INSERT/DDL.
    - `esquema.` → tabelas; `FROM esquema.tabela t WHERE t.` → colunas (com tipo);
      Ctrl+Espaço abre a lista; Ctrl+Enter executa (com seleção, só a seleção).
    - Cabeçalho estilo DBeaver: tipo com tamanho, `NOT NULL`, PK/FK e `→ esquema.tabela.coluna`
      (passe o mouse para ver Coluna / Tabela / Referencia).
  - No detalhe de uma tabela: **Ver dados** (primeiras 100 linhas).
- Python: o `start-consulta` usa o `.venv` do `oregon-online-backend` (tem o `psycopg2`). Não precisa
  ativar venv.
- Não depende do Oregon (`oregon-database` 5432 e `oregon-comercial` 5434 continuam intactos).

## 1. Quando o dump chegar (só uma vez)

1. Copie o arquivo `.sql` para:
   `C:\oregon\consulta-externa\dump\`
   (ex.: `C:\oregon\consulta-externa\dump\saj_2026.sql`)
2. Abra `C:\oregon\consulta-externa\.env` e troque:
   `DUMP_ARQUIVO=COLOQUE_AQUI_O_NOME.sql`  →  `DUMP_ARQUIVO=saj_2026.sql` (só o nome, sem pasta).

## 2. Ligar

```powershell
cd C:\oregon\consulta-externa
docker compose up -d banco-saj
docker compose logs -f banco-saj
```

Na primeira vez o dump é restaurado automaticamente. Espere aparecer `RESTAURACAO CONCLUIDA`
(depois `database system is ready to accept connections`) e saia do log com **Ctrl+C**
(o banco continua ligado). Log completo da restauração: `logs\restauracao.log`.

Depois, a página:

```powershell
powershell -ExecutionPolicy Bypass -File .\start-consulta.ps1
```

(no cmd: `start-consulta.bat`). O navegador abre em http://127.0.0.1:5056.

Nas próximas vezes não restaura de novo: os dados ficam no volume do Docker, a subida é imediata.

## 3. Desligar ao final

- Só a página: **Ctrl+C** no terminal do `start-consulta`.
- Página + banco: `powershell -ExecutionPolicy Bypass -File .\stop-consulta.ps1`
- Só o banco: `docker compose stop banco-saj` (dados guardados).
- Apagar o banco importado (para reimportar outro dump): `docker compose down -v`, ajustar
  `DUMP_ARQUIVO` e rodar `docker compose up -d banco-saj` de novo.

## Variáveis (`.env`)

| Variável | Para quê |
|----------|----------|
| `DUMP_ARQUIVO` | Nome do `.sql` dentro de `dump\` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Banco criado no container (`saj` / `postgres` / `consulta_local`) |
| `BANCO_CONSULTA` | Banco que a página lê. Igual ao `POSTGRES_DB`; só troque se o dump criar outro banco (o fim do log lista os bancos) |
| `BANCO_PORTA` / `WEB_PORTA` | 5436 (Postgres) / 5056 (página) |
| `LIMITE_LINHAS` / `TIMEOUT_CONSULTA_MS` | Teto de linhas e tempo máximo de cada consulta |
| `PERMITIR_ESCRITA` | `false` = somente leitura (padrão); `true` libera alterações no banco importado |

Trocar `BANCO_CONSULTA` vale no botão **Atualizar** (sem reiniciar a página). Trocar portas ou
`POSTGRES_*` exige `docker compose down` + `up -d banco-saj`.

## Acesso por outro cliente (DBeaver / pgAdmin), opcional

Host `localhost` · porta `5436` · banco `saj` · usuário `postgres` · senha `consulta_local`.

## Problemas comuns

- **Página mostra "Container ... não está rodando"**: `docker compose up -d banco-saj`.
- **Banco subiu vazio**: o log mostra `AVISO: dump nao encontrado`. Confira nome em `DUMP_ARQUIVO`
  e o arquivo em `dump\`, depois `docker compose down -v` e `up -d banco-saj`.
- **Muitas linhas `ERROR` no log**: erros de `role ... does not exist` / `OWNER TO` são esperados
  (usuários do servidor de origem); as tabelas e dados entram mesmo assim.
- **Porta 5056 ocupada**: troque `WEB_PORTA` no `.env`.
