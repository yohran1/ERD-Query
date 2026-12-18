"""Conexões opcionais com PostgreSQL externos ("nuvem"), alternáveis com o banco local.

As conexões ficam em nuvem.json (local, nunca versionar), com a última usada (`ultima`): ao iniciar,
o servidor reabre essa conexão (restaurar_ultima). Um nuvem.env antigo vira a primeira conexão do
nuvem.json e fica intacto como cópia. A senha nunca é devolvida para a página.

Em memória ficam o banco ativo e a escrita ligada (começa desligada e desliga a cada troca).

Arquivo igual nos dois projetos (ERD local e consulta-externa); cada um chama configurar() no
consulta.py com o caminho do nuvem.env, os parâmetros do banco local e a regra de escrita.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

MODOS_SSL = ("require", "prefer", "disable", "verify-ca", "verify-full")
CAMPOS = ("host", "porta", "banco", "usuario", "senha", "sslmode")
CHAVES_LEGADO = {
    "host": "NUVEM_HOST",
    "porta": "NUVEM_PORTA",
    "banco": "NUVEM_BANCO",
    "usuario": "NUVEM_USUARIO",
    "senha": "NUVEM_SENHA",
    "sslmode": "NUVEM_SSLMODE",
}
LOCAL = "local"
TEMPO_CONEXAO_SEG = 8
TAMANHO_MAX_CAMPO = 255
TAMANHO_MAX_NOME = 80

_trava = threading.RLock()
_estado: dict[str, Any] = {"ativa_id": None, "escrita_ativa": False, "parametros": None, "aviso": ""}
_config: dict[str, Any] = {
    "arquivo": None,
    "arquivo_legado": None,
    "parametros_locais": None,
    "escrita_permitida": lambda: False,
    "preenchimento": None,
}


def configurar(
    arquivo_legado: Path,
    parametros_locais: Callable[[], dict[str, Any]],
    escrita_permitida: Callable[[], bool],
    preenchimento: Callable[[], dict[str, Any] | None] | None = None,
) -> None:
    arquivo_legado = Path(arquivo_legado)
    _config.update({
        "arquivo": arquivo_legado.with_name("nuvem.json"),
        "arquivo_legado": arquivo_legado,
        "parametros_locais": parametros_locais,
        "escrita_permitida": escrita_permitida,
        "preenchimento": preenchimento,
    })


# ---------- arquivo ----------

def _tirar_aspas(valor: str) -> str:
    valor = valor.strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
        return valor[1:-1]
    return valor


def _ler_legado() -> dict[str, str]:
    arquivo = _config["arquivo_legado"]
    if not arquivo or not arquivo.is_file():
        return {}
    brutos: dict[str, str] = {}
    for linha in arquivo.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if not linha.strip() or linha.lstrip().startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        brutos[chave.strip()] = _tirar_aspas(valor)
    dados = {campo: brutos.get(chave, "") for campo, chave in CHAVES_LEGADO.items()}
    return dados if dados["host"] else {}


def _novo_id() -> str:
    return uuid.uuid4().hex[:10]


def _ler_dados() -> dict[str, Any]:
    """{"conexoes": [...], "ultima": "local" | id}. Sem nuvem.json, migra o nuvem.env para ele."""
    with _trava:
        arquivo = _config["arquivo"]
        if arquivo and arquivo.is_file():
            try:
                dados = json.loads(arquivo.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError) as excecao:
                raise RuntimeError(f"Não foi possível ler {arquivo.name}: {excecao}. "
                                   "O arquivo não foi alterado; corrija-o ou renomeie-o.") from excecao
            conexoes = [c for c in dados.get("conexoes") or []
                        if isinstance(c, dict) and c.get("id") and c.get("host")]
            return {"conexoes": conexoes, "ultima": dados.get("ultima") or LOCAL}
        legado = _ler_legado()
        if not legado:
            return {"conexoes": [], "ultima": LOCAL}
        conexao = {"id": _novo_id(), "nome": f"{legado['banco']}@{legado['host']}", **legado}
        conexao["porta"] = conexao["porta"] or "5432"
        conexao["sslmode"] = conexao["sslmode"] or "require"
        # Quem salvou no nuvem.env já se conectou uma vez: reabre na nuvem. O nuvem.env fica como cópia.
        registro = {"conexoes": [conexao], "ultima": conexao["id"]}
        _gravar_dados(registro)
        return registro


def _gravar_dados(dados: dict[str, Any]) -> None:
    arquivo = _config["arquivo"]
    if not arquivo:
        raise RuntimeError("Arquivo das conexões da nuvem não configurado.")
    conteudo = {
        "aviso": "Conexões do botão Consulta Nuvem. Arquivo local com senhas: NUNCA versionar nem compartilhar.",
        "conexoes": dados["conexoes"],
        "ultima": dados.get("ultima") or LOCAL,
    }
    temporario = arquivo.with_name(arquivo.name + ".tmp")
    temporario.write_text(json.dumps(conteudo, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporario, arquivo)


def _achar(dados: dict[str, Any], id_conexao: str) -> dict[str, Any] | None:
    return next((c for c in dados["conexoes"] if c["id"] == id_conexao), None)


def _sugestao_preenchimento() -> dict[str, str]:
    preencher = _config["preenchimento"]
    if not preencher:
        return {}
    try:
        sugestao = preencher() or {}
    except Exception:  # noqa: BLE001 — pré-preenchimento é só conveniência
        return {}
    if not sugestao.get("host"):
        return {}
    return {campo: str(sugestao.get(campo) or "") for campo in CAMPOS}


# ---------- validação e conexão ----------

def _validar(dados: dict[str, Any], dados_salvos: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(dados, dict):
        raise ValueError("Dados da conexão inválidos.")
    limpo = {campo: str(dados.get(campo) or "").strip() for campo in CAMPOS}
    limpo["senha"] = str(dados.get("senha") or "")
    limpo["nome"] = str(dados.get("nome") or "").strip()
    for campo, rotulo in (("host", "Host"), ("banco", "Banco"), ("usuario", "Usuário")):
        if not limpo[campo]:
            raise ValueError(f"Informe o campo {rotulo}.")
    for campo, valor in limpo.items():
        if len(valor) > TAMANHO_MAX_CAMPO:
            raise ValueError(f"Campo {campo} grande demais.")
        if any(c in valor for c in "\r\n"):
            raise ValueError(f"Campo {campo} não pode ter quebra de linha.")
    if len(limpo["nome"]) > TAMANHO_MAX_NOME:
        raise ValueError(f"Nome da conexão com mais de {TAMANHO_MAX_NOME} caracteres.")
    if any(c.isspace() for c in limpo["host"]):
        raise ValueError("O Host não pode ter espaços.")
    try:
        porta = int(limpo["porta"] or 5432)
    except ValueError as excecao:
        raise ValueError("Porta inválida.") from excecao
    if not 1 <= porta <= 65535:
        raise ValueError("Porta inválida (1 a 65535).")
    limpo["porta"] = str(porta)
    limpo["sslmode"] = limpo["sslmode"] or "require"
    if limpo["sslmode"] not in MODOS_SSL:
        raise ValueError("Modo SSL inválido.")
    if not limpo["senha"]:
        if dados_salvos and dados_salvos.get("senha"):
            limpo["senha"] = dados_salvos["senha"]
        else:
            sugestao = _sugestao_preenchimento()
            mesma = all(sugestao.get(c) == limpo[c] for c in ("host", "porta", "banco", "usuario"))
            if sugestao.get("senha") and mesma:
                limpo["senha"] = sugestao["senha"]
    if not limpo["senha"]:
        raise ValueError("Informe a Senha.")
    limpo["nome"] = limpo["nome"] or f"{limpo['banco']}@{limpo['host']}"
    return limpo


def _parametros_psycopg(dados: dict[str, Any]) -> dict[str, Any]:
    return {
        "host": dados["host"],
        "port": int(dados["porta"]),
        "user": dados["usuario"],
        "password": dados["senha"],
        "dbname": dados["banco"],
        "sslmode": dados["sslmode"],
    }


def _mensagem_erro_conexao(excecao: Exception, dados: dict[str, Any]) -> str:
    bruto = str(excecao).strip()
    minusculo = bruto.lower()
    destino = f"{dados['host']}:{dados['porta']}/{dados['banco']}"
    if "password authentication failed" in minusculo:
        motivo = "Falha de autenticação: usuário ou senha incorretos."
    elif "timeout expired" in minusculo:
        motivo = (f"Tempo esgotado ao conectar em {destino}. Confira o Host, a Porta e se o seu IP "
                  "está liberado no firewall/grupo de segurança do banco.")
    elif "could not translate host name" in minusculo:
        motivo = f'Não foi possível resolver o endereço "{dados["host"]}". Confira o Host.'
    elif "connection refused" in minusculo:
        motivo = f"Conexão recusada em {destino}. Confira a Porta e se o banco aceita conexões externas."
    elif "does not exist" in minusculo and "database" in minusculo:
        motivo = f'O banco "{dados["banco"]}" não existe nesse servidor.'
    elif "no pg_hba.conf entry" in minusculo or "ssl" in minusculo:
        motivo = "O servidor recusou a conexão pela regra de SSL/acesso. Tente outro modo SSL (ex.: require)."
    else:
        motivo = f"Não foi possível conectar em {destino}."
    return f"{motivo}\nDetalhe técnico: {bruto}" if bruto else motivo


def _conectar(dados: dict[str, Any]):
    import psycopg2

    try:
        conexao = psycopg2.connect(
            **_parametros_psycopg(dados),
            connect_timeout=TEMPO_CONEXAO_SEG,
            application_name="erd-consulta-nuvem",
            options="-c default_transaction_read_only=on -c statement_timeout=60000",
        )
    except psycopg2.OperationalError as excecao:
        raise ValueError(_mensagem_erro_conexao(excecao, dados)) from excecao
    conexao.set_session(autocommit=True, readonly=True)
    return conexao


def _testar(limpo: dict[str, Any]) -> dict[str, Any]:
    conexao = _conectar(limpo)
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user, current_setting('server_version')")
            banco, usuario, versao = cursor.fetchone()
    finally:
        conexao.close()
    return {"banco": banco, "usuario": usuario, "versao": versao}


# ---------- operações usadas pelas rotas ----------

def testar_conexao(dados: dict[str, Any]) -> dict[str, Any]:
    with _trava:
        salva = _achar(_ler_dados(), str(dados.get("id") or "")) if isinstance(dados, dict) else None
    return _testar(_validar(dados, salva))


def salvar_conexao(dados: dict[str, Any]) -> dict[str, Any]:
    with _trava:
        registro = _ler_dados()
        id_conexao = str(dados.get("id") or "") if isinstance(dados, dict) else ""
        salva = _achar(registro, id_conexao) if id_conexao else None
        if id_conexao and not salva:
            raise ValueError("Conexão não encontrada (pode ter sido excluída).")
        if salva and _estado["ativa_id"] == id_conexao:
            raise ValueError("Esta conexão está em uso. Volte ao banco local antes de alterá-la.")
        limpo = _validar(dados, salva)
        if salva:
            salva.update({campo: limpo[campo] for campo in (*CAMPOS, "nome")})
        else:
            registro["conexoes"].append({"id": _novo_id(), "nome": limpo["nome"],
                                         **{campo: limpo[campo] for campo in CAMPOS}})
        _gravar_dados(registro)
    return status()


def excluir_conexao(id_conexao: str) -> dict[str, Any]:
    with _trava:
        registro = _ler_dados()
        if not _achar(registro, id_conexao):
            raise ValueError("Conexão não encontrada.")
        if _estado["ativa_id"] == id_conexao:
            raise ValueError("Esta conexão está em uso. Volte ao banco local antes de excluí-la.")
        registro["conexoes"] = [c for c in registro["conexoes"] if c["id"] != id_conexao]
        if registro["ultima"] == id_conexao:
            registro["ultima"] = LOCAL
        _gravar_dados(registro)
    return status()


def _gravar_ultima(registro: dict[str, Any], alvo: str) -> None:
    if registro["ultima"] == alvo:
        return
    if not registro["conexoes"] and not (_config["arquivo"] and _config["arquivo"].is_file()):
        return
    registro["ultima"] = alvo
    _gravar_dados(registro)


def ativar(id_conexao: str | None) -> dict[str, Any]:
    alvo = str(id_conexao or LOCAL)
    with _trava:
        registro = _ler_dados()
        conexao = None if alvo == LOCAL else _achar(registro, alvo)
        if alvo != LOCAL and not conexao:
            raise ValueError("Conexão não encontrada. Salve-a em Consulta Nuvem.")
    if conexao:
        _testar(conexao)
    with _trava:
        if conexao:
            _estado.update({"ativa_id": alvo, "escrita_ativa": False, "parametros": _parametros_psycopg(conexao)})
        else:
            _estado.update({"ativa_id": None, "escrita_ativa": False, "parametros": None})
        _gravar_ultima(_ler_dados(), alvo)
    return status()


def restaurar_ultima() -> str:
    """Reabre a última conexão usada; se falhar, fica no banco local e guarda um aviso para a página."""
    try:
        registro = _ler_dados()
    except RuntimeError as excecao:
        _estado["aviso"] = str(excecao)
        return _estado["aviso"]
    alvo = registro["ultima"]
    conexao = _achar(registro, alvo) if alvo != LOCAL else None
    if not conexao:
        return "Banco local"
    try:
        ativar(alvo)
        return f"Nuvem: {conexao['nome']}"
    except Exception as excecao:  # noqa: BLE001 — sem a nuvem, a ferramenta continua no banco local
        motivo = str(excecao).splitlines()[0] if str(excecao) else type(excecao).__name__
        _estado["aviso"] = f"Não foi possível reabrir a conexão {conexao['nome']}: {motivo} Aberto no banco local."
        return _estado["aviso"]


# ---------- estado ----------

def ativa() -> bool:
    return _estado["ativa_id"] is not None


def chave_conexao() -> str:
    with _trava:
        if not _estado["ativa_id"] or not _estado["parametros"]:
            return LOCAL
        p = _estado["parametros"]
        return f"nuvem:{_estado['ativa_id']}:{p['host']}:{p['port']}/{p['dbname']}"


def parametros_ativos() -> dict[str, Any]:
    """Parâmetros do psycopg2 do banco ativo (local ou nuvem)."""
    with _trava:
        if _estado["ativa_id"] and _estado["parametros"]:
            return dict(_estado["parametros"])
    locais = _config["parametros_locais"]
    if not locais:
        raise RuntimeError("Parâmetros do banco local não configurados.")
    return locais()


def conectar_ativa():
    """Conexão somente leitura com o banco da nuvem ativo (usada pelo catálogo)."""
    with _trava:
        p = dict(_estado["parametros"]) if _estado["ativa_id"] and _estado["parametros"] else None
    if not p:
        raise RuntimeError("O banco da nuvem não está ativo.")
    return _conectar({"host": p["host"], "porta": p["port"], "banco": p["dbname"],
                      "usuario": p["user"], "senha": p["password"], "sslmode": p["sslmode"]})


def escrita_permitida() -> bool:
    try:
        return bool(_config["escrita_permitida"]())
    except Exception:  # noqa: BLE001
        return False


def escrita_ativa() -> bool:
    return bool(_estado["escrita_ativa"]) and escrita_permitida()


def definir_escrita(ligar: bool) -> dict[str, Any]:
    if ligar and not escrita_permitida():
        raise ValueError("Escrita bloqueada pela configuração do projeto (PERMITIR_ESCRITA=false no .env).")
    with _trava:
        _estado["escrita_ativa"] = bool(ligar)
    return status()


def _publica(conexao: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": conexao["id"],
        "nome": conexao.get("nome") or f"{conexao['banco']}@{conexao['host']}",
        "host": conexao["host"],
        "porta": conexao.get("porta") or "5432",
        "banco": conexao["banco"],
        "usuario": conexao["usuario"],
        "sslmode": conexao.get("sslmode") or "require",
        "tem_senha": bool(conexao.get("senha")),
    }


def status(consumir_aviso: bool = False) -> dict[str, Any]:
    erro_arquivo = ""
    try:
        registro = _ler_dados()
    except RuntimeError as excecao:
        registro, erro_arquivo = {"conexoes": [], "ultima": LOCAL}, str(excecao)
    conexoes = [_publica(c) for c in registro["conexoes"]]
    id_ativa = _estado["ativa_id"]
    ativa_publica = next((c for c in conexoes if c["id"] == id_ativa), None)
    if id_ativa and not ativa_publica and _estado["parametros"]:
        p = _estado["parametros"]
        ativa_publica = {"id": id_ativa, "nome": f"{p['dbname']}@{p['host']}", "host": p["host"],
                         "porta": str(p["port"]), "banco": p["dbname"]}
    preenchimento = None
    if not conexoes:
        sugestao = _sugestao_preenchimento()
        if sugestao:
            preenchimento = {**{c: sugestao[c] for c in CAMPOS if c != "senha"}, "tem_senha": bool(sugestao["senha"])}
    aviso = erro_arquivo or _estado["aviso"]
    if consumir_aviso:
        _estado["aviso"] = ""
    return {
        "ativa": id_ativa is not None,
        "conexao_ativa": id_ativa or LOCAL,
        "ativa_dados": ativa_publica,
        "conexoes": conexoes,
        "preenchimento": preenchimento,
        "escrita_ativa": escrita_ativa(),
        "escrita_permitida": escrita_permitida(),
        "aviso": aviso if consumir_aviso else "",
    }
