"""Tradutor de erros do PostgreSQL (psycopg2) para Português do Brasil (PT-BR).

Usa o código SQLSTATE (`exc.pgcode`), os metadados estruturados (`exc.diag`)
e padrões da mensagem primária para devolver uma explicação clara em PT-BR,
incluindo dica traduzida e apontamento visual de linha/coluna na query.
"""
from __future__ import annotations

import re
from typing import Any

# Classes genéricas de SQLSTATE (2 primeiros dígitos), usadas como último recurso.
_CLASSES_SQLSTATE: dict[str, str] = {
    "02": "Nenhum dado encontrado",
    "08": "Erro de conexão com o banco de dados",
    "0A": "Recurso não suportado pelo PostgreSQL",
    "21": "Erro de cardinalidade na subconsulta",
    "22": "Erro nos dados ou conversão de tipo",
    "23": "Violação de integridade dos dados",
    "25": "Estado inválido da transação",
    "26": "Nome de instrução SQL inválido",
    "28": "Erro de autenticação/autorização",
    "3D": "Banco de dados inválido",
    "3F": "Esquema inválido",
    "40": "Transação revertida (conflito de concorrência/deadlock)",
    "42": "Erro de sintaxe ou regra de acesso",
    "44": "Violação de opção WITH CHECK",
    "53": "Recursos insuficientes no servidor (memória/disco/conexões)",
    "54": "Limite do programa excedido (consulta complexa demais)",
    "55": "Objeto não está no estado esperado",
    "57": "Consulta interrompida ou servidor encerrando",
    "58": "Erro interno de sistema/I-O no servidor",
    "XX": "Erro interno do PostgreSQL",
}

# Padrões comuns de mensagem primária -> tradução direta em PT-BR.
_PADROES_MENSAGEM: list[tuple[re.Pattern[str], Any]] = [
    # Sintaxe
    (re.compile(r'^syntax error at or near "(.+)"$'),
     lambda m: f'Erro de sintaxe próximo a "{m.group(1)}".'),
    (re.compile(r"^syntax error at end of input$"),
     lambda m: "Erro de sintaxe: final inesperado da consulta (verifique parênteses, aspas ou cláusulas incompletas)."),
    (re.compile(r'^zero-length delimited identifier at or near ""$'),
     lambda m: 'Identificador vazio ("") na consulta.'),
    (re.compile(r"^unterminated quoted string at or near (.+)$"),
     lambda m: f"Texto com aspas simples sem fechar próximo a {m.group(1)}."),
    (re.compile(r"^unterminated quoted identifier at or near (.+)$"),
     lambda m: f"Identificador com aspas duplas sem fechar próximo a {m.group(1)}."),
    # Objetos inexistentes
    (re.compile(r'^relation "(.+)" does not exist$'),
     lambda m: f'A tabela ou visão "{m.group(1)}" não existe (confira o esquema e o nome).'),
    (re.compile(r'^column "(.+)" of relation "(.+)" does not exist$'),
     lambda m: f'A coluna "{m.group(1)}" não existe na tabela "{m.group(2)}".'),
    (re.compile(r'^column (.+) does not exist$'),
     lambda m: f'A coluna {m.group(1)} não existe (confira o nome da coluna e o apelido da tabela).'),
    (re.compile(r'^schema "(.+)" does not exist$'),
     lambda m: f'O esquema "{m.group(1)}" não existe.'),
    (re.compile(r'^function (.+) does not exist$'),
     lambda m: f"A função {m.group(1)} não existe (ou os tipos dos argumentos não combinam)."),
    (re.compile(r'^operator does not exist: (.+)$'),
     lambda m: f"Operador inválido para os tipos informados: {m.group(1)} (talvez falte um cast, ex.: ::text ou ::integer)."),
    (re.compile(r'^type "(.+)" does not exist$'),
     lambda m: f'O tipo de dado "{m.group(1)}" não existe.'),
    (re.compile(r'^column reference "(.+)" is ambiguous$'),
     lambda m: f'A coluna "{m.group(1)}" é ambígua (existe em mais de uma tabela do JOIN — use o apelido, ex.: p.{m.group(1)}).'),
    (re.compile(r'^missing FROM-clause entry for table "(.+)"$'),
     lambda m: f'A tabela ou apelido "{m.group(1)}" foi usado na consulta, mas não aparece no FROM/JOIN.'),
    (re.compile(r'^table name "(.+)" specified more than once$'),
     lambda m: f'A tabela "{m.group(1)}" foi informada mais de uma vez sem apelidos diferentes.'),
    (re.compile(r'^there is no parameter (\$\d+)$'),
     lambda m: f"Parâmetro indefinido {m.group(1)} na consulta."),
    # Tipos, filtros e conversões
    (re.compile(r'^invalid input syntax for type ([^:]+): "(.*)"$'),
     lambda m: f'Valor inválido para o tipo {m.group(1)}: "{m.group(2)}".'),
    (re.compile(r'^invalid input syntax for type (.+)$'),
     lambda m: f"Valor inválido para o tipo {m.group(1)}."),
    (re.compile(r'^value too long for type (.+)$'),
     lambda m: f"Texto grande demais para o limite do campo ({m.group(1)})."),
    (re.compile(r"^division by zero$"),
     lambda m: "Divisão por zero na expressão."),
    (re.compile(r"^numeric field overflow$"),
     lambda m: "Número fora do limite permitido pela coluna."),
    (re.compile(r'^date/time field value out of range: "(.*)"$'),
     lambda m: f'Data/hora fora do intervalo válido: "{m.group(1)}" (use formato YYYY-MM-DD).'),
    (re.compile(r'^invalid input value for enum ([^:]+): "(.*)"$'),
     lambda m: f'Valor "{m.group(2)}" não é permitido para o tipo enum {m.group(1)}.'),
    (re.compile(r"^argument of WHERE must be type boolean, not type (.+)$"),
     lambda m: f"O filtro WHERE precisa resultar em verdadeiro/falso (boolean), e não em {m.group(1)}."),
    (re.compile(r"^argument of (AND|OR|NOT|HAVING|ON) must be type boolean, not type (.+)$"),
     lambda m: f"A expressão em {m.group(1)} precisa resultar em verdadeiro/falso (boolean), e não em {m.group(2)}."),
    (re.compile(r"^cannot cast type (.+) to (.+)$"),
     lambda m: f"Não é possível converter o tipo {m.group(1)} para {m.group(2)}."),
    (re.compile(r'^column "(.+)" is of type (.+) but expression is of type (.+)$'),
     lambda m: f'A coluna "{m.group(1)}" é do tipo {m.group(2)}, mas o valor informado é {m.group(3)}.'),
    (re.compile(r"^invalid regular expression: (.+)$"),
     lambda m: f"Expressão regular inválida: {m.group(1)}."),
    # GROUP BY, agregação e subconsultas
    (re.compile(r'^column "(.+)" must appear in the GROUP BY clause or be used in an aggregate function$'),
     lambda m: f'A coluna "{m.group(1)}" precisa estar no GROUP BY ou dentro de uma função de agregação (COUNT, SUM, MAX, MIN...).'),
    (re.compile(r"^aggregate functions are not allowed in (WHERE|GROUP BY|JOIN|ON)$"),
     lambda m: f"Funções de agregação (COUNT, SUM, MAX...) não podem ser usadas no {m.group(1)} — use HAVING."),
    (re.compile(r"^more than one row returned by a subquery used as an expression$"),
     lambda m: "A subconsulta retornou mais de uma linha onde era esperada apenas uma (use LIMIT 1, IN ou agregação)."),
    (re.compile(r"^subquery must return only one column$"),
     lambda m: "A subconsulta deve retornar apenas uma coluna."),
    (re.compile(r"^subquery in FROM must have an alias$"),
     lambda m: "Subconsulta no FROM precisa ter um apelido (ex.: FROM (...) AS sub)."),
    # Integridade e escrita
    (re.compile(r'^duplicate key value violates unique constraint "(.+)"$'),
     lambda m: f'Chave duplicada: violação da restrição de unicidade "{m.group(1)}".'),
    (re.compile(r'^insert or update on table "(.+)" violates foreign key constraint "(.+)"$'),
     lambda m: f'Violação de chave estrangeira "{m.group(2)}" na tabela "{m.group(1)}": o registro referenciado não existe.'),
    (re.compile(r'^update or delete on table "(.+)" violates foreign key constraint "(.+)" on table "(.+)"$'),
     lambda m: f'Não é possível alterar/excluir em "{m.group(1)}": registro está referenciado pela tabela "{m.group(3)}" (constraint "{m.group(2)}").'),
    (re.compile(r'^null value in column "(.+)" of relation "(.+)" violates not-null constraint$'),
     lambda m: f'A coluna "{m.group(1)}" da tabela "{m.group(2)}" não aceita valor nulo (NOT NULL).'),
    (re.compile(r'^new row for relation "(.+)" violates check constraint "(.+)"$'),
     lambda m: f'Valor inválido na tabela "{m.group(1)}": violação da regra CHECK "{m.group(2)}".'),
    (re.compile(r"^cannot execute (.+) in a read-only transaction$"),
     lambda m: f"Comando {m.group(1)} bloqueado: a conexão está em modo somente leitura."),
    (re.compile(r"^permission denied for (table|relation|schema|database|function) (.+)$"),
     lambda m: f"Permissão negada para acessar {m.group(2)}."),
    (re.compile(r'^relation "(.+)" already exists$'),
     lambda m: f'A tabela ou relação "{m.group(1)}" já existe.'),
    # Timeout e cancelamento
    (re.compile(r"^canceling statement due to statement timeout$"),
     lambda m: "Consulta cancelada por exceder o tempo limite (adicione filtros/WHERE ou LIMIT)."),
    (re.compile(r"^canceling statement due to user request$"),
     lambda m: "Consulta cancelada pelo usuário."),
    (re.compile(r'^database "(.+)" does not exist$'),
     lambda m: f'O banco de dados "{m.group(1)}" não existe no servidor.'),
    (re.compile(r'^password authentication failed for user "(.+)"$'),
     lambda m: f'Falha de autenticação: senha inválida para o usuário "{m.group(1)}".'),
    (re.compile(r'^role "(.+)" does not exist$'),
     lambda m: f'O usuário/role "{m.group(1)}" não existe no Postgres.'),
    (re.compile(r"^WITH clause containing a data-modifying statement must be at the top level$"),
     lambda m: "Cláusula WITH que altera dados (INSERT/UPDATE/DELETE) só pode ficar no nível principal da consulta."),
]

# Tradução por código do Postgres quando a mensagem não casou com nenhum padrão específico.
_POR_CODIGO_PG: dict[str, str] = {
    "42601": "Erro de sintaxe na consulta SQL.",
    "42P01": "Tabela ou visão não encontrada.",
    "42703": "Coluna não encontrada.",
    "3F000": "Esquema não encontrado.",
    "42883": "Função ou operador não encontrado para os tipos informados.",
    "42702": "Referência de coluna ambígua (informe o apelido da tabela).",
    "42704": "Objeto ou tipo não encontrado.",
    "42P02": "Parâmetro indefinido na consulta.",
    "22P02": "Formato de valor inválido para o tipo da coluna/filtro.",
    "42804": "Incompatibilidade de tipos na expressão ou filtro.",
    "22007": "Formato de data ou hora inválido.",
    "22008": "Valor de data ou hora fora do intervalo permitido.",
    "22001": "Texto excede o tamanho máximo permitido pela coluna.",
    "22003": "Valor numérico fora do limite permitido.",
    "22012": "Divisão por zero.",
    "2201B": "Expressão regular inválida.",
    "22023": "Valor de parâmetro inválido.",
    "42803": "Erro de agrupamento (GROUP BY / função de agregação).",
    "21000": "Subconsulta retornou mais de uma linha onde era esperada apenas uma.",
    "23505": "Chave duplicada (violação de unicidade).",
    "23503": "Violação de chave estrangeira.",
    "23502": "Valor nulo em coluna obrigatória (NOT NULL).",
    "23514": "Violação de restrição CHECK.",
    "25006": "Operação bloqueada: a conexão está em modo somente leitura.",
    "42501": "Permissão negada.",
    "42P07": "Objeto já existe.",
    "57014": "Consulta cancelada por tempo limite.",
    "28P01": "Falha de autenticação (usuário ou senha inválidos).",
    "3D000": "Banco de dados não encontrado.",
}

_PADROES_DICA: list[tuple[re.Pattern[str], Any]] = [
    (re.compile(r'^Perhaps you meant to reference the column "(.+)"\.$'),
     lambda m: f'Talvez você quisesse usar a coluna "{m.group(1)}".'),
    (re.compile(r"^No operator matches the given name and argument types\. You might need to add explicit type casts\.$"),
     lambda m: "Nenhum operador combina com esses tipos. Tente converter explicitamente (ex.: ::text, ::integer, ::uuid)."),
    (re.compile(r"^No function matches the given name and argument types\. You might need to add explicit type casts\.$"),
     lambda m: "Nenhuma função combina com esses tipos de argumentos. Tente converter explicitamente os valores."),
    (re.compile(r'^There is a column named "(.+)" in table "(.+)", but it cannot be referenced from this part of the query\.$'),
     lambda m: f'Existe a coluna "{m.group(1)}" na tabela "{m.group(2)}", mas ela não pode ser referenciada neste trecho da consulta.'),
    (re.compile(r'^You might want to add "(.+)" to the FROM clause\.$'),
     lambda m: f'Talvez falte incluir "{m.group(1)}" no FROM/JOIN.'),
]


def _traduzir_dica(texto_dica: str) -> str:
    h = texto_dica.strip()
    for padrao, traduzir in _PADROES_DICA:
        m = padrao.match(h)
        if m:
            return traduzir(m)
    return h


def _traduzir_detalhe(texto_detalhe: str) -> str:
    d = texto_detalhe.strip()
    m = re.match(r"^Key \((.+)\)=\((.+)\) already exists\.$", d)
    if m:
        return f"A chave ({m.group(1)})=({m.group(2)}) já existe."
    m = re.match(r'^Key \((.+)\)=\((.+)\) is not present in table "(.+)"\.$', d)
    if m:
        return f'O valor ({m.group(1)})=({m.group(2)}) não existe na tabela "{m.group(3)}".'
    m = re.match(r'^Key \((.+)\)=\((.+)\) is still referenced from table "(.+)"\.$', d)
    if m:
        return f'O registro ({m.group(1)})=({m.group(2)}) ainda é referenciado pela tabela "{m.group(3)}".'
    return d


def _apontar_posicao(sql: str, posicao_txt: str | None) -> str | None:
    if not sql or not posicao_txt:
        return None
    try:
        indice = int(posicao_txt) - 1  # Postgres usa índice 1-based
    except ValueError:
        return None
    if indice < 0:
        return None
    indice = min(indice, len(sql))
    antes = sql[:indice]
    linha_num = antes.count("\n") + 1
    inicio_linha = antes.rfind("\n") + 1
    fim_linha = sql.find("\n", inicio_linha)
    if fim_linha == -1:
        fim_linha = len(sql)
    linha_txt = sql[inicio_linha:fim_linha]
    num_col = indice - inicio_linha + 1
    seta = " " * (num_col - 1) + "^"
    return f"Linha {linha_num}, coluna {num_col}:\n  {linha_txt}\n  {seta}"


def formatar_erro_conexao(excecao: Exception, servidor: str, porta: Any, nome_banco: str) -> str:
    """Traduz erros de conexão (OperationalError) para PT-BR."""
    bruto = (getattr(excecao, "pgerror", None) or str(excecao) or "").strip()
    minusculo = bruto.lower()
    if "connection refused" in minusculo or "could not connect" in minusculo:
        motivo = f"Conexão recusada em {servidor}:{porta} — verifique se o container do Postgres está rodando."
    elif "timeout expired" in minusculo:
        motivo = f"Tempo esgotado ao conectar em {servidor}:{porta}/{nome_banco}."
    elif "password authentication failed" in minusculo:
        motivo = "Falha de autenticação: usuário ou senha incorretos no .env."
    elif "does not exist" in minusculo and "database" in minusculo:
        motivo = f'O banco de dados "{nome_banco}" não existe no servidor {servidor}:{porta}.'
    elif "could not translate host name" in minusculo:
        motivo = f'Não foi possível resolver o endereço do servidor "{servidor}".'
    else:
        motivo = f"Não foi possível conectar em {servidor}:{porta}/{nome_banco}."
    return f"{motivo}\nDetalhe técnico: {bruto}" if bruto else motivo


def formatar_erro_pg(excecao: Exception, sql: str = "") -> str:
    """Formata qualquer psycopg2.Error em mensagem clara em PT-BR."""
    codigo_pg = getattr(excecao, "pgcode", None) or ""
    diagnostico = getattr(excecao, "diag", None)
    primaria = (getattr(diagnostico, "message_primary", None) or "").strip()
    detalhe = (getattr(diagnostico, "message_detail", None) or "").strip()
    dica = (getattr(diagnostico, "message_hint", None) or "").strip()
    posicao = getattr(diagnostico, "statement_position", None)

    if not primaria:
        bruto = (getattr(excecao, "pgerror", None) or str(excecao) or "Erro desconhecido").strip()
        primaria = bruto.splitlines()[0].removeprefix("ERROR:").strip()

    traduzida = None
    for padrao, traduzir in _PADROES_MENSAGEM:
        m = padrao.match(primaria)
        if m:
            traduzida = traduzir(m)
            break

    if not traduzida:
        if codigo_pg in _POR_CODIGO_PG:
            traduzida = f"{_POR_CODIGO_PG[codigo_pg]}\nMensagem original: {primaria}"
        elif len(codigo_pg) >= 2 and codigo_pg[:2] in _CLASSES_SQLSTATE:
            traduzida = f"{_CLASSES_SQLSTATE[codigo_pg[:2]]}.\nMensagem original: {primaria}"
        else:
            traduzida = f"Erro ao executar consulta: {primaria}"

    partes = [f"{traduzida} (código {codigo_pg})" if codigo_pg else traduzida]

    if detalhe:
        partes.append(f"Detalhe: {_traduzir_detalhe(detalhe)}")
    if dica:
        partes.append(f"Dica: {_traduzir_dica(dica)}")

    trecho = _apontar_posicao(sql, posicao)
    if trecho:
        partes.append(trecho)

    return "\n".join(partes)
