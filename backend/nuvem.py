"""Conexão opcional com um PostgreSQL externo ("nuvem"), alternável com o banco local.

O estado (banco ativo e escrita ligada) fica só na memória do servidor: ao reiniciar volta ao banco
local, em modo somente consulta. Os dados da conexão ficam em nuvem.env (local, nunca versionar).
A senha nunca é devolvida para a página; o status informa apenas se existe uma salva.

Arquivo igual nos dois projetos (ERD local e consulta-externa); cada um chama configurar() no
consulta.py com o caminho do nuvem.env, os parâmetros do banco local e a regra de escrita.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

MODOS_SSL = ("require", "prefer", "disable", "verify-ca", "verify-full")
CHAVES_ARQUIVO = {
    "host": "NUVEM_HOST",
    "porta": "NUVEM_PORTA",
    "banco": "NUVEM_BANCO",
    "usuario": "NUVEM_USUARIO",
    "senha": "NUVEM_SENHA",
    "sslmode": "NUVEM_SSLMODE",
}
TEMPO_CONEXAO_SEG = 8
TAMANHO_MAX_CAMPO = 255

_trava = threading.RLock()
_estado: dict[str, Any] = {"ativa": False, "escrita_ativa": False, "parametros": None}
_config: dict[str, Any] = {
    "arquivo": None,
    "parametros_locais": None,
    "escrita_permitida": lambda: False,
    "preenchimento": None,
}


def configurar(
    arquivo: Path,
    parametros_locais: Callable[[], dict[str, Any]],
    escrita_permitida: Callable[[], bool],
    preenchimento: Callable[[], dict[str, Any] | None] | None = None,
) -> None:
    _config.update({
        "arquivo": Path(arquivo),
        "parametros_locais": parametros_locais,
        "escrita_permitida": escrita_permitida,
        "preenchimento": preenchimento,
    })


def _tirar_aspas(valor: str) -> str:
    valor = valor.strip()
    if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in ("'", '"'):
        return valor[1:-1]
    return valor


def _ler_arquivo() -> dict[str, str]:
    arquivo = _config["arquivo"]
    if not arquivo or not arquivo.is_file():
        return {}
    brutos: dict[str, str] = {}
    for linha in arquivo.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        if not linha.strip() or linha.lstrip().startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        brutos[chave.strip()] = _tirar_aspas(valor)
    dados = {campo: brutos.get(chave, "") for campo, chave in CHAVES_ARQUIVO.items()}
    return dados if dados["host"] else {}


def _gravar_arquivo(dados: dict[str, Any]) -> None:
    arquivo = _config["arquivo"]
    if not arquivo:
        raise RuntimeError("Arquivo da conexão nuvem não configurado.")
    linhas = [
        "# Conexão do botão Consulta Nuvem. Arquivo local: NUNCA versionar nem compartilhar.",
        *(f"{chave}={dados.get(campo, '')}" for campo, chave in CHAVES_ARQUIVO.items()),
        "",
    ]
    arquivo.write_text("\n".join(linhas), encoding="utf-8")


def carregar_config_nuvem() -> dict[str, Any]:
    """Conexão salva no nuvem.env; sem arquivo, usa o pré-preenchimento do projeto (se houver)."""
    dados = _ler_arquivo()
    if dados:
        dados["origem"] = "arquivo"
        return dados
    preencher = _config["preenchimento"]
    if preencher:
        try:
            sugestao = preencher() or {}
        except Exception:  # noqa: BLE001 — pré-preenchimento é só conveniência
            sugestao = {}
        if sugestao.get("host"):
            dados = {campo: str(sugestao.get(campo) or "") for campo in CHAVES_ARQUIVO}
            dados["origem"] = "preenchimento"
            return dados
    return {}


def _validar(dados: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(dados, dict):
        raise ValueError("Dados da conexão inválidos.")
    limpo = {campo: str(dados.get(campo) or "").strip() for campo in CHAVES_ARQUIVO}
    limpo["senha"] = str(dados.get("senha") or "")
    for campo, rotulo in (("host", "Host"), ("banco", "Banco"), ("usuario", "Usuário")):
        if not limpo[campo]:
            raise ValueError(f"Informe o campo {rotulo}.")
    for campo, valor in limpo.items():
        if len(valor) > TAMANHO_MAX_CAMPO:
            raise ValueError(f"Campo {campo} grande demais.")
        if any(c in valor for c in "\r\n"):
            raise ValueError(f"Campo {campo} não pode ter quebra de linha.")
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
        salva = carregar_config_nuvem()
        mesma_conexao = all(salva.get(c) == limpo[c] for c in ("host", "porta", "banco", "usuario"))
        if salva.get("senha") and mesma_conexao:
            limpo["senha"] = salva["senha"]
    if not limpo["senha"]:
        raise ValueError("Informe a Senha.")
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


def testar_conexao(dados: dict[str, Any]) -> dict[str, Any]:
    limpo = _validar(dados)
    conexao = _conectar(limpo)
    try:
        with conexao.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user, current_setting('server_version')")
            banco, usuario, versao = cursor.fetchone()
    finally:
        conexao.close()
    return {"banco": banco, "usuario": usuario, "versao": versao}


def salvar_config_nuvem(dados: dict[str, Any]) -> dict[str, Any]:
    with _trava:
        if _estado["ativa"]:
            raise ValueError("Volte ao banco local antes de alterar a conexão da nuvem.")
        _gravar_arquivo(_validar(dados))
    return status()


def ativa() -> bool:
    return bool(_estado["ativa"])


def chave_conexao() -> str:
    with _trava:
        if not _estado["ativa"] or not _estado["parametros"]:
            return "local"
        p = _estado["parametros"]
        return f"nuvem:{p['host']}:{p['port']}/{p['dbname']}"


def parametros_ativos() -> dict[str, Any]:
    """Parâmetros do psycopg2 do banco ativo (local ou nuvem)."""
    with _trava:
        if _estado["ativa"] and _estado["parametros"]:
            return dict(_estado["parametros"])
    locais = _config["parametros_locais"]
    if not locais:
        raise RuntimeError("Parâmetros do banco local não configurados.")
    return locais()


def conectar_ativa():
    """Conexão somente leitura com o banco da nuvem ativo (usada pelo catálogo)."""
    with _trava:
        p = dict(_estado["parametros"]) if _estado["ativa"] and _estado["parametros"] else None
    if not p:
        raise RuntimeError("O banco da nuvem não está ativo.")
    return _conectar({"host": p["host"], "porta": p["port"], "banco": p["dbname"],
                      "usuario": p["user"], "senha": p["password"], "sslmode": p["sslmode"]})


def ativar(ligar: bool) -> dict[str, Any]:
    if ligar:
        salvos = _ler_arquivo()
        if not salvos:
            raise ValueError("Salve a conexão em Consulta Nuvem antes de abrir o banco na nuvem.")
        testar_conexao(salvos)
        with _trava:
            _estado.update({"ativa": True, "escrita_ativa": False, "parametros": _parametros_psycopg(salvos)})
    else:
        with _trava:
            _estado.update({"ativa": False, "escrita_ativa": False, "parametros": None})
    return status()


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


def status() -> dict[str, Any]:
    salvos = carregar_config_nuvem()
    return {
        "ativa": ativa(),
        "configurada": salvos.get("origem") == "arquivo",
        "host": salvos.get("host", ""),
        "porta": salvos.get("porta", "") or "5432",
        "banco": salvos.get("banco", ""),
        "usuario": salvos.get("usuario", ""),
        "sslmode": salvos.get("sslmode", "") or "require",
        "tem_senha": bool(salvos.get("senha")),
        "escrita_ativa": escrita_ativa(),
        "escrita_permitida": escrita_permitida(),
    }
