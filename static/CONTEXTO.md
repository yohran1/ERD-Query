# Contexto: `static/`

Página única servida por `../server.py` (pasta `ESTATICOS`). Sem build: HTML, CSS e
JavaScript puros, bibliotecas via CDN.

**Estes três arquivos são mantidos idênticos aos de `C:\oregon\consulta-externa\static`** (o
`index.html` só pode diferir no título). Ao mudar aqui, copie para lá e confira os hashes.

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
`ultimoSql`, `gradeAtual`, `exportacaoAtual`, `listaEsquemas`, `MAX_CARACTERES_CELULA` (300),
`TAMANHO_BLOCO_PADRAO` (50 mil), `MAX_BLOCOS_JANELA` (2), `MARGEM_LINHAS_GRADE` (40), `LIMIAR_CARREGAR`
(1500), `LARGURA_CARTAO`.

| Área | Funções principais | Rotas usadas |
|---|---|---|
| Correção do Firefox | troca de `getContext` com `willReadFrequently` no topo; `pixelRatio: 1` | — |
| Esquemas | `carregarMetaEEsquemas`, `renderizarListaEsquemas`, `criarBlocoEsquema` (botão ▸ por esquema), `esquemasSelecionados` | `/api/meta`, `/api/schemas` (`table_count`, `view_count`, `matview_count`) |
| Pastas por esquema | `criarPastasEsquema` (Tabelas, Views, Views materializadas), `preencherPasta` (100 por vez + botão **Mostrar mais**), `abrirObjetoLateral`, `limparCatalogoLateral` | `/api/autocomplete` (`tipos`) |
| Diagrama | `montarDiagrama`, `montarGrafo`, `garantirGrafo`, `htmlCartao`, `alturaNo`, `rotuloCardinalidade` | `/api/schema` |
| Detalhe | `mostrarDetalhe`, `definirDetalheRecolhido`, `visualizarTabela` (Ver dados); views: `mostrarDetalheObjeto` (tipo, nota, colunas, Definição SQL), `usarNaConsulta` (escreve `SELECT * FROM esq.nome LIMIT 100;` no editor sem apagar o que já existe), `citarIdentificador` | `/api/preview`, `/api/objeto` |
| Busca (lupa) | `agendarSugestoesTabela` (espera 80 ms), `atualizarSugestoesTabela`/`montarSugestoes` (sem limite: esquemas; com 2+ letras, tabelas/views de todos os esquemas; `esquema.` lista tudo do esquema), `desenharMaisSugestoes` (lotes de 100 ao rolar ou com as setas), `tipoObjeto` (rótulo tabela / view / view mat.), `abrirTabelaPesquisada`, `obterDetalheTabela` | `/api/autocomplete`, `/api/schema` |
| Autocomplete | `carregarAutocomplete`, `sugestaoSql`, `tabelasNaConsulta`, `acharTabela`, `itemSugestao`; funções: `indexarFuncoes`, `funcoesComoItens`, `itemFuncao`, `FUNCOES_COMUNS` (descrição em português, aparecem primeiro) | `/api/autocomplete` (`data` e `funcoes`) |
| Consulta SQL | `executarConsulta` (manda `fechar` com a sessão anterior e um `id`; cancela a execução anterior), `consultaNoCursor`/`separarConsultas` (Ctrl+Enter roda só a consulta do cursor), `destacarTrecho`, `renderizarResultado`, `renderizarErro`, `celulaCabecalho`, `formatarCelula` | `/api/query` |
| Execução em andamento | `execucaoAtual`, `novoIdExecucao`, `mostrarSituacaoExecucao` (fase + segundos, botão Cancelar), `acompanharExecucao` (a cada 1 s), `finalizarExecucao`, `cancelarExecucaoAtual`, `cancelarConsultaPeloUsuario`; total sem LIMIT: `contagemAtual`, `iniciarContagem`, `cancelarContagem`, `textoTotalSemLimite` (Contar de novo) | `/api/query/situacao`, `/api/query/cancelar`, `/api/query/total` |
| Grade em blocos | `desenharVisiveis`, `montarLinhasHtml`, `linhaEspaco`, `agendarDesenho`, `verificarBordas`, `carregarBloco` (frente/trás), `atualizarSituacaoGrade`, `encerrarGrade`, `fecharSessaoServidor`, `invalidarSessaoGrade`, `sessaoAtual` | `/api/query/bloco`, `/api/query/fechar` |
| Colunas | `ativarRedimensionamento` (devolve `definirLargura`), `larguraNatural` (arrastar a alça `.redimensionador`; duplo clique ajusta), `larguraColunaNumero`/`ajustarColunaNumero` (coluna `#` pelo número de dígitos) | — |
| Exportar | `paraCsv` (Copiar CSV: linhas carregadas na tela); Excel: `exportarExcelCompleto` (resultado em blocos: gera no servidor e baixa pelo navegador), `exportarExcelDaTela` (resultado sem sessão), `cancelarExportacao`, `baixarArquivo`, `restaurarBotaoExcel`, `habilitarExcel` | `/api/export/iniciar`, `/api/export/situacao`, `/api/export/baixar`, `/api/export/cancelar`, `/api/export-xlsx` |
| Consulta Nuvem | `carregarStatusNuvem`, `aplicarStatusNuvem` (selo com o nome da conexão), `mostrarAvisoConexao` (aviso único quando a última conexão não reabriu); painel: `abrirPainelConexoes`/`renderizarPainelConexoes` (Banco local, conexões salvas com Editar/Excluir, + Adicionar nova conexão), `escolherConexao` (`confirm`, ativa por id e chama `trocarDeBanco`), `excluirConexao`; modal: `abrirModalNuvem(conexao)`, `testarNuvem`, `salvarNuvem` (testa e salva); `trocarDeBanco` (limpa diagrama, lupa, pastas, Detalhe, resultado, autocomplete e relê tudo; `versaoBanco` descarta respostas atrasadas) | `/api/nuvem/status`, `/api/nuvem/testar`, `/api/nuvem/salvar`, `/api/nuvem/excluir`, `/api/nuvem/ativar` |
| Escrita | `alternarEscrita` (`confirm` ao ligar), `aplicarEstadoEscrita` (`#btn-escrita` Ativar/Desativar), `atualizarFaixaEscrita` (`#banner-escrita`) | `/api/escrita`, `/api/meta` |
| Utilitários | `chamarApi`, `escaparHtml`, `definirSobreposicao`, `mostrarAba` | — |

Grade de resultado (`renderizarResultado` e `gradeAtual`):
1. Monta `<table class="grid">` com `<colgroup>` (uma `<col>` por coluna, incluindo `#`).
2. O servidor manda o 1º bloco (até 50 mil linhas) e, se houver mais, uma `sessao`. A tela guarda no
   máximo 2 blocos (100 mil linhas) e só desenha as linhas visíveis mais 40 de margem, entre dois
   `<tr class="espaco">` com a altura das linhas não desenhadas (altura de linha medida no 1º desenho).
3. Perto do fim da janela (`LIMIAR_CARREGAR`), busca o próximo bloco; com 3 blocos, o mais antigo sai
   e o `scrollTop` é corrigido. Perto do topo com `offset > 0`, busca de novo o bloco anterior. A barra
   mostra "Linhas A a B na tela de N" (o total aparece quando a rolagem chega ao fim).
4. `ativarRedimensionamento` congela as larguras medidas nos `<col>` e liga a classe `grade-fixa`
   (`table-layout: fixed`). Arrastar: mínimo 40 px. Duplo clique: largura do conteúdo das linhas
   desenhadas, máximo 800 px. A coluna `#` cresce sozinha com o número de dígitos.
5. Zebra pela classe `par` (número da linha), não por `nth-child` (a grade virtual quebraria).
6. Texto acima de 300 caracteres aparece cortado só na tela; CSV e Excel levam o valor completo.
7. A sessão é fechada ao rodar outra consulta, ao trocar de banco e ao sair da página
   (`navigator.sendBeacon` no `pagehide`); trocar o modo de escrita a invalida (aviso na barra).

Execução: uma consulta por vez. Rodar outra (botão ou Ctrl+Enter), Ver dados, trocar de banco ou sair
da página aborta o `fetch` (`AbortController`) e cancela no banco; resposta de execução substituída é
ignorada. Enquanto roda, a barra mostra "Enviando a consulta…" (ainda não chegou ao servidor),
"Conectando ao banco…", "Executando no banco…" ou "Recebendo o resultado…" com os segundos e o botão
Cancelar (só o texto é atualizado, para não perder o clique). Em "Executando no banco…", `textoEspera`
acrescenta o que o banco faz (`espera` da situação: esperando bloqueio de outra sessão (pid), lendo
do disco, enviando o resultado, processando) e o `title` mostra o evento. Se o resultado termina em LIMIT/FETCH
(`tem_limite`), a linha `.total-sem-limite` mostra "Total sem LIMIT: calculando…" e depois o número,
ou "não calculado" com o botão Contar de novo.

Diálogos: **não usar `alert`/`confirm`/`prompt` do navegador.** Use `avisar(mensagem, {titulo})` e
`confirmar(mensagem, {titulo, textoOk, perigo})` (`Promise`; `confirmar` resolve `true`/`false`), que
mostram `#modal-dialogo` (`.modal-fundo.modal-dialogo`, `z-index` 1200, acima de tudo). Um por vez, com
fila; Enter confirma, Esc cancela (ouvinte em captura no `window`, não fecha o modal da nuvem por baixo),
Tab fica nos botões, clique fora cancela, o foco volta ao elemento anterior. Texto por `textContent`
(`\n` vira quebra de linha). `perigo` deixa o botão vermelho (`.botao-perigo`).

Formulário da nuvem: `novalidate`; `validarFormNuvem` (antes de Testar e Salvar) marca o 1º campo vazio
de `CAMPOS_OBRIGATORIOS_NUVEM` ou a porta inválida com `.campo-invalido` e mostra a mensagem em
`#nuvem-status`, sem o balão nativo.

Anotação: `#btn-anotacao` (ao lado do título Esquemas) abre/minimiza `#painel-anotacao`, painel fixo
(`z-index` 800, abaixo dos menus e modais) com `#texto-anotacao`. Uma anotação só; Excluir
(`#btn-anotacao-excluir`, com `confirm`) apaga o texto. O texto fica só no textarea, sem storage: Atualizar
mantém, F5 apaga (o textarea é zerado ao carregar e tem `autocomplete="off"` por causa do Firefox).
Tamanho por `resize: both`; arraste pela `.anotacao-barra` com Pointer Events; 1ª abertura sobre o
`<aside>`; `limitarAnotacaoNaJanela` mantém a barra alcançável. `.btn-anotacao.com-texto` = minimizada com texto.

Excel do resultado em blocos ou de LIMIT pequeno que veio direto (`limite_direto`): `/api/export/iniciar` com o SQL; a tela consulta `/api/export/situacao`
a cada 1 s (texto do botão com as linhas gravadas; clicar de novo cancela) e, pronto, baixa por um
link `<a download>` para `/api/export/baixar` (o navegador grava direto em disco: Chrome, Edge e
Firefox).

Chaves JSON lidas do backend (contrato, **não traduzir**): `ok`, `error`, `meta`, `schemas`, `data`,
`columns`, `rows`, `row_count`, `truncated`, `limit`, `elapsed_ms`, `status`, `rowcount`, `name`,
`type`, `table`, `source`, `pk`, `fk`, `nullable`, `paginado`, `sessao`, `offset`, `tem_mais`, `total`,
`tamanho_bloco`, `tem_limite`, `token`, `estado`, `fase`, `linhas`, `erro`, `nome`, `id`, `segundos`,
`cancelado`, `motivo`, `limite_ms`, `limite_direto`, `espera`, `tipo`, `evento`, `bloqueadores`, entre outras.

## `style.css`
- Tema escuro com variáveis em `:root` (`--accent`, `--pk`, `--fk`, `--panel-border`...).
- `#canvas-wrap`: fundo pontilhado; `#cy` e o canvas ficam transparentes (as linhas aparecem por cima).
- `table.grid`: cabeçalho fixo (`position: sticky`), coluna `#` fixa à esquerda (`tabular-nums`, sem
  reticências), células com reticências; `tr.par` (zebra), `tr.espaco` (espaçadores da grade virtual);
  `#sql-result` com `overflow-anchor: none` (sem isso a rolagem pula no Chrome/Edge);
  `.grade-fixa` e `.redimensionador` para o ajuste de largura; `body.redimensionando-coluna` bloqueia
  seleção de texto durante o arraste; `#btn-xlsx.exportando` e `.carregando-bloco`; na barra de
  situação, `.executando` (ponto pulsando), `.acao-situacao` (Cancelar, Contar de novo) e
  `.total-sem-limite`.
- Consulta Nuvem: `.selo-conexao(.nuvem)`, `.nuvem-ativa` (borda nos botões com a nuvem em uso),
  `.painel-conexoes`, `.conexao-item(.em-uso)`, `.conexao-adicionar`, `.aviso-conexao`,
  `.modal-fundo`, `.modal-nuvem`, `.modal-linha`, `.nuvem-status(.ok|.erro)`, `#btn-escrita.escrita-ativa`.
- Lupa e pastas: `.table-search-mais`, `.schema-expandir`, `.schema-pastas`, `.pasta-cabecalho`,
  `.pasta-item`, `.pasta-mais`; detalhe de view: `.selo-tipo`, `.nota-objeto`, `.acoes-objeto`, `.definicao-sql`.

## Validação
`node --check static/app.js`; abrir a página, F12 sem erros, testar Diagrama, Consulta SQL, ajuste de
colunas, rolagem de um resultado com mais de 100 mil linhas até o fim e de volta ao topo (número da
linha batendo com os dados, coluna `#` sem cortar), uma consulta lenta (`SELECT pg_sleep(20)`) com
Cancelar e com Ctrl+Enter repetido (só a última roda), o total sem LIMIT, Ver dados, CSV, Excel completo (e cancelar), a lupa
(rolar e setas além de 100 itens), as pastas de um esquema e o painel de conexões. Testar também no
Firefox e no Edge.
