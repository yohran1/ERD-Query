"""Servidor HTTP local da consulta externa (porta do .env, padrão 5056). Somente leitura."""
from __future__ import annotations

import json
import os
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from catalog import get_meta, get_schema, invalidate_cache, list_schemas
from config import load_env
from consulta import ErroSql, _permite_escrita, executar_sql, get_autocomplete, preview_tabela
from export_xlsx import gerar_xlsx

TITULO = "Consulta externa (SAJ)"

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
HOST = "127.0.0.1"
MAX_BODY = 1_000_000
MAX_EXPORT_BODY = 15_000_000


class ConsultaHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[consulta] {self.address_string()} {fmt % args}")

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        super().end_headers()

    def _send_json(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json({"ok": False, "error": message}, status=status)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")

        try:
            if path == "/api/meta":
                if force:
                    invalidate_cache()
                meta = get_meta(force=force)
                meta.update({"titulo": TITULO, "permite_escrita": _permite_escrita()})
                self._send_json({"ok": True, "meta": meta})
                return
            if path == "/api/autocomplete":
                self._send_json({"ok": True, "data": get_autocomplete(force=force)})
                return
            if path == "/api/schemas":
                if force:
                    invalidate_cache()
                self._send_json({"ok": True, "schemas": list_schemas(force=force)})
                return
            if path == "/api/schema":
                if force:
                    invalidate_cache()
                schemas_raw = qs.get("schemas", [""])[0]
                schemas = [s.strip() for s in schemas_raw.split(",") if s.strip()] or None
                self._send_json({"ok": True, "data": get_schema(schemas=schemas, force=force)})
                return
            if path == "/api/preview":
                tabela = qs.get("tabela", [""])[0]
                limite = qs.get("limite", ["100"])[0]
                self._send_json({"ok": True, "data": preview_tabela(tabela, int(limite or 100))})
                return
            if path in ("/", "/index.html"):
                self.path = "/index.html"
                return super().do_GET()
            if path.endswith(".map") and not os.path.isfile(self.translate_path(path)):
                # Extensões do navegador (ex.: React DevTools) pedem source maps que não existem aqui.
                self.send_response(204)
                self.end_headers()
                return
            return super().do_GET()
        except (ValueError, FileNotFoundError, ErroSql) as exc:
            self._send_error_json(400, str(exc))
        except Exception as exc:  # noqa: BLE001 — erro local, devolver JSON legível
            traceback.print_exc()
            self._send_error_json(500, str(exc))

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/export-xlsx":
                tamanho = int(self.headers.get("Content-Length") or 0)
                if tamanho > MAX_EXPORT_BODY:
                    self._send_error_json(413, "Resultado grande demais para exportar.")
                    return
                corpo = json.loads(self.rfile.read(tamanho).decode("utf-8") or "{}")
                dados = gerar_xlsx(corpo.get("columns") or [], corpo.get("rows") or [])
                nome = f"consulta_{time.strftime('%d-%m-%Y_%H-%M-%S')}.xlsx"
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
                self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)
                return
            if path != "/api/query":
                self._send_error_json(404, "Rota não encontrada")
                return
            tamanho = int(self.headers.get("Content-Length") or 0)
            if tamanho > MAX_BODY:
                self._send_error_json(413, "Consulta grande demais")
                return
            corpo = json.loads(self.rfile.read(tamanho).decode("utf-8") or "{}")
            self._send_json({"ok": True, "data": executar_sql(corpo.get("sql", ""))})
        except json.JSONDecodeError:
            self._send_error_json(400, "Corpo da requisição inválido (JSON malformado).")
        except (ValueError, ErroSql, RuntimeError) as exc:
            self._send_error_json(400, str(exc))
        except ImportError:
            self._send_error_json(500, "psycopg2 não encontrado. Suba com o Python do .venv do backend "
                                       "(start-consulta.ps1 já faz isso).")
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            self._send_error_json(500, str(exc))


def main() -> None:
    if not STATIC.is_dir():
        raise SystemExit(f"Pasta static ausente: {STATIC}")
    env = load_env()
    port = int(env["WEB_PORTA"])
    server = ThreadingHTTPServer((HOST, port), ConsultaHandler)
    banner = (
        "=" * 50
        + "\n Consulta externa (SAJ)"
        + f"\n http://{HOST}:{port}"
        + f"\n Banco: {env['BANCO_CONSULTA']} no container {env['CONTAINER']} (porta {env['BANCO_PORTA']})"
        + "\n Ctrl+C para encerrar"
        + "\n"
        + "=" * 50
    )
    print(banner, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[consulta] encerrado")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
