# Instruções para IA / assistentes de código

Leia isto **antes** de alterar qualquer arquivo deste projeto.

## Ordem de leitura obrigatória

1. `CONTEXTO.md` da raiz (visão geral, fluxo e mapa das pastas).
2. `CONTEXTO.md` da pasta do arquivo que vai mudar (`backend/`, `static/`, `docker/`, `docker/initdb/`, `dump/`).
3. O `README.md` para o uso do ponto de vista do usuário.

Só depois disso, abra o código. Se a mudança atravessa pastas (ex.: nova rota `/api` + tela), leia o
`CONTEXTO.md` de todas as pastas envolvidas.

## Regras do projeto

- **Tudo em português daqui em diante**: nomes de variáveis, funções, constantes, classes próprias,
  parâmetros, comentários e documentação. Exemplos do padrão atual: `executarConsulta`,
  `renderizarResultado`, `obter_esquema`, `carregar_env`, `ManipuladorConsulta`.
- **Não traduzir / não renomear** (são contrato ou vêm de fora):
  - rotas `/api/...` e chaves do JSON trocado entre backend e página (`ok`, `error`, `data`, `columns`,
    `rows`, `truncated`, `elapsed_ms`, `schema`, `table`, `fk`, `pk`...);
  - `id` e `class` do HTML/CSS (o JavaScript e o CSS dependem deles);
  - nomes de arquivos (scripts, `docker-compose.yml` e o `.bat` chamam pelo nome);
  - nomes de variáveis do `.env` (`WEB_PORTA`, `BANCO_PORTA`, `CONTAINER`, `DUMP_ARQUIVO`...);
  - APIs de terceiros (Cytoscape, CodeMirror, psycopg2, openpyxl, `http.server`: `do_GET`, `do_POST`,
    `log_message`, `end_headers`, `translate_path`).
- **Somente leitura por padrão**: não remover a proteção `default_transaction_read_only` nem a sessão
  readonly do psycopg2. A escrita começa desligada; o botão **Ativar escrita** só funciona com
  `PERMITIR_ESCRITA=true` no `.env` (decisão do usuário) e desliga a cada troca de banco e ao reiniciar.
  O catálogo é sempre somente leitura, no banco local e na nuvem.
- **Consulta Nuvem** (`backend/nuvem.py`): as conexões externas ficam em `nuvem.json` na raiz (com senha);
  um `nuvem.env` antigo é migrado para lá e fica intacto. Ao iniciar, reabre a última conexão usada.
  A senha nunca volta para a página (`status()` só informa `tem_senha`). Testes usam cópias em pasta
  temporária, nunca os arquivos reais.
- **Segurança e dados**: nunca commitar `.env`, `nuvem.env`, `nuvem.json`, `.venv/`, arquivos de `dump/` (`*.sql`, `*.dump`,
  `*.backup`), `logs/*.log` nem `info.txt`. Não copiar dados do banco, senhas, endereços de servidores reais
  ou nomes de clientes/empresas para código, comentários, documentação, issues ou mensagens de commit.
- **Sem dependências novas sem necessidade**: o backend usa só a biblioteca padrão do Python +
  `psycopg2-binary` + `openpyxl` + `lxml` (opcional, acelera o Excel do openpyxl) (`requirements.txt`).
  A página usa CDN (Cytoscape, dagre, CodeMirror).
- **Resultados grandes**: leitura simples vem em blocos de 50 mil por um cursor no banco (sessão com
  token); a tela guarda no máximo 2 blocos e desenha só as linhas visíveis. Não voltar a carregar o
  resultado inteiro no navegador. A exportação completa roda o SQL de novo **sempre em só leitura** e
  grava em disco (`gerar_xlsx_streaming`); nunca reexecutar comandos que alteram dados.
- **Execução**: uma consulta por vez na página; toda execução nova (botão, Ctrl+Enter, Ver dados,
  troca de banco, saída da página) cancela a anterior no banco (`/api/query/cancelar`). Não deixar
  caminho que dispare `/api/query` sem passar por `executarConsulta`/`cancelarExecucaoAtual`. A
  contagem do total sem LIMIT é sempre só leitura e com teto de 30 s. Leitura com `LIMIT`/`FETCH`
  final de até 50 mil vai pelo caminho direto (`limite_direto`), sem cursor: não forçar `DECLARE`
  nesse caso (o plano do cursor não usa paralelismo e fica lento em tabela enorme).
- **Diálogos**: nada de `alert`/`confirm`/`prompt` nem balão de validação nativo; usar `avisar`/
  `confirmar` (`#modal-dialogo`) e mensagens na própria tela, para ficar igual em Chrome, Firefox e Edge.
- **Espelhamento com o ERD local**: `static/app.js`, `static/style.css`, `backend/erros_pg.py`,
  `backend/export_xlsx.py` e `backend/nuvem.py` são mantidos **idênticos** a uma cópia do ERD local do desenvolvedor
  (`static/index.html` difere só se o título mudar). O trecho de `backend/consulta.py` abaixo da linha
  `# ---------- daqui para baixo o código é igual no consulta-externa ----------` também é igual (o
  `application_name` vem de `NOME_APLICACAO`, acima da linha). Ao mudar um desses, avise para replicar
  na outra cópia.
- **Cache do navegador**: ao alterar `static/app.js` ou `static/style.css`, suba o `?v=N` em
  `static/index.html`.

## Como validar antes de entregar

```powershell
.\.venv\Scripts\python.exe -m py_compile backend\catalog.py backend\config.py backend\consulta.py backend\erros_pg.py backend\export_xlsx.py backend\nuvem.py backend\server.py
node --check static\app.js
```

Depois, com o container ligado: `.\start-consulta.ps1` e conferir no navegador **Diagrama**,
**Consulta SQL** (executar, rolar um resultado com mais de 100 mil linhas até o fim e de volta, coluna
`#`, redimensionar coluna, Excel completo e cancelar, CSV) e **Ver dados** no Detalhe, com o console
(F12) sem erros, no Chrome, Edge e Firefox.

## Commits

O desenvolvedor faz `git add`, commit e push. A IA só altera os arquivos e sugere os comandos.
