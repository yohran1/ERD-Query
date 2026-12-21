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
import re
import secrets
import tempfile
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

import nuvem
from catalog import _ler_catalogo_bruto
from config import RAIZ, carregar_env
from erros_pg import formatar_erro_conexao, formatar_erro_pg
from export_xlsx import ExportacaoCancelada, gerar_xlsx_streaming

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
    """LIMITE_LINHAS ficou obsoleto (o resultado vem em blocos de TAMANHO_BLOCO, sem teto total)."""
    env = carregar_env()
    try:
        limite = int(env.get("LIMITE_LINHAS") or 0)
    except ValueError:
        limite = 0
    return limite, int(env["TIMEOUT_CONSULTA_MS"])


NOME_APLICACAO = "consulta-externa"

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


# Resultados de leitura vêm em blocos por um cursor no banco (DECLARE SCROLL CURSOR), sem teto total.
TAMANHO_BLOCO = 50_000
MAX_SESSOES = 4
# Sessão parada fecha sozinha: não segurar uma transação aberta no banco (RDS) à toa.
SESSAO_OCIOSA_S = 300
LOTE_EXPORTACAO = 10_000
EXPORTACAO_VALIDADE_S = 1800

_INICIO_LEITURA = re.compile(
    r"^(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*(?:\(|(?:select|with|values|table)\b)",
    re.IGNORECASE | re.DOTALL,
)

_SO_COMENTARIOS = re.compile(r"^(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/|;)*$", re.DOTALL)
_MARCA_DOLAR = re.compile(r"\$(?:[A-Za-z_]\w*)?\$")


def _varios_comandos(texto: str) -> bool:
    """True se houver código depois de um ";" fora de strings, $tag$...$tag$ e comentários."""
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if texto.startswith("--", i):
            fim = texto.find("\n", i)
            i = n if fim < 0 else fim
            continue
        if texto.startswith("/*", i):
            nivel, i = 1, i + 2
            while i < n and nivel:
                if texto.startswith("/*", i):
                    nivel, i = nivel + 1, i + 2
                elif texto.startswith("*/", i):
                    nivel, i = nivel - 1, i + 2
                else:
                    i += 1
            continue
        if c in "'\"":
            com_escape = c == "'" and i > 0 and texto[i - 1] in "eE" and (i < 2 or not (texto[i - 2].isalnum() or texto[i - 2] in "_$"))
            i += 1
            while i < n:
                if com_escape and texto[i] == "\\":
                    i += 2
                    continue
                if texto[i] == c:
                    if i + 1 < n and texto[i + 1] == c:
                        i += 2
                        continue
                    break
                i += 1
            i += 1
            continue
        if c == "$":
            marca = _MARCA_DOLAR.match(texto, i)
            if marca:
                fim = texto.find(marca.group(0), marca.end())
                i = n if fim < 0 else fim + len(marca.group(0))
                continue
        if c == ";":
            return not _SO_COMENTARIOS.match(texto[i + 1:])
        i += 1
    return False


def _leitura_simples(texto: str) -> bool:
    return bool(_INICIO_LEITURA.match(texto)) and not _varios_comandos(texto)


_sessoes: dict[str, dict[str, Any]] = {}
_exportacoes: dict[str, dict[str, Any]] = {}
_trava_sessoes = threading.Lock()
_trava_exportacoes = threading.Lock()
_limpeza_iniciada = False

# Execuções em andamento, pelo id que a página manda: permite mostrar a fase e cancelar no banco.
_execucoes: dict[str, dict[str, Any]] = {}
_cancelamentos_antecipados: dict[str, float] = {}
_trava_execucoes = threading.Lock()
_ID_EXECUCAO = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MENSAGEM_CANCELADA = "Consulta cancelada pelo usuário."
TEMPO_LIMITE_TOTAL_MS = 30_000


class ExecucaoCancelada(ErroSql):
    """A página cancelou a execução antes de terminar."""


def _registrar_execucao(id_execucao: str | None) -> dict[str, Any] | None:
    id_execucao = str(id_execucao or "")
    if not _ID_EXECUCAO.match(id_execucao):
        return None
    execucao = {
        "fase": "conectando", "inicio": time.time(), "conexao": None, "cancelado": False,
        "parametros": None, "pid": None, "removida": False, "auxiliar": None, "trava_espera": threading.Lock(),
        "espera": None, "espera_em": 0.0, "espera_falhou": False,
    }
    with _trava_execucoes:
        agora = time.time()
        for chave in [c for c, quando in _cancelamentos_antecipados.items() if agora - quando > 120]:
            del _cancelamentos_antecipados[chave]
        # O cancelamento pode chegar antes da própria consulta (a página desistiu logo).
        if _cancelamentos_antecipados.pop(id_execucao, None) is not None:
            execucao["cancelado"] = True
        _execucoes[id_execucao] = execucao
    return execucao


def _remover_execucao(id_execucao: str | None, execucao: dict[str, Any] | None) -> None:
    if execucao is None:
        return
    with _trava_execucoes:
        if _execucoes.get(str(id_execucao)) is execucao:
            del _execucoes[str(id_execucao)]
    execucao["removida"] = True
    if execucao["trava_espera"].acquire(timeout=3):
        try:
            if execucao["auxiliar"] is not None:
                _encerrar_conexao(execucao["auxiliar"], False)
                execucao["auxiliar"] = None
        finally:
            execucao["trava_espera"].release()


def _fase(execucao: dict[str, Any] | None, fase: str, conexao=None, verificar: bool = True) -> None:
    if execucao is None:
        return
    if conexao is not None:
        execucao["conexao"] = conexao
        # Lido aqui, antes da consulta: outra thread não deve usar esta conexão enquanto ela executa.
        execucao["pid"] = conexao.get_backend_pid()
    if verificar and execucao["cancelado"]:
        raise ExecucaoCancelada(MENSAGEM_CANCELADA)
    execucao["fase"] = fase


def _insistir_cancelamento(id_execucao: str, execucao: dict[str, Any]) -> None:
    # Um cancel que chega ao banco antes do comando começar é ignorado por ele: repete por alguns segundos.
    for _ in range(10):
        with _trava_execucoes:
            if _execucoes.get(id_execucao) is not execucao:
                return
        conexao = execucao["conexao"]
        if conexao is not None and not conexao.closed and execucao["fase"] in ("no_banco", "preparando"):
            try:
                conexao.cancel()
            except Exception:  # noqa: BLE001 — conexão caindo: a execução termina sozinha
                pass
        time.sleep(0.5)


def cancelar_execucao(id_execucao: str | None) -> dict[str, Any]:
    id_execucao = str(id_execucao or "")
    if not _ID_EXECUCAO.match(id_execucao):
        raise ValueError("Execução inválida.")
    with _trava_execucoes:
        execucao = _execucoes.get(id_execucao)
        if execucao is None:
            if len(_cancelamentos_antecipados) < 500:
                _cancelamentos_antecipados[id_execucao] = time.time()
            return {"cancelada": True}
        execucao["cancelado"] = True
    threading.Thread(target=_insistir_cancelamento, args=(id_execucao, execucao),
                     name="cancelar-consulta", daemon=True).start()
    return {"cancelada": True}


ESPERA_APOS_S = 5
INTERVALO_ESPERA_S = 5
SQL_ESPERA = ("SELECT state, wait_event_type, wait_event, pg_blocking_pids(pid) "
              "FROM pg_stat_activity WHERE pid = %s")


def _classificar_espera(estado: str | None, tipo: str | None, evento: str | None,
                        bloqueadores: list | None) -> dict[str, Any]:
    if tipo == "Lock" or bloqueadores:
        return {"tipo": "bloqueio", "evento": evento, "bloqueadores": list(bloqueadores or [])[:5]}
    if tipo == "IO":
        return {"tipo": "disco", "evento": evento, "bloqueadores": []}
    if tipo == "Client" and evento == "ClientWrite":
        return {"tipo": "enviando", "evento": evento, "bloqueadores": []}
    return {"tipo": "processando", "evento": evento or estado, "bloqueadores": []}


def _ler_espera(execucao: dict[str, Any]) -> dict[str, Any] | None:
    """O que o backend da consulta está fazendo no banco (pg_stat_activity), numa conexão auxiliar."""
    import psycopg2

    if execucao["removida"] or not execucao["pid"] or not execucao["parametros"]:
        return None
    auxiliar = execucao["auxiliar"]
    try:
        if auxiliar is None or auxiliar.closed:
            auxiliar = _conectar(execucao["parametros"], 2000)
            auxiliar.set_session(autocommit=True, readonly=True)
            execucao["auxiliar"] = auxiliar
        with auxiliar.cursor() as cursor:
            cursor.execute(SQL_ESPERA, (execucao["pid"],))
            linha = cursor.fetchone()
    except (psycopg2.Error, ErroSql):
        execucao["espera_falhou"] = True
        return None
    if not linha:
        return None
    return _classificar_espera(*linha)


def situacao_execucao(id_execucao: str | None) -> dict[str, Any]:
    with _trava_execucoes:
        execucao = _execucoes.get(str(id_execucao or ""))
        if execucao is None:
            return {"fase": "fora", "segundos": None, "cancelado": False, "espera": None}
        segundos = time.time() - execucao["inicio"]
    if execucao["fase"] != "no_banco" or segundos < ESPERA_APOS_S or execucao["espera_falhou"]:
        execucao["espera"] = None
    elif time.time() - execucao["espera_em"] >= INTERVALO_ESPERA_S and execucao["trava_espera"].acquire(blocking=False):
        # Uma leitura a cada INTERVALO_ESPERA_S, mesmo com a página perguntando a cada segundo.
        try:
            execucao["espera"] = _ler_espera(execucao)
            execucao["espera_em"] = time.time()
        finally:
            execucao["trava_espera"].release()
    return {
        "fase": execucao["fase"],
        "segundos": round(segundos, 1),
        "cancelado": execucao["cancelado"],
        "espera": execucao["espera"],
    }


def _conectar(parametros: dict[str, Any], tempo_limite_ms: int):
    import psycopg2

    try:
        return psycopg2.connect(
            **parametros,
            options=f"-c statement_timeout={int(tempo_limite_ms)}",
            application_name=NOME_APLICACAO,
            connect_timeout=5,
        )
    except psycopg2.OperationalError as excecao:
        raise ErroSql(formatar_erro_conexao(excecao, parametros["host"], parametros["port"], parametros["dbname"])) from excecao


def _colunas_resultado(conexao, descricao, banco: str, em_transacao: bool) -> list[dict[str, Any]]:
    import psycopg2

    if em_transacao:
        with conexao.cursor() as cursor:
            cursor.execute("SAVEPOINT erd_metadados")
    try:
        colunas = _metadados(conexao, descricao, banco)
    except psycopg2.Error:
        if em_transacao:
            with conexao.cursor() as cursor:
                cursor.execute("ROLLBACK TO SAVEPOINT erd_metadados")
        return [{"name": d.name, "type": str(d.type_code)} for d in descricao]
    if em_transacao:
        with conexao.cursor() as cursor:
            cursor.execute("RELEASE SAVEPOINT erd_metadados")
    return colunas


def _resposta_base(parametros: dict[str, Any], inicio: float) -> dict[str, Any]:
    return {
        "status": "SELECT",
        "rowcount": -1,
        "elapsed_ms": int((time.time() - inicio) * 1000),
        "database": parametros["dbname"],
        "columns": [],
        "rows": [],
        "row_count": 0,
        "truncated": False,
        "limit": None,
        "paginado": False,
        "sessao": None,
        "offset": 0,
        "tem_mais": False,
        "total": None,
        "tem_limite": False,
        "limite_direto": False,
        "tamanho_bloco": TAMANHO_BLOCO,
    }


def _encerrar_conexao(conexao, efetivar: bool) -> None:
    try:
        if not conexao.closed:
            if efetivar:
                conexao.commit()
            else:
                conexao.rollback()
    except Exception:  # noqa: BLE001 — conexão já caída: só fechar
        pass
    try:
        conexao.close()
    except Exception:  # noqa: BLE001
        pass


def _fechar_sessao_interna(sessao: dict[str, Any]) -> None:
    sessao["fechada"] = True
    if sessao["trava"].acquire(timeout=1):
        try:
            _encerrar_conexao(sessao["conexao"], sessao["escrita"])
        finally:
            sessao["trava"].release()
    else:
        # Um bloco ainda está sendo lido: cancela no banco; quem está lendo fecha a conexão.
        try:
            sessao["conexao"].cancel()
        except Exception:  # noqa: BLE001
            pass


def fechar_sessao(token: str | None) -> None:
    if not token:
        return
    with _trava_sessoes:
        sessao = _sessoes.pop(str(token), None)
    if sessao:
        _fechar_sessao_interna(sessao)


def fechar_todas_sessoes() -> None:
    """Chamado ao trocar de banco ou de modo de escrita."""
    with _trava_sessoes:
        abertas = list(_sessoes.values())
        _sessoes.clear()
    for sessao in abertas:
        _fechar_sessao_interna(sessao)


def _limpar_expiradas() -> None:
    agora = time.time()
    with _trava_sessoes:
        vencidas = [t for t, s in _sessoes.items() if agora - s["uso"] > SESSAO_OCIOSA_S and not s["trava"].locked()]
        sessoes_vencidas = [_sessoes.pop(t) for t in vencidas]
    for sessao in sessoes_vencidas:
        _fechar_sessao_interna(sessao)
    with _trava_exportacoes:
        exportacoes_vencidas = [t for t, e in _exportacoes.items() if agora - e["criado"] > EXPORTACAO_VALIDADE_S]
        removidas = [_exportacoes.pop(t) for t in exportacoes_vencidas]
    for exportacao in removidas:
        exportacao["cancelado"].set()
        _apagar_arquivo(exportacao["caminho"])


def _iniciar_limpeza() -> None:
    global _limpeza_iniciada
    with _trava_sessoes:
        if _limpeza_iniciada:
            return
        _limpeza_iniciada = True

    def ciclo() -> None:
        while True:
            time.sleep(30)
            try:
                _limpar_expiradas()
            except Exception:  # noqa: BLE001 — a limpeza nunca derruba o servidor
                pass

    threading.Thread(target=ciclo, name="limpeza-consultas", daemon=True).start()


def _registrar_sessao(sessao: dict[str, Any]) -> str:
    token = secrets.token_urlsafe(18)
    with _trava_sessoes:
        excedentes = []
        while len(_sessoes) >= MAX_SESSOES:
            mais_antiga = min(_sessoes, key=lambda t: _sessoes[t]["uso"])
            excedentes.append(_sessoes.pop(mais_antiga))
        _sessoes[token] = sessao
    for antiga in excedentes:
        _fechar_sessao_interna(antiga)
    _iniciar_limpeza()
    return token


def _abrir_sessao(texto: str, parametros: dict[str, Any], conexao, inicio: float,
                  execucao: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Abre um cursor com rolagem e lê o primeiro bloco. None = não é leitura simples (usar o caminho direto)."""
    import psycopg2

    escrita = nuvem.escrita_ativa()
    conexao.set_session(autocommit=False, readonly=not escrita)
    cursor = conexao.cursor(name=f"consulta_{uuid.uuid4().hex[:12]}", scrollable=True)
    try:
        cursor.execute(texto)
    except psycopg2.Error:
        # DECLARE não executa o comando: se falhou (DML, SELECT INTO, vários comandos...), nada rodou.
        conexao.rollback()
        return None
    try:
        linhas = cursor.fetchmany(TAMANHO_BLOCO + 1)
    except psycopg2.Error as excecao:
        conexao.rollback()
        raise ErroSql(formatar_erro_pg(excecao, texto)) from excecao
    _fase(execucao, "preparando")
    descricao = cursor.description
    resposta = _resposta_base(parametros, inicio)
    tem_mais = len(linhas) > TAMANHO_BLOCO
    linhas = linhas[:TAMANHO_BLOCO]
    resposta.update({
        "paginado": True,
        "rows": [[_valor(v) for v in linha] for linha in linhas],
        "row_count": len(linhas),
        "tem_mais": tem_mais,
        "total": None if tem_mais else len(linhas),
        "tem_limite": _sem_ordem_e_limite(texto) is not None,
        "columns": _colunas_resultado(conexao, descricao, parametros["dbname"], em_transacao=True) if descricao else [],
    })
    _fase(execucao, "preparando")
    if not tem_mais:
        _encerrar_conexao(conexao, escrita)
        return resposta
    resposta["sessao"] = _registrar_sessao({
        "conexao": conexao,
        "cursor": cursor,
        "sql": texto,
        "escrita": escrita,
        "trava": threading.Lock(),
        "uso": time.time(),
        "total": None,
        "fechada": False,
    })
    return resposta


def executar_sql(sql: str, limite: int | None = None, paginar: bool = True,
                 fechar_anterior: str | None = None, id_execucao: str | None = None) -> dict[str, Any]:
    fechar_sessao(fechar_anterior)
    texto = (sql or "").strip()
    if not texto:
        raise ValueError("Consulta vazia.")
    _, tempo_limite_ms = _limites()
    limite = max(1, min(int(limite or TAMANHO_BLOCO), TAMANHO_BLOCO))
    parametros = _parametros_conexao()

    execucao = _registrar_execucao(id_execucao)
    if execucao is not None:
        execucao["parametros"] = parametros
    try:
        return _executar(texto, limite, paginar, parametros, tempo_limite_ms, execucao)
    finally:
        _remover_execucao(id_execucao, execucao)


def _executar(texto: str, limite: int, paginar: bool, parametros: dict[str, Any], tempo_limite_ms: int,
              execucao: dict[str, Any] | None) -> dict[str, Any]:
    import psycopg2

    inicio = time.time()
    _fase(execucao, "conectando")
    conexao = _conectar(parametros, tempo_limite_ms)
    sessao_aberta = False
    try:
        _fase(execucao, "no_banco", conexao)
        leitura = _leitura_simples(texto)
        limite_direto = leitura and _limite_cabe_num_bloco(texto)
        if paginar and leitura and not limite_direto:
            resposta = _abrir_sessao(texto, parametros, conexao, inicio, execucao)
            if resposta is not None:
                sessao_aberta = bool(resposta["sessao"])
                return resposta
            _fase(execucao, "no_banco")
        conexao.set_session(autocommit=True, readonly=not nuvem.escrita_ativa())
        with conexao.cursor() as cursor:
            try:
                cursor.execute(texto)
            except psycopg2.Error as excecao:
                raise ErroSql(formatar_erro_pg(excecao, texto)) from excecao
            # Com escrita o comando já foi efetivado: não dá mais para dizer que foi cancelado.
            _fase(execucao, "preparando", verificar=False)
            resposta = _resposta_base(parametros, inicio)
            resposta.update({"status": cursor.statusmessage, "rowcount": cursor.rowcount, "limit": limite})
            if cursor.description is None:
                return resposta
            linhas = cursor.fetchmany(limite + 1)
            descricao = cursor.description
        resposta["truncated"] = len(linhas) > limite
        linhas = linhas[:limite]
        resposta["rows"] = [[_valor(v) for v in linha] for linha in linhas]
        resposta["row_count"] = len(linhas)
        resposta["columns"] = _colunas_resultado(conexao, descricao, parametros["dbname"], em_transacao=False)
        if limite_direto and paginar:
            resposta["limite_direto"] = True
            resposta["total"] = len(linhas)
            resposta["tem_limite"] = _sem_ordem_e_limite(texto) is not None
        return resposta
    finally:
        if not sessao_aberta:
            _encerrar_conexao(conexao, False)


def buscar_bloco(token: str, offset: int) -> dict[str, Any]:
    """Lê TAMANHO_BLOCO linhas a partir de offset (0 = primeira linha), para frente ou para trás."""
    import psycopg2

    with _trava_sessoes:
        sessao = _sessoes.get(str(token or ""))
    if not sessao:
        raise ValueError("Esta consulta expirou (ficou parada mais de 5 minutos ou o banco mudou). "
                         "Rode a consulta de novo.")
    offset = max(0, int(offset or 0))
    with sessao["trava"]:
        if sessao["fechada"]:
            _encerrar_conexao(sessao["conexao"], sessao["escrita"])
            raise ValueError("Esta consulta foi encerrada. Rode a consulta de novo.")
        sessao["uso"] = time.time()
        try:
            sessao["cursor"].scroll(offset, mode="absolute")
            linhas = sessao["cursor"].fetchmany(TAMANHO_BLOCO + 1)
        except psycopg2.Error as excecao:
            with _trava_sessoes:
                _sessoes.pop(str(token), None)
            sessao["fechada"] = True
            _encerrar_conexao(sessao["conexao"], False)
            raise ErroSql(formatar_erro_pg(excecao, sessao["sql"])) from excecao
        sessao["uso"] = time.time()
    tem_mais = len(linhas) > TAMANHO_BLOCO
    linhas = linhas[:TAMANHO_BLOCO]
    if not tem_mais:
        sessao["total"] = offset + len(linhas)
    return {
        "sessao": token,
        "offset": offset,
        "rows": [[_valor(v) for v in linha] for linha in linhas],
        "row_count": len(linhas),
        "tem_mais": tem_mais,
        "total": sessao["total"],
    }


_PALAVRA = re.compile(r"[^\W\d][\w$]*")
_INICIOS_CONSULTA = {"select", "union", "intersect", "except", "values", "table"}


def _palavras_nivel_zero(texto: str) -> list[tuple[str, int]]:
    """Palavras fora de parênteses, strings, $tag$...$tag$ e comentários, com a posição no texto."""
    palavras: list[tuple[str, int]] = []
    i, n, nivel = 0, len(texto), 0
    while i < n:
        c = texto[i]
        if texto.startswith("--", i):
            fim = texto.find("\n", i)
            i = n if fim < 0 else fim
            continue
        if texto.startswith("/*", i):
            profundidade, i = 1, i + 2
            while i < n and profundidade:
                if texto.startswith("/*", i):
                    profundidade, i = profundidade + 1, i + 2
                elif texto.startswith("*/", i):
                    profundidade, i = profundidade - 1, i + 2
                else:
                    i += 1
            continue
        if c in "'\"":
            com_escape = c == "'" and i > 0 and texto[i - 1] in "eE" and (i < 2 or not (texto[i - 2].isalnum() or texto[i - 2] in "_$"))
            i += 1
            while i < n:
                if com_escape and texto[i] == "\\":
                    i += 2
                    continue
                if texto[i] == c:
                    if i + 1 < n and texto[i + 1] == c:
                        i += 2
                        continue
                    break
                i += 1
            i += 1
            continue
        if c == "$":
            marca = _MARCA_DOLAR.match(texto, i)
            if marca:
                fim = texto.find(marca.group(0), marca.end())
                i = n if fim < 0 else fim + len(marca.group(0))
                continue
        if c == "(":
            nivel += 1
        elif c == ")":
            nivel = max(0, nivel - 1)
        else:
            palavra = _PALAVRA.match(texto, i)
            if palavra:
                if nivel == 0:
                    palavras.append((palavra.group(0).lower(), i))
                i = palavra.end()
                continue
        i += 1
    return palavras


def _clausulas_finais(texto: str) -> list[tuple[str, int]]:
    """ORDER/LIMIT/OFFSET/FETCH do fim da consulta (nível 0, depois do último SELECT/UNION...)."""
    palavras = _palavras_nivel_zero(texto)
    ultima = max((i for i, (p, _) in enumerate(palavras) if p in _INICIOS_CONSULTA), default=-1)
    clausulas = []
    for indice in range(ultima + 1, len(palavras)):
        palavra, posicao = palavras[indice]
        if indice > 0 and palavras[indice - 1][0] == "as":
            continue
        proxima = palavras[indice + 1][0] if indice + 1 < len(palavras) else ""
        if (palavra == "order" and proxima == "by") or palavra in ("limit", "offset", "fetch"):
            clausulas.append((palavra, posicao))
    return clausulas


def _sem_ordem_e_limite(texto: str) -> str | None:
    """Consulta sem o ORDER BY/LIMIT/OFFSET/FETCH do fim. None = não termina em LIMIT/FETCH."""
    clausulas = _clausulas_finais(texto)
    if not any(palavra in ("limit", "fetch") for palavra, _ in clausulas):
        return None
    return texto[:clausulas[0][1]].rstrip() or None


_NUMERO_LIMIT = re.compile(r"limit\s+(\d+)", re.IGNORECASE)
_NUMERO_FETCH = re.compile(r"fetch\s+(?:first|next)\s+(\d+\s+)?rows?\s+(?:only|with\s+ties)\b", re.IGNORECASE)
_DEPOIS_DO_NUMERO = re.compile(r"(?:$|;|--|/\*|offset\b|fetch\b|for\b)", re.IGNORECASE)


def _limite_final(texto: str) -> int | None:
    """Número do LIMIT n / FETCH FIRST n ROWS do fim. None = sem limite fixo (LIMIT ALL, expressão...)."""
    for palavra, posicao in _clausulas_finais(texto):
        if palavra == "limit":
            achado = _NUMERO_LIMIT.match(texto, posicao)
            if achado and _DEPOIS_DO_NUMERO.match(texto[achado.end():].lstrip()):
                return int(achado.group(1))
            return None
        if palavra == "fetch":
            achado = _NUMERO_FETCH.match(texto, posicao)
            if achado:
                return int(achado.group(1)) if achado.group(1) else 1
            return None
    return None


def _limite_cabe_num_bloco(texto: str) -> bool:
    """Leitura que termina em LIMIT pequeno: roda direto, como o DBeaver (em cursor o PostgreSQL usa
    outro plano e nunca usa workers paralelos, o que pode tornar um ORDER BY numa tabela enorme lento)."""
    limite = _limite_final(texto)
    return limite is not None and limite <= TAMANHO_BLOCO


def contar_total(sql: str, id_execucao: str | None = None) -> dict[str, Any]:
    """Conta as linhas da consulta sem o LIMIT do fim, só leitura e com teto de tempo."""
    import psycopg2

    texto = (sql or "").strip()
    base = _sem_ordem_e_limite(texto) if _leitura_simples(texto) else None
    if base is None:
        return {"total": None, "motivo": "sem_limite"}
    _, tempo_limite_ms = _limites()
    tempo = TEMPO_LIMITE_TOTAL_MS if tempo_limite_ms <= 0 else min(tempo_limite_ms, TEMPO_LIMITE_TOTAL_MS)
    parametros = _parametros_conexao()
    consulta = f"SELECT count(*) FROM (\n{base}\n) AS total_sem_limite"
    inicio = time.time()
    execucao = _registrar_execucao(id_execucao)
    if execucao is not None:
        execucao["parametros"] = parametros
    try:
        _fase(execucao, "conectando")
        conexao = _conectar(parametros, tempo)
        try:
            _fase(execucao, "no_banco", conexao)
            conexao.set_session(autocommit=True, readonly=True)
            with conexao.cursor() as cursor:
                cursor.execute(consulta)
                total = cursor.fetchone()[0]
        finally:
            _encerrar_conexao(conexao, False)
    except ExecucaoCancelada:
        return {"total": None, "motivo": "cancelado"}
    except psycopg2.Error as excecao:
        if execucao is not None and execucao["cancelado"]:
            return {"total": None, "motivo": "cancelado"}
        if getattr(excecao, "pgcode", None) == "57014":
            return {"total": None, "motivo": "tempo", "limite_ms": tempo}
        return {"total": None, "motivo": "erro", "erro": formatar_erro_pg(excecao, consulta)}
    finally:
        _remover_execucao(id_execucao, execucao)
    return {"total": int(total), "motivo": None, "elapsed_ms": int((time.time() - inicio) * 1000)}


def _apagar_arquivo(caminho: Path) -> None:
    try:
        caminho.unlink(missing_ok=True)
    except OSError:
        pass


def _gerar_exportacao(exportacao: dict[str, Any], texto: str, parametros: dict[str, Any], tempo_limite_ms: int) -> None:
    import psycopg2

    conexao = None
    try:
        conexao = _conectar(parametros, tempo_limite_ms)
        # Sempre só leitura: a exportação roda o SQL de novo e nunca pode alterar dados.
        conexao.set_session(autocommit=False, readonly=True)
        # LIMIT pequeno roda direto, com o mesmo plano da tela (cabe na memória: até TAMANHO_BLOCO linhas).
        if _limite_cabe_num_bloco(texto):
            cursor = conexao.cursor()
        else:
            cursor = conexao.cursor(name=f"exportacao_{uuid.uuid4().hex[:12]}")
        try:
            cursor.execute(texto)
            primeiro_lote = cursor.fetchmany(LOTE_EXPORTACAO)
        except psycopg2.Error as excecao:
            raise ErroSql(formatar_erro_pg(excecao, texto)) from excecao
        nomes = [d.name for d in (cursor.description or [])]
        if not nomes:
            raise ValueError("A consulta não retornou colunas para exportar.")

        def linhas():
            lote = primeiro_lote
            while lote:
                for linha in lote:
                    yield [_valor(v) for v in linha]
                try:
                    lote = cursor.fetchmany(LOTE_EXPORTACAO)
                except psycopg2.Error as excecao:
                    raise ErroSql(formatar_erro_pg(excecao, texto)) from excecao

        def progresso(quantidade: int, fase: str) -> None:
            exportacao["linhas"] = quantidade
            exportacao["fase"] = fase

        total = gerar_xlsx_streaming(nomes, linhas(), exportacao["caminho"], progresso,
                                     exportacao["cancelado"].is_set)
        if exportacao["cancelado"].is_set():
            raise ExportacaoCancelada()
        exportacao["linhas"] = total
        exportacao["estado"] = "pronto"
    except ExportacaoCancelada:
        exportacao["estado"] = "cancelada"
        _apagar_arquivo(exportacao["caminho"])
    except (ErroSql, ValueError) as excecao:
        exportacao["estado"] = "erro"
        exportacao["erro"] = str(excecao)
        _apagar_arquivo(exportacao["caminho"])
    except Exception as excecao:  # noqa: BLE001 — o erro vai para a tela pela situação da exportação
        traceback.print_exc()
        exportacao["estado"] = "erro"
        exportacao["erro"] = f"Falha ao gerar o Excel: {excecao}"
        _apagar_arquivo(exportacao["caminho"])
    finally:
        if conexao is not None:
            _encerrar_conexao(conexao, False)


def iniciar_exportacao(sql: str) -> dict[str, Any]:
    """Gera em segundo plano o Excel com todas as linhas da consulta; a tela acompanha pela situação."""
    texto = (sql or "").strip()
    if not texto:
        raise ValueError("Consulta vazia.")
    if not _leitura_simples(texto):
        raise ValueError("A exportação completa funciona só para uma consulta de leitura por vez "
                         "(SELECT, WITH, VALUES ou TABLE).")
    _, tempo_limite_ms = _limites()
    parametros = _parametros_conexao()
    token = secrets.token_urlsafe(18)
    exportacao = {
        "estado": "gerando",
        "fase": "lendo",
        "linhas": 0,
        "erro": None,
        "caminho": Path(tempfile.gettempdir()) / f"{NOME_APLICACAO}_exportacao_{token}.xlsx",
        "nome": f"consulta_{time.strftime('%d-%m-%Y_%H-%M-%S')}.xlsx",
        "criado": time.time(),
        "cancelado": threading.Event(),
    }
    with _trava_exportacoes:
        # Uma exportação por vez: a anterior que ainda estiver gerando é cancelada.
        anteriores = list(_exportacoes.items())
        _exportacoes.clear()
        _exportacoes[token] = exportacao
    for _, anterior in anteriores:
        anterior["cancelado"].set()
        if anterior["estado"] != "gerando":
            _apagar_arquivo(anterior["caminho"])
    _iniciar_limpeza()
    threading.Thread(target=_gerar_exportacao, args=(exportacao, texto, parametros, tempo_limite_ms),
                     name="exportacao-excel", daemon=True).start()
    return {"token": token}


def _obter_exportacao(token: str) -> dict[str, Any]:
    with _trava_exportacoes:
        exportacao = _exportacoes.get(str(token or ""))
    if not exportacao:
        raise ValueError("Exportação não encontrada ou expirada. Clique em Exportar Excel de novo.")
    return exportacao


def situacao_exportacao(token: str) -> dict[str, Any]:
    exportacao = _obter_exportacao(token)
    return {
        "estado": exportacao["estado"],
        "fase": exportacao["fase"],
        "linhas": exportacao["linhas"],
        "erro": exportacao["erro"],
        "nome": exportacao["nome"],
    }


def cancelar_exportacao(token: str) -> dict[str, Any]:
    with _trava_exportacoes:
        exportacao = _exportacoes.pop(str(token or ""), None)
    if exportacao:
        exportacao["cancelado"].set()
        if exportacao["estado"] != "gerando":
            _apagar_arquivo(exportacao["caminho"])
    return {"cancelada": bool(exportacao)}


def arquivo_exportacao(token: str) -> tuple[Path, str]:
    exportacao = _obter_exportacao(token)
    if exportacao["estado"] != "pronto":
        raise ValueError("O Excel ainda não está pronto.")
    return exportacao["caminho"], exportacao["nome"]


def concluir_download(token: str) -> None:
    with _trava_exportacoes:
        exportacao = _exportacoes.pop(str(token or ""), None)
    if exportacao:
        _apagar_arquivo(exportacao["caminho"])


def _citar_identificador(nome: str) -> str:
    return '"' + nome.replace('"', '""') + '"'


def pre_visualizar_tabela(tabela_id: str, limite: int | None = None) -> dict[str, Any]:
    limite = max(1, min(int(limite or 100), 1000))
    if "." not in tabela_id:
        raise ValueError("Informe a tabela como esquema.nome")
    esquema, nome = tabela_id.split(".", 1)
    bruto = _ler_catalogo_bruto()
    existentes = {(t["schema"], t["tabela"]) for t in bruto["tabelas"]}
    existentes.update((v["schema"], v["nome"]) for v in bruto.get("views") or [])
    if (esquema, nome) not in existentes:
        raise ValueError(f"Tabela não encontrada no catálogo: {tabela_id}")
    sql = f"SELECT * FROM {_citar_identificador(esquema)}.{_citar_identificador(nome)} LIMIT {limite}"
    resultado = executar_sql(sql, limite, paginar=False)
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
