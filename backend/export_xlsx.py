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
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# Limite de caracteres por célula no Excel.
_MAX_CELULA = 32767


def _limpar_texto(s: str) -> str:
    return _ILLEGAL_XML.sub("", s)[:_MAX_CELULA]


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


def gerar_xlsx(columns: list[Any], rows: list[list[Any]], nome_aba: str = "Consulta") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    wb = Workbook()
    ws = wb.active
    ws.title = (nome_aba or "Consulta")[:31]

    nomes = [c["name"] if isinstance(c, dict) else str(c) for c in columns]
    if not nomes:
        raise ValueError("Não há colunas para exportar.")
    cabecalho = _nomes_unicos(["#"] + [_limpar_texto(n) for n in nomes])

    alinhar_num = Alignment(horizontal="right", vertical="top")
    alinhar_txt = Alignment(horizontal="left", vertical="top")
    fonte_num = Font(color="6B7280")

    larguras = [len(n) for n in cabecalho]

    ws.append(cabecalho)
    for idx, linha in enumerate(rows, start=1):
        valores: list[Any] = [idx]
        formatos: list[str | None] = [None]
        for col_idx in range(len(nomes)):
            bruto = linha[col_idx] if col_idx < len(linha) else None
            val, num_fmt = _valor_celula(bruto)
            valores.append(val)
            formatos.append(num_fmt)
            if val is not None:
                texto = str(val)
                tam = max(len(p) for p in texto.splitlines()) if "\n" in texto else len(texto)
                if tam > larguras[col_idx + 1]:
                    larguras[col_idx + 1] = tam
        ws.append(valores)
        excel_row = idx + 1
        celula_num = ws.cell(row=excel_row, column=1)
        celula_num.alignment = alinhar_num
        celula_num.font = fonte_num
        for col_idx, fmt in enumerate(formatos[1:], start=2):
            if fmt:
                c = ws.cell(row=excel_row, column=col_idx)
                c.number_format = fmt
                c.alignment = alinhar_txt

    ws.column_dimensions["A"].width = max(7, len(str(len(rows))) + 3)
    for col_idx, max_len in enumerate(larguras[1:], start=2):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(12, min(max_len + 4, 60))

    ws.freeze_panes = "B2"
    ultima_col = get_column_letter(len(cabecalho))
    if rows:
        tabela = Table(displayName="Consulta", ref=f"A1:{ultima_col}{len(rows) + 1}")
        tabela.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
        )
        ws.add_table(tabela)
    else:
        ws.auto_filter.ref = f"A1:{ultima_col}1"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
