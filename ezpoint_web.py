"""Baixa o "Espelho de Pontos" direto do EzPoint Web, sem passar pelo e-mail.

Refaz os mesmos pedidos que o navegador faz (gravados com ferramentas/gravador):

    1. login em ezpoint.com.br/LoginAction.do; a resposta reenvia o login ao
       servidor da empresa (clientN.ezpointweb.com.br), que abre o home.do
    2. relEspelhoPontos.do traz a lista de colaboradores (select funcTodos)
    3. relEspelhoPontosSearch.*: confere, processa em lotes de 7, gera o
       relatório e devolve o PDF em mostrarRelatorio.do

Com `diagnostico` cada resposta é salva numa pasta, para entender o que
mudou se o site trocar alguma tela. A senha é apagada do que for salvo.
"""
from __future__ import annotations

import random
import re
import time
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, quote_plus, urljoin, urlparse

import requests

SITE = "https://ezpoint.com.br/"
LOTE = 7                 # o site processa os colaboradores de 7 em 7
PAUSAS_LOGIN = (30, 90)  # segundos entre tentativas de login na mesma rodada
NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class ErroEzPoint(RuntimeError):
    pass


class LoginRecusado(ErroEzPoint):
    """O EzPoint disse por que recusou (empresa, usuário ou senha): repetir não adianta
    e ainda arrisca bloquear a conta."""


class _Formularios(HTMLParser):
    """Coleta formulários (action + campos) e as opções de cada <select>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms: list[dict] = []
        self.selects: dict[str, list[tuple[str, str]]] = {}
        self._select: str | None = None
        self._option: str | None = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form":
            self.forms.append({"action": a.get("action") or "", "campos": []})
        elif tag == "input" and self.forms and a.get("name"):
            if a.get("type") not in ("button", "submit", "checkbox", "radio") or "checked" in a:
                self.forms[-1]["campos"].append((a["name"], a.get("value") or ""))
        elif tag == "select":
            self._select = a.get("name") or a.get("id") or f"select{len(self.selects)}"
            self.selects.setdefault(self._select, [])
        elif tag == "option" and self._select is not None:
            self._option = a.get("value") or ""
            self.selects[self._select].append((self._option, ""))

    def handle_data(self, data):
        if self._select is not None and self._option is not None and data.strip():
            valor, nome = self.selects[self._select][-1]
            self.selects[self._select][-1] = (valor, (nome + " " + data.strip()).strip())

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None
        elif tag == "option":
            self._option = None


def _ler(html: str) -> _Formularios:
    p = _Formularios()
    p.feed(html)
    return p


def _motivos_da_recusa(html: str) -> list[str]:
    """O que a tela de login mostra no aviso vermelho quando recusa a entrada.

    O servidor escreve cada motivo no JavaScript da própria página, por exemplo
    `mensagemErros = "- " + "Empresa não encontrada!";` (só textos fixos do
    site, nunca o que foi digitado).
    """
    achados = re.findall(r'mensagemErros\s*\+?=\s*"[^"]*"\s*\+\s*"([^"]+)"', html)
    return list(dict.fromkeys(achados))


# campos ocultos que podem ecoar o que foi digitado: ficam fora do retrato
_PESSOAIS = re.compile(r"senha|usuario|login|empresa|cpf|chave|pin|device|mac", re.I)


def _retrato(r: requests.Response) -> str:
    """Descreve uma página inesperada sem expor dados: status, tamanho, título e
    as marcas que o servidor deixa em campos ocultos (ex.: isAutenticacao=true
    quando pede o código MFA)."""
    titulo = re.search(r"(?is)<title[^>]*>(.*?)</title>", r.text)
    partes = [f"HTTP {r.status_code}", f"{len(r.content) // 1024} KB",
              f"título: {' '.join(titulo.group(1).split())[:60]}" if titulo else "sem título"]
    for tag in re.findall(r"(?is)<input\b[^>]*>", r.text):
        if not re.search(r'type\s*=\s*["\']?hidden', tag, re.I):
            continue
        nome = re.search(r'\b(?:id|name)\s*=\s*["\']([^"\']+)', tag)
        valor = re.search(r'\bvalue\s*=\s*["\']([^"\']*)', tag)
        if nome and valor and valor.group(1).strip() and not _PESSOAIS.search(nome.group(1)):
            if not valor.group(1).startswith("[L"):          # lixo de array Java
                partes.append(f"{nome.group(1)}={valor.group(1).strip()[:30]}")
    return ", ".join(partes)


class EzPointWeb:
    def __init__(self, empresa: str, usuario: str, senha: str, diagnostico: str | None = None):
        self.empresa, self.usuario, self.senha = empresa, usuario, senha
        self.s = self._sessao()
        self.base = ""
        self.pasta = Path(diagnostico) if diagnostico else None
        self._n = 0

    # ------------------------------------------------------------- utilidades
    @staticmethod
    def _sessao() -> requests.Session:
        s = requests.Session()
        s.headers["User-Agent"] = NAVEGADOR
        return s

    def _guardar(self, nome: str, r: requests.Response) -> None:
        if not self.pasta:
            return
        self.pasta.mkdir(parents=True, exist_ok=True)
        self._n += 1
        tipo = r.headers.get("content-type", "")
        ext = ".pdf" if r.content[:4] == b"%PDF" else ".json" if "json" in tipo else ".html"
        conteudo = r.content
        if ext != ".pdf" and self.senha:   # a página de login devolve a senha num campo oculto
            for forma in {self.senha, quote(self.senha), quote_plus(self.senha)}:
                conteudo = conteudo.replace(forma.encode(), b"***")
        (self.pasta / f"{self._n:02d}_{nome}{ext}").write_bytes(conteudo)
        print(f"  [{self._n:02d}] {r.request.method} {urlparse(r.url).path} -> {r.status_code} {tipo}")

    def _post(self, acao: str, dados) -> requests.Response:
        # sem o charset o servidor lê o formulário em Latin-1, como o jQuery não deixa acontecer
        r = self.s.post(urljoin(self.base, acao), data=dados, timeout=60, headers={
            "X-Requested-With": "XMLHttpRequest",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
        self._guardar(acao.split(".do")[0].split(".")[-1], r)
        r.raise_for_status()
        return r

    # ------------------------------------------------------------------ login
    def entrar(self) -> None:
        """Entra no EzPoint Web, com até 3 tentativas.

        Nos picos de batida de ponto (08:00, 12:00, 13:00) o site às vezes devolve
        uma página que não é nem o reenvio do login nem o aviso de erro. Isso passa
        sozinho, então vale esperar e tentar de novo com uma sessão limpa. Recusa
        com motivo (dado errado) não é repetida.
        """
        for n, pausa in enumerate((*PAUSAS_LOGIN, None), start=1):
            try:
                return self._entrar()
            except LoginRecusado:
                raise
            except (ErroEzPoint, requests.RequestException) as e:
                if pausa is None:
                    raise
                print(f"  tentativa {n} de login falhou ({e}); de novo em {pausa} s")
                time.sleep(pausa)
                self.s = self._sessao()

    def _entrar(self) -> None:
        self.s.get(SITE, timeout=60)
        r = self.s.post(urljoin(SITE, "LoginAction.do"), timeout=60, data=[
            ("senhaJaInformada", ""), ("cpf", ""), ("isAutenticacao", ""), ("aut", ""),
            ("aut", ""), ("chaveAutenticacao", ""), ("loginEmpresa", self.empresa),
            ("usuario", self.usuario), ("senha", self.senha)])
        self._guardar("login", r)

        # a resposta é uma página que reenvia o login ao servidor da empresa
        for _ in range(3):
            if urlparse(r.url).path.endswith("home.do"):
                break
            destino, campos = self._reenvio_do_login(r)
            if not destino:
                break
            r = self.s.post(destino, data=campos, timeout=60)
            self._guardar("login_empresa", r)

        if not urlparse(r.url).path.endswith("home.do"):
            onde = urlparse(r.url).netloc
            if motivos := _motivos_da_recusa(r.text):
                raise LoginRecusado(f"O EzPoint Web recusou o login em {onde}: {' '.join(motivos)}")
            print(f"  login parou em {onde}{urlparse(r.url).path}: {_retrato(r)}")
            raise ErroEzPoint(
                f"O EzPoint Web não aceitou o login em {onde} [{_retrato(r)}] (empresa, "
                "usuário ou senha errados, conta com código MFA, acesso bloqueado ou a "
                "tela de login mudou)")
        u = urlparse(r.url)
        self.base = f"{u.scheme}://{u.netloc}/"

    def _reenvio_do_login(self, r: requests.Response) -> tuple[str | None, list]:
        """Formulário que leva o login ao servidor da empresa (clientN.ezpointweb.com.br).

        Só vale formulário para OUTRO servidor: a própria tela de login, que
        volta quando a senha está errada, também posta em LoginAction.do.
        """
        aqui = urlparse(r.url).netloc
        for f in _ler(r.text).forms:
            destino = urljoin(r.url, f["action"])
            if "LoginAction" in destino and urlparse(destino).netloc != aqui:
                return destino, f["campos"]
        # sem formulário: manda direto ao servidor citado na página, como o navegador fez
        m = re.search(r"https://client\d*\.ezpointweb\.com\.br", r.text)
        if not m:
            return None, []
        return f"{m.group(0)}/LoginAction.do?oem=", [
            ("loginEmpresa", self.empresa), ("usuario", self.usuario), ("senha", self.senha),
            ("chaveAutenticacao", ""), ("isAutenticacao", "")]

    # --------------------------------------------------------- colaboradores
    def colaboradores(self) -> list[tuple[str, str]]:
        """(id, nome) de quem aparece na tela do espelho de pontos."""
        r = self.s.get(urljoin(self.base, "relEspelhoPontos.do"), timeout=60)
        self._guardar("relEspelhoPontos", r)
        r.raise_for_status()
        selects = _ler(r.text).selects
        lista = selects.get("funcTodos") or max(selects.values(), key=len, default=[])
        lista = [(i, n) for i, n in lista if i.isdigit()]
        if not lista:
            raise ErroEzPoint("Não achei a lista de colaboradores na tela do espelho de pontos")
        return lista

    # ---------------------------------------------------------------- espelho
    def baixar_espelho(self, inicio: date, fim: date | None = None,
                       ignorar: frozenset[str] = frozenset()) -> bytes:
        """PDF do espelho de todos da lista, menos os ids em `ignorar` (ex.: demitidos
        que o EzPoint ainda mostra: no PDF eles aparecem como falta todo dia)."""
        fim = fim or inicio
        ids = [i for i, _ in self.colaboradores() if i not in ignorar]
        if not ids:
            raise ErroEzPoint("Nenhum colaborador sobrou depois de tirar os ignorados")
        di, df = f"{inicio:%d/%m/%Y}", f"{fim:%d/%m/%Y}"
        todos = [("funcTodos", i) for i in ids]
        # identifica o relatório entre o geraRelatorio e o mostrarRelatorio. O site usa
        # Math.random() + a data com "Horário" (acento); aqui só dígitos, para o código
        # chegar igual nos dois pedidos qualquer que seja a codificação
        tab = f"{random.random()}{int(time.time() * 1000)}"

        self._post("fechamentoPonto.verificarFuncionarioEmFechamento.do",
                   [("idsFuncFechamento", ",".join(ids)), *todos, ("inicio", di), ("fim", df),
                    ("isRelatorioEspelhoPontos", "true")])
        lotes = [ids[i:i + LOTE] for i in range(0, len(ids), LOTE)]
        for lote in lotes:
            self._post("relEspelhoPontosSearch.checkParticipanteBH.do",
                       [("funcTodos", ",".join(lote)), ("inicio", di), ("fim", df)])

        comum: list = []
        for n, lote in enumerate(lotes):
            comum = [("extensao", "1"), ("excel1Aba", "false"), ("idFunc", ",idFunc=".join(lote)),
                     ("indice", str(min((n + 1) * LOTE, len(ids)) - 1)),
                     ("checkarParticipanteBH", "false"), ("iniciarComSaldoZerado", "false"),
                     ("inicio", di), ("fim", df)]
            self._post("relEspelhoPontosSearch.processaDadosRelatorio.do", comum + todos + [("tabID", tab)])
        self._post("relEspelhoPontosSearch.geraRelatorio.do",
                   comum + [("baixarRelatorio", "true"), ("exportacao", ""), ("tabID", tab)])

        # o PDF pode levar alguns segundos: enquanto não fica pronto vem um JSON
        for _ in range(15):
            r = self.s.get(urljoin(self.base, "relEspelhoPontosSearch.mostrarRelatorio.do"), timeout=120,
                           params={"extensao": "1", "tabID": tab, "baixarRelatorio": "true"},
                           headers={"Referer": urljoin(self.base, "relEspelhoPontos.do")})
            self._guardar("mostrarRelatorio", r)
            if r.content[:4] == b"%PDF":
                return r.content
            time.sleep(2)
        raise ErroEzPoint("O EzPoint Web não entregou o PDF do espelho de pontos")
