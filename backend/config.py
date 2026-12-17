"""Configuração lida do .env na raiz do projeto consulta-externa."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"

PADROES = {
    "POSTGRES_DB": "saj",
    "POSTGRES_USER": "postgres",
    "BANCO_CONSULTA": "",
    "BANCO_PORTA": "5436",
    "WEB_PORTA": "5056",
    "CONTAINER": "consulta-externa-banco-saj",
    "LIMITE_LINHAS": "500",
    "TIMEOUT_CONSULTA_MS": "30000",
    "PERMITIR_ESCRITA": "false",
}


def load_env() -> dict[str, str]:
    """Relido a cada chamada: trocar o .env vale no próximo Atualizar, sem reiniciar."""
    valores = dict(PADROES)
    if ENV_FILE.is_file():
        for linha in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            chave, valor = linha.split("=", 1)
            valores[chave.strip()] = valor.strip().strip("'").strip('"')
    if not valores["BANCO_CONSULTA"]:
        valores["BANCO_CONSULTA"] = valores["POSTGRES_DB"]
    return valores
