"""Catálogo PostgreSQL somente-leitura do banco da consulta externa.

Lê o .env do próprio projeto e consulta via docker exec no container do banco (consulta-banco)
com default_transaction_read_only=on. Não retorna dados de linhas.
"""
from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from config import load_env

CACHE_TTL_SEC = 60

FILTRO = (
    "n.nspname NOT IN ('pg_catalog','information_schema','pg_toast') "
    "AND n.nspname NOT LIKE 'pg_temp%'"
)

SQL_ESQUEMAS = f"""
SELECT coalesce(json_agg(n.nspname ORDER BY n.nspname), '[]')
FROM pg_namespace n
WHERE n.nspname NOT IN ('pg_catalog','information_schema','pg_toast')
  AND n.nspname NOT LIKE 'pg_temp%';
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
  WHERE c.relkind IN ('r','p') AND a.attnum > 0 AND NOT a.attisdropped AND {FILTRO}
) x;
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

_cache: dict[str, Any] = {"raw": None, "fetched_at": 0.0, "db": None, "meta": None}


def load_db_config() -> dict[str, str]:
    env = load_env()
    return {
        "host": "localhost",
        "port": env["BANCO_PORTA"],
        "user": env["POSTGRES_USER"],
        "database": env["BANCO_CONSULTA"],
        "container": env["CONTAINER"],
    }


def _psql(database: str, sql: str, timeout_ms: int | None = None) -> str:
    env = load_env()
    pgoptions = "-c default_transaction_read_only=on"
    if timeout_ms:
        pgoptions += f" -c statement_timeout={int(timeout_ms)}"
    cmd = [
        "docker", "exec",
        "-e", f"PGOPTIONS={pgoptions}",
        env["CONTAINER"],
        "psql", "-U", env["POSTGRES_USER"], "-d", database,
        "-At", "-q", "-v", "ON_ERROR_STOP=1", "-c", sql,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    except FileNotFoundError as exc:
        raise RuntimeError("Docker não encontrado no PATH.") from exc
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "erro psql").strip()
        if "No such container" in err or "is not running" in err:
            err = (f"Container {env['CONTAINER']} não está rodando. "
                   "Rode: docker compose up -d consulta-banco")
        raise RuntimeError(err)
    return res.stdout.strip()


def _q_json(database: str, sql: str) -> Any:
    out = _psql(database, sql)
    if not out:
        return []
    return json.loads(out)


def invalidate_cache() -> None:
    _cache["raw"] = None
    _cache["fetched_at"] = 0.0
    _cache["db"] = None
    _cache["meta"] = None


def _fetch_raw(force: bool = False) -> dict[str, Any]:
    cfg = load_db_config()
    now = time.time()
    if (
        not force
        and _cache["raw"] is not None
        and _cache["db"] == cfg["database"]
        and (now - _cache["fetched_at"]) < CACHE_TTL_SEC
    ):
        return _cache["raw"]

    database = cfg["database"]
    ro = _psql(database, "SHOW default_transaction_read_only;")
    if ro != "on":
        raise RuntimeError("sessão Postgres não está em modo somente leitura")

    esquemas = _q_json(database, SQL_ESQUEMAS)
    tabelas = _q_json(database, SQL_TABELAS)
    colunas = _q_json(database, SQL_COLUNAS)
    restricoes = _q_json(database, SQL_RESTRICOES)

    raw = {
        "config": cfg,
        "esquemas": esquemas,
        "tabelas": tabelas,
        "colunas": colunas,
        "restricoes": restricoes,
        "fetched_at": time.strftime("%d/%m/%Y - %H:%M:%S"),
    }
    _cache["raw"] = raw
    _cache["fetched_at"] = now
    _cache["db"] = database
    _cache["meta"] = {
        "database": cfg["database"],
        "host": cfg["host"],
        "port": cfg["port"],
        "user": cfg["user"],
        "container": cfg["container"],
        "fetched_at": raw["fetched_at"],
        "schema_count": len(esquemas),
        "table_count": len(tabelas),
        "cache_ttl_sec": CACHE_TTL_SEC,
    }
    return raw


def get_meta(force: bool = False) -> dict[str, Any]:
    _fetch_raw(force=force)
    return dict(_cache["meta"] or {})


def list_schemas(force: bool = False) -> list[dict[str, Any]]:
    raw = _fetch_raw(force=force)
    counts: dict[str, int] = {}
    for t in raw["tabelas"]:
        counts[t["schema"]] = counts.get(t["schema"], 0) + 1
    return [
        {"name": s, "table_count": counts.get(s, 0)}
        for s in raw["esquemas"]
    ]


def _build_schema_payload(raw: dict[str, Any], schema_filter: set[str] | None) -> dict[str, Any]:
    por_tab: dict[str, dict[str, Any]] = {}
    for t in raw["tabelas"]:
        if schema_filter and t["schema"] not in schema_filter:
            continue
        key = f"{t['schema']}.{t['tabela']}"
        por_tab[key] = {
            "id": key,
            "schema": t["schema"],
            "name": t["tabela"],
            "columns": [],
            "pk": [],
        }

    pk_sets: dict[str, set[str]] = {k: set() for k in por_tab}
    fk_map: dict[str, list[dict[str, Any]]] = {k: [] for k in por_tab}

    for r in raw["restricoes"]:
        key = f"{r['schema']}.{r['tabela']}"
        if key not in por_tab:
            continue
        if r["tipo"] == "p":
            por_tab[key]["pk"] = list(r["colunas"] or [])
            pk_sets[key] = set(r["colunas"] or [])
        elif r["tipo"] == "f":
            fk_map[key].append({
                "name": r["nome"],
                "columns": list(r["colunas"] or []),
                "ref_schema": r["ref_schema"],
                "ref_table": r["ref_tabela"],
                "ref_columns": list(r["ref_colunas"] or []),
            })

    col_nullable: dict[tuple[str, str], bool] = {}
    for c in raw["colunas"]:
        key = f"{c['schema']}.{c['tabela']}"
        if key not in por_tab:
            continue
        col_name = c["coluna"]
        nullable = bool(c["nulo"])
        col_nullable[(key, col_name)] = nullable
        fk_info = None
        for fk in fk_map[key]:
            if col_name in fk["columns"]:
                idx = fk["columns"].index(col_name)
                ref_col = fk["ref_columns"][idx] if idx < len(fk["ref_columns"]) else None
                fk_info = {
                    "constraint": fk["name"],
                    "ref_table": f"{fk['ref_schema']}.{fk['ref_table']}",
                    "ref_column": ref_col,
                }
                break
        por_tab[key]["columns"].append({
            "name": col_name,
            "type": c["tipo"],
            "nullable": nullable,
            "pk": col_name in pk_sets[key],
            "fk": fk_info,
        })

    relationships = []
    for key, fks in fk_map.items():
        table = por_tab[key]
        for fk in fks:
            ref_id = f"{fk['ref_schema']}.{fk['ref_table']}"
            # Só inclui edge se a tabela referenciada também está no filtro
            # (ou se não há filtro — mas ref pode estar fora; ainda mostramos se ambas existem)
            if ref_id not in por_tab:
                continue
            any_nullable = any(
                col_nullable.get((key, col), True) for col in fk["columns"]
            )
            from_card = "zero_or_many" if any_nullable else "one_or_many"
            relationships.append({
                "id": f"{key}__{fk['name']}",
                "name": fk["name"],
                "from_table": key,
                "from_columns": fk["columns"],
                "to_table": ref_id,
                "to_columns": fk["ref_columns"],
                "from_cardinality": from_card,
                "to_cardinality": "one_and_only_one",
            })

    schemas_out: dict[str, list[dict[str, Any]]] = {}
    for table in sorted(por_tab.values(), key=lambda x: (x["schema"], x["name"])):
        schemas_out.setdefault(table["schema"], []).append(table)

    return {
        "database": raw["config"]["database"],
        "fetched_at": raw["fetched_at"],
        "schemas": schemas_out,
        "tables": list(por_tab.values()),
        "relationships": relationships,
    }


def get_schema(schemas: list[str] | None = None, force: bool = False) -> dict[str, Any]:
    raw = _fetch_raw(force=force)
    schema_filter = set(schemas) if schemas else None
    if schema_filter is not None and not schema_filter:
        return {
            "database": raw["config"]["database"],
            "fetched_at": raw["fetched_at"],
            "schemas": {},
            "tables": [],
            "relationships": [],
        }
    return _build_schema_payload(raw, schema_filter)
