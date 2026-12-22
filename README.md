# Consulta externa

Ferramenta local para **visualizar o diagrama (ERD) e executar consultas SQL somente leitura** em um
banco PostgreSQL restaurado a partir de um dump `.sql`. Tudo roda na sua máquina: o banco fica num
container Docker e a página é servida por um servidor Python local em `http://127.0.0.1:5056`.

- **Diagrama**: tabelas, chaves primárias (PK) e estrangeiras (FK) em notação crow's foot.
- **Consulta SQL**: editor com autocomplete (`esquema.` lista tabelas; `FROM esquema.tabela t WHERE t.` lista colunas),
  grade de resultado com cabeçalho estilo DBeaver (tipo, `NOT NULL`, PK/FK), exportação para Excel (.xlsx) e cópia em CSV.
  A largura das colunas muda arrastando a borda do cabeçalho; duplo clique na borda ajusta ao conteúdo.
  **Ctrl+Enter** roda só a consulta onde está o cursor (separadas por `;` ou linha em branco), como no DBeaver;
  com texto selecionado, roda só a seleção. O autocomplete também sugere as funções do PostgreSQL com os argumentos.
  Somente leitura por padrão: `SELECT`, `WITH` e `EXPLAIN` funcionam; `UPDATE`, `DELETE`, `INSERT` e DDL são recusados pelo Postgres.
  Com `PERMITIR_ESCRITA=true` no `.env`, o botão **Ativar escrita** libera alterações (com confirmação) e **Desativar escrita** volta a só consultas.
- **Detalhe**: clique em uma tabela para ver colunas, PK e FK, e o botão **Ver dados** (primeiras 100 linhas).
- **Consulta Nuvem**: conecta a página a um PostgreSQL externo (ex.: AWS RDS) e alterna entre ele e o banco local (ver seção 6).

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

1. Copie o arquivo `.sql` (texto, em **UTF-8**) para a pasta `dump\` do projeto. Exemplo: `dump\NOME_DO_ARQUIVO.sql`.
2. No arquivo `.env` (na raiz do projeto), troque a linha:
   `DUMP_ARQUIVO=COLOQUE_AQUI_O_NOME.sql` → `DUMP_ARQUIVO=NOME_DO_ARQUIVO.sql` (só o nome, sem a pasta `dump\`).

Se o dump criar um banco com outro nome, ajuste `BANCO_CONSULTA` no `.env` com o nome que aparece no fim do log de restauração (ver seção de variáveis).

### Como gerar o dump `.sql` a partir de outro container PostgreSQL (UTF-8)

Execute o comando **na pasta raiz do projeto** (`cd CAMINHO\DO\PROJETO\consulta-externa`), substituindo o que está em **CAIXA ALTA**:

- **Dump completo (estrutura + dados):**
```powershell
cmd /c "docker exec NOME_DO_CONTAINER_ORIGEM pg_dump -U USUARIO_ORIGEM -d NOME_DO_BANCO_ORIGEM --no-owner > dump\NOME_DO_ARQUIVO.sql"
```
- **Só estrutura (tabelas, PKs e FKs — bem rápido, ideal para testar o diagrama):**
```powershell
cmd /c "docker exec NOME_DO_CONTAINER_ORIGEM pg_dump -U USUARIO_ORIGEM -d NOME_DO_BANCO_ORIGEM --schema-only --no-owner > dump\NOME_DO_ARQUIVO.sql"
```

> **Importante:** no PowerShell 5.1 do Windows, **não use `>` direto sem `cmd /c`**, pois o PowerShell grava o arquivo em UTF-16 e o `psql` falha na restauração com erro de encoding.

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

## 6. Consulta Nuvem (PostgreSQL externo)

1. Clique em **Abrir banco nuvem** (ao lado de **Montar diagrama**). Abre um painel com **Banco local**,
   as **conexões salvas** (com Editar e Excluir) e **+ Adicionar nova conexão**.
2. Em **+ Adicionar nova conexão** (ou em **Consulta Nuvem**, ao lado da busca, quando ainda não há
   conexão salva) preencha **Nome da conexão** (opcional; em branco vira `banco@host`), Host, Porta,
   Banco, Usuário, Senha e SSL (para AWS RDS use `require`).
3. Clique em **Testar conexão**. Deu certo? Clique em **Salvar** (ele testa de novo antes de gravar).
   As conexões ficam no arquivo `nuvem.json` na raiz do projeto, que está no `.gitignore` e **nunca deve
   ser compartilhado** (tem as senhas). A senha não volta para a página: ao editar, deixe o campo em
   branco para manter a salva.
4. Clique numa conexão do painel e confirme: a tela inteira (esquemas, diagrama, busca, autocomplete,
   Consulta SQL e Detalhe) passa a usar aquele banco, e o selo no topo mostra `Nuvem: <nome>`.
   Para voltar, abra o painel e clique em **Banco local**.

- **Ao iniciar (`start-consulta`), a página reabre a última conexão usada.** Se ela não responder, abre
  no banco local e mostra um aviso no topo uma única vez.
- Quem já tinha um `nuvem.env` (formato antigo) não perde nada: ele vira a primeira conexão do
  `nuvem.json` e continua na pasta como cópia.
- O diagrama e o autocomplete leem o banco da nuvem em modo somente leitura.
- A aba Consulta SQL começa em somente consultas também na nuvem. **Ativar escrita** (só com
  `PERMITIR_ESCRITA=true`) avisa que é o banco real; a escrita desliga a cada troca de banco.
- A conexão em uso não pode ser editada nem excluída; volte antes ao banco local.
- "Tempo esgotado" no teste geralmente significa que o seu IP não está liberado no firewall/grupo de
  segurança do banco.

## 7. Busca, pastas e views

- A busca **Ir para tabela…** mostra todas as tabelas, sem corte: desenha 100 por vez e carrega mais ao
  rolar ou ao descer com as setas. Com 2 letras ou mais ela procura o nome em todos os esquemas;
  `esquema.` lista tudo daquele esquema. Cada item mostra o tipo: `tabela`, `view` ou `view mat.`.
- Na barra **ESQUEMAS**, o botão **▸** ao lado de cada esquema abre as pastas **Tabelas**, **Views** e
  **Views materializadas**. Cada pasta mostra 100 por vez (**Mostrar mais** para o restante).
- Clicar numa view mostra o tipo, as colunas e a **Definição SQL**, com **Ver dados** (primeiras 100
  linhas) e **Usar na consulta** (escreve `SELECT * FROM esquema.view LIMIT 100;` no editor, sem apagar
  o que já está lá).
- **View**: consulta salva no banco, não guarda dados; use como uma tabela no `FROM`.
  **View materializada**: guarda o resultado; só atualiza com `REFRESH MATERIALIZED VIEW`.

## 8. Resultados grandes e Excel completo

- Não há limite de linhas. A consulta traz **50 mil linhas por vez**; ao rolar perto do fim, vêm mais
  50 mil, e assim até o final. A tela guarda no máximo 100 mil linhas: as que ficaram muito para trás
  saem e voltam do banco se você rolar para cima. A barra mostra `Linhas A a B na tela de N` (o total
  `N` aparece quando a rolagem chega ao fim). A coluna `#` cresce para caber números grandes.
- **Exportar Excel** leva **todas** as linhas da consulta, não só as da tela: o servidor roda o SQL de
  novo (sempre em modo leitura), grava o arquivo em disco e o navegador baixa quando fica pronto. O
  botão mostra quantas linhas já foram gravadas; clicar nele de novo cancela. Acima de 1.048.575 linhas
  (limite de uma aba do Excel) o arquivo ganha as abas `Consulta 2`, `Consulta 3`... com a numeração
  `#` contínua.
- Resultado de comando (ex.: `UPDATE ... RETURNING`), de vários comandos juntos ou de **Ver dados**
  mostra até 50 mil linhas e exporta as linhas da tela.
- **Copiar CSV** copia as linhas carregadas na tela (até 100 mil).
- Uma consulta parada há mais de 5 minutos é encerrada no banco; ao rolar de novo, a barra pede para
  rodar outra vez. O mesmo acontece ao trocar de banco ou ligar/desligar a escrita.

## 9. Acompanhar e cancelar uma consulta

- Enquanto a consulta roda, a barra ao lado dos botões mostra em que ponto ela está, com os segundos:
  **Enviando a consulta…** (ainda não chegou ao servidor), **Conectando ao banco…**, **Executando no
  banco…** (o banco está processando; um `ORDER BY` em tabela enorme fica aqui) e **Recebendo o
  resultado…**. O botão **Cancelar** interrompe a consulta no próprio banco (local ou nuvem).
- Depois de 5 s em **Executando no banco…**, a barra diz o que o banco está fazendo: **esperando
  bloqueio de outra sessão (pid N)** (outra conexão segura a tabela; o pid ajuda a achá-la no
  `pg_stat_activity`), **lendo do disco**, **enviando o resultado** ou **processando**.
- Consulta de leitura que termina em `LIMIT` ou `FETCH FIRST` de até 50 mil linhas roda direto no
  banco, como no DBeaver, e um `ORDER BY ... LIMIT` em tabela enorme responde no mesmo tempo. Sem
  `LIMIT`, ou com `LIMIT` maior, o resultado continua vindo em blocos de 50 mil.
- Rodar outra consulta (botão ou Ctrl+Enter) enquanto uma ainda roda cancela a anterior no banco e
  roda a nova; sair ou recarregar a página também cancela. Assim nenhuma consulta fica presa no banco
  nem ocupa o navegador.
- Consulta que termina em `LIMIT` (ou `FETCH FIRST`): abaixo da barra aparece **Total sem LIMIT**, a
  quantidade de linhas que a consulta teria sem o `LIMIT`, contada em segundo plano (só leitura, até
  30 s). Se passar disso, aparece **Total sem LIMIT não calculado** com o botão **Contar de novo**.
- **Anotação** (botão ao lado de ESQUEMAS): painel de texto simples para deixar comandos à vista
  enquanto consulta ("colinha"). Ajuste a altura e a largura pelo canto inferior direito e arraste
  pela barra do painel. Minimizar guarda o texto e o botão reabre a mesma anotação; **Atualizar** não
  apaga. Só existe uma anotação (use Excluir para começar outra). O texto fica só na aba: recarregar a
  página (F5) apaga.
- No terminal do `start-consulta`, cada consulta aparece como `recebida /api/query` assim que chega
  e, ao terminar, com o tempo em ms. Uma consulta que ainda está rodando no banco já aparece como
  recebida.

## Variáveis (`.env`)

| Variável | Para quê |
|----------|----------|
| `DUMP_ARQUIVO` | Nome do `.sql` dentro de `dump\` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Banco criado no container (padrão `banco` / `postgres` / `consulta_local`) |
| `BANCO_CONSULTA` | Banco que a página consulta. Igual ao `POSTGRES_DB`; só troque se o dump criar outro banco |
| `CONTAINER` | Nome do container (padrão `consulta-banco`) |
| `BANCO_PORTA` / `WEB_PORTA` | 5436 (Postgres) / 5056 (página) |
| `TIMEOUT_CONSULTA_MS` | Tempo máximo de cada leitura (30 s; `0` = sem limite). Não há teto de linhas: `LIMITE_LINHAS` ficou obsoleto e, se estiver no `.env`, é ignorado |
| `PERMITIR_ESCRITA` | `false` = somente leitura (padrão). `true` habilita o botão **Ativar escrita** (a escrita começa desligada) |

Trocar `BANCO_CONSULTA` vale no botão **Atualizar**, sem reiniciar a página. Trocar portas ou
`POSTGRES_*` exige `docker compose down` e `docker compose up -d consulta-banco`.

## Acesso por outro cliente (DBeaver, pgAdmin), opcional

Host `localhost` · porta `5436` · banco `banco` · usuário `postgres` · senha `consulta_local`.

## Problemas comuns

Todos os comandos abaixo devem ser executados **na pasta raiz do projeto** (`cd CAMINHO\DO\PROJETO\consulta-externa`). Substitua o que estiver em **CAIXA ALTA** pelos dados do seu ambiente.

- **`ERROR: invalid byte sequence for encoding "UTF8": 0xff` (ou outros bytes inválidos)**: acontece quando o `.sql` foi gerado usando `>` direto no PowerShell 5.1 (que grava em UTF-16). Gere o dump de novo usando `cmd /c` (UTF-8 puro) e reimporte:
  ```powershell
  cmd /c "docker exec NOME_DO_CONTAINER_ORIGEM pg_dump -U USUARIO_ORIGEM -d NOME_DO_BANCO_ORIGEM --no-owner > dump\NOME_DO_ARQUIVO.sql"
  docker compose down -v
  docker compose up -d consulta-banco
  docker compose logs -f consulta-banco
  ```
- **Restauração interrompida / container `Exited (255)` / PC ou VS Code travou no meio**: confira o status e o fim do log:
  ```powershell
  docker ps -a --filter name=^consulta-banco$
  docker logs --tail 20 consulta-banco
  ```
  Se não tiver terminado com `RESTAURACAO CONCLUIDA`, o volume ficou pela metade. Limpe o volume e suba de novo (o Docker continua restaurando em segundo plano mesmo se você fechar o terminal):
  ```powershell
  docker compose down -v
  docker compose up -d consulta-banco
  ```
- **Página mostra `0 tabelas` logo após subir o banco**: o dump ainda está sendo restaurado. Acompanhe com `docker compose logs -f consulta-banco` (ou `docker logs --tail 20 consulta-banco`), espere aparecer `RESTAURACAO CONCLUIDA` e `database system is ready to accept connections`, e clique em **Atualizar** na página.
- **`ERROR: canceling autovacuum task` durante a restauração**: é normal durante cargas grandes enquanto o Postgres cria tabelas e índices. Se ao final aparecer `RESTAURACAO CONCLUIDA ... - 0 linha(s) ERROR no log`, a restauração foi 100% bem-sucedida.
- **Aviso `Found orphan containers (NOME_CONTAINER_ANTIGO)`**: aparece se você renomeou o serviço no `docker-compose.yml`. Não atrapalha o uso; para remover o container antigo:
  ```powershell
  docker rm NOME_CONTAINER_ANTIGO
  ```
- **Consultas cortadas em 30 segundos**: edite o `.env` na raiz do projeto para liberar:
  ```env
  TIMEOUT_CONSULTA_MS=0
  ```
  `TIMEOUT_CONSULTA_MS=0` desativa o limite de tempo. O `.env` é relido a cada consulta, sem precisar reiniciar a página. Não existe mais teto de linhas (veja a seção 8); `LIMITE_LINHAS` pode ficar no `.env`, é ignorado.
- **"Esta consulta expirou" ao rolar**: a consulta ficou mais de 5 minutos parada (ou o banco/escrita mudou) e foi encerrada no banco para não segurar transação aberta. Rode a consulta de novo.
- **Excel lento em resultados muito grandes**: confira se o `lxml` está instalado no `.venv` (`.\.venv\Scripts\python.exe -m pip install -r requirements.txt`); sem ele o arquivo sai, só que mais devagar.
- **"Container ... não está rodando"**: rode `docker compose up -d consulta-banco`.
- **"dependências ausentes no .venv"** ou erro de `psycopg2`: rode `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
- **Banco subiu vazio**: o log mostra `AVISO: dump nao encontrado`. Confira `DUMP_ARQUIVO` no `.env` e o arquivo em `dump\`; depois rode `docker compose down -v` e `docker compose up -d consulta-banco`.
- **Muitas linhas `ERROR` no log**: erros de `role ... does not exist` ou `OWNER TO` são esperados quando o dump veio de outro servidor; as tabelas e os dados entram mesmo assim.
- **Porta 5056 ocupada**: troque `WEB_PORTA` no `.env`.
- **Página sem cores ou diagrama vazio**: confira a internet (os componentes vêm de CDN) e atualize com Ctrl+F5.
- **Diagrama preto e sem linhas só no Firefox**: atualize com Ctrl+F5. Se continuar, abra `about:config`, defina `gfx.canvas.accelerated` como `false` (ou desligue a aceleração de hardware em Configurações > Desempenho) e reinicie o Firefox.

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
nuvem.json          conexões da Consulta Nuvem (criado pelo botão Salvar; não versionado)
AGENTS.md           regras para IA/assistentes antes de alterar o código
CONTEXTO.md         contexto de cada pasta (existe um em cada subpasta)
```
