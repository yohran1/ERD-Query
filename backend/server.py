"""Servidor HTTP local da consulta externa (porta do .env, padrão 5056). Somente leitura por padrão."""
from __future__ import annotations

import json
import os
import time
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import nuvem
from catalog import obter_meta, obter_esquema, obter_objeto, invalidar_cache, listar_esquemas, listar_funcoes
from config import carregar_env
from consulta import (
    ErroSql,
    arquivo_exportacao,
    buscar_bloco,
    cancelar_execucao,
    cancelar_exportacao,
    concluir_download,
    contar_total,
    executar_sql,
    fechar_sessao,
    fechar_todas_sessoes,
    iniciar_exportacao,
    obter_autocomplete,
    obter_tipos_objetos,
    pre_visualizar_tabela,
    situacao_execucao,
    situacao_exportacao,
)
from export_xlsx import gerar_xlsx

TITULO = "Consulta externa"

RAIZ = Path(__file__).resolve().parents[1]
ESTATICOS = RAIZ / "static"
ENDERECO = "127.0.0.1"
TAMANHO_MAX_CORPO = 1_000_000
TAMANHO_MAX_EXPORTACAO = 15_000_000
TAMANHO_MAX_NUVEM = 10_000
# Consultadas a cada segundo pela página: só aparecem no terminal se derem erro.
ROTAS_SILENCIOSAS = ("/api/query/situacao", "/api/export/situacao")
ERROS_CONEXAO_CLIENTE = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)


class ManipuladorConsulta(SimpleHTTPRequestHandler):
    def __init__(self, *argumentos, **parametros):
        super().__init__(*argumentos, directory=str(ESTATICOS), **parametros)

    def handle(self) -> None:
        try:
            super().handle()
        except ERROS_CONEXAO_CLIENTE:
            # A página desistiu da requisição (consulta cancelada, aba fechada): nada a responder.
            pass

    def log_message(self, formato: str, *argumentos) -> None:
        if getattr(self, "path", "").startswith(ROTAS_SILENCIOSAS) and len(argumentos) > 1 and str(argumentos[1]) == "200":
            return
        inicio = getattr(self, "_inicio_requisicao", None)
        duracao = f" · {int((time.time() - inicio) * 1000)} ms" if inicio else ""
        print(f"[consulta] {self.address_string()} {formato % argumentos}{duracao}", flush=True)

    def _registrar_chegada(self, caminho: str, corpo: dict) -> None:
        self._inicio_requisicao = time.time()
        id_execucao = str(corpo.get("id") or "")[:64]
        print(f"[consulta] {self.address_string()} recebida {caminho}" + (f" (id {id_execucao})" if id_execucao else ""), flush=True)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        super().end_headers()

    def _enviar_json(self, dados_json, codigo_status: int = 200) -> None:
        corpo_resposta = json.dumps(dados_json, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(codigo_status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo_resposta)))
        self.end_headers()
        self.wfile.write(corpo_resposta)

    def _enviar_erro_json(self, codigo_status: int, mensagem: str) -> None:
        self._enviar_json({"ok": False, "error": mensagem}, codigo_status=codigo_status)

    def do_GET(self) -> None:  # noqa: N802
        analisada = urlparse(self.path)
        caminho = analisada.path
        parametros_url = parse_qs(analisada.query)
        forcar = parametros_url.get("refresh", ["0"])[0] in ("1", "true", "yes")

        try:
            if caminho == "/api/meta":
                if forcar:
                    invalidar_cache()
                meta = obter_meta(forcar=forcar)
                meta.update({
                    "titulo": TITULO,
                    "permite_escrita": nuvem.escrita_ativa(),
                    "escrita_ativa": nuvem.escrita_ativa(),
                    "escrita_permitida": nuvem.escrita_permitida(),
                    "conexao": "nuvem" if nuvem.ativa() else "local",
                })
                self._enviar_json({"ok": True, "meta": meta})
                return
            if caminho == "/api/nuvem/status":
                self._enviar_json({"ok": True, "data": nuvem.status(consumir_aviso=True)})
                return
            if caminho == "/api/autocomplete":
                dados_autocomplete = obter_autocomplete(forcar=forcar)
                try:
                    funcoes = listar_funcoes(forcar=forcar)
                except Exception:  # noqa: BLE001 — sem funções, o autocomplete de tabelas continua
                    traceback.print_exc()
                    funcoes = []
                self._enviar_json({"ok": True, "data": dados_autocomplete, "funcoes": funcoes,
                                   "tipos": obter_tipos_objetos()})
                return
            if caminho == "/api/objeto":
                esquema = parametros_url.get("schema", [""])[0]
                nome = parametros_url.get("nome", [""])[0]
                if not esquema or not nome:
                    raise ValueError("Informe schema e nome.")
                self._enviar_json({"ok": True, "data": obter_objeto(esquema, nome)})
                return
            if caminho == "/api/schemas":
                if forcar:
                    invalidar_cache()
                self._enviar_json({"ok": True, "schemas": listar_esquemas(forcar=forcar)})
                return
            if caminho == "/api/query/situacao":
                self._enviar_json({"ok": True, "data": situacao_execucao(parametros_url.get("id", [""])[0])})
                return
            if caminho == "/api/export/situacao":
                token = parametros_url.get("token", [""])[0]
                self._enviar_json({"ok": True, "data": situacao_exportacao(token)})
                return
            if caminho == "/api/export/baixar":
                self._enviar_arquivo_exportacao(parametros_url.get("token", [""])[0])
                return
            if caminho == "/api/schema":
                if forcar:
                    invalidar_cache()
                esquemas_txt = parametros_url.get("schemas", [""])[0]
                esquemas = [s.strip() for s in esquemas_txt.split(",") if s.strip()] or None
                self._enviar_json({"ok": True, "data": obter_esquema(esquemas=esquemas, forcar=forcar)})
                return
            if caminho == "/api/preview":
                tabela = parametros_url.get("tabela", [""])[0]
                limite = parametros_url.get("limite", ["100"])[0]
                self._enviar_json({"ok": True, "data": pre_visualizar_tabela(tabela, int(limite or 100))})
                return
            if caminho in ("/", "/index.html"):
                self.path = "/index.html"
                return super().do_GET()
            if caminho.endswith(".map") and not os.path.isfile(self.translate_path(caminho)):
                # Extensões do navegador (ex.: React DevTools) pedem source maps que não existem aqui.
                self.send_response(204)
                self.end_headers()
                return
            return super().do_GET()
        except (ValueError, FileNotFoundError, ErroSql) as excecao:
            self._enviar_erro_json(400, str(excecao))
        except Exception as excecao:  # noqa: BLE001 — erro local, devolver JSON legível
            traceback.print_exc()
            self._enviar_erro_json(500, str(excecao))

    def _enviar_arquivo_exportacao(self, token: str) -> None:
        caminho_arquivo, nome = arquivo_exportacao(token)
        tamanho = caminho_arquivo.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
        self.send_header("Content-Length", str(tamanho))
        self.end_headers()
        try:
            with open(caminho_arquivo, "rb") as arquivo:
                while True:
                    pedaco = arquivo.read(1024 * 1024)
                    if not pedaco:
                        break
                    self.wfile.write(pedaco)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Download interrompido pelo navegador: o arquivo fica disponível até expirar.
            return
        concluir_download(token)

    def _tratar_rota_consulta(self, caminho: str, corpo: dict) -> dict | None:
        if caminho == "/api/query":
            return executar_sql(corpo.get("sql", ""), fechar_anterior=corpo.get("fechar"), id_execucao=corpo.get("id"))
        if caminho == "/api/query/cancelar":
            return cancelar_execucao(corpo.get("id"))
        if caminho == "/api/query/total":
            return contar_total(corpo.get("sql", ""), corpo.get("id"))
        if caminho == "/api/query/bloco":
            return buscar_bloco(str(corpo.get("sessao") or ""), int(corpo.get("offset") or 0))
        if caminho == "/api/query/fechar":
            fechar_sessao(str(corpo.get("sessao") or ""))
            return {"fechada": True}
        if caminho == "/api/export/iniciar":
            return iniciar_exportacao(corpo.get("sql", ""))
        if caminho == "/api/export/cancelar":
            return cancelar_exportacao(str(corpo.get("token") or ""))
        return None

    def _ler_corpo_json(self, tamanho_max: int) -> dict | None:
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho > tamanho_max:
            self._enviar_erro_json(413, "Corpo da requisição grande demais.")
            return None
        corpo = json.loads(self.rfile.read(tamanho).decode("utf-8") or "{}")
        if not isinstance(corpo, dict):
            raise ValueError("Corpo da requisição inválido.")
        return corpo

    def _tratar_rota_nuvem(self, caminho: str, corpo: dict) -> dict | None:
        if caminho == "/api/nuvem/testar":
            return nuvem.testar_conexao(corpo)
        if caminho == "/api/nuvem/salvar":
            return nuvem.salvar_conexao(corpo)
        if caminho == "/api/nuvem/excluir":
            return nuvem.excluir_conexao(str(corpo.get("id") or ""))
        if caminho == "/api/nuvem/ativar":
            alvo = corpo.get("id") or ("local" if corpo.get("ativa") is False else None)
            if not alvo:
                raise ValueError("Informe a conexão (id) ou \"local\".")
            fechar_todas_sessoes()
            dados = nuvem.ativar(str(alvo))
            invalidar_cache()
            return dados
        if caminho == "/api/escrita":
            fechar_todas_sessoes()
            return nuvem.definir_escrita(bool(corpo.get("ativa")))
        return None

    def do_POST(self) -> None:  # noqa: N802
        caminho = urlparse(self.path).path
        try:
            if caminho.startswith("/api/nuvem/") or caminho == "/api/escrita":
                corpo = self._ler_corpo_json(TAMANHO_MAX_NUVEM)
                if corpo is None:
                    return
                dados = self._tratar_rota_nuvem(caminho, corpo)
                if dados is None:
                    self._enviar_erro_json(404, "Rota não encontrada")
                    return
                self._enviar_json({"ok": True, "data": dados})
                return
            if caminho == "/api/export-xlsx":
                tamanho = int(self.headers.get("Content-Length") or 0)
                if tamanho > TAMANHO_MAX_EXPORTACAO:
                    self._enviar_erro_json(413, "Resultado grande demais para exportar.")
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
            if not (caminho.startswith("/api/query") or caminho.startswith("/api/export/")):
                self._enviar_erro_json(404, "Rota não encontrada")
                return
            corpo = self._ler_corpo_json(TAMANHO_MAX_CORPO)
            if corpo is None:
                return
            if caminho in ("/api/query", "/api/query/total"):
                self._registrar_chegada(caminho, corpo)
            dados = self._tratar_rota_consulta(caminho, corpo)
            if dados is None:
                self._enviar_erro_json(404, "Rota não encontrada")
                return
            self._enviar_json({"ok": True, "data": dados})
        except ERROS_CONEXAO_CLIENTE:
            return
        except json.JSONDecodeError:
            self._enviar_erro_json(400, "Corpo da requisição inválido (JSON malformado).")
        except (ValueError, ErroSql, RuntimeError) as excecao:
            self._enviar_erro_json(400, str(excecao))
        except ImportError:
            self._enviar_erro_json(500, "psycopg2 não encontrado. Rode no .venv do projeto: pip install -r requirements.txt.")
        except Exception as excecao:  # noqa: BLE001
            traceback.print_exc()
            self._enviar_erro_json(500, str(excecao))


def principal() -> None:
    if not ESTATICOS.is_dir():
        raise SystemExit(f"Pasta static ausente: {ESTATICOS}")
    env = carregar_env()
    porta = int(env["WEB_PORTA"])
    server = ThreadingHTTPServer((ENDERECO, porta), ManipuladorConsulta)
    print("[consulta] abrindo a última conexão usada…", flush=True)
    banco_inicial = nuvem.restaurar_ultima()
    faixa = (
        "=" * 50
        + "\n Consulta externa"
        + f"\n http://{ENDERECO}:{porta}"
        + f"\n Banco local: {env['BANCO_CONSULTA']} no container {env['CONTAINER']} (porta {env['BANCO_PORTA']})"
        + f"\n Em uso: {banco_inicial}"
        + "\n Ctrl+C para encerrar"
        + "\n"
        + "=" * 50
    )
    print(faixa, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[consulta] encerrado")
    finally:
        server.server_close()


if __name__ == "__main__":
    principal()
