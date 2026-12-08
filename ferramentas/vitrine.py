"""Publica a cópia de vitrine (repositório público) a partir do último commit.

O repositório de produção é privado: a rodada executa num PC da empresa por um
runner self-hosted, e executor próprio em repositório público deixaria um pull
request de fora rodar código nesse PC. A vitrine recebe o mesmo código com duas
diferenças:

  - .github/workflows/ponto.yml sem o agendamento (lá não há executor nem secrets)
  - os READMEs (português e inglês) com os selos apontando para a vitrine e,
    no lugar do marcador <!-- vitrine -->, o aviso de que é um espelho

Antes de commitar, confere que nenhum e-mail pessoal, PDF ou termo da lista
local .vitrine-proibido (fora do git: nome da empresa, clientes...) foi junto.
Os commits saem com o e-mail "noreply" do GitHub, nunca com o e-mail pessoal.

    python ferramentas/vitrine.py https://github.com/dono/vitrine.git              # só monta e mostra
    python ferramentas/vitrine.py https://github.com/dono/vitrine.git --publicar   # monta e dá o push
"""
from __future__ import annotations

import argparse
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
EMAILS = r"[\w.+-]+@(?:gmail|hotmail|outlook|yahoo|icloud)\.com"
MARCADOR = "<!-- vitrine -->\n"
AVISOS = {
    "README.md": "> 📌 **Vitrine.** Este é o espelho público do projeto em produção. A versão de produção é "
                 "privada porque a rodada executa num PC da empresa ([por quê](#decisões-de-engenharia)); "
                 "aqui o código é o mesmo, só sem o agendamento.\n",
    "README.en.md": "> 📌 **Showcase.** This is the public mirror of the production project. The production "
                    "version is private because the run executes on a company PC ([why](#engineering-decisions)); "
                    "the code here is the same, just without the scheduling.\n",
}


def git(*args: str, cwd: Path = RAIZ) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, check=True)
    return r.stdout.decode("utf-8").strip()


def dono_e_nome(url: str) -> tuple[str, str]:
    m = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", url)
    if not m:
        raise SystemExit(f"Não reconheci o repositório: {url}")
    return m.group(1), m.group(2)


def email_noreply(dono: str) -> str:
    with urllib.request.urlopen(f"https://api.github.com/users/{dono}", timeout=30) as r:
        return f"{json.load(r)['id']}+{dono}@users.noreply.github.com"


def montar(destino: Path, privado: str, publico: str) -> None:
    for item in destino.iterdir():                       # recomeça do zero, menos o .git
        if item.name != ".git":
            shutil.rmtree(item) if item.is_dir() else item.unlink()
    arquivo = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=RAIZ,
                             capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(arquivo)) as tar:
        tar.extractall(destino, filter="data")

    yml = destino / ".github" / "workflows" / "ponto.yml"
    texto, n = re.subn(r"  # Reserva:.*?(?=\npermissions:)",
                       "  # Na vitrine o agendamento fica desligado: a rodada de verdade é a do\n"
                       "  # repositório privado, no PC da empresa.\n",
                       yml.read_text(encoding="utf-8"), flags=re.S)
    if n != 1:
        raise SystemExit("Não achei o bloco de agendamento no ponto.yml; nada foi publicado.")
    yml.write_text(texto, encoding="utf-8")

    for nome, aviso in AVISOS.items():
        readme = destino / nome
        texto = readme.read_text(encoding="utf-8").replace("\r\n", "\n")
        if texto.count(MARCADOR) != 1:
            raise SystemExit(f"Não achei o marcador {MARCADOR.strip()} no {nome}; nada foi publicado.")
        readme.write_text(texto.replace(privado, publico).replace(MARCADOR, aviso), encoding="utf-8")


def proibidos() -> re.Pattern:
    """E-mails pessoais e os termos de .vitrine-proibido, que fica só no PC:
    a lista do que não pode vazar não pode ir junto na vitrine."""
    lista = RAIZ / ".vitrine-proibido"
    termos = []
    if lista.exists():
        termos = [re.escape(t.strip()) for t in lista.read_text(encoding="utf-8").splitlines()
                  if t.strip() and not t.startswith("#")]
    if not termos:
        print("Aviso: sem .vitrine-proibido; confiro só e-mails e PDFs.")
    return re.compile("|".join([EMAILS, *termos]), re.I)


def conferir(destino: Path, privado: str) -> None:
    proibido = proibidos()
    problemas = []
    for f in destino.rglob("*"):
        if ".git" in f.parts or not f.is_file():
            continue
        nome = f.relative_to(destino).as_posix()
        if f.suffix.lower() == ".pdf" or "gravacao" in f.parts:
            problemas.append(f"{nome}: arquivo de dados")
            continue
        texto = f.read_text(encoding="utf-8", errors="ignore")
        if m := proibido.search(texto):
            problemas.append(f"{nome}: contém {m.group(0)!r}")
        if privado in texto:
            problemas.append(f"{nome}: cita o repositório privado")
    if problemas:
        raise SystemExit("Parei antes de commitar:\n  " + "\n  ".join(problemas))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("vitrine", help="URL do repositório público")
    ap.add_argument("--publicar", action="store_true", help="dá o push no fim")
    args = ap.parse_args()

    if git("status", "--porcelain"):
        print("Aviso: há mudanças sem commit; a vitrine leva só o último commit.")
    dono_priv, nome_priv = dono_e_nome(git("remote", "get-url", "origin"))
    dono_pub, nome_pub = dono_e_nome(args.vitrine)
    privado, publico = f"{dono_priv}/{nome_priv}", f"{dono_pub}/{nome_pub}"
    sha = git("rev-parse", "--short", "HEAD")

    destino = Path(tempfile.mkdtemp(prefix="vitrine-")) / nome_pub
    subprocess.run(["git", "clone", "-q", args.vitrine, str(destino)], check=True)
    montar(destino, privado, publico)
    conferir(destino, privado)

    git("add", "-A", cwd=destino)
    if not git("status", "--porcelain", cwd=destino):
        print("A vitrine já está igual ao último commit. Nada a publicar.")
        return 0
    primeiro = subprocess.run(["git", "rev-parse", "HEAD"], cwd=destino, capture_output=True).returncode != 0
    titulo = "Agente de conferência de ponto" if primeiro else f"Sincroniza com a produção ({sha})"
    autor = git("config", "user.name") or dono_pub
    git("-c", f"user.name={autor}", "-c", f"user.email={email_noreply(dono_pub)}",
        "commit", "-q", "-m", titulo, "-m", "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>",
        cwd=destino)
    print(git("show", "--stat", "--format=%h %an <%ae>%n%s", "HEAD", cwd=destino))

    if args.publicar:
        git("push", "-q", "origin", "HEAD:main", cwd=destino)
        print(f"\nPublicado em https://github.com/{publico}")
    else:
        print(f"\nMontado em {destino} (sem push). Rode de novo com --publicar.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
