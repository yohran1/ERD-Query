# Contexto: `static/`

Página única servida por `../backend/server.py` (pasta `ESTATICOS`). Sem build: HTML, CSS e
JavaScript puros, bibliotecas via CDN.

**Estes três arquivos são mantidos idênticos aos do ERD local** (o `index.html` só pode diferir no
título). Ao mudar aqui, avise para replicar lá.

## `index.html`
- Carrega do CDN: Cytoscape, dagre, cytoscape-dagre, cytoscape-node-html-label (diagrama) e
  CodeMirror 5 com modo SQL e `show-hint` (editor).
- Carrega `/style.css?v=N` e `/app.js?v=N`: **suba o `N`** sempre que mudar CSS ou JS (cache).
- Estrutura: abas `Diagrama` / `Consulta SQL` (`.tab`, `data-tab`), painel de esquemas à esquerda,
  `#cy` (diagrama) dentro de `#canvas-wrap`, `#sql-editor`, `#sql-status`, `#sql-result`, painel
  `#detail` à direita. Os `id`/`class` são usados pelo `app.js` e pelo `style.css`: **não renomear**.
- Consulta Nuvem: `#selo-conexao`, `#btn-nuvem` (ao lado da lupa), `#btn-abrir-nuvem` (ao lado de
  Montar diagrama, sempre visível) com o painel `#painel-conexoes` (dentro de `.conexoes-wrap`),
  `#btn-escrita` (barra da Consulta SQL) e o modal `#modal-nuvem` / `#form-nuvem` (campos `id` oculto,
  `nome`, `host`, `porta`, `sslmode`, `banco`, `usuario`, `senha`), `#nuvem-status`.

## `app.js` (IIFE, sem módulos)
Constantes e estado: `elementos` (referências do DOM), `grafo` (Cytoscape), `ultimoResultado`,
`listaEsquemas`, `MAX_CARACTERES_CELULA` (300), `TAMANHO_LOTE_GRADE` (200), `LARGURA_CARTAO`.

| Área | Funções principais | Rotas usadas |
|---|---|---|
| Correção do Firefox | troca de `getContext` com `willReadFrequently` no topo; `pixelRatio: 1` | — |
| Esquemas | `carregarMetaEEsquemas`, `renderizarListaEsquemas`, `criarBlocoEsquema` (botão ▸ por esquema), `esquemasSelecionados` | `/api/meta`, `/api/schemas` (`table_count`, `view_count`, `matview_count`) |
| Pastas por esquema | `criarPastasEsquema` (Tabelas, Views, Views materializadas), `preencherPasta` (100 por vez + botão **Mostrar mais**), `abrirObjetoLateral`, `limparCatalogoLateral` | `/api/autocomplete` (`tipos`) |
| Diagrama | `montarDiagrama`, `montarGrafo`, `garantirGrafo`, `htmlCartao`, `alturaNo`, `rotuloCardinalidade` | `/api/schema` |
| Detalhe | `mostrarDetalhe`, `definirDetalheRecolhido`, `visualizarTabela` (Ver dados); views: `mostrarDetalheObjeto` (tipo, nota, colunas, Definição SQL), `usarNaConsulta` (escreve `SELECT * FROM esq.nome LIMIT 100;` no editor sem apagar o que já existe), `citarIdentificador` | `/api/preview`, `/api/objeto` |
| Busca (lupa) | `agendarSugestoesTabela` (espera 80 ms), `atualizarSugestoesTabela`/`montarSugestoes` (sem limite: esquemas; com 2+ letras, tabelas/views de todos os esquemas; `esquema.` lista tudo do esquema), `desenharMaisSugestoes` (lotes de 100 ao rolar ou com as setas), `tipoObjeto` (rótulo tabela / view / view mat.), `abrirTabelaPesquisada`, `obterDetalheTabela` | `/api/autocomplete`, `/api/schema` |
| Autocomplete | `carregarAutocomplete`, `sugestaoSql`, `tabelasNaConsulta`, `acharTabela`, `itemSugestao`; funções: `indexarFuncoes`, `funcoesComoItens`, `itemFuncao`, `FUNCOES_COMUNS` (descrição em português, aparecem primeiro) | `/api/autocomplete` (`data` e `funcoes`) |
| Consulta SQL | `executarConsulta`, `consultaNoCursor`/`separarConsultas` (Ctrl+Enter roda só a consulta do cursor), `destacarTrecho`, `renderizarResultado`, `renderizarErro`, `celulaCabecalho`, `formatarCelula` | `/api/query` |
| Colunas | `ativarRedimensionamento`, `larguraNatural` (arrastar a alça `.redimensionador`; duplo clique ajusta) | — |
| Exportar | `paraCsv` (Copiar CSV), botão Excel | `/api/export-xlsx` |
| Consulta Nuvem | `carregarStatusNuvem`, `aplicarStatusNuvem` (selo com o nome da conexão), `mostrarAvisoConexao` (aviso único quando a última conexão não reabriu); painel: `abrirPainelConexoes`/`renderizarPainelConexoes` (Banco local, conexões salvas com Editar/Excluir, + Adicionar nova conexão), `escolherConexao` (`confirm`, ativa por id e chama `trocarDeBanco`), `excluirConexao`; modal: `abrirModalNuvem(conexao)`, `testarNuvem`, `salvarNuvem` (testa e salva); `trocarDeBanco` (limpa diagrama, lupa, pastas, Detalhe, resultado, autocomplete e relê tudo; `versaoBanco` descarta respostas atrasadas) | `/api/nuvem/status`, `/api/nuvem/testar`, `/api/nuvem/salvar`, `/api/nuvem/excluir`, `/api/nuvem/ativar` |
| Escrita | `alternarEscrita` (`confirm` ao ligar), `aplicarEstadoEscrita` (`#btn-escrita` Ativar/Desativar; desabilitado com `PERMITIR_ESCRITA=false`), `atualizarFaixaEscrita` (`#banner-escrita`) | `/api/escrita`, `/api/meta` |
| Utilitários | `chamarApi`, `escaparHtml`, `definirSobreposicao`, `mostrarAba` | — |

Grade de resultado (`renderizarResultado`):
1. Monta `<table class="grid">` com `<colgroup>` (uma `<col>` por coluna, incluindo `#`).
2. Mostra lotes de 200 linhas (`adicionarLote`; mais ao rolar ou em **Carregar mais**).
3. Depois do 1º lote, `ativarRedimensionamento` congela as larguras medidas nos `<col>` e liga a
   classe `grade-fixa` (`table-layout: fixed`). Arrastar: mínimo 40 px. Duplo clique: largura do
   conteúdo das linhas já exibidas (até 1000 linhas), máximo 800 px.
4. Texto acima de 300 caracteres aparece cortado só na tela; CSV e Excel levam o valor completo.

Chaves JSON lidas do backend (contrato, **não traduzir**): `ok`, `error`, `meta`, `schemas`, `data`,
`columns`, `rows`, `row_count`, `truncated`, `limit`, `elapsed_ms`, `status`, `rowcount`, `name`,
`type`, `table`, `source`, `pk`, `fk`, `nullable`, entre outras.

## `style.css`
- Tema escuro com variáveis em `:root` (`--accent`, `--pk`, `--fk`, `--panel-border`...).
- `#canvas-wrap`: fundo pontilhado; `#cy` e o canvas ficam transparentes (as linhas aparecem por cima).
- `table.grid`: cabeçalho fixo (`position: sticky`), coluna `#` fixa à esquerda, células com
  reticências; `.grade-fixa` e `.redimensionador` para o ajuste de largura;
  `body.redimensionando-coluna` bloqueia seleção de texto durante o arraste.
- Consulta Nuvem: `.selo-conexao(.nuvem)`, `.nuvem-ativa` (borda nos botões com a nuvem em uso),
  `.painel-conexoes`, `.conexao-item(.em-uso)`, `.conexao-adicionar`, `.aviso-conexao`,
  `.modal-fundo`, `.modal-nuvem`, `.modal-linha`, `.nuvem-status(.ok|.erro)`, `#btn-escrita.escrita-ativa`.
- Lupa e pastas: `.table-search-mais`, `.schema-expandir`, `.schema-pastas`, `.pasta-cabecalho`,
  `.pasta-item`, `.pasta-mais`; detalhe de view: `.selo-tipo`, `.nota-objeto`, `.acoes-objeto`, `.definicao-sql`.

## Validação
`node --check static/app.js`; abrir a página, F12 sem erros, testar Diagrama, Consulta SQL, ajuste de
colunas, Carregar mais, Ver dados, CSV e Excel, a lupa (rolar e setas além de 100 itens), as pastas
de um esquema e o painel de conexões. Testar também no Firefox.
