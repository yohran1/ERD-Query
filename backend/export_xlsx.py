"""Exportação de resultados SQL para Excel (.xlsx) usando openpyxl.

Garante:
- coluna "#" com a numeração das linhas, congelada junto com o cabeçalho;
- dados formatados como Tabela do Excel (cabeçalho, zebra e filtro nativos e leves);
- largura automática de cada coluna (sem ficar espremida com ###);
- linhas com altura padrão (sem quebra de texto), para a rolagem ficar fluida;
- preservação de textos longos, UUIDs, CPFs/CNPJs e números de processo como texto
  para o Excel não converter em notação científica.
"""
from __future__ import annotations

import io
import json
import re
from typing import Any

# Caracteres de controle ilegais no XML do Excel (openpyxl rejeita se não remover).
_XML_ILEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# Limite de caracteres por célula no Excel.
_MAX_CELULA = 32767


def _limpar_texto(s: str) -> str:
    return _XML_ILEGAL.sub("", s)[:_MAX_CELULA]


def _valor_celula(v: Any) -> tuple[Any, str | None]:
    """Devolve (valor_excel, number_format_opcional)."""
    if v is None:
        return None, None
    if isinstance(v, bool):
        return v, None
    if isinstance(v, int):
        # Excel perde precisão acima de 15 dígitos (ex.: números de processo, CPF/CNPJ).
        if abs(v) >= 10**15:
            return str(v), "@"
        return v, None
    if isinstance(v, float):
        return v, None
    if isinstance(v, (dict, list)):
        return _limpar_texto(json.dumps(v, ensure_ascii=False)), "@"
    texto = _limpar_texto(str(v))
    # Evita que o Excel interprete texto começando com =, +, -, @ como fórmula,
    # e preserva zeros à esquerda / números longos como texto.
    return texto, "@"


def _nomes_unicos(nomes: list[str]) -> list[str]:
    """Tabelas do Excel exigem cabeçalhos únicos e não vazios."""
    vistos: dict[str, int] = {}
    saida = []
    for nome in nomes:
        base = nome.strip() or "coluna"
        chave = base.lower()
        if chave in vistos:
            vistos[chave] += 1
            novo = f"{base}_{vistos[chave]}"
            while novo.lower() in vistos:
                vistos[chave] += 1
                novo = f"{base}_{vistos[chave]}"
            vistos[novo.lower()] = 1
            saida.append(novo)
        else:
            vistos[chave] = 1
            saida.append(base)
    return saida


def gerar_xlsx(colunas: list[Any], linhas: list[list[Any]], nome_aba: str = "Consulta") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    pasta = Workbook()
    planilha = pasta.active
    planilha.title = (nome_aba or "Consulta")[:31]

    nomes = [c["name"] if isinstance(c, dict) else str(c) for c in colunas]
    if not nomes:
        raise ValueError("Não há colunas para exportar.")
    cabecalho = _nomes_unicos(["#"] + [_limpar_texto(n) for n in nomes])

    alinhar_num = Alignment(horizontal="right", vertical="top")
    alinhar_txt = Alignment(horizontal="left", vertical="top")
    fonte_num = Font(color="6B7280")

    larguras = [len(n) for n in cabecalho]

    planilha.append(cabecalho)
    for idx, linha in enumerate(linhas, start=1):
        valores: list[Any] = [idx]
        formatos: list[str | None] = [None]
        for idx_col in range(len(nomes)):
            bruto = linha[idx_col] if idx_col < len(linha) else None
            valor, fmt_num = _valor_celula(bruto)
            valores.append(valor)
            formatos.append(fmt_num)
            if valor is not None:
                texto = str(valor)
                tam = max(len(p) for p in texto.splitlines()) if "\n" in texto else len(texto)
                if tam > larguras[idx_col + 1]:
                    larguras[idx_col + 1] = tam
        planilha.append(valores)
        linha_excel = idx + 1
        celula_num = planilha.cell(row=linha_excel, column=1)
        celula_num.alignment = alinhar_num
        celula_num.font = fonte_num
        for idx_col, formato in enumerate(formatos[1:], start=2):
            if formato:
                c = planilha.cell(row=linha_excel, column=idx_col)
                c.number_format = formato
                c.alignment = alinhar_txt

    planilha.column_dimensions["A"].width = max(7, len(str(len(linhas))) + 3)
    for idx_col, tam_max in enumerate(larguras[1:], start=2):
        planilha.column_dimensions[get_column_letter(idx_col)].width = max(12, min(tam_max + 4, 60))

    planilha.freeze_panes = "B2"
    ultima_col = get_column_letter(len(cabecalho))
    if linhas:
        tabela = Table(displayName="Consulta", ref=f"A1:{ultima_col}{len(linhas) + 1}")
        tabela.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
        )
        planilha.add_table(tabela)
    else:
        planilha.auto_filter.ref = f"A1:{ultima_col}1"

    memoria = io.BytesIO()
    pasta.save(memoria)
    return memoria.getvalue()
