/* global cytoscape, dagre */
(function () {
  "use strict";

  // Firefox no Windows: Canvas2D acelerado por GPU pode pintar o canvas do Cytoscape de preto.
  if (/firefox/i.test(navigator.userAgent)) {
    const getContextOriginal = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (tipo, opcoes) {
      if (tipo === "2d") opcoes = Object.assign({ willReadFrequently: true }, opcoes);
      return getContextOriginal.call(this, tipo, opcoes);
    };
  }

  if (typeof cytoscapeDagre !== "undefined") {
    cytoscape.use(cytoscapeDagre);
  }

  const elementos = {
    meta: document.getElementById("meta"),
    listaEsquemas: document.getElementById("schema-list"),
    busca: document.getElementById("search"),
    buscaTabela: document.getElementById("table-search"),
    listaBuscaTabela: document.getElementById("table-search-list"),
    detalhe: document.getElementById("detail-body"),
    vazio: document.getElementById("empty"),
    carregando: document.getElementById("loading"),
    erro: document.getElementById("error"),
    btnMontar: document.getElementById("btn-load"),
    btnAtualizar: document.getElementById("btn-refresh"),
    btnEnquadrar: document.getElementById("btn-fit"),
    btnTodos: document.getElementById("btn-all"),
    btnNenhum: document.getElementById("btn-none"),
    abas: document.querySelectorAll("header .tab"),
    paineis: document.querySelectorAll("#canvas-wrap .panel"),
    sqlTexto: document.getElementById("sql-text"),
    sqlResultado: document.getElementById("sql-result"),
    sqlSituacao: document.getElementById("sql-status"),
    btnExecutar: document.getElementById("btn-run"),
    btnExcel: document.getElementById("btn-xlsx"),
    btnCsv: document.getElementById("btn-csv"),
    aplicacao: document.getElementById("app"),
    btnFecharDetalhe: document.getElementById("btn-close-detail"),
    btnAbrirDetalhe: document.getElementById("btn-open-detail"),
    seloConexao: document.getElementById("selo-conexao"),
    btnNuvem: document.getElementById("btn-nuvem"),
    btnAbrirNuvem: document.getElementById("btn-abrir-nuvem"),
    painelConexoes: document.getElementById("painel-conexoes"),
    tituloModalNuvem: document.getElementById("modal-nuvem-titulo"),
    btnEscrita: document.getElementById("btn-escrita"),
    faixaEscrita: document.getElementById("banner-escrita"),
    modalNuvem: document.getElementById("modal-nuvem"),
    formNuvem: document.getElementById("form-nuvem"),
    situacaoNuvem: document.getElementById("nuvem-status"),
    btnNuvemTestar: document.getElementById("btn-nuvem-testar"),
    btnNuvemSalvar: document.getElementById("btn-nuvem-salvar"),
    btnNuvemCancelar: document.getElementById("btn-nuvem-cancelar"),
  };

  let ultimoResultado = null;

  let listaEsquemas = [];
  let ultimosDados = null;
  let grafo = null;

  // Diálogos do projeto no lugar de alert/confirm do navegador (iguais em Chrome, Firefox e Edge).
  // Um por vez; pedidos que chegam com outro aberto esperam na fila.
  const dialogo = {
    fundo: document.getElementById("modal-dialogo"),
    titulo: document.getElementById("dialogo-titulo"),
    mensagem: document.getElementById("dialogo-mensagem"),
    btnOk: document.getElementById("btn-dialogo-ok"),
    btnCancelar: document.getElementById("btn-dialogo-cancelar"),
    fila: [],
    atual: null,
    focoAnterior: null,
  };

  function abrirDialogo(pedido) {
    return new Promise((resolver) => {
      dialogo.fila.push({ ...pedido, resolver });
      if (!dialogo.atual) mostrarProximoDialogo();
    });
  }

  function mostrarProximoDialogo() {
    const pedido = dialogo.fila.shift();
    dialogo.atual = pedido || null;
    if (!pedido) {
      dialogo.fundo.hidden = true;
      const foco = dialogo.focoAnterior;
      dialogo.focoAnterior = null;
      if (foco && foco.isConnected && typeof foco.focus === "function") foco.focus({ preventScroll: true });
      return;
    }
    if (dialogo.fundo.hidden) dialogo.focoAnterior = document.activeElement;
    dialogo.titulo.textContent = pedido.titulo;
    dialogo.mensagem.textContent = pedido.mensagem;
    dialogo.btnOk.textContent = pedido.textoOk;
    dialogo.btnOk.classList.toggle("botao-perigo", Boolean(pedido.perigo));
    dialogo.btnCancelar.hidden = !pedido.confirmacao;
    dialogo.fundo.hidden = false;
    dialogo.btnOk.focus({ preventScroll: true });
  }

  function responderDialogo(confirmado) {
    const pedido = dialogo.atual;
    if (!pedido) return;
    pedido.resolver(pedido.confirmacao ? confirmado : undefined);
    mostrarProximoDialogo();
  }

  function confirmar(mensagem, opcoes = {}) {
    return abrirDialogo({
      mensagem: String(mensagem),
      titulo: opcoes.titulo || "Confirmar",
      textoOk: opcoes.textoOk || "OK",
      perigo: opcoes.perigo,
      confirmacao: true,
    });
  }

  function avisar(mensagem, opcoes = {}) {
    return abrirDialogo({
      mensagem: String(mensagem),
      titulo: opcoes.titulo || "Aviso",
      textoOk: "OK",
      confirmacao: false,
    });
  }

  dialogo.btnOk.addEventListener("click", () => responderDialogo(true));
  dialogo.btnCancelar.addEventListener("click", () => responderDialogo(false));
  dialogo.fundo.addEventListener("click", (e) => {
    if (e.target === dialogo.fundo) responderDialogo(false);
  });
  // Em captura: Esc/Enter do diálogo não chegam ao modal da nuvem, ao editor nem aos atalhos da página.
  window.addEventListener("keydown", (e) => {
    if (!dialogo.atual) return;
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      responderDialogo(false);
    } else if (e.key === "Enter") {
      e.preventDefault();
      e.stopPropagation();
      if (document.activeElement === dialogo.btnCancelar) responderDialogo(false);
      else responderDialogo(true);
    } else if (e.key === "Tab") {
      e.preventDefault();
      e.stopPropagation();
      const botoes = [dialogo.btnOk, dialogo.btnCancelar].filter((b) => !b.hidden);
      const indice = botoes.indexOf(document.activeElement);
      const proximo = e.shiftKey ? indice - 1 + botoes.length : indice + 1;
      botoes[proximo % botoes.length].focus();
    }
  }, true);

  function definirSobreposicao(qual, mensagem) {
    elementos.vazio.classList.toggle("visible", qual === "empty");
    elementos.carregando.classList.toggle("visible", qual === "loading");
    elementos.erro.classList.toggle("visible", qual === "error");
    if (qual === "error") elementos.erro.textContent = mensagem || "Erro";
    else elementos.erro.textContent = "";
  }

  async function chamarApi(caminho) {
    const resposta = await fetch(caminho);
    const corpoJson = await resposta.json();
    if (!resposta.ok || corpoJson.ok === false) {
      throw new Error(corpoJson.error || `HTTP ${resposta.status}`);
    }
    return corpoJson;
  }

  function esquemasSelecionados() {
    return Array.from(elementos.listaEsquemas.querySelectorAll('input[type="checkbox"]:checked'))
      .map((c) => c.value);
  }

  // Pastas por esquema (Tabelas, Views, Views materializadas), desenhadas de 100 em 100.
  const esquemasAbertos = new Set();
  const pastasAbertas = new Set();
  const itensDesenhadosPasta = new Map();
  const PASTAS = [
    { tipo: "t", titulo: "Tabelas", contagem: "table_count" },
    { tipo: "v", titulo: "Views", contagem: "view_count" },
    { tipo: "m", titulo: "Views materializadas", contagem: "matview_count" },
  ];

  function limparCatalogoLateral() {
    esquemasAbertos.clear();
    pastasAbertas.clear();
    itensDesenhadosPasta.clear();
  }

  function renderizarListaEsquemas(textoFiltro) {
    const q = (textoFiltro || "").trim().toLowerCase();
    const selecao = new Set(esquemasSelecionados());
    elementos.listaEsquemas.innerHTML = "";
    listaEsquemas
      .filter((s) => !q || s.name.toLowerCase().includes(q))
      .forEach((s) => elementos.listaEsquemas.appendChild(criarBlocoEsquema(s, selecao.has(s.name))));
  }

  function criarBlocoEsquema(s, marcado) {
    const bloco = document.createElement("div");
    bloco.className = "schema-bloco";
    const rotuloItem = document.createElement("label");
    rotuloItem.className = "schema-item";
    const aberto = esquemasAbertos.has(s.name);
    const expandir = document.createElement("button");
    expandir.type = "button";
    expandir.className = "schema-expandir";
    expandir.textContent = aberto ? "▾" : "▸";
    expandir.title = aberto ? "Fechar as pastas deste esquema" : "Ver tabelas, views e views materializadas";
    expandir.setAttribute("aria-expanded", String(aberto));
    const caixa = document.createElement("input");
    caixa.type = "checkbox";
    caixa.value = s.name;
    caixa.checked = marcado;
    expandir.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (esquemasAbertos.has(s.name)) esquemasAbertos.delete(s.name);
      else esquemasAbertos.add(s.name);
      bloco.replaceWith(criarBlocoEsquema(s, caixa.checked));
    });
    const spanNome = document.createElement("span");
    spanNome.textContent = s.name;
    const contagem = document.createElement("span");
    contagem.className = "count";
    contagem.textContent = `${s.table_count} tab.`;
    if ((s.view_count || 0) + (s.matview_count || 0)) {
      contagem.title = `${s.view_count || 0} views · ${s.matview_count || 0} views materializadas`;
    }
    rotuloItem.append(expandir, caixa, spanNome, contagem);
    bloco.appendChild(rotuloItem);
    if (aberto) bloco.appendChild(criarPastasEsquema(s));
    return bloco;
  }

  function criarPastasEsquema(s) {
    const pastas = document.createElement("div");
    pastas.className = "schema-pastas";
    for (const pasta of PASTAS) {
      const chave = `${s.name}|${pasta.tipo}`;
      const total = s[pasta.contagem] || 0;
      const aberta = pastasAbertas.has(chave);
      const cabecalho = document.createElement("button");
      cabecalho.type = "button";
      cabecalho.className = "pasta-cabecalho";
      cabecalho.disabled = !total;
      cabecalho.textContent = `${aberta ? "▾" : "▸"} ${pasta.titulo} (${total})`;
      const itens = document.createElement("div");
      itens.className = "pasta-itens";
      itens.hidden = !aberta;
      cabecalho.addEventListener("click", () => {
        if (pastasAbertas.has(chave)) {
          pastasAbertas.delete(chave);
          itensDesenhadosPasta.delete(chave);
          itens.hidden = true;
          itens.innerHTML = "";
          cabecalho.textContent = `▸ ${pasta.titulo} (${total})`;
        } else {
          pastasAbertas.add(chave);
          itens.hidden = false;
          cabecalho.textContent = `▾ ${pasta.titulo} (${total})`;
          preencherPasta(itens, s.name, pasta.tipo, chave);
        }
      });
      pastas.append(cabecalho, itens);
      if (aberta) preencherPasta(itens, s.name, pasta.tipo, chave);
    }
    return pastas;
  }

  async function preencherPasta(container, esquema, tipo, chave) {
    container.innerHTML = '<div class="pasta-vazia">Carregando…</div>';
    const versao = versaoBanco;
    const cat = await carregarAutocomplete(false);
    if (versao !== versaoBanco || !container.isConnected || !pastasAbertas.has(chave)) return;
    const nomes = Object.keys((cat && cat[esquema]) || {})
      .filter((n) => tipoObjeto(esquema, n) === tipo)
      .sort((a, b) => a.localeCompare(b));
    container.innerHTML = "";
    if (!nomes.length) {
      container.innerHTML = '<div class="pasta-vazia">Nada nesta pasta.</div>';
      return;
    }
    const desenhar = (quantidade) => {
      const inicio = container.querySelectorAll(".pasta-item").length;
      const fim = Math.min(nomes.length, quantidade);
      const mais = container.querySelector(".pasta-mais");
      if (mais) mais.remove();
      const fragmento = document.createDocumentFragment();
      for (let i = inicio; i < fim; i += 1) {
        const item = document.createElement("button");
        item.type = "button";
        item.className = "pasta-item";
        item.textContent = nomes[i];
        item.title = `${esquema}.${nomes[i]}`;
        item.addEventListener("click", () => abrirObjetoLateral(esquema, nomes[i], tipo));
        fragmento.appendChild(item);
      }
      container.appendChild(fragmento);
      itensDesenhadosPasta.set(chave, fim);
      if (fim < nomes.length) {
        const botao = document.createElement("button");
        botao.type = "button";
        botao.className = "pasta-mais";
        botao.textContent = `Mostrar mais ${Math.min(TAMANHO_LOTE, nomes.length - fim)} (restam ${nomes.length - fim})`;
        botao.addEventListener("click", () => desenhar(fim + TAMANHO_LOTE));
        container.appendChild(botao);
      }
    };
    desenhar(Math.max(TAMANHO_LOTE, itensDesenhadosPasta.get(chave) || 0));
  }

  async function abrirObjetoLateral(esquema, nome, tipo) {
    if (tipo !== "t") {
      mostrarDetalheObjeto(esquema, nome);
      return;
    }
    try {
      const detalhe = await obterDetalheTabela(`${esquema}.${nome}`);
      if (detalhe) mostrarDetalhe(detalhe.tabela, detalhe.relacoes);
      else avisar("Tabela não encontrada no banco conectado.");
    } catch (erro) {
      avisar(`Erro ao buscar detalhes da tabela: ${erro.message || erro}`);
    }
  }

  const LARGURA_CARTAO = 300;

  function alturaNo(tabela) {
    const colunasTab = tabela.columns || [];
    // Cabecalho + cada coluna (altura generosa para nomes/tipos longos que quebram linha)
    let h = 40;
    colunasTab.forEach((c) => {
      const tamNome = (c.name || "").length;
      const tamTipo = (c.type || "").length;
      const quebras = Math.ceil(Math.max(tamNome, tamTipo) / 28);
      h += 16 + Math.max(0, quebras - 1) * 12;
      if (c.fk) h += 14;
    });
    return Math.max(56, h);
  }

  function htmlCartao(dados) {
    const tabela = dados.table;
    if (!tabela) return "";
    const colunasTab = tabela.columns || [];
    const linhasHtml = colunasTab
      .map((c) => {
        let tag = "";
        let classeLinha = "erd-row";
        if (c.pk && c.fk) {
          tag = '<span class="tag pk">PK</span><span class="tag fk">FK</span>';
          classeLinha += " pk fk";
        } else if (c.pk) {
          tag = '<span class="tag pk">PK</span>';
          classeLinha += " pk";
        } else if (c.fk) {
          tag = '<span class="tag fk">FK</span>';
          classeLinha += " fk";
        }
        const referencia = c.fk
          ? `<div class="fk-ref">→ ${escaparHtml(c.fk.ref_table)}.${escaparHtml(c.fk.ref_column || "?")}</div>`
          : "";
        return `<div class="${classeLinha}">
          <span class="tag">${tag}</span>
          <span class="col-name">${escaparHtml(c.name)}</span>
          <span class="col-type">${escaparHtml(c.type)}</span>
        </div>${referencia}`;
      })
      .join("");
    const selecao = dados._selected ? " selected" : "";
    return `<div class="erd-card${selecao}">
      <div class="erd-head">${escaparHtml(tabela.id)}</div>
      <div class="erd-cols">${linhasHtml}</div>
    </div>`;
  }

  function rotuloCardinalidade(cardOrigem, cardDestino) {
    const mapaOrigem = {
      zero_or_many: "0..*",
      one_or_many: "1..*",
    };
    const mapaDestino = {
      one_and_only_one: "1",
      one: "1",
    };
    return `${mapaOrigem[cardOrigem] || cardOrigem}  →  ${mapaDestino[cardDestino] || cardDestino}`;
  }

  function garantirGrafo() {
    if (grafo) return grafo;
    grafo = cytoscape({
      container: document.getElementById("cy"),
      style: [
        {
          selector: "node",
          style: {
            shape: "round-rectangle",
            // Caixa nativa transparente: o HTML do cartão desenha a borda/fundo
            "background-opacity": 0,
            "border-width": 0,
            label: "",
            width: LARGURA_CARTAO,
            height: "data(height)",
            padding: 0,
          },
        },
        {
          selector: "edge",
          style: {
            width: 2.5,
            "curve-style": "bezier",
            "line-color": "#8fa8c8",
            "target-arrow-shape": "triangle",
            "target-arrow-color": "#8fa8c8",
            "source-arrow-shape": "tee",
            "source-arrow-color": "#6bcB77",
            label: "data(label)",
            "font-size": 9,
            color: "#b8c7dc",
            "text-background-color": "#111824",
            "text-background-opacity": 0.85,
            "text-background-padding": 2,
            "text-rotation": "autorotate",
          },
        },
        {
          selector: "edge:loop",
          style: {
            "curve-style": "bezier",
            "loop-direction": "-45deg",
            "loop-sweep": "-30deg",
            "control-point-step-size": (elemento) =>
              Math.max(LARGURA_CARTAO, Number(elemento.source().data("height")) || 0) * 0.75,
            "text-rotation": "none",
          },
        },
        {
          selector: "edge:selected",
          style: {
            "line-color": "#f0c14b",
            "target-arrow-color": "#f0c14b",
            width: 3.5,
          },
        },
      ],
      minZoom: 0.05,
      maxZoom: 2.5,
      pixelRatio: 1,
    });

    if (typeof grafo.nodeHtmlLabel === "function") {
      grafo.nodeHtmlLabel([
        {
          query: "node",
          halign: "center",
          valign: "center",
          halignBox: "center",
          valignBox: "center",
          tpl: htmlCartao,
        },
      ]);
    }

    grafo.on("tap", "node", (evento) => {
      const noClicado = evento.target;
      grafo.batch(() => {
        grafo.nodes().forEach((n) => {
          n.data("_selected", n.id() === noClicado.id());
        });
      });
      mostrarDetalhe(noClicado.data("table"));
    });

    grafo.on("tap", (evento) => {
      if (evento.target === grafo) {
        grafo.batch(() => {
          grafo.nodes().forEach((n) => n.data("_selected", false));
        });
        elementos.detalhe.innerHTML =
          '<p style="color:var(--muted); font-size:13px;">Clique em uma tabela no diagrama para ver colunas, PK e FK.</p>';
      }
    });

    return grafo;
  }

  function mostrarDetalhe(tabela, relacoesPersonalizadas) {
    if (!tabela) return;
    versaoDetalheObjeto += 1;
    definirDetalheRecolhido(false);
    const itensColunas = (tabela.columns || [])
      .map((c) => {
        const tags = [];
        if (c.pk) tags.push('<span class="tag pk">PK</span>');
        if (c.fk) tags.push('<span class="tag fk">FK</span>');
        const referencia = c.fk
          ? `<div class="ref">→ ${escaparHtml(c.fk.ref_table)}.${escaparHtml(c.fk.ref_column || "?")} <span style="color:var(--muted)">(${escaparHtml(c.fk.constraint)})</span></div>`
          : "";
        return `<div class="col-item">
          <div class="col-top">
            ${tags.join("")}
            <span class="col-name">${escaparHtml(c.name)}</span>
            <span class="col-type">${escaparHtml(c.type)}</span>
            <span class="col-null">${c.nullable ? "NULL" : "NOT NULL"}</span>
          </div>
          ${referencia}
        </div>`;
      })
      .join("");

    const relacoes = (relacoesPersonalizadas || ultimosDados?.relationships || [])
      .filter((r) => r.from_table === tabela.id || r.to_table === tabela.id)
      .map((r) => {
        const direcao = r.from_table === tabela.id ? "sai" : "entra";
        return `<li><strong>${direcao}</strong>: ${escaparHtml(r.from_table)}.${escaparHtml(r.from_columns.join(","))}
          → ${escaparHtml(r.to_table)}.${escaparHtml(r.to_columns.join(","))}
          <span style="color:var(--muted)">(${rotuloCardinalidade(r.from_cardinality, r.to_cardinality)})</span></li>`;
      })
      .join("");

    elementos.detalhe.innerHTML = `
      <div class="title">${escaparHtml(tabela.id)}</div>
      <button type="button" id="btn-preview" style="margin-bottom:10px;">Ver dados (primeiras 100 linhas)</button>
      <div style="color:var(--muted); margin-bottom:10px;">${(tabela.columns || []).length} colunas · ${(tabela.pk || []).length ? "PK: " + escaparHtml(tabela.pk.join(", ")) : "sem PK"}</div>
      <div class="col-list">${itensColunas}</div>
      <h2 style="margin-top:16px;">Conexões</h2>
      ${relacoes ? `<ul style="padding-left:18px; margin:0; line-height:1.6;">${relacoes}</ul>` : "<p style='color:var(--muted)'>Sem FKs neste recorte.</p>"}
    `;
    document.getElementById("btn-preview").addEventListener("click", () => visualizarTabela(tabela.id));
  }

  const NOTAS_TIPO_OBJETO = {
    view: {
      rotulo: "view",
      nota: "View é uma consulta salva no banco: não guarda dados, roda a definição abaixo a cada uso. " +
        "Use como uma tabela no FROM (dá para filtrar com WHERE e juntar com JOIN).",
    },
    view_materializada: {
      rotulo: "view materializada",
      nota: "View materializada guarda o resultado da definição abaixo. É rápida de consultar, mas os dados " +
        "só mudam quando alguém roda REFRESH MATERIALIZED VIEW; podem estar desatualizados.",
    },
  };

  function citarIdentificador(nome) {
    const simples = /^[a-z_][a-z0-9_$]*$/.test(nome) && !PALAVRAS_SQL.includes(nome.toUpperCase()) && nome !== "user";
    return simples ? nome : `"${nome.replace(/"/g, '""')}"`;
  }

  function usarNaConsulta(esquema, nome) {
    const sql = `SELECT * FROM ${citarIdentificador(esquema)}.${citarIdentificador(nome)} LIMIT 100;`;
    mostrarAba("sql");
    const atual = editor.getValue();
    if (!atual.trim()) {
      editor.setValue(sql);
    } else {
      const ultimaLinha = editor.lastLine();
      const fimTexto = CodeMirror.Pos(ultimaLinha, editor.getLine(ultimaLinha).length);
      editor.replaceRange(`\n\n${sql}`, fimTexto);
    }
    const linha = editor.lastLine();
    editor.setSelection(CodeMirror.Pos(linha, 0), CodeMirror.Pos(linha, sql.length));
    editor.focus();
  }

  let versaoDetalheObjeto = 0;

  async function mostrarDetalheObjeto(esquema, nome) {
    definirDetalheRecolhido(false);
    const versao = ++versaoDetalheObjeto;
    elementos.detalhe.innerHTML = '<p style="color:var(--muted); font-size:13px;">Carregando…</p>';
    let objeto;
    try {
      const resposta = await chamarApi(`/api/objeto?schema=${encodeURIComponent(esquema)}&nome=${encodeURIComponent(nome)}`);
      objeto = resposta.data;
    } catch (erro) {
      if (versao !== versaoDetalheObjeto) return;
      elementos.detalhe.innerHTML = `<p class="erro-detalhe">${escaparHtml(String(erro.message || erro))}</p>`;
      return;
    }
    if (versao !== versaoDetalheObjeto) return;
    const info = NOTAS_TIPO_OBJETO[objeto.tipo];
    if (!info) {
      abrirObjetoLateral(esquema, nome, "t");
      return;
    }
    const itensColunas = (objeto.columns || [])
      .map((c) => `<div class="col-item"><div class="col-top">
          <span class="col-name">${escaparHtml(c.name)}</span>
          <span class="col-type">${escaparHtml(c.type)}</span>
        </div></div>`)
      .join("");
    elementos.detalhe.innerHTML = `
      <div class="title">${escaparHtml(objeto.id)} <span class="selo-tipo">${escaparHtml(info.rotulo)}</span></div>
      <p class="nota-objeto">${escaparHtml(info.nota)}</p>
      <div class="acoes-objeto">
        <button type="button" id="btn-preview">Ver dados (primeiras 100 linhas)</button>
        <button type="button" id="btn-usar-consulta" class="secondary" title="Escreve o SELECT no editor da aba Consulta SQL">Usar na consulta</button>
      </div>
      <div style="color:var(--muted); margin-bottom:10px;">${(objeto.columns || []).length} colunas</div>
      <div class="col-list">${itensColunas}</div>
      <h2 style="margin-top:16px;">Definição SQL</h2>
      <pre class="definicao-sql">${escaparHtml(objeto.definicao || "(definição indisponível)")}</pre>
    `;
    document.getElementById("btn-preview").addEventListener("click", () => visualizarTabela(objeto.id));
    document.getElementById("btn-usar-consulta").addEventListener("click", () => usarNaConsulta(objeto.schema, objeto.name));
  }

  // ---------- Abas e consulta de dados ----------

  function mostrarAba(nomeAba) {
    elementos.abas.forEach((t) => t.classList.toggle("active", t.dataset.tab === nomeAba));
    elementos.paineis.forEach((p) => p.classList.toggle("active", p.id === `panel-${nomeAba}`));
    if (nomeAba === "diagrama" && grafo) grafo.resize();
    if (nomeAba === "sql") {
      editor.refresh();
      editor.focus();
      carregarAutocomplete(false);
      if (gradeAtual) agendarDesenho(gradeAtual);
    }
  }

  // ---------- Editor SQL com autocomplete (esquema., tabela/apelido.) ----------

  // {esquema: {tabela: [[coluna, tipo], ...]}}
  let catalogo = null;
  let carregandoCatalogo = null;
  // {esquema: {nome: "v" | "m"}}: views e views materializadas; o que não está aqui é tabela.
  let tiposObjetos = {};
  // nome em minúsculas -> [[esquema, nome, argumentos, retorno, tipo], ...] (vem do pg_proc do banco conectado)
  let funcoesSql = new Map();
  let nomesFuncoes = [];

  function indexarFuncoes(lista) {
    const mapa = new Map();
    for (const f of lista || []) {
      const chave = String(f[1]).toLowerCase();
      if (!mapa.has(chave)) mapa.set(chave, []);
      mapa.get(chave).push(f);
    }
    funcoesSql = mapa;
    nomesFuncoes = Array.from(mapa.keys()).sort();
  }

  // Muda a cada troca local/nuvem: respostas atrasadas do banco anterior são descartadas.
  let versaoBanco = 0;

  async function carregarAutocomplete(atualizar) {
    if (catalogo && !atualizar) return catalogo;
    if (carregandoCatalogo && !atualizar) return carregandoCatalogo;
    const versao = versaoBanco;
    const promessa = chamarApi(`/api/autocomplete${atualizar ? "?refresh=1" : ""}`)
      .then((resposta) => {
        if (versao !== versaoBanco) return catalogo;
        catalogo = resposta.data || {};
        tiposObjetos = resposta.tipos || {};
        indexarFuncoes(resposta.funcoes);
        return catalogo;
      })
      .catch(() => {
        if (versao !== versaoBanco) return catalogo;
        catalogo = catalogo || {};
        return catalogo;
      })
      .finally(() => {
        if (carregandoCatalogo === promessa) carregandoCatalogo = null;
      });
    carregandoCatalogo = promessa;
    return promessa;
  }

  const PALAVRAS_SQL = (
    "SELECT FROM WHERE AND OR NOT IN IS NULL LIKE ILIKE BETWEEN EXISTS JOIN LEFT RIGHT INNER FULL OUTER CROSS ON USING " +
    "GROUP BY ORDER ASC DESC HAVING LIMIT OFFSET DISTINCT AS CASE WHEN THEN ELSE END UNION ALL INTERSECT EXCEPT WITH " +
    "INSERT INTO VALUES UPDATE SET DELETE RETURNING CREATE TABLE ALTER DROP INDEX VIEW TRUNCATE BEGIN COMMIT ROLLBACK " +
    "EXPLAIN ANALYZE CURRENT_DATE CURRENT_TIMESTAMP TRUE FALSE OVER PARTITION FILTER WITHIN NULLS FIRST LAST " +
    "LATERAL SIMILAR TEMP TEMPORARY RECURSIVE INTERVAL ILIKE ANY SOME"
  ).split(" ");

  // Funções mais usadas, com argumentos na ordem e descrição em português. Aparecem antes das demais.
  // "[...]" = argumento opcional; "..." = quantos quiser.
  const FUNCOES_COMUNS = [
    ["coalesce", "valor1, valor2, ...", "mesmo tipo", "primeiro valor não nulo da lista"],
    ["nullif", "valor1, valor2", "tipo de valor1", "NULL se valor1 = valor2; senão devolve valor1"],
    ["greatest", "valor1, valor2, ...", "mesmo tipo", "maior valor da lista (ignora NULL)"],
    ["least", "valor1, valor2, ...", "mesmo tipo", "menor valor da lista (ignora NULL)"],
    ["cast", "valor AS tipo", "tipo", "converte o valor para o tipo (igual a valor::tipo)"],
    ["regexp_replace", "texto, padrao, substituto [, flags]", "text", "troca por expressão regular; flags 'g' = todas, 'i' = ignora maiúsculas"],
    ["regexp_matches", "texto, padrao [, flags]", "setof text[]", "trechos que casam com a expressão regular"],
    ["regexp_split_to_array", "texto, padrao [, flags]", "text[]", "divide o texto por expressão regular"],
    ["replace", "texto, de, para", "text", "troca todas as ocorrências (sem regex)"],
    ["trim", "[both|leading|trailing] [caracteres FROM] texto", "text", "remove espaços (ou caracteres) das pontas"],
    ["ltrim", "texto [, caracteres]", "text", "remove do começo"],
    ["rtrim", "texto [, caracteres]", "text", "remove do fim"],
    ["upper", "texto", "text", "tudo em MAIÚSCULAS"],
    ["lower", "texto", "text", "tudo em minúsculas"],
    ["initcap", "texto", "text", "Primeira Letra De Cada Palavra"],
    ["unaccent", "texto", "text", "remove acentos (extensão unaccent)"],
    ["length", "texto", "integer", "quantidade de caracteres"],
    ["substring", "texto FROM inicio [FOR quantidade]", "text", "pedaço do texto (também: substring(texto, inicio, qtd))"],
    ["left", "texto, n", "text", "n primeiros caracteres"],
    ["right", "texto, n", "text", "n últimos caracteres"],
    ["split_part", "texto, delimitador, posicao", "text", "parte n do texto dividido pelo delimitador"],
    ["position", "trecho IN texto", "integer", "posição do trecho no texto (0 = não achou)"],
    ["concat", "valor1, valor2, ...", "text", "junta valores (ignora NULL)"],
    ["concat_ws", "separador, valor1, valor2, ...", "text", "junta valores com separador (ignora NULL)"],
    ["lpad", "texto, tamanho [, preenchimento]", "text", "completa à esquerda até o tamanho"],
    ["rpad", "texto, tamanho [, preenchimento]", "text", "completa à direita até o tamanho"],
    ["md5", "texto", "text", "hash MD5 em hexadecimal"],
    ["to_char", "valor, formato", "text", "data/número em texto, ex.: to_char(data, 'DD/MM/YYYY HH24:MI')"],
    ["to_date", "texto, formato", "date", "texto em data, ex.: to_date('31/12/2026', 'DD/MM/YYYY')"],
    ["to_timestamp", "texto, formato", "timestamptz", "texto em data e hora"],
    ["to_number", "texto, formato", "numeric", "texto em número"],
    ["date_trunc", "unidade, data", "timestamp", "corta a data na unidade: 'day', 'month', 'year'..."],
    ["extract", "campo FROM data", "numeric", "parte da data: year, month, day, hour, dow..."],
    ["date_part", "campo, data", "double precision", "parte da data (igual ao extract)"],
    ["age", "data_fim [, data_inicio]", "interval", "diferença entre datas (sem data_inicio = até hoje)"],
    ["now", "", "timestamptz", "data e hora do início da transação"],
    ["clock_timestamp", "", "timestamptz", "data e hora exata do momento"],
    ["make_date", "ano, mes, dia", "date", "monta uma data"],
    ["count", "* | expressao | DISTINCT expressao", "bigint", "conta linhas (expressão: só não nulas)"],
    ["sum", "expressao", "numeric", "soma"],
    ["avg", "expressao", "numeric", "média"],
    ["min", "expressao", "mesmo tipo", "menor valor do grupo"],
    ["max", "expressao", "mesmo tipo", "maior valor do grupo"],
    ["string_agg", "expressao, separador [ORDER BY ...]", "text", "junta os textos do grupo com separador"],
    ["array_agg", "expressao [ORDER BY ...]", "array", "junta os valores do grupo em um array"],
    ["bool_or", "condicao", "boolean", "verdadeiro se alguma linha do grupo for verdadeira"],
    ["bool_and", "condicao", "boolean", "verdadeiro se todas as linhas do grupo forem verdadeiras"],
    ["row_number", "", "bigint", "numera as linhas: row_number() OVER (PARTITION BY ... ORDER BY ...)"],
    ["rank", "", "bigint", "posição com saltos em empates: rank() OVER (...)"],
    ["dense_rank", "", "bigint", "posição sem saltos em empates: dense_rank() OVER (...)"],
    ["lag", "expressao [, deslocamento [, padrao]]", "mesmo tipo", "valor da linha anterior: lag(x) OVER (...)"],
    ["lead", "expressao [, deslocamento [, padrao]]", "mesmo tipo", "valor da próxima linha: lead(x) OVER (...)"],
    ["first_value", "expressao", "mesmo tipo", "primeiro valor da janela: first_value(x) OVER (...)"],
    ["last_value", "expressao", "mesmo tipo", "último valor da janela: last_value(x) OVER (...)"],
    ["generate_series", "inicio, fim [, passo]", "setof", "gera uma sequência de números ou datas"],
    ["unnest", "array", "setof", "transforma o array em linhas"],
    ["array_length", "array, dimensao", "integer", "tamanho do array (dimensão 1 na maioria dos casos)"],
    ["cardinality", "array", "integer", "total de elementos do array"],
    ["round", "numero [, casas]", "numeric", "arredonda"],
    ["trunc", "numero [, casas]", "numeric", "corta casas decimais sem arredondar"],
    ["abs", "numero", "mesmo tipo", "valor absoluto"],
    ["ceil", "numero", "mesmo tipo", "arredonda para cima"],
    ["floor", "numero", "mesmo tipo", "arredonda para baixo"],
    ["json_agg", "expressao", "json", "junta os valores do grupo em um array JSON"],
    ["jsonb_agg", "expressao", "jsonb", "junta os valores do grupo em um array JSONB"],
    ["json_build_object", "chave1, valor1, ...", "json", "monta um objeto JSON"],
    ["jsonb_build_object", "chave1, valor1, ...", "jsonb", "monta um objeto JSONB"],
    ["jsonb_extract_path_text", "json, chave1 [, chave2, ...]", "text", "valor de um caminho do JSON como texto (igual a json #>> '{a,b}')"],
    ["jsonb_array_elements", "jsonb", "setof jsonb", "cada elemento do array JSON vira uma linha"],
  ];
  const FUNCOES_COMUNS_MAPA = new Map(FUNCOES_COMUNS.map((f) => [f[0], f]));

  const NAO_ALIAS = new Set(
    ("where join left right inner full outer cross on using group order having limit offset union " +
      "intersect except set values returning natural lateral window for into select from and or").split(" ")
  );

  function tirarAspas(s) {
    return s.replace(/^"|"$/g, "");
  }

  function acharTabela(esquema, tabela) {
    if (!catalogo) return null;
    if (esquema) {
      const colunasTab = catalogo[esquema] && catalogo[esquema][tabela];
      return colunasTab ? { schema: esquema, table: tabela, cols: colunasTab } : null;
    }
    const preferidos = ["public"].concat(Object.keys(catalogo));
    for (const s of preferidos) {
      if (catalogo[s] && catalogo[s][tabela]) return { schema: s, table: tabela, cols: catalogo[s][tabela] };
    }
    return null;
  }

  // Lê "FROM/JOIN/UPDATE/INTO esquema.tabela [AS] apelido" do texto inteiro do editor.
  function tabelasNaConsulta(texto) {
    const saida = {};
    const padrao = /\b(?:from|join|update|into)\s+((?:"[^"]+"|[\w$]+)(?:\.(?:"[^"]+"|[\w$]+))?)(?:\s+(?:as\s+)?("[^"]+"|[\w$]+))?/gi;
    let m;
    while ((m = padrao.exec(texto))) {
      const partes = m[1].split(".").map(tirarAspas);
      const achada = partes.length === 2 ? acharTabela(partes[0], partes[1]) : acharTabela(null, partes[0]);
      if (!achada) continue;
      saida[achada.table.toLowerCase()] = achada;
      saida[`${achada.schema}.${achada.table}`.toLowerCase()] = achada;
      const alias = m[2] && tirarAspas(m[2]);
      if (alias && !NAO_ALIAS.has(alias.toLowerCase())) saida[alias.toLowerCase()] = achada;
    }
    return saida;
  }

  function itemSugestao(texto, tipo, tipoItem) {
    return {
      text: texto,
      className: `hint-${tipoItem}`,
      render(elemento) {
        elemento.innerHTML = `<span class="hint-kind">${tipoItem}</span><span class="hint-name">${escaparHtml(texto)}</span>` +
          (tipo ? `<span class="hint-type">${escaparHtml(tipo)}</span>` : "");
      },
    };
  }

  function filtrar(itens, prefixo) {
    const p = prefixo.toLowerCase();
    const comeca = itens.filter((i) => i.text.toLowerCase().startsWith(p));
    const contem = p ? itens.filter((i) => !i.text.toLowerCase().startsWith(p) && i.text.toLowerCase().includes(p)) : [];
    return comeca.concat(contem).slice(0, 300);
  }

  function colunasComoItens(achada) {
    return achada.cols.map(([nome, tipo]) => itemSugestao(nome, tipo, "col"));
  }

  const MAX_FUNCOES_SUGERIDAS = 80;
  const MAX_ASSINATURAS_POR_NOME = 5;

  // Insere "nome()" com o cursor entre os parênteses (depois deles se a função não tem argumentos).
  function itemFuncao(nome, argumentos, retorno, descricao, maiusculas) {
    const texto = maiusculas ? nome.toUpperCase() : nome;
    return {
      text: texto,
      className: "hint-fn",
      hint(cm, dados, item) {
        const de = item.from || dados.from;
        const ate = item.to || dados.to;
        cm.replaceRange(`${texto}()`, de, ate);
        const coluna = de.ch + texto.length + (argumentos ? 1 : 2);
        cm.setCursor(CodeMirror.Pos(de.line, coluna));
      },
      render(elemento) {
        elemento.innerHTML =
          `<span class="hint-kind">fn</span><span class="hint-name">${escaparHtml(texto)}</span>` +
          `<span class="hint-funcao">(${escaparHtml(argumentos)})${retorno ? ` → ${escaparHtml(retorno)}` : ""}` +
          `${descricao ? ` · ${escaparHtml(descricao)}` : ""}</span>`;
      },
    };
  }

  function funcoesComoItens(prefixo) {
    const p = prefixo.toLowerCase();
    const maiusculas = /[A-Z]/.test(prefixo) && prefixo === prefixo.toUpperCase();
    const itens = [];
    const vistos = new Set();
    for (const [nome, args, ret, desc] of FUNCOES_COMUNS) {
      if (itens.length >= MAX_FUNCOES_SUGERIDAS) break;
      if (!nome.startsWith(p)) continue;
      vistos.add(nome);
      itens.push(itemFuncao(nome, args, ret, desc, maiusculas));
    }
    for (const nome of nomesFuncoes) {
      if (itens.length >= MAX_FUNCOES_SUGERIDAS) break;
      if (vistos.has(nome) || !nome.startsWith(p)) continue;
      for (const [esquema, nomeReal, args, ret] of funcoesSql.get(nome).slice(0, MAX_ASSINATURAS_POR_NOME)) {
        const exibido = esquema === "pg_catalog" || esquema === "public" ? nomeReal : `${esquema}.${nomeReal}`;
        itens.push(itemFuncao(exibido, args, ret, "", maiusculas));
      }
    }
    return itens.slice(0, MAX_FUNCOES_SUGERIDAS);
  }

  function sugestaoSql(cm) {
    if (!catalogo) return null;
    const cursor = cm.getCursor();
    const antes = cm.getLine(cursor.line).slice(0, cursor.ch);
    const m = antes.match(/((?:(?:"[^"]+"|[\w$]+)\.){0,2})([\w$]*)$/);
    if (!m) return null;
    const prefixo = m[2];
    const qualificadores = m[1] ? m[1].slice(0, -1).split(".").map(tirarAspas) : [];
    const de = CodeMirror.Pos(cursor.line, cursor.ch - prefixo.length);
    const ate = cursor;
    let itens = [];

    if (qualificadores.length === 2) {
      const achada = acharTabela(qualificadores[0], qualificadores[1]);
      if (achada) itens = colunasComoItens(achada);
    } else if (qualificadores.length === 1) {
      const q = qualificadores[0];
      const ql = q.toLowerCase();
      const noTexto = tabelasNaConsulta(cm.getValue());
      if (noTexto[ql]) {
        itens = colunasComoItens(noTexto[ql]);
      } else if (catalogo[q]) {
        itens = Object.keys(catalogo[q]).sort().map((t) => itemSugestao(t, `${catalogo[q][t].length} col.`, "tab"));
      } else {
        const achada = acharTabela(null, q);
        if (achada) itens = colunasComoItens(achada);
      }
    } else {
      if (prefixo.length < 2) return null;
      const noTexto = tabelasNaConsulta(cm.getValue());
      const vistos = new Set();
      const colunas = [];
      Object.values(noTexto).forEach((f) => {
        f.cols.forEach(([nome, tipo]) => {
          if (vistos.has(nome)) return;
          vistos.add(nome);
          colunas.push(itemSugestao(nome, tipo, "col"));
        });
      });
      const esquemas = Object.keys(catalogo).map((s) => itemSugestao(s, `${Object.keys(catalogo[s]).length} tab.`, "esq"));
      const palavras = PALAVRAS_SQL.map((k) => itemSugestao(k, "", "sql"));
      itens = filtrar(colunas, prefixo).concat(funcoesComoItens(prefixo), filtrar(esquemas, prefixo), filtrar(palavras, prefixo));
      if (itens.length === 1 && itens[0].text.toLowerCase() === prefixo.toLowerCase()) return null;
      return itens.length ? { list: itens, from: de, to: ate } : null;
    }
    itens = filtrar(itens, prefixo);
    return itens.length ? { list: itens, from: de, to: ate } : null;
  }

  const editor = CodeMirror.fromTextArea(elementos.sqlTexto, {
    mode: "text/x-pgsql",
    theme: "material-darker",
    lineNumbers: true,
    matchBrackets: true,
    indentWithTabs: false,
    tabSize: 2,
    lineWrapping: true,
    extraKeys: {
      "Ctrl-Enter": () => executarConsulta(),
      "Cmd-Enter": () => executarConsulta(),
      "Ctrl-Space": (cm) => cm.showHint({ hint: sugestaoSql, completeSingle: false }),
    },
    hintOptions: { hint: sugestaoSql, completeSingle: false },
  });

  editor.on("inputRead", (cm, mudanca) => {
    if (mudanca.origin !== "+input") return;
    const caractere = mudanca.text[mudanca.text.length - 1].slice(-1);
    if (caractere === "." || /[\w$]/.test(caractere)) {
      carregarAutocomplete(false).then(() => {
        if (!cm.state.completionActive || caractere === ".") {
          cm.showHint({ hint: sugestaoSql, completeSingle: false });
        }
      });
    }
  });

  const MAX_CARACTERES_CELULA = 300;

  function formatarCelula(v) {
    if (v === null || v === undefined) return '<span class="null">NULL</span>';
    const bruto = typeof v === "object" ? JSON.stringify(v) : String(v);
    if (bruto.length > MAX_CARACTERES_CELULA) {
      return escaparHtml(bruto.slice(0, MAX_CARACTERES_CELULA)) + "…";
    }
    return escaparHtml(bruto);
  }

  function tipoCurto(tipo) {
    return String(tipo || "")
      .replace(/^character varying/, "varchar")
      .replace(/^timestamp with time zone/, "timestamptz")
      .replace(/^timestamp without time zone/, "timestamp")
      .replace(/^character\(/, "char(")
      .replace(/^double precision/, "float8");
  }

  function celulaCabecalho(c) {
    const tags = [];
    if (c.pk) tags.push('<span class="tag pk">PK</span>');
    if (c.fk) tags.push('<span class="tag fk">FK</span>');
    const naoNulo = c.nullable === false ? " NOT NULL" : "";
    const dicaTela = [
      `Coluna: ${c.name} ${c.type || ""}${naoNulo}`,
      c.table ? `Tabela: ${c.table}` : "Tabela: (calculada pela consulta)",
      c.source ? `Origem: ${c.source}` : null,
      c.fk ? `Referencia: ${c.fk}` : null,
    ].filter(Boolean).join("\n");
    return `<th title="${escaparHtml(dicaTela)}">
      <div class="th-name">${tags.join("")}${escaparHtml(c.name)}</div>
      <div class="th-type">${escaparHtml(tipoCurto(c.type))}${naoNulo}</div>
      ${c.fk ? `<div class="th-fk">→ ${escaparHtml(c.fk)}</div>` : ""}
      <span class="redimensionador" title="Arraste para ajustar a largura · duplo clique ajusta ao conteúdo"></span>
    </th>`;
  }

  const LARGURA_MIN_COLUNA = 40;
  const LARGURA_MAX_AJUSTE = 800;
  const LINHAS_MAX_AJUSTE = 1000;

  function larguraNatural(no) {
    const intervalo = document.createRange();
    intervalo.selectNodeContents(no);
    return intervalo.getBoundingClientRect().width;
  }

  // Congela as larguras atuais em <col> (table-layout: fixed) e liga arrastar/duplo clique nas alças.
  function ativarRedimensionamento(tabela) {
    const colunasGrade = Array.from(tabela.querySelectorAll("colgroup col"));
    const cabecalhos = Array.from(tabela.querySelectorAll("thead th"));
    const larguras = cabecalhos.map((th) => Math.ceil(th.getBoundingClientRect().width));
    colunasGrade.forEach((col, i) => { col.style.width = `${larguras[i]}px`; });
    tabela.style.width = `${larguras.reduce((soma, l) => soma + l, 0)}px`;
    tabela.classList.add("grade-fixa");

    function definirLargura(indice, largura) {
      const anterior = parseFloat(colunasGrade[indice].style.width) || 0;
      const nova = Math.max(LARGURA_MIN_COLUNA, Math.round(largura));
      colunasGrade[indice].style.width = `${nova}px`;
      tabela.style.width = `${(parseFloat(tabela.style.width) || 0) + nova - anterior}px`;
    }

    tabela.addEventListener("pointerdown", (evento) => {
      const alca = evento.target.closest(".redimensionador");
      if (!alca || evento.button !== 0) return;
      evento.preventDefault();
      const indice = alca.parentElement.cellIndex;
      const xInicial = evento.clientX;
      const larguraInicial = parseFloat(colunasGrade[indice].style.width) || 0;
      alca.setPointerCapture(evento.pointerId);
      alca.classList.add("ativo");
      document.body.classList.add("redimensionando-coluna");
      const mover = (e) => definirLargura(indice, larguraInicial + e.clientX - xInicial);
      const soltar = () => {
        alca.removeEventListener("pointermove", mover);
        alca.removeEventListener("pointerup", soltar);
        alca.removeEventListener("pointercancel", soltar);
        alca.classList.remove("ativo");
        document.body.classList.remove("redimensionando-coluna");
      };
      alca.addEventListener("pointermove", mover);
      alca.addEventListener("pointerup", soltar);
      alca.addEventListener("pointercancel", soltar);
    });

    tabela.addEventListener("dblclick", (evento) => {
      const alca = evento.target.closest(".redimensionador");
      if (!alca) return;
      const th = alca.parentElement;
      const indice = th.cellIndex;
      let necessaria = 0;
      th.querySelectorAll("div").forEach((d) => { necessaria = Math.max(necessaria, larguraNatural(d)); });
      const linhasGrade = tabela.tBodies[0]
        ? Array.from(tabela.tBodies[0].rows).filter((tr) => !tr.classList.contains("espaco"))
        : [];
      const total = Math.min(linhasGrade.length, LINHAS_MAX_AJUSTE);
      for (let i = 0; i < total; i++) {
        const celula = linhasGrade[i].cells[indice];
        if (celula) necessaria = Math.max(necessaria, larguraNatural(celula));
      }
      definirLargura(indice, Math.min(LARGURA_MAX_AJUSTE, Math.ceil(necessaria) + 20));
    });
    return definirLargura;
  }

  let contextoMedida = null;

  // Largura da coluna "#" para caber o maior número de linha (fonte monoespaçada da grade).
  function larguraColunaNumero(tabela, maiorNumero) {
    const referencia = tabela.querySelector("td.rownum") || tabela.querySelector("th.th-rownum");
    if (!referencia) return LARGURA_MIN_COLUNA;
    const estilo = getComputedStyle(referencia);
    if (!contextoMedida) contextoMedida = document.createElement("canvas").getContext("2d");
    contextoMedida.font = `${estilo.fontStyle} ${estilo.fontWeight} ${estilo.fontSize} ${estilo.fontFamily}`;
    const digitos = Math.max(3, String(maiorNumero).length);
    const texto = contextoMedida.measureText("0".repeat(digitos)).width;
    const folga = (parseFloat(estilo.paddingLeft) || 0) + (parseFloat(estilo.paddingRight) || 0) + 6;
    return Math.ceil(texto + folga);
  }

  // ---------- Grade virtual: o servidor entrega blocos de 50 mil linhas; a tela guarda no máximo
  // MAX_BLOCOS_JANELA blocos e só desenha as linhas visíveis (mais uma margem). ----------
  const TAMANHO_BLOCO_PADRAO = 50000;
  const MAX_BLOCOS_JANELA = 2;
  const MARGEM_LINHAS_GRADE = 40;
  const PASSO_DESENHO = 20;
  const LIMIAR_CARREGAR = 1500;

  let gradeAtual = null;
  let ultimoSql = "";
  let exportacaoAtual = null;
  // Só uma consulta e uma contagem por vez: a nova cancela a anterior no banco e libera a conexão do navegador.
  let execucaoAtual = null;
  let contagemAtual = null;

  const TEXTO_FASE = {
    conectando: "Conectando ao banco…",
    no_banco: "Executando no banco…",
    preparando: "Recebendo o resultado…",
  };

  const novoIdExecucao = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10);

  // O que o banco está fazendo com a consulta (pg_stat_activity), quando ela passa de alguns segundos.
  function textoEspera(espera) {
    if (!espera || !espera.tipo) return "";
    if (espera.tipo === "bloqueio") {
      const pids = (espera.bloqueadores || []).join(", ");
      return ` · esperando bloqueio de outra sessão${pids ? ` (pid ${pids})` : ""}`;
    }
    if (espera.tipo === "disco") return " · lendo do disco";
    if (espera.tipo === "enviando") return " · enviando o resultado";
    return " · processando";
  }

  function mostrarSituacaoExecucao(execucao) {
    if (execucao !== execucaoAtual) return;
    const segundos = Math.floor((Date.now() - execucao.inicio) / 1000);
    const fase = TEXTO_FASE[execucao.fase] || (execucao.viuServidor ? "Recebendo o resultado…" : "Enviando a consulta…");
    const espera = execucao.fase === "no_banco" ? textoEspera(execucao.espera) : "";
    const texto = `${fase} · ${segundos} s${espera}`;
    const dica = execucao.espera && execucao.espera.evento ? `Evento no banco: ${execucao.espera.evento}` : "";
    // Atualiza só o texto: recriar o botão a cada segundo poderia perder o clique em Cancelar.
    if (!execucao.elementoTexto || !execucao.elementoTexto.isConnected) {
      elementos.sqlSituacao.innerHTML =
        `<span class="executando"></span> <button type="button" class="acao-situacao" data-acao="cancelar-consulta" title="Cancela a consulta no banco">Cancelar</button>`;
      execucao.elementoTexto = elementos.sqlSituacao.querySelector(".executando");
    }
    execucao.elementoTexto.textContent = texto;
    execucao.elementoTexto.title = dica;
  }

  async function acompanharExecucao(execucao) {
    if (execucao !== execucaoAtual) return;
    mostrarSituacaoExecucao(execucao);
    if (execucao.consultando) return;
    execucao.consultando = true;
    try {
      const resposta = await fetch(`/api/query/situacao?id=${encodeURIComponent(execucao.id)}`);
      const corpo = await resposta.json();
      if (corpo.ok && corpo.data) {
        if (corpo.data.fase !== "fora") {
          execucao.fase = corpo.data.fase;
          execucao.espera = corpo.data.espera || null;
          execucao.viuServidor = true;
        } else if (execucao.viuServidor) {
          execucao.fase = null;
        }
      }
    } catch (erro) {
      // Sem a fase do servidor o contador local continua; a consulta em si não depende disto.
    } finally {
      execucao.consultando = false;
    }
    mostrarSituacaoExecucao(execucao);
  }

  function finalizarExecucao(execucao) {
    clearInterval(execucao.timer);
    if (execucaoAtual === execucao) execucaoAtual = null;
  }

  function cancelarExecucaoAtual() {
    const atual = execucaoAtual;
    if (!atual) return false;
    finalizarExecucao(atual);
    atual.controle.abort();
    enviarJson("/api/query/cancelar", { id: atual.id }).catch(() => {});
    fecharSessaoServidor(atual.sessaoAnterior);
    return true;
  }

  function cancelarContagem() {
    const atual = contagemAtual;
    if (!atual) return;
    contagemAtual = null;
    atual.controle.abort();
    enviarJson("/api/query/cancelar", { id: atual.id }).catch(() => {});
  }

  function cancelarConsultaPeloUsuario() {
    if (!cancelarExecucaoAtual()) return;
    ultimoResultado = null;
    elementos.btnCsv.disabled = true;
    habilitarExcel(false);
    elementos.sqlSituacao.textContent = "Consulta cancelada.";
    elementos.sqlResultado.innerHTML = '<p class="muted">Consulta cancelada no banco. Rode de novo quando quiser.</p>';
  }

  async function iniciarContagem(grade, sql) {
    cancelarContagem();
    if (!grade || grade !== gradeAtual || !sql) return;
    const contagem = { id: novoIdExecucao(), controle: new AbortController() };
    contagemAtual = contagem;
    grade.totalSemLimite = { estado: "calculando" };
    atualizarSituacaoGrade(grade);
    try {
      const resposta = await fetch("/api/query/total", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql, id: contagem.id }),
        signal: contagem.controle.signal,
      });
      const corpo = await resposta.json().catch(() => ({}));
      if (contagem !== contagemAtual) return;
      if (!resposta.ok || corpo.ok === false) throw new Error(corpo.error || `HTTP ${resposta.status}`);
      const d = corpo.data || {};
      if (d.total !== null && d.total !== undefined) grade.totalSemLimite = { estado: "pronto", total: d.total };
      else if (d.motivo === "sem_limite") grade.totalSemLimite = null;
      else grade.totalSemLimite = { estado: "falhou", motivo: d.motivo, erro: d.erro, limiteMs: d.limite_ms };
    } catch (erro) {
      if (contagem !== contagemAtual) return;
      grade.totalSemLimite = { estado: "falhou", motivo: "erro", erro: String(erro.message || erro) };
    } finally {
      if (contagem === contagemAtual) {
        contagemAtual = null;
        atualizarSituacaoGrade(grade);
      }
    }
  }

  function textoTotalSemLimite(grade) {
    const t = grade.totalSemLimite;
    if (!t) return "";
    let html;
    if (t.estado === "calculando") {
      html = `<span class="carregando-bloco">Total sem LIMIT: calculando…</span>`;
    } else if (t.estado === "pronto") {
      html = `Total sem LIMIT: <b>${formatarNumero(t.total)}</b> ${t.total === 1 ? "linha" : "linhas"}`;
    } else {
      const porque = t.motivo === "tempo"
        ? `passou de ${Math.round((t.limiteMs || 30000) / 1000)} s`
        : t.motivo === "cancelado" ? "cancelado" : "o banco recusou a contagem";
      const dica = t.erro ? ` title="${escaparHtml(t.erro)}"` : "";
      html = `<span${dica}>Total sem LIMIT não calculado (${porque})</span> ` +
        `<button type="button" class="acao-situacao" data-acao="contar-total">Contar de novo</button>`;
    }
    return `<span class="total-sem-limite">${html}</span>`;
  }

  // Durante uma exportação o botão Excel continua clicável (serve para cancelar).
  function habilitarExcel(habilitar) {
    elementos.btnExcel.disabled = !exportacaoAtual && !habilitar;
  }

  const formatarNumero = (x) => Number(x || 0).toLocaleString("pt-BR");

  function sessaoAtual() {
    return gradeAtual && gradeAtual.sessao ? gradeAtual.sessao : null;
  }

  function fecharSessaoServidor(sessao) {
    if (sessao) enviarJson("/api/query/fechar", { sessao }).catch(() => {});
  }

  // Solta a grade atual; devolve a sessão dela para quem chamou decidir se fecha no servidor.
  function encerrarGrade() {
    const grade = gradeAtual;
    gradeAtual = null;
    elementos.sqlResultado.onscroll = null;
    return grade ? grade.sessao : null;
  }

  // O servidor fecha as sessões ao trocar de banco ou o modo de escrita: a grade fica com o que já carregou.
  function invalidarSessaoGrade(motivo) {
    const grade = gradeAtual;
    if (!grade || !grade.sessao) return;
    grade.sessao = null;
    if (grade.temMaisDepois || grade.offset > 0) {
      grade.erro = `${motivo}: rode a consulta de novo para carregar o restante.`;
    }
    atualizarSituacaoGrade(grade);
  }

  function montarLinhasHtml(grade, inicio, fim) {
    let html = "";
    for (let i = inicio; i < fim; i++) {
      const numero = grade.offset + i + 1;
      const r = grade.linhas[i];
      let linha = numero % 2 === 0 ? '<tr class="par">' : "<tr>";
      linha += `<td class="rownum">${numero}</td>`;
      for (let j = 0; j < r.length; j++) linha += `<td>${formatarCelula(r[j])}</td>`;
      html += linha + "</tr>";
    }
    return html;
  }

  function linhaEspaco(grade, altura) {
    return `<tr class="espaco" aria-hidden="true"><td colspan="${grade.colunas}" style="height:${altura}px"></td></tr>`;
  }

  // Desenha só as linhas visíveis. Com rolagemAlvo, desenha nessa posição e depois aplica a rolagem
  // (a altura nova precisa existir antes, senão o navegador corta o scrollTop).
  function desenharVisiveis(grade, forcar, rolagemAlvo) {
    const area = elementos.sqlResultado;
    const n = grade.linhas.length;
    if (!grade.alturaLinha) {
      grade.corpo.innerHTML = montarLinhasHtml(grade, 0, Math.min(n, 2 * MARGEM_LINHAS_GRADE));
      const linhas = grade.corpo.rows;
      if (linhas.length) {
        const topo = linhas[0].getBoundingClientRect().top;
        const base = linhas[linhas.length - 1].getBoundingClientRect().bottom;
        grade.alturaLinha = (base - topo) / linhas.length;
      }
      if (!(grade.alturaLinha > 0)) grade.alturaLinha = 24;
      forcar = true;
    }
    const h = grade.alturaLinha;
    const rolagem = Math.max(0, (rolagemAlvo === undefined ? area.scrollTop : rolagemAlvo) - grade.cabecalho.offsetHeight);
    let inicio = Math.floor(rolagem / h) - MARGEM_LINHAS_GRADE;
    let fim = Math.ceil((rolagem + (area.clientHeight || 600)) / h) + MARGEM_LINHAS_GRADE;
    inicio = Math.min(Math.max(0, Math.floor(inicio / PASSO_DESENHO) * PASSO_DESENHO), n);
    fim = Math.max(inicio, Math.min(n, Math.ceil(fim / PASSO_DESENHO) * PASSO_DESENHO));
    if (!forcar && inicio === grade.inicio && fim === grade.fim) return;
    grade.inicio = inicio;
    grade.fim = fim;
    grade.corpo.innerHTML =
      (inicio > 0 ? linhaEspaco(grade, inicio * h) : "") +
      montarLinhasHtml(grade, inicio, fim) +
      (fim < n ? linhaEspaco(grade, (n - fim) * h) : "");
    if (rolagemAlvo !== undefined) area.scrollTop = rolagemAlvo;
  }

  function ajustarColunaNumero(grade) {
    const maior = Math.max(grade.maiorNumero, grade.total || 0, grade.offset + grade.linhas.length);
    grade.maiorNumero = maior;
    const digitos = Math.max(3, String(maior).length);
    if (digitos <= grade.digitosNumero || !grade.definirLargura) return;
    grade.digitosNumero = digitos;
    grade.definirLargura(0, larguraColunaNumero(grade.tabela, maior));
  }

  function atualizarSituacaoGrade(grade) {
    if (grade !== gradeAtual) return;
    const d = grade.dados;
    const n = grade.linhas.length;
    const completo = !grade.sessao && !grade.erro
      ? true
      : grade.total !== null && grade.offset === 0 && n >= grade.total;
    let texto;
    if (completo) {
      texto = `<b>${formatarNumero(n)}</b> ${n === 1 ? "linha retornada" : "linhas retornadas"}`;
    } else {
      const de = grade.total !== null
        ? `de <b>${formatarNumero(grade.total)}</b>`
        : `<span title="O total aparece quando a rolagem chegar ao fim do resultado">· há mais linhas${grade.sessao ? " (carregam ao rolar)" : ""}</span>`;
      texto = `Linhas <b>${formatarNumero(grade.offset + 1)}</b> a <b>${formatarNumero(grade.offset + n)}</b> na tela ${de}`;
    }
    texto += ` · ${d.elapsed_ms} ms`;
    if (d.truncated) {
      texto += ` · <span class="warn">limitado a ${formatarNumero(d.limit)} linhas (este comando não usa blocos; use WHERE/LIMIT para refinar)</span>`;
    }
    if (grade.carregando) texto += ` · <span class="carregando-bloco">carregando ${formatarNumero(grade.tamanhoBloco)} linhas…</span>`;
    if (grade.erro) texto += ` · <span class="warn">${escaparHtml(grade.erro)}</span>`;
    elementos.sqlSituacao.innerHTML = texto + textoTotalSemLimite(grade);
  }

  function verificarBordas(grade) {
    if (grade !== gradeAtual || grade.carregando || grade.erro || !grade.sessao) return;
    const n = grade.linhas.length;
    if (grade.temMaisDepois && grade.fim >= n - LIMIAR_CARREGAR) {
      carregarBloco(grade, grade.offset + n, "frente");
    } else if (grade.offset > 0 && grade.inicio <= LIMIAR_CARREGAR) {
      carregarBloco(grade, Math.max(0, grade.offset - grade.tamanhoBloco), "tras");
    }
  }

  function agendarDesenho(grade) {
    if (grade.quadroAgendado) return;
    grade.quadroAgendado = true;
    requestAnimationFrame(() => {
      grade.quadroAgendado = false;
      if (grade !== gradeAtual) return;
      desenharVisiveis(grade, false);
      verificarBordas(grade);
    });
  }

  async function carregarBloco(grade, offsetAlvo, direcao) {
    grade.carregando = true;
    atualizarSituacaoGrade(grade);
    try {
      const resposta = await enviarJson("/api/query/bloco", { sessao: grade.sessao, offset: offsetAlvo });
      if (grade !== gradeAtual) return;
      const bloco = resposta.data;
      const area = elementos.sqlResultado;
      const h = grade.alturaLinha;
      const limiteJanela = MAX_BLOCOS_JANELA * grade.tamanhoBloco;
      let rolagem = area.scrollTop;
      if (bloco.total !== null && bloco.total !== undefined) grade.total = bloco.total;
      if (direcao === "frente") {
        grade.linhas = grade.linhas.concat(bloco.rows);
        grade.temMaisDepois = !!bloco.tem_mais;
        if (grade.linhas.length > limiteJanela) {
          const sai = grade.linhas.length - limiteJanela;
          grade.linhas = grade.linhas.slice(sai);
          grade.offset += sai;
          rolagem -= sai * h;
        }
      } else {
        const entram = grade.offset - offsetAlvo;
        grade.linhas = bloco.rows.slice(0, entram).concat(grade.linhas);
        grade.offset = offsetAlvo;
        rolagem += entram * h;
        if (grade.linhas.length > limiteJanela) {
          grade.linhas = grade.linhas.slice(0, limiteJanela);
          grade.temMaisDepois = true;
        }
      }
      grade.dados.rows = grade.linhas;
      desenharVisiveis(grade, true, Math.max(0, rolagem));
      ajustarColunaNumero(grade);
    } catch (erro) {
      if (grade !== gradeAtual) return;
      grade.erro = String(erro.message || erro);
    } finally {
      grade.carregando = false;
      atualizarSituacaoGrade(grade);
      if (grade === gradeAtual && !grade.erro) agendarDesenho(grade);
    }
  }

  function renderizarResultado(dados, sql) {
    fecharSessaoServidor(encerrarGrade());
    ultimoResultado = dados;
    ultimoSql = sql || dados.sql || "";
    const temColunas = dados.columns && dados.columns.length;
    elementos.btnCsv.disabled = !dados.rows.length;
    habilitarExcel(temColunas && dados.rows.length);
    if (!temColunas) {
      elementos.sqlSituacao.innerHTML = `${escaparHtml(dados.status || "OK")} · ${dados.elapsed_ms} ms`;
      const afetadas = dados.rowcount >= 0 ? `<br>Linhas afetadas: ${dados.rowcount}` : "";
      elementos.sqlResultado.innerHTML = `<pre class="sql-ok">${escaparHtml(dados.status || "Comando executado")}${afetadas}</pre>`;
      return;
    }
    const cabecalho = `<th class="th-rownum" title="Número da linha">#</th>` + dados.columns.map(celulaCabecalho).join("");
    const grupoColunas = `<colgroup><col>${dados.columns.map(() => "<col>").join("")}</colgroup>`;
    elementos.sqlResultado.scrollTop = 0;
    if (!dados.rows.length) {
      elementos.sqlSituacao.innerHTML = `<b>0</b> linhas retornadas · ${dados.elapsed_ms} ms`;
      elementos.sqlResultado.innerHTML = `<table class="grid">${grupoColunas}<thead><tr>${cabecalho}</tr></thead></table><p class="muted">Nenhuma linha retornada.</p>`;
      ativarRedimensionamento(elementos.sqlResultado.querySelector("table.grid"));
      return;
    }

    elementos.sqlResultado.innerHTML = `<table class="grid">${grupoColunas}<thead><tr>${cabecalho}</tr></thead><tbody></tbody></table>`;
    const tabela = elementos.sqlResultado.querySelector("table.grid");
    const grade = {
      dados,
      sessao: dados.sessao || null,
      offset: 0,
      linhas: dados.rows,
      total: dados.total !== undefined && dados.total !== null ? dados.total : (dados.sessao ? null : dados.rows.length),
      temMaisDepois: !!dados.tem_mais,
      tamanhoBloco: dados.tamanho_bloco || TAMANHO_BLOCO_PADRAO,
      carregando: false,
      erro: null,
      sql: ultimoSql,
      totalSemLimite: null,
      alturaLinha: 0,
      inicio: -1,
      fim: -1,
      maiorNumero: 0,
      digitosNumero: 0,
      colunas: dados.columns.length + 1,
      tabela,
      corpo: tabela.tBodies[0],
      cabecalho: tabela.tHead,
      definirLargura: null,
      quadroAgendado: false,
    };
    gradeAtual = grade;
    desenharVisiveis(grade, true);
    grade.definirLargura = ativarRedimensionamento(tabela);
    ajustarColunaNumero(grade);
    atualizarSituacaoGrade(grade);
    elementos.sqlResultado.onscroll = () => agendarDesenho(grade);
  }

  window.addEventListener("resize", () => { if (gradeAtual) agendarDesenho(gradeAtual); });

  function renderizarErro(mensagem) {
    fecharSessaoServidor(encerrarGrade());
    ultimoResultado = null;
    elementos.btnCsv.disabled = true;
    habilitarExcel(false);
    elementos.sqlSituacao.textContent = "";
    elementos.sqlResultado.innerHTML = `<pre class="sql-error">${escaparHtml(mensagem)}</pre>`;
  }

  // Divide o texto em consultas por ";" ou linha em branco, sem cortar dentro de strings,
  // $tag$...$tag$ ou comentários (/* */ pode ser aninhado no PostgreSQL).
  function separarConsultas(texto) {
    const trechos = [];
    const n = texto.length;
    let ini = 0;
    let temCodigo = false;
    let i = 0;
    const fechar = (fim) => {
      trechos.push({ ini, fim, temCodigo });
      ini = fim;
      temCodigo = false;
    };
    while (i < n) {
      const c = texto[i];
      const prox = texto[i + 1];
      if (c === "-" && prox === "-") {
        const fimLinha = texto.indexOf("\n", i);
        i = fimLinha < 0 ? n : fimLinha;
        continue;
      }
      if (c === "/" && prox === "*") {
        let nivel = 1;
        i += 2;
        while (i < n && nivel) {
          if (texto[i] === "/" && texto[i + 1] === "*") { nivel++; i += 2; }
          else if (texto[i] === "*" && texto[i + 1] === "/") { nivel--; i += 2; }
          else i++;
        }
        continue;
      }
      if (c === "'" || c === '"') {
        const comEscape = c === "'" && /[eE]/.test(texto[i - 1] || "") && !/[\w$]/.test(texto[i - 2] || "");
        temCodigo = true;
        i++;
        while (i < n) {
          if (comEscape && texto[i] === "\\") { i += 2; continue; }
          if (texto[i] === c) {
            if (texto[i + 1] === c) { i += 2; continue; }
            i++;
            break;
          }
          i++;
        }
        continue;
      }
      if (c === "$") {
        const marca = /^\$(?:[A-Za-z_]\w*)?\$/.exec(texto.slice(i, i + 64));
        if (marca) {
          temCodigo = true;
          const fimMarca = texto.indexOf(marca[0], i + marca[0].length);
          i = fimMarca < 0 ? n : fimMarca + marca[0].length;
          continue;
        }
      }
      if (c === ";") {
        i++;
        fechar(i);
        continue;
      }
      if (c === "\n") {
        let j = i + 1;
        while (j < n && (texto[j] === " " || texto[j] === "\t" || texto[j] === "\r")) j++;
        if (j >= n || texto[j] === "\n") {
          i++;
          fechar(i);
          continue;
        }
      }
      if (c !== " " && c !== "\t" && c !== "\r" && c !== "\n") temCodigo = true;
      i++;
    }
    if (ini < n || !trechos.length) fechar(n);
    return trechos;
  }

  function aparar(texto, trecho) {
    let { ini, fim } = trecho;
    while (ini < fim && /\s/.test(texto[ini])) ini++;
    while (fim > ini && /\s/.test(texto[fim - 1])) fim--;
    return { ini, fim, temCodigo: trecho.temCodigo };
  }

  // Consulta onde está o cursor; em linha em branco, a consulta anterior mais próxima.
  function consultaNoCursor(texto, posicao) {
    const trechos = separarConsultas(texto).map((t) => aparar(texto, t));
    const naPosicao = trechos.find((t) => t.fim > t.ini && posicao >= t.ini && posicao <= t.fim);
    if (naPosicao) return naPosicao.temCodigo ? naPosicao : { ...naPosicao, soComentario: true };
    const anteriores = trechos.filter((t) => t.temCodigo && t.fim <= posicao);
    if (anteriores.length) return anteriores[anteriores.length - 1];
    return trechos.find((t) => t.temCodigo && t.ini >= posicao) || null;
  }

  let marcaExecutada = null;
  function destacarTrecho(trecho) {
    if (marcaExecutada) marcaExecutada.clear();
    const marca = editor.markText(editor.posFromIndex(trecho.ini), editor.posFromIndex(trecho.fim), {
      className: "sql-trecho-executado",
    });
    marcaExecutada = marca;
    setTimeout(() => {
      marca.clear();
      if (marcaExecutada === marca) marcaExecutada = null;
    }, 1000);
  }

  async function executarConsulta() {
    let sql = editor.getSelection();
    if (!sql.trim()) {
      const texto = editor.getValue();
      const trecho = consultaNoCursor(texto, editor.indexFromPos(editor.getCursor()));
      if (!trecho) return;
      if (trecho.soComentario) {
        elementos.sqlSituacao.textContent = "O cursor está em um comentário. Posicione o cursor em uma consulta.";
        return;
      }
      sql = texto.slice(trecho.ini, trecho.fim);
      destacarTrecho(trecho);
    }
    sql = sql.trim();
    if (!sql) return;
    if (editor.state.completionActive) editor.state.completionActive.close();
    cancelarExecucaoAtual();
    cancelarContagem();
    const execucao = {
      id: novoIdExecucao(),
      controle: new AbortController(),
      inicio: Date.now(),
      fase: null,
      espera: null,
      viuServidor: false,
      consultando: false,
      elementoTexto: null,
      sessaoAnterior: encerrarGrade(),
      timer: null,
    };
    execucaoAtual = execucao;
    mostrarSituacaoExecucao(execucao);
    execucao.timer = setInterval(() => acompanharExecucao(execucao), 1000);
    try {
      const resposta = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql, fechar: execucao.sessaoAnterior, id: execucao.id }),
        signal: execucao.controle.signal,
      });
      const corpoJson = await resposta.json().catch(() => ({}));
      // Resposta de uma consulta que já foi substituída ou cancelada: não mexe na tela.
      if (execucao !== execucaoAtual) {
        if (corpoJson.data && corpoJson.data.sessao) fecharSessaoServidor(corpoJson.data.sessao);
        return;
      }
      if (!resposta.ok || corpoJson.ok === false) throw new Error(corpoJson.error || `HTTP ${resposta.status}`);
      finalizarExecucao(execucao);
      renderizarResultado(corpoJson.data, sql);
      if (corpoJson.data.tem_limite && gradeAtual) iniciarContagem(gradeAtual, sql);
    } catch (erro) {
      if (execucao !== execucaoAtual) return;
      finalizarExecucao(execucao);
      renderizarErro(String(erro.message || erro));
    }
  }

  elementos.sqlSituacao.addEventListener("click", (evento) => {
    const alvo = evento.target.closest("[data-acao]");
    if (!alvo) return;
    if (alvo.dataset.acao === "cancelar-consulta") cancelarConsultaPeloUsuario();
    else if (alvo.dataset.acao === "contar-total" && gradeAtual) iniciarContagem(gradeAtual, gradeAtual.sql);
  });

  async function visualizarTabela(idTabela) {
    cancelarExecucaoAtual();
    cancelarContagem();
    mostrarAba("sql");
    elementos.sqlSituacao.textContent = "Carregando…";
    try {
      const resposta = await chamarApi(`/api/preview?tabela=${encodeURIComponent(idTabela)}&limite=100`);
      editor.setValue(resposta.data.sql);
      renderizarResultado(resposta.data);
    } catch (erro) {
      renderizarErro(String(erro.message || erro));
    }
  }

  function paraCsv(dados) {
    const escaparCsv = (v) => {
      if (v === null || v === undefined) return "";
      const s = typeof v === "object" ? JSON.stringify(v) : String(v);
      return /[";\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const linhasCsv = [dados.columns.map((c) => escaparCsv(c.name)).join(";")];
    dados.rows.forEach((r) => linhasCsv.push(r.map(escaparCsv).join(";")));
    return linhasCsv.join("\r\n");
  }

  elementos.abas.forEach((t) => t.addEventListener("click", () => mostrarAba(t.dataset.tab)));
  elementos.btnExecutar.addEventListener("click", executarConsulta);
  elementos.btnCsv.addEventListener("click", async () => {
    if (!ultimoResultado) return;
    try {
      await navigator.clipboard.writeText(paraCsv(ultimoResultado));
      elementos.btnCsv.textContent = "Copiado!";
      setTimeout(() => { elementos.btnCsv.textContent = "Copiar CSV"; }, 1500);
    } catch (erro) {
      avisar("Não foi possível copiar: " + erro);
    }
  });

  const TEXTO_BOTAO_EXCEL = "Exportar Excel (.xlsx)";
  const TITULO_BOTAO_EXCEL = "Exporta todas as linhas da consulta (não só as que estão na tela)";

  function baixarArquivo(url, nome) {
    const link = document.createElement("a");
    link.href = url;
    link.download = nome || "consulta.xlsx";
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  function restaurarBotaoExcel() {
    elementos.btnExcel.textContent = TEXTO_BOTAO_EXCEL;
    elementos.btnExcel.title = TITULO_BOTAO_EXCEL;
    elementos.btnExcel.classList.remove("exportando");
    habilitarExcel(ultimoResultado && ultimoResultado.rows.length);
  }

  // Resultado pequeno, sem sessão (ex.: preview, UPDATE ... RETURNING): o Excel sai das linhas da tela.
  async function exportarExcelDaTela() {
    elementos.btnExcel.disabled = true;
    elementos.btnExcel.textContent = "Gerando Excel…";
    try {
      const resposta = await fetch("/api/export-xlsx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ columns: ultimoResultado.columns, rows: ultimoResultado.rows }),
      });
      if (!resposta.ok) {
        const erro = await resposta.json().catch(() => ({}));
        throw new Error(erro.error || `HTTP ${resposta.status}`);
      }
      const arquivo = await resposta.blob();
      const disposicao = resposta.headers.get("Content-Disposition") || "";
      const achado = disposicao.match(/filename="([^"]+)"/);
      const url = URL.createObjectURL(arquivo);
      baixarArquivo(url, achado ? achado[1] : "consulta.xlsx");
      // O Firefox perde o download se a URL for liberada na hora.
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (erro) {
      avisar("Erro ao exportar Excel: " + (erro.message || erro));
    } finally {
      restaurarBotaoExcel();
    }
  }

  // Consulta de leitura: o servidor roda o SQL de novo e grava todas as linhas em disco; a tela só
  // acompanha o progresso e o navegador baixa o arquivo pronto direto do servidor.
  async function exportarExcelCompleto(sql) {
    const atual = { token: null, cancelada: false };
    exportacaoAtual = atual;
    const botao = elementos.btnExcel;
    botao.classList.add("exportando");
    botao.title = "Clique para cancelar a exportação";
    botao.textContent = "Preparando Excel… (cancelar)";
    try {
      const inicio = await enviarJson("/api/export/iniciar", { sql });
      atual.token = inicio.data.token;
      if (atual.cancelada) {
        enviarJson("/api/export/cancelar", { token: atual.token }).catch(() => {});
        return;
      }
      for (;;) {
        await new Promise((resolver) => setTimeout(resolver, 1000));
        if (atual.cancelada) return;
        const situacao = (await chamarApi(`/api/export/situacao?token=${encodeURIComponent(atual.token)}`)).data;
        if (atual.cancelada) return;
        if (situacao.estado === "pronto") {
          atual.baixando = true;
          baixarArquivo(`/api/export/baixar?token=${encodeURIComponent(atual.token)}`, situacao.nome);
          return;
        }
        if (situacao.estado === "erro") throw new Error(situacao.erro || "Falha ao gerar o Excel.");
        if (situacao.estado === "cancelada") return;
        botao.textContent = situacao.fase === "salvando"
          ? `Finalizando Excel… ${formatarNumero(situacao.linhas)} linhas`
          : `Gerando Excel… ${formatarNumero(situacao.linhas)} linhas (cancelar)`;
      }
    } catch (erro) {
      if (!atual.cancelada) avisar("Erro ao exportar Excel: " + (erro.message || erro));
    } finally {
      if (exportacaoAtual === atual) exportacaoAtual = null;
      if (!exportacaoAtual) restaurarBotaoExcel();
    }
  }

  async function cancelarExportacao() {
    const atual = exportacaoAtual;
    if (!atual || atual.baixando) return;
    const confirmado = await confirmar("Cancelar a geração do Excel?", {
      titulo: "Exportar Excel",
      textoOk: "Cancelar geração",
    });
    // Enquanto o diálogo estava aberto a exportação pode ter terminado ou começado a baixar.
    if (!confirmado || exportacaoAtual !== atual || atual.baixando) return;
    atual.cancelada = true;
    if (atual.token) enviarJson("/api/export/cancelar", { token: atual.token }).catch(() => {});
    exportacaoAtual = null;
    restaurarBotaoExcel();
  }

  elementos.btnExcel.title = TITULO_BOTAO_EXCEL;
  elementos.btnExcel.addEventListener("click", () => {
    if (exportacaoAtual) {
      cancelarExportacao();
      return;
    }
    if (!ultimoResultado || !ultimoResultado.rows.length) return;
    if ((ultimoResultado.paginado || ultimoResultado.limite_direto) && ultimoSql) exportarExcelCompleto(ultimoSql);
    else exportarExcelDaTela();
  });

  window.addEventListener("pagehide", () => {
    if (!navigator.sendBeacon) return;
    const sessao = sessaoAtual();
    if (sessao) navigator.sendBeacon("/api/query/fechar", JSON.stringify({ sessao }));
    for (const andamento of [execucaoAtual, contagemAtual]) {
      if (andamento) navigator.sendBeacon("/api/query/cancelar", JSON.stringify({ id: andamento.id }));
    }
    const atual = exportacaoAtual;
    if (atual && atual.token && !atual.baixando) {
      navigator.sendBeacon("/api/export/cancelar", JSON.stringify({ token: atual.token }));
    }
  });

  function definirDetalheRecolhido(recolhido) {
    elementos.aplicacao.classList.toggle("detail-collapsed", recolhido);
    try { localStorage.setItem("erd_detail_collapsed", recolhido ? "1" : "0"); } catch (_) {}
    setTimeout(() => {
      if (grafo) grafo.resize();
      editor.refresh();
    }, 300);
  }

  elementos.btnFecharDetalhe.addEventListener("click", () => definirDetalheRecolhido(true));
  elementos.btnAbrirDetalhe.addEventListener("click", () => definirDetalheRecolhido(false));
  try {
    if (localStorage.getItem("erd_detail_collapsed") === "1") {
      elementos.aplicacao.classList.add("detail-collapsed");
    }
  } catch (_) {}

  function escaparHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function montarGrafo(dados) {
    ultimosDados = dados;
    const grafoAtual = garantirGrafo();
    const elementosGrafo = [];

    (dados.tables || []).forEach((t) => {
      elementosGrafo.push({
        group: "nodes",
        data: {
          id: t.id,
          height: alturaNo(t),
          table: t,
          _selected: false,
        },
      });
    });

    (dados.relationships || []).forEach((r) => {
      elementosGrafo.push({
        group: "edges",
        data: {
          id: r.id,
          source: r.from_table,
          target: r.to_table,
          label: `${r.from_columns.join(",")}\n${rotuloCardinalidade(r.from_cardinality, r.to_cardinality)}`,
          rel: r,
        },
      });
    });

    grafoAtual.elements().remove();
    grafoAtual.add(elementosGrafo);

    if (elementosGrafo.length === 0) {
      definirSobreposicao("empty");
      return;
    }

    definirSobreposicao(null);
    grafoAtual.layout({
      name: "dagre",
      rankDir: "LR",
      nodeSep: 40,
      rankSep: 90,
      padding: 30,
      animate: false,
    }).run();

    grafoAtual.fit(undefined, 40);
    requestAnimationFrame(() => {
      grafoAtual.resize();
      grafoAtual.forceRender();
    });
  }

  async function carregarMetaEEsquemas(atualizar) {
    definirSobreposicao("loading");
    try {
      const q = atualizar ? "?refresh=1" : "";
      const respostaMeta = await chamarApi(`/api/meta${q}`);
      const m = respostaMeta.meta;
      elementos.meta.textContent =
        `${m.database} @ ${m.host}:${m.port} · ${m.schema_count} esquemas · ${m.table_count} tabelas · lido ${m.fetched_at}`;
      if (m.titulo) {
        document.getElementById("titulo").textContent = m.titulo;
        document.title = m.titulo;
      }
      bancoAtual = m.database || "";
      conexaoAtual = m.conexao || "local";
      aplicarEstadoEscrita(!!m.escrita_ativa, m.escrita_permitida !== false);
      if (atualizar) carregarAutocomplete(true);
      const respostaEsquemas = await chamarApi(`/api/schemas${atualizar ? "?refresh=1" : ""}`);
      listaEsquemas = respostaEsquemas.schemas || [];
      renderizarListaEsquemas(elementos.busca.value);
      definirSobreposicao("empty");
    } catch (erro) {
      elementos.meta.textContent = "Falha ao ler o banco";
      definirSobreposicao("error", String(erro.message || erro));
    }
  }

  async function montarDiagrama(atualizar) {
    const selecao = esquemasSelecionados();
    if (!selecao.length) {
      definirSobreposicao("empty");
      avisar("Marque pelo menos um esquema.");
      return;
    }
    if (selecao.length > 8) {
      const confirmado = await confirmar(
        `Você marcou ${selecao.length} esquemas. O diagrama pode ficar pesado. Continuar?`,
        { titulo: "Montar diagrama", textoOk: "Continuar" }
      );
      if (!confirmado) return;
    }

    mostrarAba("diagrama");
    definirSobreposicao("loading");
    elementos.btnMontar.disabled = true;
    try {
      const parametros = new URLSearchParams();
      parametros.set("schemas", selecao.join(","));
      if (atualizar) parametros.set("refresh", "1");
      const resposta = await chamarApi(`/api/schema?${parametros.toString()}`);
      montarGrafo(resposta.data);
      const n = (resposta.data.tables || []).length;
      if (n === 0) definirSobreposicao("empty");
    } catch (erro) {
      definirSobreposicao("error", String(erro.message || erro));
    } finally {
      elementos.btnMontar.disabled = false;
    }
  }

  elementos.busca.addEventListener("input", () => renderizarListaEsquemas(elementos.busca.value));
  elementos.btnTodos.addEventListener("click", () => {
    elementos.listaEsquemas.querySelectorAll('input[type="checkbox"]').forEach((c) => {
      c.checked = true;
    });
  });
  elementos.btnNenhum.addEventListener("click", () => {
    elementos.listaEsquemas.querySelectorAll('input[type="checkbox"]').forEach((c) => {
      c.checked = false;
    });
  });
  elementos.btnMontar.addEventListener("click", () => montarDiagrama(false));
  elementos.btnAtualizar.addEventListener("click", async () => {
    cacheEsquemaDetalhe.clear();
    await carregarMetaEEsquemas(true);
    if (esquemasSelecionados().length) await montarDiagrama(true);
  });
  elementos.btnEnquadrar.addEventListener("click", () => {
    if (grafo) grafo.fit(undefined, 40);
  });

  // Busca "Ir para tabela..." com sugestoes de esquemas e tabelas do banco conectado.
  // A lista guarda todos os resultados em memória e desenha de 100 em 100 (rolagem e setas pedem mais).
  const cacheEsquemaDetalhe = new Map();
  const TAMANHO_LOTE = 100;
  const MIN_LETRAS_BUSCA_GERAL = 2;
  let sugestoesBusca = [];
  let sugestoesDesenhadas = 0;
  let indiceSugestaoAtiva = -1;
  let temporizadorBusca = null;
  let versaoBusca = 0;

  const ROTULOS_TIPO = { v: "view", m: "view mat." };

  function tipoObjeto(esquema, nome) {
    return (tiposObjetos[esquema] && tiposObjetos[esquema][nome]) || "t";
  }

  function fecharSugestoesTabela() {
    versaoBusca += 1;
    clearTimeout(temporizadorBusca);
    sugestoesBusca = [];
    sugestoesDesenhadas = 0;
    indiceSugestaoAtiva = -1;
    elementos.listaBuscaTabela.classList.remove("aberta");
    elementos.listaBuscaTabela.innerHTML = "";
  }

  function htmlSugestao(it, idx) {
    return `<div class="table-search-item" data-idx="${idx}"><span>${escaparHtml(it.texto)}</span>` +
      `<span class="tipo">${escaparHtml(it.rotulo)}</span></div>`;
  }

  function desenharMaisSugestoes() {
    if (sugestoesDesenhadas >= sugestoesBusca.length) return false;
    const fim = Math.min(sugestoesBusca.length, sugestoesDesenhadas + TAMANHO_LOTE);
    let html = "";
    for (let i = sugestoesDesenhadas; i < fim; i += 1) html += htmlSugestao(sugestoesBusca[i], i);
    const aviso = elementos.listaBuscaTabela.querySelector(".table-search-mais");
    if (aviso) aviso.remove();
    elementos.listaBuscaTabela.insertAdjacentHTML("beforeend", html);
    sugestoesDesenhadas = fim;
    if (fim < sugestoesBusca.length) {
      elementos.listaBuscaTabela.insertAdjacentHTML(
        "beforeend",
        `<div class="table-search-mais">${fim} de ${sugestoesBusca.length} · role para carregar mais</div>`,
      );
    }
    return true;
  }

  function destacarSugestao(novoIndice) {
    if (!sugestoesBusca.length) { indiceSugestaoAtiva = -1; return; }
    let alvo = novoIndice;
    if (alvo < 0) alvo = sugestoesDesenhadas - 1;
    if (alvo >= sugestoesBusca.length) alvo = 0;
    while (alvo >= sugestoesDesenhadas && desenharMaisSugestoes()) { /* desenha o próximo lote */ }
    const anterior = elementos.listaBuscaTabela.querySelector(".table-search-item.ativo");
    if (anterior) anterior.classList.remove("ativo");
    const el = elementos.listaBuscaTabela.querySelector(`.table-search-item[data-idx="${alvo}"]`);
    if (!el) return;
    indiceSugestaoAtiva = alvo;
    el.classList.add("ativo");
    el.scrollIntoView({ block: "nearest" });
  }

  async function obterDetalheTabela(idTabela) {
    const alvoLower = idTabela.toLowerCase();
    const doDiagrama = (ultimosDados?.tables || []).find((t) => t.id.toLowerCase() === alvoLower);
    if (doDiagrama) return { tabela: doDiagrama, relacoes: ultimosDados?.relationships || [] };

    const ponto = idTabela.indexOf(".");
    if (ponto < 0) return null;
    const esquema = idTabela.slice(0, ponto);
    let dadosEsq = cacheEsquemaDetalhe.get(esquema);
    if (!dadosEsq) {
      const resp = await chamarApi(`/api/schema?schemas=${encodeURIComponent(esquema)}`);
      dadosEsq = resp.data;
      cacheEsquemaDetalhe.set(esquema, dadosEsq);
    }
    const tabela = (dadosEsq?.tables || []).find((t) => t.id.toLowerCase() === alvoLower);
    return tabela ? { tabela, relacoes: dadosEsq.relationships || [] } : null;
  }

  async function abrirTabelaPesquisada(texto) {
    const q = (texto || "").trim().toLowerCase();
    if (!q) return;
    fecharSugestoesTabela();
    const abaSqlAtiva = document.getElementById("panel-sql").classList.contains("active");

    if (!abaSqlAtiva && grafo) {
      const achada = grafo.nodes().filter((n) => n.id().toLowerCase() === q);
      const alvo = achada.length ? achada[0] : grafo.nodes().filter((n) => n.id().toLowerCase().includes(q))[0];
      if (alvo) {
        grafo.animate({ center: { eles: alvo }, zoom: Math.max(grafo.zoom(), 1) }, { duration: 300 });
        grafo.nodes().unselect();
        alvo.select();
        mostrarDetalhe(alvo.data("table"));
        return;
      }
    }

    // Na aba Consulta SQL (ou se a tabela nao estiver no diagrama atual), busca metadados e abre o Detalhe sem trocar de aba.
    let idExato = q;
    const cat = await carregarAutocomplete(false);
    if (cat && !q.includes(".")) {
      for (const esq of Object.keys(cat)) {
        const tab = Object.keys(cat[esq] || {}).find((t) => t.toLowerCase() === q || t.toLowerCase().includes(q));
        if (tab) { idExato = `${esq}.${tab}`; break; }
      }
    }
    const real = acharObjetoCatalogo(idExato);
    if (real && real.tipo !== "t") {
      mostrarDetalheObjeto(real.esquema, real.nome);
      return;
    }
    try {
      const detalhe = await obterDetalheTabela(idExato);
      if (detalhe) {
        mostrarDetalhe(detalhe.tabela, detalhe.relacoes);
        return;
      }
    } catch (err) {
      avisar(`Erro ao buscar detalhes da tabela: ${err.message}`);
      return;
    }
    avisar(abaSqlAtiva ? "Tabela não encontrada no banco conectado." : "Tabela não encontrada no diagrama atual.");
  }

  // {esquema, nome, tipo} do catálogo para "esquema.nome" (sem diferenciar maiúsculas).
  function acharObjetoCatalogo(id) {
    if (!catalogo || !id) return null;
    const ponto = id.indexOf(".");
    if (ponto < 0) return null;
    const esqDig = id.slice(0, ponto).toLowerCase();
    const nomeDig = id.slice(ponto + 1).toLowerCase();
    const esquema = Object.keys(catalogo).find((e) => e.toLowerCase() === esqDig);
    if (!esquema) return null;
    const nome = Object.keys(catalogo[esquema] || {}).find((t) => t.toLowerCase() === nomeDig);
    return nome ? { esquema, nome, tipo: tipoObjeto(esquema, nome) } : null;
  }

  function ordenarPorInicio(lista, termo, chave) {
    const comeca = [];
    const contem = [];
    for (const item of lista) {
      const texto = chave(item).toLowerCase();
      if (!termo || texto.startsWith(termo)) comeca.push(item);
      else if (texto.includes(termo)) contem.push(item);
    }
    const porNome = (a, b) => chave(a).localeCompare(chave(b));
    return comeca.sort(porNome).concat(contem.sort(porNome));
  }

  function itemObjeto(esquema, nome) {
    const tipo = tipoObjeto(esquema, nome);
    return { tipo: tipo === "t" ? "tabela" : "view", texto: `${esquema}.${nome}`, rotulo: ROTULOS_TIPO[tipo] || "tabela" };
  }

  function montarSugestoes(cat, valor) {
    const ponto = valor.indexOf(".");
    const itens = [];
    if (ponto < 0) {
      const termo = valor.toLowerCase();
      for (const esq of ordenarPorInicio(Object.keys(cat), termo, (e) => e)) {
        itens.push({ tipo: "esquema", texto: esq, rotulo: `${Object.keys(cat[esq] || {}).length} obj.` });
      }
      // Com 2+ letras, procura também o nome da tabela/view em todos os esquemas.
      if (termo.length >= MIN_LETRAS_BUSCA_GERAL) {
        const achados = [];
        for (const esq of Object.keys(cat)) {
          for (const nome of Object.keys(cat[esq] || {})) {
            if (nome.toLowerCase().includes(termo)) achados.push([esq, nome]);
          }
        }
        for (const [esq, nome] of ordenarPorInicio(achados, termo, (a) => a[1])) itens.push(itemObjeto(esq, nome));
      }
      return itens;
    }
    const esqDig = valor.slice(0, ponto).toLowerCase();
    const tabDig = valor.slice(ponto + 1).toLowerCase();
    const esqReal = Object.keys(cat).find((e) => e.toLowerCase() === esqDig);
    if (!esqReal) return itens;
    for (const nome of ordenarPorInicio(Object.keys(cat[esqReal] || {}), tabDig, (t) => t)) {
      itens.push(itemObjeto(esqReal, nome));
    }
    return itens;
  }

  async function atualizarSugestoesTabela() {
    clearTimeout(temporizadorBusca);
    const versao = ++versaoBusca;
    const cat = await carregarAutocomplete(false);
    if (versao !== versaoBusca) return;
    if (!cat) { fecharSugestoesTabela(); return; }
    const itens = montarSugestoes(cat, elementos.buscaTabela.value.trim());
    if (!itens.length) { fecharSugestoesTabela(); return; }
    sugestoesBusca = itens;
    sugestoesDesenhadas = 0;
    indiceSugestaoAtiva = -1;
    elementos.listaBuscaTabela.innerHTML = "";
    elementos.listaBuscaTabela.scrollTop = 0;
    desenharMaisSugestoes();
    elementos.listaBuscaTabela.classList.add("aberta");
  }

  function agendarSugestoesTabela() {
    clearTimeout(temporizadorBusca);
    temporizadorBusca = setTimeout(atualizarSugestoesTabela, 80);
  }

  function selecionarSugestao(item) {
    if (!item) return;
    if (item.tipo === "esquema") {
      elementos.buscaTabela.value = `${item.texto}.`;
      elementos.buscaTabela.focus();
      atualizarSugestoesTabela();
      return;
    }
    elementos.buscaTabela.value = item.texto;
    abrirTabelaPesquisada(item.texto);
  }

  elementos.listaBuscaTabela.addEventListener("scroll", () => {
    const lista = elementos.listaBuscaTabela;
    if (lista.scrollTop + lista.clientHeight >= lista.scrollHeight - 40) desenharMaisSugestoes();
  });
  elementos.buscaTabela.addEventListener("input", agendarSugestoesTabela);
  elementos.buscaTabela.addEventListener("focus", () => {
    if (elementos.buscaTabela.value.trim() || !elementos.listaBuscaTabela.classList.contains("aberta")) {
      atualizarSugestoesTabela();
    }
  });
  elementos.buscaTabela.addEventListener("keydown", (e) => {
    const aberta = elementos.listaBuscaTabela.classList.contains("aberta");
    if (e.key === "ArrowDown" && aberta) {
      e.preventDefault();
      destacarSugestao(indiceSugestaoAtiva + 1);
      return;
    }
    if (e.key === "ArrowUp" && aberta) {
      e.preventDefault();
      destacarSugestao(indiceSugestaoAtiva - 1);
      return;
    }
    if (e.key === "Escape" && aberta) {
      fecharSugestoesTabela();
      return;
    }
    if (e.key === "Enter") {
      e.preventDefault();
      if (aberta && indiceSugestaoAtiva >= 0 && sugestoesBusca[indiceSugestaoAtiva]) {
        selecionarSugestao(sugestoesBusca[indiceSugestaoAtiva]);
        return;
      }
      abrirTabelaPesquisada(elementos.buscaTabela.value);
    }
  });
  elementos.listaBuscaTabela.addEventListener("mousedown", (e) => {
    const itemEl = e.target.closest(".table-search-item");
    if (!itemEl) return;
    e.preventDefault();
    selecionarSugestao(sugestoesBusca[Number(itemEl.dataset.idx)]);
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".table-search-wrap")) fecharSugestoesTabela();
  });

  // ---------- Consulta Nuvem: conexões salvas e troca entre banco local / nuvem ----------

  let statusNuvem = null;
  let bancoAtual = "";
  let conexaoAtual = "local";
  let escritaAtiva = false;

  async function enviarJson(caminho, dados) {
    const resposta = await fetch(caminho, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dados || {}),
    });
    const corpoJson = await resposta.json().catch(() => ({}));
    if (!resposta.ok || corpoJson.ok === false) throw new Error(corpoJson.error || `HTTP ${resposta.status}`);
    return corpoJson;
  }

  function atualizarFaixaEscrita() {
    const onde = conexaoAtual === "nuvem" ? " (nuvem)" : "";
    elementos.faixaEscrita.className = escritaAtiva ? "escrita" : "leitura";
    elementos.faixaEscrita.textContent = escritaAtiva
      ? `ESCRITA ATIVA - UPDATE/DELETE/INSERT/DDL são efetivados na hora no banco ${bancoAtual}${onde}`
      : `Somente consultas - banco ${bancoAtual}${onde}`;
  }

  function aplicarEstadoEscrita(ativa, permitida) {
    escritaAtiva = ativa;
    const botao = elementos.btnEscrita;
    botao.textContent = ativa ? "Desativar escrita" : "Ativar escrita";
    botao.classList.toggle("escrita-ativa", ativa);
    botao.disabled = !permitida && !ativa;
    botao.title = !permitida
      ? "Escrita bloqueada pela configuração do projeto (PERMITIR_ESCRITA=false no .env)"
      : ativa
        ? "Voltar a somente consultas"
        : "Permitir UPDATE/DELETE/INSERT/DDL nesta conexão";
    atualizarFaixaEscrita();
  }

  function mostrarAvisoConexao(texto) {
    if (!texto) return;
    let aviso = document.getElementById("aviso-conexao");
    if (!aviso) {
      aviso = document.createElement("div");
      aviso.id = "aviso-conexao";
      aviso.className = "aviso-conexao";
      aviso.setAttribute("role", "alert");
      document.body.appendChild(aviso);
    }
    aviso.innerHTML = "";
    const mensagem = document.createElement("span");
    mensagem.textContent = texto;
    const fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "secondary";
    fechar.textContent = "Fechar";
    fechar.addEventListener("click", () => aviso.remove());
    aviso.append(mensagem, fechar);
  }

  function aplicarStatusNuvem(s) {
    statusNuvem = s;
    const ativa = !!s.ativa;
    const dados = s.ativa_dados || {};
    conexaoAtual = ativa ? "nuvem" : "local";
    elementos.btnAbrirNuvem.classList.toggle("nuvem-ativa", ativa);
    elementos.btnNuvem.classList.toggle("nuvem-ativa", ativa);
    elementos.seloConexao.classList.toggle("nuvem", ativa);
    elementos.seloConexao.textContent = ativa ? `Nuvem: ${dados.nome || dados.banco || ""}` : "Banco local";
    elementos.seloConexao.title = ativa
      ? `Banco na nuvem: ${dados.banco}@${dados.host}:${dados.porta}`
      : "Banco local desta máquina";
    aplicarEstadoEscrita(!!s.escrita_ativa, !!s.escrita_permitida);
    if (!elementos.painelConexoes.hidden) renderizarPainelConexoes();
    mostrarAvisoConexao(s.aviso);
  }

  async function carregarStatusNuvem() {
    try {
      const resposta = await chamarApi("/api/nuvem/status");
      aplicarStatusNuvem(resposta.data);
    } catch (_) {
      /* sem o status, a tela continua no banco local */
    }
  }

  // ----- painel "Abrir banco nuvem": banco local, conexões salvas, adicionar nova -----

  function itemPainel(texto, detalhe, emUso, aoClicar) {
    const item = document.createElement("div");
    item.className = `conexao-item${emUso ? " em-uso" : ""}`;
    const escolher = document.createElement("button");
    escolher.type = "button";
    escolher.className = "conexao-escolher";
    escolher.setAttribute("role", "menuitem");
    escolher.title = emUso ? "Banco em uso nesta tela" : "Abrir este banco";
    const nome = document.createElement("span");
    nome.className = "conexao-nome";
    nome.textContent = (emUso ? "● " : "") + texto;
    escolher.appendChild(nome);
    if (detalhe) {
      const sub = document.createElement("span");
      sub.className = "conexao-detalhe";
      sub.textContent = detalhe;
      escolher.appendChild(sub);
    }
    escolher.addEventListener("click", aoClicar);
    item.appendChild(escolher);
    return item;
  }

  function botaoPainel(texto, titulo, aoClicar, desabilitado) {
    const botao = document.createElement("button");
    botao.type = "button";
    botao.className = "secondary conexao-acao";
    botao.textContent = texto;
    botao.title = titulo;
    botao.disabled = !!desabilitado;
    botao.addEventListener("click", (e) => {
      e.stopPropagation();
      aoClicar();
    });
    return botao;
  }

  function renderizarPainelConexoes() {
    const s = statusNuvem || { conexoes: [] };
    const painel = elementos.painelConexoes;
    painel.innerHTML = "";
    painel.appendChild(itemPainel("Banco local", "banco desta máquina", !s.ativa, () => escolherConexao(null)));
    const conexoes = s.conexoes || [];
    if (conexoes.length) {
      const titulo = document.createElement("div");
      titulo.className = "conexoes-titulo";
      titulo.textContent = "Conexões salvas";
      painel.appendChild(titulo);
    }
    for (const c of conexoes) {
      const emUso = s.conexao_ativa === c.id;
      const item = itemPainel(c.nome, `${c.banco}@${c.host}:${c.porta}`, emUso, () => escolherConexao(c));
      const motivo = emUso ? "Volte ao banco local para alterar esta conexão" : "";
      item.appendChild(botaoPainel("Editar", motivo || "Editar esta conexão", () => abrirModalNuvem(c), emUso));
      item.appendChild(botaoPainel("Excluir", motivo || "Excluir esta conexão", () => excluirConexao(c), emUso));
      painel.appendChild(item);
    }
    const adicionar = document.createElement("button");
    adicionar.type = "button";
    adicionar.className = "conexao-adicionar";
    adicionar.textContent = "+ Adicionar nova conexão";
    adicionar.addEventListener("click", () => abrirModalNuvem(null));
    painel.appendChild(adicionar);
  }

  function abrirPainelConexoes() {
    renderizarPainelConexoes();
    elementos.painelConexoes.hidden = false;
    elementos.btnAbrirNuvem.setAttribute("aria-expanded", "true");
    carregarStatusNuvem();
  }

  function fecharPainelConexoes() {
    elementos.painelConexoes.hidden = true;
    elementos.btnAbrirNuvem.setAttribute("aria-expanded", "false");
  }

  async function escolherConexao(conexao) {
    const s = statusNuvem || {};
    const alvo = conexao ? conexao.id : "local";
    if (alvo === (s.conexao_ativa || "local")) {
      fecharPainelConexoes();
      return;
    }
    const pergunta = conexao
      ? `Abrir o banco na nuvem "${conexao.nome}" (${conexao.banco}@${conexao.host})?\n\n` +
        "A tela do banco atual será fechada. Clique em Cancelar para continuar onde está."
      : "Voltar ao banco local?\n\nA tela do banco na nuvem será fechada.";
    if (!(await confirmar(pergunta, { titulo: "Abrir banco", textoOk: "Abrir" }))) return;
    fecharPainelConexoes();
    const botao = elementos.btnAbrirNuvem;
    botao.disabled = true;
    botao.textContent = conexao ? "Conectando…" : "Voltando…";
    try {
      const resposta = await enviarJson("/api/nuvem/ativar", { id: alvo });
      aplicarStatusNuvem(resposta.data);
      await trocarDeBanco();
    } catch (erro) {
      avisar(`Não foi possível trocar de banco:\n${erro.message || erro}`);
      await carregarStatusNuvem();
    } finally {
      botao.disabled = false;
      botao.textContent = "Abrir banco nuvem";
    }
  }

  async function excluirConexao(conexao) {
    const confirmado = await confirmar(
      `Excluir a conexão "${conexao.nome}" (${conexao.banco}@${conexao.host})?\n\nA senha salva também será apagada.`,
      { titulo: "Excluir conexão", textoOk: "Excluir", perigo: true }
    );
    if (!confirmado) return;
    try {
      const resposta = await enviarJson("/api/nuvem/excluir", { id: conexao.id });
      aplicarStatusNuvem(resposta.data);
    } catch (erro) {
      avisar(String(erro.message || erro));
    }
  }

  // ----- modal de conexão (nova ou edição) -----

  function mostrarSituacaoNuvem(texto, tipo) {
    elementos.situacaoNuvem.textContent = texto || "";
    elementos.situacaoNuvem.className = `nuvem-status${tipo ? ` ${tipo}` : ""}`;
  }

  function abrirModalNuvem(conexao) {
    fecharPainelConexoes();
    const s = statusNuvem || {};
    const base = conexao || s.preenchimento || {};
    const campos = elementos.formNuvem.elements;
    campos.id.value = conexao ? conexao.id : "";
    campos.nome.value = conexao ? conexao.nome : "";
    campos.host.value = base.host || "";
    campos.porta.value = base.porta || "5432";
    campos.banco.value = base.banco || "";
    campos.usuario.value = base.usuario || "";
    campos.sslmode.value = base.sslmode || "require";
    campos.senha.value = "";
    campos.senha.placeholder = base.tem_senha ? "mantida a salva (deixe em branco)" : "";
    elementos.tituloModalNuvem.textContent = conexao
      ? `Consulta Nuvem: editar "${conexao.nome}"`
      : "Consulta Nuvem: nova conexão PostgreSQL";
    mostrarSituacaoNuvem("", "");
    limparValidacaoNuvem();
    travarModalNuvem(false);
    elementos.modalNuvem.hidden = false;
    (conexao ? campos.nome : campos.host).focus();
  }

  function fecharModalNuvem() {
    elementos.modalNuvem.hidden = true;
    elementos.formNuvem.elements.senha.value = "";
  }

  function dadosFormNuvem() {
    const campos = elementos.formNuvem.elements;
    return {
      id: campos.id.value,
      nome: campos.nome.value.trim(),
      host: campos.host.value.trim(),
      porta: campos.porta.value.trim(),
      banco: campos.banco.value.trim(),
      usuario: campos.usuario.value.trim(),
      senha: campos.senha.value,
      sslmode: campos.sslmode.value,
    };
  }

  function travarModalNuvem(travar) {
    elementos.btnNuvemTestar.disabled = travar;
    elementos.btnNuvemSalvar.disabled = travar;
  }

  // Validação na própria tela (o form tem novalidate): sem o balão nativo do navegador.
  const CAMPOS_OBRIGATORIOS_NUVEM = [["host", "Host"], ["banco", "Banco"], ["usuario", "Usuário"]];

  function limparValidacaoNuvem() {
    elementos.formNuvem.querySelectorAll(".campo-invalido").forEach((campo) => campo.classList.remove("campo-invalido"));
  }

  function marcarCampoInvalido(campo, mensagem) {
    campo.classList.add("campo-invalido");
    mostrarSituacaoNuvem(mensagem, "erro");
    campo.focus();
    return false;
  }

  function validarFormNuvem() {
    limparValidacaoNuvem();
    const campos = elementos.formNuvem.elements;
    for (const [nome, rotulo] of CAMPOS_OBRIGATORIOS_NUVEM) {
      if (!campos[nome].value.trim()) return marcarCampoInvalido(campos[nome], `Preencha o campo ${rotulo}.`);
    }
    const porta = campos.porta.value.trim();
    if (campos.porta.validity.badInput || (porta && !/^\d+$/.test(porta)) || (porta && (+porta < 1 || +porta > 65535))) {
      return marcarCampoInvalido(campos.porta, "Porta deve ser um número entre 1 e 65535.");
    }
    return true;
  }

  async function testarNuvem() {
    if (!validarFormNuvem()) return;
    travarModalNuvem(true);
    mostrarSituacaoNuvem("Testando conexão…", "");
    try {
      const r = (await enviarJson("/api/nuvem/testar", dadosFormNuvem())).data;
      mostrarSituacaoNuvem(`Conexão OK: banco ${r.banco}, usuário ${r.usuario}, PostgreSQL ${r.versao}.`, "ok");
    } catch (erro) {
      mostrarSituacaoNuvem(String(erro.message || erro), "erro");
    } finally {
      travarModalNuvem(false);
    }
  }

  async function salvarNuvem(evento) {
    evento.preventDefault();
    if (!validarFormNuvem()) return;
    travarModalNuvem(true);
    mostrarSituacaoNuvem("Testando e salvando…", "");
    try {
      const dados = dadosFormNuvem();
      await enviarJson("/api/nuvem/testar", dados);
      const resposta = await enviarJson("/api/nuvem/salvar", dados);
      aplicarStatusNuvem(resposta.data);
      fecharModalNuvem();
      abrirPainelConexoes();
    } catch (erro) {
      mostrarSituacaoNuvem(String(erro.message || erro), "erro");
    } finally {
      travarModalNuvem(false);
    }
  }

  async function trocarDeBanco() {
    versaoBanco += 1;
    catalogo = null;
    carregandoCatalogo = null;
    tiposObjetos = {};
    indexarFuncoes([]);
    ultimosDados = null;
    cacheEsquemaDetalhe.clear();
    limparCatalogoLateral();
    fecharSugestoesTabela();
    elementos.buscaTabela.value = "";
    if (grafo) grafo.elements().remove();
    listaEsquemas = [];
    elementos.listaEsquemas.innerHTML = "";
    cancelarExecucaoAtual();
    cancelarContagem();
    encerrarGrade();
    ultimoResultado = null;
    habilitarExcel(false);
    elementos.btnCsv.disabled = true;
    elementos.sqlSituacao.textContent = "";
    elementos.sqlResultado.innerHTML =
      '<p class="muted">Escreva uma consulta e clique em Executar, ou use <strong>Ver dados</strong> no detalhe de uma tabela.</p>';
    elementos.detalhe.innerHTML =
      '<p style="color:var(--muted); font-size:13px;">Clique em uma tabela no diagrama para ver colunas, PK e FK.</p>';
    mostrarAba("diagrama");
    await carregarMetaEEsquemas(true);
  }

  async function alternarEscrita() {
    const ligar = !escritaAtiva;
    if (ligar) {
      const onde = conexaoAtual === "nuvem"
        ? `banco REAL na nuvem (${bancoAtual})`
        : `banco ${bancoAtual}`;
      const confirmado = await confirmar(
        `Permitir alterações no ${onde}?\n\nUPDATE/DELETE/INSERT/DDL serão efetivados na hora.`,
        { titulo: "Ativar escrita", textoOk: "Permitir alterações", perigo: true }
      );
      if (!confirmado) return;
    }
    elementos.btnEscrita.disabled = true;
    try {
      const resposta = await enviarJson("/api/escrita", { ativa: ligar });
      invalidarSessaoGrade("O modo de escrita mudou");
      aplicarStatusNuvem(resposta.data);
    } catch (erro) {
      avisar(String(erro.message || erro));
      await carregarStatusNuvem();
    }
  }

  elementos.btnNuvem.addEventListener("click", () => {
    const s = statusNuvem || {};
    if ((s.conexoes || []).length) abrirPainelConexoes();
    else abrirModalNuvem(null);
  });
  elementos.btnAbrirNuvem.addEventListener("click", (e) => {
    e.stopPropagation();
    if (elementos.painelConexoes.hidden) abrirPainelConexoes();
    else fecharPainelConexoes();
  });
  document.addEventListener("click", (e) => {
    if (!elementos.painelConexoes.hidden && !e.target.closest(".conexoes-wrap")) fecharPainelConexoes();
  });
  elementos.btnEscrita.addEventListener("click", alternarEscrita);
  elementos.btnNuvemTestar.addEventListener("click", testarNuvem);
  elementos.btnNuvemCancelar.addEventListener("click", fecharModalNuvem);
  elementos.formNuvem.addEventListener("submit", salvarNuvem);
  elementos.formNuvem.addEventListener("input", (e) => {
    if (e.target.classList && e.target.classList.contains("campo-invalido")) e.target.classList.remove("campo-invalido");
  });
  elementos.modalNuvem.addEventListener("mousedown", (e) => {
    if (e.target === elementos.modalNuvem) fecharModalNuvem();
  });
  // Anotação: uma só, texto simples guardado apenas no textarea (memória da página).
  // Atualizar não recarrega a página, então mantém o texto; F5 apaga de propósito (nada em storage).
  const anotacao = {
    botao: document.getElementById("btn-anotacao"),
    painel: document.getElementById("painel-anotacao"),
    barra: document.querySelector("#painel-anotacao .anotacao-barra"),
    texto: document.getElementById("texto-anotacao"),
    btnMinimizar: document.getElementById("btn-anotacao-minimizar"),
    btnExcluir: document.getElementById("btn-anotacao-excluir"),
    posicionada: false,
    arraste: null,
  };
  const MARGEM_ANOTACAO = 120;

  function atualizarBotaoAnotacao() {
    const aberta = !anotacao.painel.hidden;
    const temTexto = anotacao.texto.value.length > 0;
    anotacao.botao.setAttribute("aria-expanded", aberta ? "true" : "false");
    anotacao.botao.classList.toggle("com-texto", temTexto && !aberta);
    anotacao.botao.title = aberta
      ? "Minimizar a anotação (o texto continua guardado)"
      : temTexto
        ? "Abrir anotação"
        : "Abrir anotação (texto simples; some ao recarregar a página com F5)";
  }

  function posicionarAnotacaoInicial() {
    const area = document.querySelector("aside").getBoundingClientRect();
    const topo = Math.round(anotacao.botao.closest(".aside-titulo").getBoundingClientRect().bottom + 6);
    const painel = anotacao.painel;
    painel.style.left = `${Math.round(area.left)}px`;
    painel.style.top = `${topo}px`;
    painel.style.width = `${Math.max(220, Math.round(area.width))}px`;
    painel.style.height = `${Math.max(140, Math.round((area.bottom - topo) * 0.6))}px`;
    anotacao.posicionada = true;
  }

  // Mantém a barra de título alcançável e o painel dentro da janela.
  function limitarAnotacaoNaJanela() {
    const painel = anotacao.painel;
    if (painel.hidden) return;
    const largura = Math.min(painel.offsetWidth, window.innerWidth);
    const altura = Math.min(painel.offsetHeight, window.innerHeight);
    if (painel.offsetWidth > window.innerWidth) painel.style.width = `${largura}px`;
    if (painel.offsetHeight > window.innerHeight) painel.style.height = `${altura}px`;
    const esquerda = Math.min(Math.max(painel.offsetLeft, MARGEM_ANOTACAO - largura), window.innerWidth - MARGEM_ANOTACAO);
    const topo = Math.min(Math.max(painel.offsetTop, 0), window.innerHeight - MARGEM_ANOTACAO);
    painel.style.left = `${esquerda}px`;
    painel.style.top = `${topo}px`;
  }

  function abrirAnotacao() {
    anotacao.painel.hidden = false;
    if (!anotacao.posicionada) posicionarAnotacaoInicial();
    limitarAnotacaoNaJanela();
    atualizarBotaoAnotacao();
    anotacao.texto.focus({ preventScroll: true });
  }

  function minimizarAnotacao() {
    anotacao.painel.hidden = true;
    atualizarBotaoAnotacao();
  }

  function alternarAnotacao() {
    if (anotacao.painel.hidden) abrirAnotacao();
    else minimizarAnotacao();
  }

  async function excluirAnotacao() {
    if (anotacao.texto.value) {
      const confirmado = await confirmar("Excluir a anotação? O texto será apagado.", {
        titulo: "Excluir anotação",
        textoOk: "Excluir",
        perigo: true,
      });
      if (!confirmado) return;
    }
    anotacao.texto.value = "";
    minimizarAnotacao();
  }

  function moverAnotacao(e) {
    const arraste = anotacao.arraste;
    if (!arraste || e.pointerId !== arraste.ponteiro) return;
    anotacao.painel.style.left = `${arraste.esquerda + e.clientX - arraste.x}px`;
    anotacao.painel.style.top = `${arraste.topo + e.clientY - arraste.y}px`;
    limitarAnotacaoNaJanela();
  }

  function soltarAnotacao(e) {
    const arraste = anotacao.arraste;
    if (!arraste || e.pointerId !== arraste.ponteiro) return;
    anotacao.arraste = null;
    document.body.classList.remove("movendo-anotacao");
    if (anotacao.barra.hasPointerCapture(e.pointerId)) anotacao.barra.releasePointerCapture(e.pointerId);
  }

  anotacao.texto.value = "";
  anotacao.botao.addEventListener("click", alternarAnotacao);
  anotacao.btnMinimizar.addEventListener("click", minimizarAnotacao);
  anotacao.btnExcluir.addEventListener("click", excluirAnotacao);
  anotacao.texto.addEventListener("input", atualizarBotaoAnotacao);
  anotacao.barra.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || e.target.closest("button")) return;
    e.preventDefault();
    anotacao.arraste = {
      ponteiro: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      esquerda: anotacao.painel.offsetLeft,
      topo: anotacao.painel.offsetTop,
    };
    anotacao.barra.setPointerCapture(e.pointerId);
    document.body.classList.add("movendo-anotacao");
  });
  anotacao.barra.addEventListener("pointermove", moverAnotacao);
  anotacao.barra.addEventListener("pointerup", soltarAnotacao);
  anotacao.barra.addEventListener("pointercancel", soltarAnotacao);
  window.addEventListener("resize", limitarAnotacaoNaJanela);

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!elementos.modalNuvem.hidden) fecharModalNuvem();
    else if (!elementos.painelConexoes.hidden) fecharPainelConexoes();
  });

  carregarStatusNuvem();
  carregarMetaEEsquemas(false);
})();
