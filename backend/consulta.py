"""Execução de SQL da consulta externa (aba Consulta SQL).

Usa psycopg2 (instalado no .venv do projeto, via requirements.txt) porque o cursor.description traz, para
cada coluna do resultado, a tabela/coluna de origem (table_oid/table_column) — é o
que permite mostrar tipo, PK e FK no cabeçalho, como o DBeaver.

PERMITIR_ESCRITA=false no .env (padrão): sessão readonly, o Postgres recusa alterações.
"""
from __future__ import annotations

import datetime
import decimal
import time
import uuid
from typing import Any

from catalog import _fetch_raw
from config import load_env
from erros_pg import formatar_erro_conexao, formatar_erro_pg


def _permite_escrita() -> bool:
    return load_env().get("PERMITIR_ESCRITA", "false").strip().lower() in ("1", "true", "sim", "yes")


def _conn_kwargs() -> dict[str, Any]:
    env = load_env()
    return {
        "host": "localhost",
        "port": int(env["BANCO_PORTA"]),
        "user": env["POSTGRES_USER"],
        "password": env.get("POSTGRES_PASSWORD", ""),
        "dbname": env["BANCO_CONSULTA"],
    }


def _limites() -> tuple[int, int]:
    env = load_env()
    return int(env["LIMITE_LINHAS"]), int(env["TIMEOUT_CONSULTA_MS"])

# ---------- daqui para baixo o código é igual no consulta-externa ----------

SQL_META_COLUNAS = """
SELECT a.attrelid::bigint, a.attnum::int, n.nspname, c.relname, a.attname,
       format_type(a.atttypid, a.atttypmod), a.attnotnull,
       EXISTS (SELECT 1 FROM pg_constraint k
               WHERE k.conrelid = a.attrelid AND k.contype = 'p' AND a.attnum = ANY (k.conkey)) AS pk,
       (SELECT rn.nspname || '.' || rc.relname || '.' || ra.attname
          FROM pg_constraint k
          JOIN pg_class rc ON rc.oid = k.confrelid
          JOIN pg_namespace rn ON rn.oid = rc.relnamespace
          JOIN pg_attribute ra ON ra.attrelid = k.confrelid
                              AND ra.attnum = k.confkey[array_position(k.conkey, a.attnum)]
         WHERE k.conrelid = a.attrelid AND k.contype = 'f' AND a.attnum = ANY (k.conkey)
         LIMIT 1) AS fk
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE (a.attrelid, a.attnum) IN (SELECT * FROM unnest(%s::oid[], %s::int2[]))
"""

SQL_META_TIPOS = "SELECT oid::bigint, format_type(oid, NULL) FROM pg_type WHERE oid = ANY (%s::oid[])"


class ErroSql(Exception):
    """Erro do Postgres já formatado para a tela."""


def _valor(v: Any) -> Any:
    if v is None or isinstance(v, (bool, int, float, str, dict, list)):
        return v
    if isinstance(v, decimal.Decimal):
        return str(v)
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat(sep=" ") if isinstance(v, datetime.datetime) else v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (memoryview, bytes, bytearray)):
        b = bytes(v)
        return "\\x" + b[:64].hex() + ("…" if len(b) > 64 else "")
    return str(v)


def _metadados(conn, description, database: str) -> list[dict[str, Any]]:
    origens = [(d.table_oid, d.table_column) for d in description if d.table_oid]
    por_origem: dict[tuple[int, int], tuple] = {}
    tipos: dict[int, str] = {}
    with conn.cursor() as cur:
        if origens:
            cur.execute(SQL_META_COLUNAS, ([o for o, _ in origens], [c for _, c in origens]))
            for row in cur.fetchall():
                por_origem[(row[0], row[1])] = row
        cur.execute(SQL_META_TIPOS, ([d.type_code for d in description],))
        tipos = {oid: nome for oid, nome in cur.fetchall()}

    colunas = []
    for d in description:
        info = por_origem.get((d.table_oid, d.table_column)) if d.table_oid else None
        if info:
            _, _, schema, tabela, coluna, tipo, notnull, pk, fk = info
            colunas.append({
                "name": d.name,
                "type": tipo,
                "nullable": not notnull,
                "pk": bool(pk),
                "fk": fk,
                "source": f"{schema}.{tabela}.{coluna}",
                "table": f"{database}.{schema}.{tabela}",
            })
        else:
            colunas.append({
                "name": d.name,
                "type": tipos.get(d.type_code, str(d.type_code)),
                "nullable": None,
                "pk": False,
                "fk": None,
                "source": None,
                "table": None,
            })
    return colunas


def _formatar_erro(exc) -> str:
    texto = (getattr(exc, "pgerror", None) or str(exc) or "erro").strip()
    return texto


def executar_sql(sql: str, limite: int | None = None) -> dict[str, Any]:
    import psycopg2

    texto = (sql or "").strip()
    if not texto:
        raise ValueError("Consulta vazia.")
    limite_padrao, timeout_ms = _limites()
    limite = max(1, min(int(limite or limite_padrao), limite_padrao))
    kwargs = _conn_kwargs()

    inicio = time.time()
    try:
        conn = psycopg2.connect(
            **kwargs,
            options=f"-c statement_timeout={int(timeout_ms)}",
            application_name="consulta-externa",
            connect_timeout=5,
        )
    except psycopg2.OperationalError as exc:
        raise ErroSql(formatar_erro_conexao(exc, kwargs["host"], kwargs["port"], kwargs["dbname"])) from exc
    try:
        conn.set_session(autocommit=True, readonly=not _permite_escrita())
        with conn.cursor() as cur:
            try:
                cur.execute(texto)
            except psycopg2.Error as exc:
                raise ErroSql(formatar_erro_pg(exc, texto)) from exc
            elapsed = int((time.time() - inicio) * 1000)
            resposta: dict[str, Any] = {
                "status": cur.statusmessage,
                "rowcount": cur.rowcount,
                "elapsed_ms": elapsed,
                "database": kwargs["dbname"],
                "columns": [],
                "rows": [],
                "row_count": 0,
                "truncated": False,
                "limit": limite,
            }
            if cur.description is None:
                return resposta
            linhas = cur.fetchmany(limite + 1)
            description = cur.description
        resposta["truncated"] = len(linhas) > limite
        linhas = linhas[:limite]
        resposta["rows"] = [[_valor(v) for v in linha] for linha in linhas]
        resposta["row_count"] = len(linhas)
        try:
            resposta["columns"] = _metadados(conn, description, kwargs["dbname"])
        except psycopg2.Error:
            resposta["columns"] = [{"name": d.name, "type": str(d.type_code)} for d in description]
        return resposta
    finally:
        conn.close()


def _quote_ident(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def preview_tabela(tabela_id: str, limite: int | None = None) -> dict[str, Any]:
    limite = max(1, min(int(limite or 100), _limites()[0]))
    if "." not in tabela_id:
        raise ValueError("Informe a tabela como esquema.nome")
    schema, nome = tabela_id.split(".", 1)
    existentes = {(t["schema"], t["tabela"]) for t in _fetch_raw()["tabelas"]}
    if (schema, nome) not in existentes:
        raise ValueError(f"Tabela não encontrada no catálogo: {tabela_id}")
    sql = f"SELECT * FROM {_quote_ident(schema)}.{_quote_ident(nome)} LIMIT {limite}"
    resultado = executar_sql(sql, limite)
    resultado["sql"] = sql
    return resultado


def get_autocomplete(force: bool = False) -> dict[str, dict[str, list[list[str]]]]:
    """{esquema: {tabela: [[coluna, tipo], ...]}} a partir do catálogo em cache."""
    raw = _fetch_raw(force=force)
    mapa: dict[str, dict[str, list[list[str]]]] = {s: {} for s in raw["esquemas"]}
    for t in raw["tabelas"]:
        mapa.setdefault(t["schema"], {})[t["tabela"]] = []
    for c in raw["colunas"]:
        tabelas = mapa.get(c["schema"], {})
        if c["tabela"] in tabelas:
            tabelas[c["tabela"]].append([c["coluna"], c["tipo"]])
    return mapa
