"""Exportação de resultados SQL para Excel (.xlsx) usando openpyxl.

Garante:
- coluna "#" com a numeração das linhas, congelada junto com o cabeçalho;
- dados formatados como Tabela do Excel (cabeçalho, zebra e filtro nativos e leves);
- largura automática de cada coluna (sem ficar espremida com ###);
- linhas com altura padrão (sem quebra de texto), para a rolagem ficar fluida;
- preservação de textos longos, UUIDs, CPFs/CNPJs e números de processo como texto
  para o Excel não converter em notação científica.

gerar_xlsx monta o arquivo em memória a partir das linhas da tela (resultados pequenos, sem sessão).
gerar_xlsx_streaming grava direto em disco (modo write_only) todas as linhas da consulta, abrindo uma
nova aba a cada 1.048.575 linhas, sem guardar o resultado em memória.
"""
from __future__ import annotations

import io
import json
import os
import re
import warnings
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


# Uma aba do Excel tem 1.048.576 linhas; a primeira é o cabeçalho.
MAX_LINHAS_ABA = 1_048_575
LINHAS_AMOSTRA_LARGURA = 1000


class ExportacaoCancelada(Exception):
    """O usuário cancelou ou começou outra exportação."""


def _celula_streaming(planilha, valor: Any, celula_cls) -> Any:
    """Valor pronto para o modo write_only, sem estilo por célula (mantém a gravação rápida)."""
    if valor is None or isinstance(valor, (bool, float)):
        return valor
    if isinstance(valor, int):
        return str(valor) if abs(valor) >= 10**15 else valor
    if isinstance(valor, (dict, list)):
        texto = _limpar_texto(json.dumps(valor, ensure_ascii=False))
    else:
        texto = _limpar_texto(str(valor))
    if texto.startswith("="):
        # Sem isso o openpyxl grava como fórmula e o Excel pode recusar o arquivo.
        celula = celula_cls(planilha, value=texto)
        celula.data_type = "s"
        return celula
    return texto


def gerar_xlsx_streaming(nomes: list[str], linhas, caminho, progresso=None, cancelado=None,
                         nome_aba: str = "Consulta") -> int:
    """Grava todas as linhas em disco sem guardar o resultado em memória; abre nova aba a cada MAX_LINHAS_ABA.

    linhas: iterável de listas de valores. progresso(quantidade, fase) e cancelado() são opcionais.
    Devolve o total de linhas gravadas.
    """
    from itertools import islice

    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    if not nomes:
        raise ValueError("Não há colunas para exportar.")
    cabecalho = _nomes_unicos(["#"] + [_limpar_texto(str(n)) for n in nomes])
    ultima_col = get_column_letter(len(cabecalho))
    base_aba = (nome_aba or "Consulta")[:25]

    iterador = iter(linhas)
    amostra = list(islice(iterador, LINHAS_AMOSTRA_LARGURA))
    larguras = [len(n) for n in cabecalho]
    for linha in amostra:
        for idx_col, bruto in enumerate(linha[: len(nomes)], start=1):
            if bruto is None:
                continue
            texto = json.dumps(bruto, ensure_ascii=False) if isinstance(bruto, (dict, list)) else str(bruto)
            tam = max(len(p) for p in texto.splitlines()) if "\n" in texto else len(texto)
            if tam > larguras[idx_col]:
                larguras[idx_col] = tam

    pasta = Workbook(write_only=True)
    fonte_cabecalho = Font(bold=True)

    def nova_aba(numero: int):
        titulo = base_aba if numero == 1 else f"{base_aba} {numero}"
        planilha = pasta.create_sheet(title=titulo)
        planilha.column_dimensions["A"].width = 12
        for idx_col, tam in enumerate(larguras[1:], start=2):
            planilha.column_dimensions[get_column_letter(idx_col)].width = max(12, min(tam + 4, 60))
        planilha.freeze_panes = "B2"
        celulas = []
        for nome in cabecalho:
            celula = WriteOnlyCell(planilha, value=nome)
            celula.data_type = "s"
            celula.font = fonte_cabecalho
            celulas.append(celula)
        planilha.append(celulas)
        return planilha

    def fechar_aba(planilha, numero: int, quantidade: int) -> None:
        if quantidade:
            tabela = Table(displayName=f"Consulta{numero}", ref=f"A1:{ultima_col}{quantidade + 1}")
            tabela.tableStyleInfo = TableStyleInfo(
                name="TableStyleMedium2", showRowStripes=True, showColumnStripes=False
            )
            tabela._initialise_columns()
            for coluna_tabela, nome in zip(tabela.tableColumns, cabecalho):
                coluna_tabela.name = nome
            with warnings.catch_warnings():
                # As colunas da tabela já foram preenchidas acima; o aviso do modo write_only não se aplica.
                warnings.simplefilter("ignore", UserWarning)
                planilha.add_table(tabela)

    numero_aba = 1
    total = 0
    qtd_colunas = len(nomes)
    try:
        planilha = nova_aba(numero_aba)
        na_aba = 0
        for linha in _encadear(amostra, iterador):
            if na_aba >= MAX_LINHAS_ABA:
                fechar_aba(planilha, numero_aba, na_aba)
                numero_aba += 1
                planilha = nova_aba(numero_aba)
                na_aba = 0
            total += 1
            na_aba += 1
            valores = [total]
            for idx_col in range(qtd_colunas):
                valores.append(_celula_streaming(planilha, linha[idx_col] if idx_col < len(linha) else None,
                                                 WriteOnlyCell))
            planilha.append(valores)
            if total % 1000 == 0:
                if cancelado and cancelado():
                    raise ExportacaoCancelada()
                if progresso:
                    progresso(total, "lendo")
        fechar_aba(planilha, numero_aba, na_aba)
        if progresso:
            progresso(total, "salvando")
        if cancelado and cancelado():
            raise ExportacaoCancelada()
    except BaseException:
        _descartar_pasta(pasta)
        raise
    caminho_tmp = f"{caminho}.tmp"
    try:
        pasta.save(caminho_tmp)
        os.replace(caminho_tmp, caminho)
    finally:
        if os.path.exists(caminho_tmp):
            os.remove(caminho_tmp)
    return total


def _descartar_pasta(pasta) -> None:
    """Fecha as abas e apaga os temporários do openpyxl de uma exportação interrompida."""
    for planilha in list(getattr(pasta, "_sheets", [])):
        escritor = getattr(planilha, "_writer", None)
        try:
            if not planilha.closed:
                planilha.close()
        except Exception:  # noqa: BLE001
            pass
        if escritor is not None:
            try:
                escritor.cleanup()
            except Exception:  # noqa: BLE001
                pass


def _encadear(primeiros, restantes):
    yield from primeiros
    yield from restantes
