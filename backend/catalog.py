"""Catálogo PostgreSQL somente-leitura do banco da consulta externa.

Lê o .env do próprio projeto e consulta via docker exec no container do banco (consulta-banco)
com default_transaction_read_only=on. Com a nuvem ativa (nuvem.py), roda as mesmas consultas
por psycopg2 numa sessão somente leitura. Não retorna dados de linhas.
"""
from __future__ import annotations

import json
import subprocess
import time
from typing import Any

import nuvem
from config import carregar_env

VALIDADE_CACHE_SEG = 60

FILTRO = (
    "n.nspname NOT IN ('pg_catalog','information_schema','pg_toast') "
    "AND n.nspname NOT LIKE 'pg_temp%' AND n.nspname NOT LIKE 'pg_toast_temp%'"
)

SQL_ESQUEMAS = f"""
SELECT coalesce(json_agg(n.nspname ORDER BY n.nspname), '[]')
FROM pg_namespace n
WHERE n.nspname NOT IN ('pg_catalog','information_schema','pg_toast')
  AND n.nspname NOT LIKE 'pg_temp%' AND n.nspname NOT LIKE 'pg_toast_temp%';
"""

SQL_TABELAS = f"""
SELECT coalesce(json_agg(t ORDER BY t.schema, t.tabela), '[]') FROM (
  SELECT n.nspname AS schema, c.relname AS tabela
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind IN ('r','p') AND {FILTRO}
) t;
"""

SQL_COLUNAS = f"""
SELECT coalesce(json_agg(x ORDER BY x.schema, x.tabela, x.ordem), '[]') FROM (
  SELECT n.nspname AS schema, c.relname AS tabela, a.attnum AS ordem,
         a.attname AS coluna, format_type(a.atttypid, a.atttypmod) AS tipo,
         NOT a.attnotnull AS nulo
  FROM pg_attribute a
  JOIN pg_class c ON c.oid = a.attrelid
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind IN ('r','p','v','m') AND a.attnum > 0 AND NOT a.attisdropped AND {FILTRO}
) x;
"""

# Views ('v') e views materializadas ('m'); o oid serve para ler a definição sob demanda.
SQL_VIEWS = f"""
SELECT coalesce(json_agg(v ORDER BY v.schema, v.nome), '[]') FROM (
  SELECT n.nspname AS schema, c.relname AS nome, c.relkind AS tipo, c.oid::bigint AS oid
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE c.relkind IN ('v','m') AND {FILTRO}
) v;
"""

SQL_RESTRICOES = f"""
SELECT coalesce(json_agg(x ORDER BY x.schema, x.tabela, x.nome), '[]') FROM (
  SELECT n.nspname AS schema, c.relname AS tabela, k.conname AS nome, k.contype AS tipo,
         ARRAY(
           SELECT a.attname FROM unnest(k.conkey) WITH ORDINALITY u(attnum, ord)
           JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = u.attnum
           ORDER BY u.ord
         ) AS colunas,
         rn.nspname AS ref_schema, rc.relname AS ref_tabela,
         ARRAY(
           SELECT a.attname FROM unnest(k.confkey) WITH ORDINALITY u(attnum, ord)
           JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = u.attnum
           ORDER BY u.ord
         ) AS ref_colunas
  FROM pg_constraint k
  JOIN pg_class c ON c.oid = k.conrelid
  JOIN pg_namespace n ON n.oid = c.relnamespace
  LEFT JOIN pg_class rc ON rc.oid = k.confrelid
  LEFT JOIN pg_namespace rn ON rn.oid = rc.relnamespace
  WHERE k.contype IN ('p','f','u') AND {FILTRO}
) x;
"""

# Funções chamáveis em SELECT (sem procedures, gatilhos, handlers, E/S de tipos e
# implementações de operadores), uma linha por nome + argumentos.
SQL_FUNCOES = """
SELECT coalesce(json_agg(json_build_array(f.esquema, f.nome, f.argumentos, f.retorno, f.tipo)
                         ORDER BY f.nome, f.argumentos), '[]') FROM (
  SELECT DISTINCT ON (p.proname, pg_get_function_arguments(p.oid))
         n.nspname AS esquema, p.proname AS nome,
         pg_get_function_arguments(p.oid) AS argumentos,
         pg_get_function_result(p.oid) AS retorno,
         p.prokind AS tipo
  FROM pg_proc p
  JOIN pg_namespace n ON n.oid = p.pronamespace
  WHERE p.prokind IN ('f', 'a', 'w')
    AND n.nspname NOT IN ('information_schema', 'pg_toast')
    AND n.nspname NOT LIKE 'pg_temp%' AND n.nspname NOT LIKE 'pg_toast_temp%'
    AND p.proname !~ '^_'
    AND p.prorettype NOT IN ('trigger'::regtype, 'event_trigger'::regtype, 'internal'::regtype,
                             'language_handler'::regtype, 'fdw_handler'::regtype,
                             'index_am_handler'::regtype, 'table_am_handler'::regtype,
                             'tsm_handler'::regtype, 'cstring'::regtype)
    AND NOT EXISTS (
      SELECT 1 FROM unnest(p.proargtypes::oid[]) a
      WHERE a IN ('internal'::regtype, 'cstring'::regtype)
    )
    AND coalesce(obj_description(p.oid, 'pg_proc'), '') NOT LIKE 'implementation of %'
  ORDER BY p.proname, pg_get_function_arguments(p.oid), (n.nspname = 'pg_catalog') DESC
) f;
"""

_cache: dict[str, Any] = {"raw": None, "fetched_at": 0.0, "db": None, "meta": None}
_cache_funcoes: dict[str, Any] = {"lista": None, "fetched_at": 0.0, "db": None}


def carregar_config_banco() -> dict[str, str]:
    env = carregar_env()
    return {
        "host": "localhost",
        "port": env["BANCO_PORTA"],
        "user": env["POSTGRES_USER"],
        "database": env["BANCO_CONSULTA"],
        "container": env["CONTAINER"],
    }


def _config_ativa() -> dict[str, str]:
    """Banco que a tela está usando: o local (container do .env) ou o da nuvem."""
    if nuvem.ativa():
        p = nuvem.parametros_ativos()
        return {"host": p["host"], "port": str(p["port"]), "user": p["user"],
                "database": p["dbname"], "container": "nuvem"}
    return carregar_config_banco()


def _chave_cache(conf: dict[str, str]) -> str:
    return f"{nuvem.chave_conexao()}|{conf['database']}"


def _psql(banco: str, sql: str, tempo_limite_ms: int | None = None) -> str:
    env = carregar_env()
    opcoes_pg = "-c default_transaction_read_only=on"
    if tempo_limite_ms:
        opcoes_pg += f" -c statement_timeout={int(tempo_limite_ms)}"
    comando = [
        "docker", "exec",
        "-e", f"PGOPTIONS={opcoes_pg}",
        env["CONTAINER"],
        "psql", "-U", env["POSTGRES_USER"], "-d", banco,
        "-At", "-q", "-v", "ON_ERROR_STOP=1", "-c", sql,
    ]
    try:
        processo = subprocess.run(comando, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError as excecao:
        raise RuntimeError("Docker não encontrado no PATH.") from excecao
    if processo.returncode != 0:
        erro = (processo.stderr or processo.stdout or "erro psql").strip()
        if "No such container" in erro or "is not running" in erro:
            erro = (f"Container {env['CONTAINER']} não está rodando. "
                   "Rode: docker compose up -d consulta-banco")
        raise RuntimeError(erro)
    return processo.stdout.strip()


def _consultar_json(banco: str, sql: str) -> Any:
    saida = _psql(banco, sql)
    if not saida:
        return []
    return json.loads(saida)


def _consultar_remoto(consultas: list[str]) -> list[Any]:
    """Banco da nuvem: roda as consultas do catálogo numa única conexão somente leitura.

    Devolve a primeira coluna da primeira linha de cada uma (mesmo formato do _psql + json.loads).
    """
    conexao = nuvem.conectar_ativa()
    resultados: list[Any] = []
    try:
        with conexao.cursor() as cursor:
            for sql in consultas:
                cursor.execute(sql)
                linha = cursor.fetchone()
                valor = linha[0] if linha else None
                if isinstance(valor, str) and valor[:1] in ("[", "{"):
                    valor = json.loads(valor)
                resultados.append([] if valor is None else valor)
    finally:
        conexao.close()
    return resultados


def invalidar_cache() -> None:
    _cache["raw"] = None
    _cache["fetched_at"] = 0.0
    _cache["db"] = None
    _cache["meta"] = None
    _cache_funcoes["lista"] = None
    _cache_funcoes["fetched_at"] = 0.0


def listar_funcoes(forcar: bool = False) -> list[list[str]]:
    """Funções do banco conectado para o autocomplete: [[esquema, nome, argumentos, retorno, tipo], ...]."""
    conf = _config_ativa()
    chave = _chave_cache(conf)
    agora = time.time()
    if (
        not forcar
        and _cache_funcoes["lista"] is not None
        and _cache_funcoes["db"] == chave
        and (agora - _cache_funcoes["fetched_at"]) < VALIDADE_CACHE_SEG
    ):
        return _cache_funcoes["lista"]
    if nuvem.ativa():
        lista = _consultar_remoto([SQL_FUNCOES])[0]
    else:
        lista = _consultar_json(conf["database"], SQL_FUNCOES)
    _cache_funcoes.update({"lista": lista, "fetched_at": agora, "db": chave})
    return lista


def _ler_catalogo_bruto(forcar: bool = False) -> dict[str, Any]:
    conf = _config_ativa()
    chave = _chave_cache(conf)
    agora = time.time()
    if (
        not forcar
        and _cache["raw"] is not None
        and _cache["db"] == chave
        and (agora - _cache["fetched_at"]) < VALIDADE_CACHE_SEG
    ):
        return _cache["raw"]

    banco = conf["database"]
    if nuvem.ativa():
        somente_leitura, esquemas, tabelas, colunas, restricoes, views = _consultar_remoto([
            "SHOW default_transaction_read_only;", SQL_ESQUEMAS, SQL_TABELAS, SQL_COLUNAS, SQL_RESTRICOES,
            SQL_VIEWS,
        ])
        if somente_leitura != "on":
            raise RuntimeError("sessão Postgres não está em modo somente leitura")
    else:
        somente_leitura = _psql(banco, "SHOW default_transaction_read_only;")
        if somente_leitura != "on":
            raise RuntimeError("sessão Postgres não está em modo somente leitura")

        esquemas = _consultar_json(banco, SQL_ESQUEMAS)
        tabelas = _consultar_json(banco, SQL_TABELAS)
        colunas = _consultar_json(banco, SQL_COLUNAS)
        restricoes = _consultar_json(banco, SQL_RESTRICOES)
        views = _consultar_json(banco, SQL_VIEWS)

    bruto = {
        "config": conf,
        "esquemas": esquemas,
        "tabelas": tabelas,
        "colunas": colunas,
        "restricoes": restricoes,
        "views": views,
        "fetched_at": time.strftime("%d/%m/%Y - %H:%M:%S"),
    }
    _cache["raw"] = bruto
    _cache["fetched_at"] = agora
    _cache["db"] = chave
    _cache["meta"] = {
        "database": conf["database"],
        "host": conf["host"],
        "port": conf["port"],
        "user": conf["user"],
        "container": conf["container"],
        "fetched_at": bruto["fetched_at"],
        "schema_count": len(esquemas),
        "table_count": len(tabelas),
        "cache_ttl_sec": VALIDADE_CACHE_SEG,
    }
    return bruto


def obter_meta(forcar: bool = False) -> dict[str, Any]:
    _ler_catalogo_bruto(forcar=forcar)
    return dict(_cache["meta"] or {})


def listar_esquemas(forcar: bool = False) -> list[dict[str, Any]]:
    bruto = _ler_catalogo_bruto(forcar=forcar)
    contagens: dict[str, int] = {}
    for t in bruto["tabelas"]:
        contagens[t["schema"]] = contagens.get(t["schema"], 0) + 1
    contagens_views: dict[tuple[str, str], int] = {}
    for v in bruto.get("views") or []:
        chave = (v["schema"], v["tipo"])
        contagens_views[chave] = contagens_views.get(chave, 0) + 1
    return [
        {
            "name": s,
            "table_count": contagens.get(s, 0),
            "view_count": contagens_views.get((s, "v"), 0),
            "matview_count": contagens_views.get((s, "m"), 0),
        }
        for s in bruto["esquemas"]
    ]


def obter_objeto(esquema: str, nome: str) -> dict[str, Any]:
    """Tabela, view ou view materializada: tipo, colunas e (para views) a definição SQL."""
    bruto = _ler_catalogo_bruto()
    tipo = None
    oid = None
    if any(t["schema"] == esquema and t["tabela"] == nome for t in bruto["tabelas"]):
        tipo = "tabela"
    else:
        view = next((v for v in bruto.get("views") or [] if v["schema"] == esquema and v["nome"] == nome), None)
        if view:
            tipo = "view" if view["tipo"] == "v" else "view_materializada"
            oid = int(view["oid"])
    if not tipo:
        raise ValueError(f"Objeto não encontrado no catálogo: {esquema}.{nome}")
    colunas = [
        {"name": c["coluna"], "type": c["tipo"], "nullable": bool(c["nulo"])}
        for c in bruto["colunas"]
        if c["schema"] == esquema and c["tabela"] == nome
    ]
    definicao = None
    if oid is not None:
        sql = f"SELECT pg_get_viewdef({oid}::oid, true);"
        if nuvem.ativa():
            definicao = _consultar_remoto([sql])[0]
        else:
            definicao = _psql(bruto["config"]["database"], sql)
        if not isinstance(definicao, str):
            definicao = None
    return {
        "id": f"{esquema}.{nome}",
        "schema": esquema,
        "name": nome,
        "tipo": tipo,
        "columns": colunas,
        "definicao": definicao,
    }


def _montar_resposta_esquema(bruto: dict[str, Any], filtro_esquemas: set[str] | None) -> dict[str, Any]:
    por_tab: dict[str, dict[str, Any]] = {}
    for t in bruto["tabelas"]:
        if filtro_esquemas and t["schema"] not in filtro_esquemas:
            continue
        chave = f"{t['schema']}.{t['tabela']}"
        por_tab[chave] = {
            "id": chave,
            "schema": t["schema"],
            "name": t["tabela"],
            "columns": [],
            "pk": [],
        }

    conjuntos_pk: dict[str, set[str]] = {k: set() for k in por_tab}
    mapa_fk: dict[str, list[dict[str, Any]]] = {k: [] for k in por_tab}

    for r in bruto["restricoes"]:
        chave = f"{r['schema']}.{r['tabela']}"
        if chave not in por_tab:
            continue
        if r["tipo"] == "p":
            por_tab[chave]["pk"] = list(r["colunas"] or [])
            conjuntos_pk[chave] = set(r["colunas"] or [])
        elif r["tipo"] == "f":
            mapa_fk[chave].append({
                "name": r["nome"],
                "columns": list(r["colunas"] or []),
                "ref_schema": r["ref_schema"],
                "ref_table": r["ref_tabela"],
                "ref_columns": list(r["ref_colunas"] or []),
            })

    col_anulavel: dict[tuple[str, str], bool] = {}
    for c in bruto["colunas"]:
        chave = f"{c['schema']}.{c['tabela']}"
        if chave not in por_tab:
            continue
        nome_col = c["coluna"]
        anulavel = bool(c["nulo"])
        col_anulavel[(chave, nome_col)] = anulavel
        info_fk = None
        for fk in mapa_fk[chave]:
            if nome_col in fk["columns"]:
                idx = fk["columns"].index(nome_col)
                col_ref = fk["ref_columns"][idx] if idx < len(fk["ref_columns"]) else None
                info_fk = {
                    "constraint": fk["name"],
                    "ref_table": f"{fk['ref_schema']}.{fk['ref_table']}",
                    "ref_column": col_ref,
                }
                break
        por_tab[chave]["columns"].append({
            "name": nome_col,
            "type": c["tipo"],
            "nullable": anulavel,
            "pk": nome_col in conjuntos_pk[chave],
            "fk": info_fk,
        })

    relacionamentos = []
    for chave, fks in mapa_fk.items():
        tabela = por_tab[chave]
        for fk in fks:
            id_ref = f"{fk['ref_schema']}.{fk['ref_table']}"
            # Só inclui a aresta se a tabela referenciada também está no filtro
            # (sem filtro, mostra sempre que as duas tabelas existem no recorte)
            if id_ref not in por_tab:
                continue
            algum_nulo = any(
                col_anulavel.get((chave, col), True) for col in fk["columns"]
            )
            card_origem = "zero_or_many" if algum_nulo else "one_or_many"
            relacionamentos.append({
                "id": f"{chave}__{fk['name']}",
                "name": fk["name"],
                "from_table": chave,
                "from_columns": fk["columns"],
                "to_table": id_ref,
                "to_columns": fk["ref_columns"],
                "from_cardinality": card_origem,
                "to_cardinality": "one_and_only_one",
            })

    esquemas_saida: dict[str, list[dict[str, Any]]] = {}
    for tabela in sorted(por_tab.values(), key=lambda x: (x["schema"], x["name"])):
        esquemas_saida.setdefault(tabela["schema"], []).append(tabela)

    return {
        "database": bruto["config"]["database"],
        "fetched_at": bruto["fetched_at"],
        "schemas": esquemas_saida,
        "tables": list(por_tab.values()),
        "relationships": relacionamentos,
    }


def obter_esquema(esquemas: list[str] | None = None, forcar: bool = False) -> dict[str, Any]:
    bruto = _ler_catalogo_bruto(forcar=forcar)
    filtro_esquemas = set(esquemas) if esquemas else None
    if filtro_esquemas is not None and not filtro_esquemas:
        return {
            "database": bruto["config"]["database"],
            "fetched_at": bruto["fetched_at"],
            "schemas": {},
            "tables": [],
            "relationships": [],
        }
    return _montar_resposta_esquema(bruto, filtro_esquemas)
