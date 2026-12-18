"""Execução de SQL da consulta externa (aba Consulta SQL).

Usa psycopg2 (instalado no .venv do projeto, via requirements.txt) porque o cursor.description traz, para
cada coluna do resultado, a tabela/coluna de origem (table_oid/table_column) — é o
que permite mostrar tipo, PK e FK no cabeçalho, como o DBeaver.

A sessão é readonly até o usuário clicar em Ativar escrita, o que só é aceito com
PERMITIR_ESCRITA=true no .env (padrão false). Banco local ou nuvem: nuvem.parametros_ativos().
"""
from __future__ import annotations

import datetime
import decimal
import time
import uuid
from typing import Any

import nuvem
from catalog import _ler_catalogo_bruto
from config import RAIZ, carregar_env
from erros_pg import formatar_erro_conexao, formatar_erro_pg

ARQUIVO_NUVEM = RAIZ / "nuvem.env"


def _permite_escrita() -> bool:
    """Teto do botão Ativar escrita: sem PERMITIR_ESCRITA=true no .env a escrita não pode ser ligada."""
    return carregar_env().get("PERMITIR_ESCRITA", "false").strip().lower() in ("1", "true", "sim", "yes")


def _parametros_locais() -> dict[str, Any]:
    env = carregar_env()
    return {
        "host": "localhost",
        "port": int(env["BANCO_PORTA"]),
        "user": env["POSTGRES_USER"],
        "password": env.get("POSTGRES_PASSWORD", ""),
        "dbname": env["BANCO_CONSULTA"],
    }


def _parametros_conexao() -> dict[str, Any]:
    return nuvem.parametros_ativos()


nuvem.configurar(ARQUIVO_NUVEM, _parametros_locais, _permite_escrita)


def _limites() -> tuple[int, int]:
    env = carregar_env()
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


def _metadados(conexao, descricao, banco: str) -> list[dict[str, Any]]:
    origens = [(d.table_oid, d.table_column) for d in descricao if d.table_oid]
    por_origem: dict[tuple[int, int], tuple] = {}
    tipos: dict[int, str] = {}
    with conexao.cursor() as cursor:
        if origens:
            cursor.execute(SQL_META_COLUNAS, ([o for o, _ in origens], [c for _, c in origens]))
            for registro in cursor.fetchall():
                por_origem[(registro[0], registro[1])] = registro
        cursor.execute(SQL_META_TIPOS, ([d.type_code for d in descricao],))
        tipos = {oid: nome for oid, nome in cursor.fetchall()}

    colunas = []
    for d in descricao:
        info = por_origem.get((d.table_oid, d.table_column)) if d.table_oid else None
        if info:
            _, _, esquema, tabela, coluna, tipo, nao_nulo, pk, fk = info
            colunas.append({
                "name": d.name,
                "type": tipo,
                "nullable": not nao_nulo,
                "pk": bool(pk),
                "fk": fk,
                "source": f"{esquema}.{tabela}.{coluna}",
                "table": f"{banco}.{esquema}.{tabela}",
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


def _formatar_erro(excecao) -> str:
    texto = (getattr(excecao, "pgerror", None) or str(excecao) or "erro").strip()
    return texto


def executar_sql(sql: str, limite: int | None = None) -> dict[str, Any]:
    import psycopg2

    texto = (sql or "").strip()
    if not texto:
        raise ValueError("Consulta vazia.")
    limite_padrao, tempo_limite_ms = _limites()
    limite = max(1, min(int(limite or limite_padrao), limite_padrao))
    parametros = _parametros_conexao()

    inicio = time.time()
    try:
        conexao = psycopg2.connect(
            **parametros,
            options=f"-c statement_timeout={int(tempo_limite_ms)}",
            application_name="consulta-externa",
            connect_timeout=5,
        )
    except psycopg2.OperationalError as excecao:
        raise ErroSql(formatar_erro_conexao(excecao, parametros["host"], parametros["port"], parametros["dbname"])) from excecao
    try:
        conexao.set_session(autocommit=True, readonly=not nuvem.escrita_ativa())
        with conexao.cursor() as cursor:
            try:
                cursor.execute(texto)
            except psycopg2.Error as excecao:
                raise ErroSql(formatar_erro_pg(excecao, texto)) from excecao
            decorrido_ms = int((time.time() - inicio) * 1000)
            resposta: dict[str, Any] = {
                "status": cursor.statusmessage,
                "rowcount": cursor.rowcount,
                "elapsed_ms": decorrido_ms,
                "database": parametros["dbname"],
                "columns": [],
                "rows": [],
                "row_count": 0,
                "truncated": False,
                "limit": limite,
            }
            if cursor.description is None:
                return resposta
            linhas = cursor.fetchmany(limite + 1)
            descricao = cursor.description
        resposta["truncated"] = len(linhas) > limite
        linhas = linhas[:limite]
        resposta["rows"] = [[_valor(v) for v in linha] for linha in linhas]
        resposta["row_count"] = len(linhas)
        try:
            resposta["columns"] = _metadados(conexao, descricao, parametros["dbname"])
        except psycopg2.Error:
            resposta["columns"] = [{"name": d.name, "type": str(d.type_code)} for d in descricao]
        return resposta
    finally:
        conexao.close()


def _citar_identificador(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def pre_visualizar_tabela(tabela_id: str, limite: int | None = None) -> dict[str, Any]:
    limite = max(1, min(int(limite or 100), _limites()[0]))
    if "." not in tabela_id:
        raise ValueError("Informe a tabela como esquema.nome")
    esquema, nome = tabela_id.split(".", 1)
    bruto = _ler_catalogo_bruto()
    existentes = {(t["schema"], t["tabela"]) for t in bruto["tabelas"]}
    existentes.update((v["schema"], v["nome"]) for v in bruto.get("views") or [])
    if (esquema, nome) not in existentes:
        raise ValueError(f"Tabela não encontrada no catálogo: {tabela_id}")
    sql = f"SELECT * FROM {_citar_identificador(esquema)}.{_citar_identificador(nome)} LIMIT {limite}"
    resultado = executar_sql(sql, limite)
    resultado["sql"] = sql
    return resultado


def obter_autocomplete(forcar: bool = False) -> dict[str, dict[str, list[list[str]]]]:
    """{esquema: {tabela_ou_view: [[coluna, tipo], ...]}} a partir do catálogo em cache."""
    bruto = _ler_catalogo_bruto(forcar=forcar)
    mapa: dict[str, dict[str, list[list[str]]]] = {s: {} for s in bruto["esquemas"]}
    for t in bruto["tabelas"]:
        mapa.setdefault(t["schema"], {})[t["tabela"]] = []
    for v in bruto.get("views") or []:
        mapa.setdefault(v["schema"], {})[v["nome"]] = []
    for c in bruto["colunas"]:
        tabelas = mapa.get(c["schema"], {})
        if c["tabela"] in tabelas:
            tabelas[c["tabela"]].append([c["coluna"], c["tipo"]])
    return mapa


def obter_tipos_objetos() -> dict[str, dict[str, str]]:
    """{esquema: {nome: "v" | "m"}} das views; o que não está aqui é tabela."""
    tipos: dict[str, dict[str, str]] = {}
    for v in _ler_catalogo_bruto().get("views") or []:
        tipos.setdefault(v["schema"], {})[v["nome"]] = v["tipo"]
    return tipos
