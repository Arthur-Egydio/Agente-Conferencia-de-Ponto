"""EzPoint Web falso para os testes: um servidor HTTP local que imita os
pedidos gravados no site de verdade (login em dois servidores, tela do
espelho com a lista de colaboradores, processamento em lotes e o PDF que só
fica pronto na segunda consulta).

O site real tem o login em ezpoint.com.br e o resto em clientN.ezpointweb.com.br;
aqui os dois servidores são 127.0.0.1 e localhost na mesma porta.
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, parse_qsl, urlparse

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

EMPRESA_CERTA = "empresa-teste"
SENHA_CERTA = "s3nh@ Certa"
USUARIO_SEM_MOTIVO = "mfa"   # recusado sem aviso na tela (ex.: conta que pede código MFA)
COLABORADORES = [(str(100 + i), f"COLABORADOR {i:02d}") for i in range(12)]
PDF_FALSO = b"%PDF-1.4\n% espelho de pontos falso\n"

TELA_LOGIN = """<html><head><title>EzPoint Web</title></head><body>
<form id="loginForm" action="/LoginAction.do" method="post">
  <input type="text" name="loginEmpresa"><input type="text" name="usuario">
  <input type="password" name="senha">
  <input type="hidden" name="isAutenticacao" id="isAutenticacao" value="{mfa}" />
  <input type="hidden" name="aut" id="aut" value="[Ljava.lang.String;@427cf37a" />
  <input type="hidden" id="login" value="{usuario}" />
</form>{erros}</body></html>"""


def tela_login(*motivos: str, mfa: str = "", usuario: str = "") -> bytes:
    """Tela de login devolvida na recusa. Como no site real, cada motivo vem
    escrito no JavaScript da página ("Empresa não encontrada!" é o texto real;
    o da senha é ilustrativo)."""
    js = "".join(f'''
  if (mensagemErros != '') {{ mensagemErros += "<br> - " + "{m}"; }}
  else {{ mensagemErros = "- " + "{m}"; }}''' for m in motivos)
    erros = f'<script>var mensagemErros = "";{js}\n</script>' if motivos else ""
    return TELA_LOGIN.format(erros=erros, mfa=mfa, usuario=usuario).encode()


class EzPointFalso(BaseHTTPRequestHandler):
    servidor: "Estado"

    def log_message(self, *_):
        pass

    def _responder(self, status=200, corpo=b"", tipo="text/html; charset=UTF-8", extras=()):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        for k, v in extras:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _json(self, dados):
        self._responder(corpo=json.dumps(dados).encode(), tipo="application/json;charset=UTF-8")

    def do_GET(self):
        e = self.server.estado
        caminho = urlparse(self.path).path
        e.pedidos.append(("GET", self.headers["Host"], caminho, []))
        if caminho == "/":
            return self._responder(corpo=tela_login())
        if "sessao=ok" not in (self.headers.get("Cookie") or ""):
            return self._responder(302, extras=[("Location", "/")])
        if caminho == "/home.do":
            return self._responder(corpo=b"<html>Dashboard</html>")
        if caminho == "/relEspelhoPontos.do":
            opcoes = "".join(f'<option value="{i}">{n}</option>' for i, n in COLABORADORES)
            return self._responder(corpo=(
                '<select name="departamento"><option value="1">Oficina</option></select>'
                f'<select name="funcTodos" multiple>{opcoes}</select>').encode())
        if caminho == "/relEspelhoPontosSearch.mostrarRelatorio.do":
            # o servidor real só acha o relatório se o tabID bater com o do geraRelatorio
            tab = parse_qs(urlparse(self.path).query).get("tabID", [""])[0]
            if tab not in e.relatorios_gerados:
                return self._responder(404)
            e.consultas_pdf += 1
            if e.consultas_pdf < 2:   # na primeira consulta ainda não está pronto
                return self._json({"getRelatorio": True, "processaDadosRelatorio": False})
            return self._responder(corpo=PDF_FALSO, tipo="application/octet-stream")
        self._responder(404)

    def do_POST(self):
        e = self.server.estado
        tamanho = int(self.headers.get("Content-Length") or 0)
        # como o servidor real (Tomcat): sem "charset=UTF-8" o formulário é lido em Latin-1
        utf8 = "charset=utf-8" in (self.headers.get("Content-Type") or "").lower()
        campos = parse_qsl(self.rfile.read(tamanho).decode("ascii"), keep_blank_values=True,
                           encoding="utf-8" if utf8 else "latin-1")
        host = self.headers["Host"]
        caminho = urlparse(self.path).path
        e.pedidos.append(("POST", host, caminho, campos))
        dados = dict(campos)

        if caminho == "/LoginAction.do" and host.startswith("127.0.0.1") and e.logins_com_falha > 0:
            e.logins_com_falha -= 1            # pico de acesso: o servidor não dá conta
            return self._responder(503, corpo=b"<html><head><title>503 Service Unavailable</title></head></html>")
        if caminho == "/LoginAction.do" and host.startswith("127.0.0.1"):
            # o primeiro servidor só procura a empresa para achar o servidor dela
            if dados.get("loginEmpresa") != EMPRESA_CERTA:
                return self._responder(corpo=tela_login("Empresa não encontrada!"))
            # reenvia o login ao "servidor da empresa", com a senha num campo oculto
            porta = host.split(":")[1]
            return self._responder(corpo=f"""<html><body onload="document.forms[0].submit()">
<form action="http://localhost:{porta}/LoginAction.do?oem=" method="post">
<input type="hidden" name="loginEmpresa" value="{dados['loginEmpresa']}">
<input type="hidden" name="usuario" value="{dados['usuario']}">
<input type="hidden" name="senha" value="{dados['senha']}">
</form></body></html>""".encode())
        if caminho == "/LoginAction.do":
            if dados.get("usuario") == USUARIO_SEM_MOTIVO:
                # pede o código MFA: a tela volta sem aviso, só com a marca no campo oculto
                return self._responder(corpo=tela_login(mfa="true", usuario=dados["usuario"]))
            if dados.get("senha") != SENHA_CERTA:
                return self._responder(corpo=tela_login("Usuário ou senha inválidos!"))
            return self._responder(302, extras=[("Location", "/home.do"),
                                                ("Set-Cookie", "sessao=ok; Path=/")])
        if "sessao=ok" not in (self.headers.get("Cookie") or ""):
            return self._responder(403)
        if caminho == "/relEspelhoPontosSearch.geraRelatorio.do":
            e.relatorios_gerados.add(dados.get("tabID"))
            return self._json({"getRelatorio": True, "processaDadosRelatorio": False})
        self._json({"processaDadosRelatorio": True})


class Estado:
    def __init__(self):
        self.pedidos: list[tuple[str, str, str, list]] = []
        self.consultas_pdf = 0
        self.relatorios_gerados: set[str] = set()
        self.logins_com_falha = 0

    def posts(self, acao: str) -> list[list[tuple[str, str]]]:
        return [c for m, _, p, c in self.pedidos if m == "POST" and p.endswith(acao)]


@pytest.fixture
def ezpoint_falso(monkeypatch):
    import ezpoint_web

    srv = ThreadingHTTPServer(("127.0.0.1", 0), EzPointFalso)
    srv.estado = Estado()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(ezpoint_web, "SITE", f"http://127.0.0.1:{srv.server_port}/")
    monkeypatch.setattr(ezpoint_web.time, "sleep", lambda _: None)
    yield srv.estado
    srv.shutdown()
