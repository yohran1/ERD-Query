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
  Montar diagrama, `hidden` até haver conexão salva), `#btn-escrita` (barra da Consulta SQL) e o modal
  `#modal-nuvem` / `#form-nuvem` (campos `host`, `porta`, `sslmode`, `banco`, `usuario`, `senha`), `#nuvem-status`.

## `app.js` (IIFE, sem módulos)
Constantes e estado: `elementos` (referências do DOM), `grafo` (Cytoscape), `ultimoResultado`,
`listaEsquemas`, `MAX_CARACTERES_CELULA` (300), `TAMANHO_LOTE_GRADE` (200), `LARGURA_CARTAO`.

| Área | Funções principais | Rotas usadas |
|---|---|---|
| Correção do Firefox | troca de `getContext` com `willReadFrequently` no topo; `pixelRatio: 1` | — |
| Esquemas | `carregarMetaEEsquemas`, `renderizarListaEsquemas`, `esquemasSelecionados` | `/api/meta`, `/api/schemas` |
| Diagrama | `montarDiagrama`, `montarGrafo`, `garantirGrafo`, `htmlCartao`, `alturaNo`, `rotuloCardinalidade` | `/api/schema` |
| Detalhe | `mostrarDetalhe`, `definirDetalheRecolhido`, `visualizarTabela` (Ver dados) | `/api/preview` |
| Busca (lupa) | `atualizarSugestoesTabela`, `abrirTabelaPesquisada`, `obterDetalheTabela` (esquemas → `esquema.` → tabelas; mantém aba Consulta SQL) | `/api/autocomplete`, `/api/schema` |
| Autocomplete | `carregarAutocomplete`, `sugestaoSql`, `tabelasNaConsulta`, `acharTabela`, `itemSugestao`; funções: `indexarFuncoes`, `funcoesComoItens`, `itemFuncao`, `FUNCOES_COMUNS` (descrição em português, aparecem primeiro) | `/api/autocomplete` (`data` e `funcoes`) |
| Consulta SQL | `executarConsulta`, `consultaNoCursor`/`separarConsultas` (Ctrl+Enter roda só a consulta do cursor), `destacarTrecho`, `renderizarResultado`, `renderizarErro`, `celulaCabecalho`, `formatarCelula` | `/api/query` |
| Colunas | `ativarRedimensionamento`, `larguraNatural` (arrastar a alça `.redimensionador`; duplo clique ajusta) | — |
| Exportar | `paraCsv` (Copiar CSV), botão Excel | `/api/export-xlsx` |
| Consulta Nuvem | `carregarStatusNuvem`, `aplicarStatusNuvem` (selo `#selo-conexao`, `#btn-abrir-nuvem` só com conexão salva), `abrirModalNuvem`/`fecharModalNuvem`, `testarNuvem`, `salvarNuvem` (testa e salva), `alternarBancoNuvem` (`confirm` nos dois sentidos), `trocarDeBanco` (limpa diagrama, lupa, Detalhe, resultado, autocomplete e relê tudo; `versaoBanco` descarta respostas atrasadas) | `/api/nuvem/status`, `/api/nuvem/testar`, `/api/nuvem/salvar`, `/api/nuvem/ativar` |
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
  `.modal-fundo`, `.modal-nuvem`, `.modal-linha`, `.nuvem-status(.ok|.erro)`, `#btn-escrita.escrita-ativa`.

## Validação
`node --check static/app.js`; abrir a página, F12 sem erros, testar Diagrama, Consulta SQL, ajuste de
colunas, Carregar mais, Ver dados, CSV e Excel. Testar também no Firefox.
