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

  const el = {
    meta: document.getElementById("meta"),
    schemaList: document.getElementById("schema-list"),
    search: document.getElementById("search"),
    tableSearch: document.getElementById("table-search"),
    detail: document.getElementById("detail-body"),
    empty: document.getElementById("empty"),
    loading: document.getElementById("loading"),
    error: document.getElementById("error"),
    btnLoad: document.getElementById("btn-load"),
    btnRefresh: document.getElementById("btn-refresh"),
    btnFit: document.getElementById("btn-fit"),
    btnAll: document.getElementById("btn-all"),
    btnNone: document.getElementById("btn-none"),
    tabs: document.querySelectorAll("header .tab"),
    panels: document.querySelectorAll("#canvas-wrap .panel"),
    sqlText: document.getElementById("sql-text"),
    sqlResult: document.getElementById("sql-result"),
    sqlStatus: document.getElementById("sql-status"),
    btnRun: document.getElementById("btn-run"),
    btnXlsx: document.getElementById("btn-xlsx"),
    btnCsv: document.getElementById("btn-csv"),
    app: document.getElementById("app"),
    btnCloseDetail: document.getElementById("btn-close-detail"),
    btnOpenDetail: document.getElementById("btn-open-detail"),
  };

  let lastResult = null;

  let schemas = [];
  let lastData = null;
  let cy = null;

  function setOverlay(which, message) {
    el.empty.classList.toggle("visible", which === "empty");
    el.loading.classList.toggle("visible", which === "loading");
    el.error.classList.toggle("visible", which === "error");
    if (which === "error") el.error.textContent = message || "Erro";
    else el.error.textContent = "";
  }

  async function api(path) {
    const res = await fetch(path);
    const json = await res.json();
    if (!res.ok || json.ok === false) {
      throw new Error(json.error || `HTTP ${res.status}`);
    }
    return json;
  }

  function selectedSchemas() {
    return Array.from(el.schemaList.querySelectorAll('input[type="checkbox"]:checked'))
      .map((c) => c.value);
  }

  function renderSchemaList(filterText) {
    const q = (filterText || "").trim().toLowerCase();
    const selected = new Set(selectedSchemas());
    el.schemaList.innerHTML = "";
    schemas
      .filter((s) => !q || s.name.toLowerCase().includes(q))
      .forEach((s) => {
        const label = document.createElement("label");
        label.className = "schema-item";
        const cb = document.createElement("input");
        cb.type = "checkbox";
        cb.value = s.name;
        cb.checked = selected.has(s.name);
        const name = document.createElement("span");
        name.textContent = s.name;
        const count = document.createElement("span");
        count.className = "count";
        count.textContent = `${s.table_count} tab.`;
        label.append(cb, name, count);
        el.schemaList.appendChild(label);
      });
  }

  const CARD_WIDTH = 300;

  function nodeHeight(table) {
    const cols = table.columns || [];
    // Cabecalho + cada coluna (altura generosa para nomes/tipos longos que quebram linha)
    let h = 40;
    cols.forEach((c) => {
      const nameLen = (c.name || "").length;
      const typeLen = (c.type || "").length;
      const wraps = Math.ceil(Math.max(nameLen, typeLen) / 28);
      h += 16 + Math.max(0, wraps - 1) * 12;
      if (c.fk) h += 14;
    });
    return Math.max(56, h);
  }

  function cardHtml(data) {
    const table = data.table;
    if (!table) return "";
    const cols = table.columns || [];
    const rows = cols
      .map((c) => {
        let tag = "";
        let rowClass = "erd-row";
        if (c.pk && c.fk) {
          tag = '<span class="tag pk">PK</span><span class="tag fk">FK</span>';
          rowClass += " pk fk";
        } else if (c.pk) {
          tag = '<span class="tag pk">PK</span>';
          rowClass += " pk";
        } else if (c.fk) {
          tag = '<span class="tag fk">FK</span>';
          rowClass += " fk";
        }
        const ref = c.fk
          ? `<div class="fk-ref">→ ${escapeHtml(c.fk.ref_table)}.${escapeHtml(c.fk.ref_column || "?")}</div>`
          : "";
        return `<div class="${rowClass}">
          <span class="tag">${tag}</span>
          <span class="col-name">${escapeHtml(c.name)}</span>
          <span class="col-type">${escapeHtml(c.type)}</span>
        </div>${ref}`;
      })
      .join("");
    const selected = data._selected ? " selected" : "";
    return `<div class="erd-card${selected}">
      <div class="erd-head">${escapeHtml(table.id)}</div>
      <div class="erd-cols">${rows}</div>
    </div>`;
  }

  function cardinalityLabel(fromCard, toCard) {
    const fromMap = {
      zero_or_many: "0..*",
      one_or_many: "1..*",
    };
    const toMap = {
      one_and_only_one: "1",
      one: "1",
    };
    return `${fromMap[fromCard] || fromCard}  →  ${toMap[toCard] || toCard}`;
  }

  function ensureCy() {
    if (cy) return cy;
    cy = cytoscape({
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
            width: CARD_WIDTH,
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
            "control-point-step-size": (ele) =>
              Math.max(CARD_WIDTH, Number(ele.source().data("height")) || 0) * 0.75,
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

    if (typeof cy.nodeHtmlLabel === "function") {
      cy.nodeHtmlLabel([
        {
          query: "node",
          halign: "center",
          valign: "center",
          halignBox: "center",
          valignBox: "center",
          tpl: cardHtml,
        },
      ]);
    }

    cy.on("tap", "node", (evt) => {
      const node = evt.target;
      cy.batch(() => {
        cy.nodes().forEach((n) => {
          n.data("_selected", n.id() === node.id());
        });
      });
      showDetail(node.data("table"));
    });

    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        cy.batch(() => {
          cy.nodes().forEach((n) => n.data("_selected", false));
        });
        el.detail.innerHTML =
          '<p style="color:var(--muted); font-size:13px;">Clique em uma tabela no diagrama para ver colunas, PK e FK.</p>';
      }
    });

    return cy;
  }

  function showDetail(table) {
    if (!table) return;
    setDetailCollapsed(false);
    const items = (table.columns || [])
      .map((c) => {
        const tags = [];
        if (c.pk) tags.push('<span class="tag pk">PK</span>');
        if (c.fk) tags.push('<span class="tag fk">FK</span>');
        const ref = c.fk
          ? `<div class="ref">→ ${escapeHtml(c.fk.ref_table)}.${escapeHtml(c.fk.ref_column || "?")} <span style="color:var(--muted)">(${escapeHtml(c.fk.constraint)})</span></div>`
          : "";
        return `<div class="col-item">
          <div class="col-top">
            ${tags.join("")}
            <span class="col-name">${escapeHtml(c.name)}</span>
            <span class="col-type">${escapeHtml(c.type)}</span>
            <span class="col-null">${c.nullable ? "NULL" : "NOT NULL"}</span>
          </div>
          ${ref}
        </div>`;
      })
      .join("");

    const rels = (lastData?.relationships || [])
      .filter((r) => r.from_table === table.id || r.to_table === table.id)
      .map((r) => {
        const dir = r.from_table === table.id ? "sai" : "entra";
        return `<li><strong>${dir}</strong>: ${escapeHtml(r.from_table)}.${escapeHtml(r.from_columns.join(","))}
          → ${escapeHtml(r.to_table)}.${escapeHtml(r.to_columns.join(","))}
          <span style="color:var(--muted)">(${cardinalityLabel(r.from_cardinality, r.to_cardinality)})</span></li>`;
      })
      .join("");

    el.detail.innerHTML = `
      <div class="title">${escapeHtml(table.id)}</div>
      <button type="button" id="btn-preview" style="margin-bottom:10px;">Ver dados (primeiras 100 linhas)</button>
      <div style="color:var(--muted); margin-bottom:10px;">${(table.columns || []).length} colunas · ${(table.pk || []).length ? "PK: " + escapeHtml(table.pk.join(", ")) : "sem PK"}</div>
      <div class="col-list">${items}</div>
      <h2 style="margin-top:16px;">Conexões</h2>
      ${rels ? `<ul style="padding-left:18px; margin:0; line-height:1.6;">${rels}</ul>` : "<p style='color:var(--muted)'>Sem FKs neste recorte.</p>"}
    `;
    document.getElementById("btn-preview").addEventListener("click", () => previewTable(table.id));
  }

  // ---------- Abas e consulta de dados ----------

  function showTab(name) {
    el.tabs.forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
    el.panels.forEach((p) => p.classList.toggle("active", p.id === `panel-${name}`));
    if (name === "diagrama" && cy) cy.resize();
    if (name === "sql") {
      editor.refresh();
      editor.focus();
      loadAutocomplete(false);
    }
  }

  // ---------- Editor SQL com autocomplete (esquema., tabela/apelido.) ----------

  // {esquema: {tabela: [[coluna, tipo], ...]}}
  let catalogo = null;
  let carregandoCatalogo = null;

  async function loadAutocomplete(refresh) {
    if (catalogo && !refresh) return catalogo;
    if (carregandoCatalogo && !refresh) return carregandoCatalogo;
    carregandoCatalogo = api(`/api/autocomplete${refresh ? "?refresh=1" : ""}`)
      .then((res) => {
        catalogo = res.data || {};
        return catalogo;
      })
      .catch(() => {
        catalogo = catalogo || {};
        return catalogo;
      })
      .finally(() => {
        carregandoCatalogo = null;
      });
    return carregandoCatalogo;
  }

  const SQL_KEYWORDS = (
    "SELECT FROM WHERE AND OR NOT IN IS NULL LIKE ILIKE BETWEEN EXISTS JOIN LEFT RIGHT INNER FULL OUTER CROSS ON USING " +
    "GROUP BY ORDER ASC DESC HAVING LIMIT OFFSET DISTINCT AS CASE WHEN THEN ELSE END UNION ALL INTERSECT EXCEPT WITH " +
    "INSERT INTO VALUES UPDATE SET DELETE RETURNING CREATE TABLE ALTER DROP INDEX VIEW TRUNCATE BEGIN COMMIT ROLLBACK " +
    "EXPLAIN ANALYZE COUNT SUM AVG MIN MAX COALESCE NULLIF CAST UNACCENT LOWER UPPER TRIM NOW CURRENT_DATE TRUE FALSE"
  ).split(" ");

  const NAO_ALIAS = new Set(
    ("where join left right inner full outer cross on using group order having limit offset union " +
      "intersect except set values returning natural lateral window for into select from and or").split(" ")
  );

  function stripQuotes(s) {
    return s.replace(/^"|"$/g, "");
  }

  function findTable(schema, table) {
    if (!catalogo) return null;
    if (schema) {
      const cols = catalogo[schema] && catalogo[schema][table];
      return cols ? { schema, table, cols } : null;
    }
    const prefer = ["public"].concat(Object.keys(catalogo));
    for (const s of prefer) {
      if (catalogo[s] && catalogo[s][table]) return { schema: s, table, cols: catalogo[s][table] };
    }
    return null;
  }

  // Lê "FROM/JOIN/UPDATE/INTO esquema.tabela [AS] apelido" do texto inteiro do editor.
  function tablesInQuery(text) {
    const out = {};
    const re = /\b(?:from|join|update|into)\s+((?:"[^"]+"|[\w$]+)(?:\.(?:"[^"]+"|[\w$]+))?)(?:\s+(?:as\s+)?("[^"]+"|[\w$]+))?/gi;
    let m;
    while ((m = re.exec(text))) {
      const partes = m[1].split(".").map(stripQuotes);
      const found = partes.length === 2 ? findTable(partes[0], partes[1]) : findTable(null, partes[0]);
      if (!found) continue;
      out[found.table.toLowerCase()] = found;
      out[`${found.schema}.${found.table}`.toLowerCase()] = found;
      const alias = m[2] && stripQuotes(m[2]);
      if (alias && !NAO_ALIAS.has(alias.toLowerCase())) out[alias.toLowerCase()] = found;
    }
    return out;
  }

  function hintItem(text, tipo, kind) {
    return {
      text,
      className: `hint-${kind}`,
      render(elt) {
        elt.innerHTML = `<span class="hint-kind">${kind}</span><span class="hint-name">${escapeHtml(text)}</span>` +
          (tipo ? `<span class="hint-type">${escapeHtml(tipo)}</span>` : "");
      },
    };
  }

  function filtrar(itens, prefixo) {
    const p = prefixo.toLowerCase();
    const comeca = itens.filter((i) => i.text.toLowerCase().startsWith(p));
    const contem = p ? itens.filter((i) => !i.text.toLowerCase().startsWith(p) && i.text.toLowerCase().includes(p)) : [];
    return comeca.concat(contem).slice(0, 300);
  }

  function colunasComoItens(found) {
    return found.cols.map(([nome, tipo]) => hintItem(nome, tipo, "col"));
  }

  function sqlHint(cm) {
    if (!catalogo) return null;
    const cur = cm.getCursor();
    const antes = cm.getLine(cur.line).slice(0, cur.ch);
    const m = antes.match(/((?:(?:"[^"]+"|[\w$]+)\.){0,2})([\w$]*)$/);
    if (!m) return null;
    const prefixo = m[2];
    const qualificadores = m[1] ? m[1].slice(0, -1).split(".").map(stripQuotes) : [];
    const from = CodeMirror.Pos(cur.line, cur.ch - prefixo.length);
    const to = cur;
    let itens = [];

    if (qualificadores.length === 2) {
      const found = findTable(qualificadores[0], qualificadores[1]);
      if (found) itens = colunasComoItens(found);
    } else if (qualificadores.length === 1) {
      const q = qualificadores[0];
      const ql = q.toLowerCase();
      const noTexto = tablesInQuery(cm.getValue());
      if (noTexto[ql]) {
        itens = colunasComoItens(noTexto[ql]);
      } else if (catalogo[q]) {
        itens = Object.keys(catalogo[q]).sort().map((t) => hintItem(t, `${catalogo[q][t].length} col.`, "tab"));
      } else {
        const found = findTable(null, q);
        if (found) itens = colunasComoItens(found);
      }
    } else {
      if (prefixo.length < 2) return null;
      const noTexto = tablesInQuery(cm.getValue());
      const vistos = new Set();
      const colunas = [];
      Object.values(noTexto).forEach((f) => {
        f.cols.forEach(([nome, tipo]) => {
          if (vistos.has(nome)) return;
          vistos.add(nome);
          colunas.push(hintItem(nome, tipo, "col"));
        });
      });
      const esquemas = Object.keys(catalogo).map((s) => hintItem(s, `${Object.keys(catalogo[s]).length} tab.`, "esq"));
      const palavras = SQL_KEYWORDS.map((k) => hintItem(k, "", "sql"));
      itens = filtrar(colunas, prefixo).concat(filtrar(esquemas, prefixo), filtrar(palavras, prefixo));
      if (itens.length === 1 && itens[0].text.toLowerCase() === prefixo.toLowerCase()) return null;
      return itens.length ? { list: itens, from, to } : null;
    }
    itens = filtrar(itens, prefixo);
    return itens.length ? { list: itens, from, to } : null;
  }

  const editor = CodeMirror.fromTextArea(el.sqlText, {
    mode: "text/x-pgsql",
    theme: "material-darker",
    lineNumbers: true,
    matchBrackets: true,
    indentWithTabs: false,
    tabSize: 2,
    lineWrapping: true,
    extraKeys: {
      "Ctrl-Enter": () => runQuery(),
      "Cmd-Enter": () => runQuery(),
      "Ctrl-Space": (cm) => cm.showHint({ hint: sqlHint, completeSingle: false }),
    },
    hintOptions: { hint: sqlHint, completeSingle: false },
  });

  editor.on("inputRead", (cm, change) => {
    if (change.origin !== "+input") return;
    const ch = change.text[change.text.length - 1].slice(-1);
    if (ch === "." || /[\w$]/.test(ch)) {
      loadAutocomplete(false).then(() => {
        if (!cm.state.completionActive || ch === ".") {
          cm.showHint({ hint: sqlHint, completeSingle: false });
        }
      });
    }
  });

  const MAX_CELL_CHARS = 300;
  const GRID_BATCH_SIZE = 200;

  function formatCell(v) {
    if (v === null || v === undefined) return '<span class="null">NULL</span>';
    const raw = typeof v === "object" ? JSON.stringify(v) : String(v);
    if (raw.length > MAX_CELL_CHARS) {
      return escapeHtml(raw.slice(0, MAX_CELL_CHARS)) + "…";
    }
    return escapeHtml(raw);
  }

  function tipoCurto(tipo) {
    return String(tipo || "")
      .replace(/^character varying/, "varchar")
      .replace(/^timestamp with time zone/, "timestamptz")
      .replace(/^timestamp without time zone/, "timestamp")
      .replace(/^character\(/, "char(")
      .replace(/^double precision/, "float8");
  }

  function headerCell(c) {
    const tags = [];
    if (c.pk) tags.push('<span class="tag pk">PK</span>');
    if (c.fk) tags.push('<span class="tag fk">FK</span>');
    const notNull = c.nullable === false ? " NOT NULL" : "";
    const tooltip = [
      `Coluna: ${c.name} ${c.type || ""}${notNull}`,
      c.table ? `Tabela: ${c.table}` : "Tabela: (calculada pela consulta)",
      c.source ? `Origem: ${c.source}` : null,
      c.fk ? `Referencia: ${c.fk}` : null,
    ].filter(Boolean).join("\n");
    return `<th title="${escapeHtml(tooltip)}">
      <div class="th-name">${tags.join("")}${escapeHtml(c.name)}</div>
      <div class="th-type">${escapeHtml(tipoCurto(c.type))}${notNull}</div>
      ${c.fk ? `<div class="th-fk">→ ${escapeHtml(c.fk)}</div>` : ""}
    </th>`;
  }

  function renderResult(data) {
    lastResult = data;
    const temColunas = data.columns && data.columns.length;
    el.btnCsv.disabled = !data.rows.length;
    el.btnXlsx.disabled = !temColunas || !data.rows.length;
    const aviso = data.truncated
      ? ` · <span class="warn">limitado a ${data.limit} linhas (use WHERE/LIMIT para refinar)</span>`
      : "";
    if (!temColunas) {
      el.sqlStatus.innerHTML = `${escapeHtml(data.status || "OK")} · ${data.elapsed_ms} ms`;
      const afetadas = data.rowcount >= 0 ? `<br>Linhas afetadas: ${data.rowcount}` : "";
      el.sqlResult.innerHTML = `<pre class="sql-ok">${escapeHtml(data.status || "Comando executado")}${afetadas}</pre>`;
      return;
    }
    const n = data.row_count;
    const rotulo = n === 1 ? "linha retornada" : "linhas retornadas";
    el.sqlStatus.innerHTML = `<b>${n.toLocaleString("pt-BR")}</b> ${rotulo} · ${data.elapsed_ms} ms${aviso}`;
    const head = `<th class="th-rownum" title="Número da linha">#</th>` + data.columns.map(headerCell).join("");
    el.sqlResult.onscroll = null;
    if (!data.rows.length) {
      el.sqlResult.innerHTML = `<table class="grid"><thead><tr>${head}</tr></thead></table><p class="muted">Nenhuma linha retornada.</p>`;
      return;
    }

    el.sqlResult.innerHTML = `<table class="grid"><thead><tr>${head}</tr></thead><tbody></tbody></table><div class="grid-more"></div>`;
    const tbody = el.sqlResult.querySelector("tbody");
    const moreBox = el.sqlResult.querySelector(".grid-more");
    let rendered = 0;

    function buildRow(r, idx) {
      const tr = document.createElement("tr");
      let html = `<td class="rownum">${idx + 1}</td>`;
      for (let j = 0; j < r.length; j++) {
        html += `<td>${formatCell(r[j])}</td>`;
      }
      tr.innerHTML = html;
      return tr;
    }

    function appendBatch() {
      if (rendered >= data.rows.length) return;
      const end = Math.min(rendered + GRID_BATCH_SIZE, data.rows.length);
      const frag = document.createDocumentFragment();
      for (let i = rendered; i < end; i++) {
        frag.appendChild(buildRow(data.rows[i], i));
      }
      tbody.appendChild(frag);
      rendered = end;
      updateMore();
    }

    function updateMore() {
      if (rendered >= data.rows.length) {
        moreBox.innerHTML = "";
        el.sqlResult.onscroll = null;
        return;
      }
      const faltam = data.rows.length - rendered;
      const prox = Math.min(GRID_BATCH_SIZE, faltam);
      moreBox.innerHTML = `<span>Mostrando ${rendered.toLocaleString("pt-BR")} de ${data.rows.length.toLocaleString("pt-BR")} linhas</span><button type="button" class="grid-more-btn">Carregar mais (+${prox})</button>`;
      moreBox.querySelector(".grid-more-btn").addEventListener("click", appendBatch);
    }

    el.sqlResult.onscroll = () => {
      if (rendered >= data.rows.length) return;
      if (el.sqlResult.scrollTop + el.sqlResult.clientHeight >= el.sqlResult.scrollHeight - 240) {
        appendBatch();
      }
    };

    appendBatch();
  }

  function renderError(message) {
    lastResult = null;
    el.btnCsv.disabled = true;
    el.btnXlsx.disabled = true;
    el.sqlStatus.textContent = "";
    el.sqlResult.innerHTML = `<pre class="sql-error">${escapeHtml(message)}</pre>`;
  }

  async function runQuery() {
    const sql = (editor.getSelection() || editor.getValue()).trim();
    if (!sql) return;
    if (editor.state.completionActive) editor.state.completionActive.close();
    el.btnRun.disabled = true;
    el.sqlStatus.textContent = "Executando…";
    try {
      const res = await fetch("/api/query", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sql }),
      });
      const json = await res.json();
      if (!res.ok || json.ok === false) throw new Error(json.error || `HTTP ${res.status}`);
      renderResult(json.data);
    } catch (err) {
      renderError(String(err.message || err));
    } finally {
      el.btnRun.disabled = false;
    }
  }

  async function previewTable(tableId) {
    showTab("sql");
    el.sqlStatus.textContent = "Carregando…";
    try {
      const res = await api(`/api/preview?tabela=${encodeURIComponent(tableId)}&limite=100`);
      editor.setValue(res.data.sql);
      renderResult(res.data);
    } catch (err) {
      renderError(String(err.message || err));
    }
  }

  function toCsv(data) {
    const esc = (v) => {
      if (v === null || v === undefined) return "";
      const s = typeof v === "object" ? JSON.stringify(v) : String(v);
      return /[";\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const lines = [data.columns.map((c) => esc(c.name)).join(";")];
    data.rows.forEach((r) => lines.push(r.map(esc).join(";")));
    return lines.join("\r\n");
  }

  el.tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  el.btnRun.addEventListener("click", runQuery);
  el.btnCsv.addEventListener("click", async () => {
    if (!lastResult) return;
    try {
      await navigator.clipboard.writeText(toCsv(lastResult));
      el.btnCsv.textContent = "Copiado!";
      setTimeout(() => { el.btnCsv.textContent = "Copiar CSV"; }, 1500);
    } catch (err) {
      alert("Não foi possível copiar: " + err);
    }
  });

  el.btnXlsx.addEventListener("click", async () => {
    if (!lastResult || !lastResult.rows.length) return;
    const textoOriginal = el.btnXlsx.textContent;
    el.btnXlsx.disabled = true;
    el.btnXlsx.textContent = "Gerando Excel…";
    try {
      const res = await fetch("/api/export-xlsx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ columns: lastResult.columns, rows: lastResult.rows }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.error || `HTTP ${res.status}`);
      }
      const blob = await res.blob();
      const disp = res.headers.get("Content-Disposition") || "";
      const match = disp.match(/filename="([^"]+)"/);
      const nome = match ? match[1] : "consulta.xlsx";
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = nome;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert("Erro ao exportar Excel: " + (err.message || err));
    } finally {
      el.btnXlsx.textContent = textoOriginal;
      el.btnXlsx.disabled = !lastResult || !lastResult.rows.length;
    }
  });

  function setDetailCollapsed(collapsed) {
    el.app.classList.toggle("detail-collapsed", collapsed);
    try { localStorage.setItem("erd_detail_collapsed", collapsed ? "1" : "0"); } catch (_) {}
    setTimeout(() => {
      if (cy) cy.resize();
      editor.refresh();
    }, 300);
  }

  el.btnCloseDetail.addEventListener("click", () => setDetailCollapsed(true));
  el.btnOpenDetail.addEventListener("click", () => setDetailCollapsed(false));
  try {
    if (localStorage.getItem("erd_detail_collapsed") === "1") {
      el.app.classList.add("detail-collapsed");
    }
  } catch (_) {}

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function buildGraph(data) {
    lastData = data;
    const graph = ensureCy();
    const elements = [];

    (data.tables || []).forEach((t) => {
      elements.push({
        group: "nodes",
        data: {
          id: t.id,
          height: nodeHeight(t),
          table: t,
          _selected: false,
        },
      });
    });

    (data.relationships || []).forEach((r) => {
      elements.push({
        group: "edges",
        data: {
          id: r.id,
          source: r.from_table,
          target: r.to_table,
          label: `${r.from_columns.join(",")}\n${cardinalityLabel(r.from_cardinality, r.to_cardinality)}`,
          rel: r,
        },
      });
    });

    graph.elements().remove();
    graph.add(elements);

    if (elements.length === 0) {
      setOverlay("empty");
      return;
    }

    setOverlay(null);
    graph.layout({
      name: "dagre",
      rankDir: "LR",
      nodeSep: 40,
      rankSep: 90,
      padding: 30,
      animate: false,
    }).run();

    graph.fit(undefined, 40);
    requestAnimationFrame(() => {
      graph.resize();
      graph.forceRender();
    });
  }

  async function loadMetaAndSchemas(refresh) {
    setOverlay("loading");
    try {
      const q = refresh ? "?refresh=1" : "";
      const metaRes = await api(`/api/meta${q}`);
      const m = metaRes.meta;
      el.meta.textContent =
        `${m.database} @ ${m.host}:${m.port} · ${m.schema_count} esquemas · ${m.table_count} tabelas · lido ${m.fetched_at}`;
      if (m.titulo) {
        document.getElementById("titulo").textContent = m.titulo;
        document.title = m.titulo;
      }
      const banner = document.getElementById("banner-escrita");
      banner.className = m.permite_escrita ? "escrita" : "leitura";
      banner.textContent = m.permite_escrita
        ? `ESCRITA LIBERADA - UPDATE/DELETE/INSERT/DDL são efetivados na hora no banco ${m.database}`
        : `Somente leitura - banco ${m.database}`;
      if (refresh) loadAutocomplete(true);
      const schemasRes = await api(`/api/schemas${refresh ? "?refresh=1" : ""}`);
      schemas = schemasRes.schemas || [];
      renderSchemaList(el.search.value);
      setOverlay("empty");
    } catch (err) {
      el.meta.textContent = "Falha ao ler o banco";
      setOverlay("error", String(err.message || err));
    }
  }

  async function mountDiagram(refresh) {
    const selected = selectedSchemas();
    if (!selected.length) {
      setOverlay("empty");
      alert("Marque pelo menos um esquema.");
      return;
    }
    if (selected.length > 8) {
      const ok = confirm(
        `Você marcou ${selected.length} esquemas. O diagrama pode ficar pesado. Continuar?`
      );
      if (!ok) return;
    }

    showTab("diagrama");
    setOverlay("loading");
    el.btnLoad.disabled = true;
    try {
      const params = new URLSearchParams();
      params.set("schemas", selected.join(","));
      if (refresh) params.set("refresh", "1");
      const res = await api(`/api/schema?${params.toString()}`);
      buildGraph(res.data);
      const n = (res.data.tables || []).length;
      if (n === 0) setOverlay("empty");
    } catch (err) {
      setOverlay("error", String(err.message || err));
    } finally {
      el.btnLoad.disabled = false;
    }
  }

  el.search.addEventListener("input", () => renderSchemaList(el.search.value));
  el.btnAll.addEventListener("click", () => {
    el.schemaList.querySelectorAll('input[type="checkbox"]').forEach((c) => {
      c.checked = true;
    });
  });
  el.btnNone.addEventListener("click", () => {
    el.schemaList.querySelectorAll('input[type="checkbox"]').forEach((c) => {
      c.checked = false;
    });
  });
  el.btnLoad.addEventListener("click", () => mountDiagram(false));
  el.btnRefresh.addEventListener("click", async () => {
    await loadMetaAndSchemas(true);
    if (selectedSchemas().length) await mountDiagram(true);
  });
  el.btnFit.addEventListener("click", () => {
    if (cy) cy.fit(undefined, 40);
  });

  el.tableSearch.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !cy) return;
    const q = el.tableSearch.value.trim().toLowerCase();
    if (!q) return;
    const found = cy.nodes().filter((n) => n.id().toLowerCase().includes(q));
    if (!found.length) {
      alert("Tabela não encontrada no diagrama atual.");
      return;
    }
    const target = found[0];
    cy.animate({ center: { eles: target }, zoom: Math.max(cy.zoom(), 1) }, { duration: 300 });
    cy.nodes().unselect();
    target.select();
    showDetail(target.data("table"));
  });

  loadMetaAndSchemas(false);
})();
