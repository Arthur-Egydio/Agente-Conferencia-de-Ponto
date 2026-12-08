"""Agente diário: baixa o espelho de ponto no EzPoint Web e manda o relatório no Telegram.

Roda algumas vezes pela manhã (ver .github/workflows/ponto.yml), no PC do
escritório: o EzPoint barra os servidores de nuvem, inclusive os do GitHub.

Cada rodada manda os dias pendentes, do mais antigo para o mais novo: normalmente
só ontem, mas depois de um fim de semana com o PC desligado, também sexta e
sábado. Os dias enviados ficam anotados no próprio PC (PONTO_ESTADO), então
rodar de novo não repete nada. Nas rodadas comuns uma falha fica só no log e a
próxima tenta de novo; na última tentativa (--ultima-tentativa, ou qualquer
rodada depois das 10:30) a falha vira aviso no Telegram.

Variáveis de ambiente:
    EZPOINT_EMPRESA, EZPOINT_USUARIO, EZPOINT_SENHA   login do EzPoint Web
    EZPOINT_IGNORAR     opcional: ids do EzPoint fora do relatório (ex.: demitidos), "1,14"
    TELEGRAM_TOKEN, TELEGRAM_CHAT_ID
    PONTO_ESTADO        opcional: arquivo dos dias enviados
                        (padrão: %LOCALAPPDATA%\\agente-ponto\\enviados.json)
    CRON_TOKEN_VENCE    opcional: AAAA-MM-DD em que vence o token do cron-job.org;
                        a partir de 30 dias antes o relatório lembra de renovar

Teste no PC, sem mandar nada no Telegram:
    scripts\\testar_ezpoint.ps1   (pede o login sem mostrar a senha)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import date, datetime, time, timedelta
from html import escape
from pathlib import Path

from espelho import ler_espelho
from ezpoint_web import ErroEzPoint, EzPointWeb
from relatorio import montar_mensagens
from telegrama import enviar_telegram

ULTIMA_TENTATIVA_DEPOIS_DE = time(10, 30)
JANELA = 7          # no máximo uma semana de dias atrasados por rodada
AVISAR_TOKEN = 30   # dias de antecedência do lembrete de renovar o token do cron-job.org
GUARDAR = 60        # dias de histórico mantidos no arquivo de estado
LOGIN = ("EZPOINT_EMPRESA", "EZPOINT_USUARIO", "EZPOINT_SENHA")


# ------------------------------------------------------------------- estado
class Estado:
    """Dias já enviados, anotados no PC que executa as rodadas.

    Na primeira rodada só ontem fica pendente: instalar o agente não despeja
    uma semana de relatórios antigos no Telegram.
    """

    def __init__(self, caminho: Path, hoje: date):
        self.caminho = caminho
        if caminho.exists():
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            self.desde = date.fromisoformat(dados["desde"])
            self.enviados = {date.fromisoformat(d) for d in dados["enviados"]}
        else:
            self.desde, self.enviados = hoje - timedelta(days=1), set()

    @staticmethod
    def padrao() -> Path:
        if caminho := os.environ.get("PONTO_ESTADO"):
            return Path(caminho)
        base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
        return Path(base) / "agente-ponto" / "enviados.json"

    def pendentes(self, ontem: date) -> list[date]:
        inicio = max(self.desde, ontem - timedelta(days=JANELA - 1))
        dias = (inicio + timedelta(days=n) for n in range((ontem - inicio).days + 1))
        return [d for d in dias if d not in self.enviados]

    def marcar(self, dia: date) -> None:
        self.enviados.add(dia)
        corte = max(self.enviados) - timedelta(days=GUARDAR)
        self.enviados = {d for d in self.enviados if d > corte}
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        provisorio = self.caminho.with_suffix(".tmp")
        provisorio.write_text(json.dumps({
            "desde": self.desde.isoformat(),
            "enviados": sorted(d.isoformat() for d in self.enviados)}, indent=1), encoding="utf-8")
        provisorio.replace(self.caminho)   # troca atômica: queda no meio não corrompe


# ------------------------------------------------------------------ EzPoint
def conectar(diagnostico: str | None) -> EzPointWeb:
    # secret que não existe chega vazio; melhor dizer qual do que tentar o login
    if faltando := [n for n in LOGIN if not os.environ.get(n, "").strip()]:
        raise ErroEzPoint(f"Secret vazio ou inexistente no GitHub: {', '.join(faltando)} "
                          "(Settings → Secrets and variables → Actions)")
    ez = EzPointWeb(os.environ["EZPOINT_EMPRESA"].strip(),
                    os.environ["EZPOINT_USUARIO"].strip(),
                    os.environ["EZPOINT_SENHA"].strip("\r\n"),
                    diagnostico)
    ez.entrar()
    return ez


def _ignorados() -> frozenset[str]:
    return frozenset(i.strip() for i in os.environ.get("EZPOINT_IGNORAR", "").split(",") if i.strip())


def relatorio_do_dia(ez: EzPointWeb, dia: date, diagnostico: str | None) -> list[str]:
    ignorar = _ignorados()
    if diagnostico:   # só no teste local: nomes não vão para o log do GitHub
        for i, nome in ez.colaboradores():
            print(f"  {'ignorado ' if i in ignorar else 'incluído '} id {i:>4}  {nome}")
    pdf = ez.baixar_espelho(dia, ignorar=ignorar)
    with tempfile.TemporaryDirectory() as tmp:
        caminho = os.path.join(tmp, "espelho.pdf")
        with open(caminho, "wb") as f:
            f.write(pdf)
        if diagnostico:
            print(f"  PDF salvo também em {diagnostico}")
        mensagens = montar_mensagens(ler_espelho(caminho))
    return mensagens or [f"⚠️ <b>O espelho de ponto de {dia:%d/%m/%Y} veio sem nenhum dia</b>\n"
                         "Confira o espelho direto no EzPoint."]


def aviso_do_token(hoje: date) -> str | None:
    """Lembrete de renovar o token que o cron-job.org usa para disparar a rodada.

    Sem ele o despertador principal para em silêncio (sobra só o agendamento do
    GitHub, que atrasa horas), então o aviso começa um mês antes do vencimento.
    """
    texto = os.environ.get("CRON_TOKEN_VENCE", "").strip()
    if not texto:
        return None
    try:
        vence = date.fromisoformat(texto)
    except ValueError:
        print(f"CRON_TOKEN_VENCE inválido ({texto!r}); use AAAA-MM-DD")
        return None
    faltam = (vence - hoje).days
    if faltam > AVISAR_TOKEN:
        return None
    como = ("Gere outro token no GitHub, troque no cron-job.org e atualize a variável "
            "CRON_TOKEN_VENCE (passo a passo no README, \"Renovar o token\").")
    if faltam < 0:
        return (f"🔑 <b>O token do cron-job.org venceu em {vence:%d/%m/%Y}</b>\n"
                f"O despertador das 08:10 parou; só a reserva do GitHub está disparando. {como}")
    return f"🔑 <b>O token do cron-job.org vence em {vence:%d/%m/%Y}</b> (faltam {faltam} dias)\n{como}"


# --------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dia", type=date.fromisoformat,
                    help="AAAA-MM-DD; padrão: os dias pendentes (normalmente só ontem)")
    ap.add_argument("--reenviar", action="store_true", help="manda o --dia mesmo que já tenha ido")
    ap.add_argument("--ultima-tentativa", action="store_true")
    ap.add_argument("--mostrar", action="store_true", help="imprime em vez de mandar no Telegram")
    ap.add_argument("--diagnostico", help="pasta onde salvar cada resposta do EzPoint Web")
    args = ap.parse_args()

    agora = datetime.now()
    ontem = agora.date() - timedelta(days=1)
    ultima = args.ultima_tentativa or agora.time() >= ULTIMA_TENTATIVA_DEPOIS_DE
    estado = Estado(Estado.padrao(), agora.date())

    if args.mostrar:
        dias = [args.dia or ontem]
    elif args.dia:
        if args.dia in estado.enviados and not args.reenviar:
            print(f"O ponto de {args.dia:%d/%m/%Y} já foi enviado (use --reenviar para mandar de novo).")
            return 0
        dias = [args.dia]
    else:
        dias = estado.pendentes(ontem)
    if not dias:
        print("Nada pendente: os dias até ontem já foram enviados.")
        return 0
    print("Dias desta rodada: " + ", ".join(f"{d:%d/%m}" for d in dias))

    ez = None
    for n, dia in enumerate(dias):
        try:
            ez = ez or conectar(args.diagnostico)
            mensagens = relatorio_do_dia(ez, dia, args.diagnostico)
        except Exception as e:
            print(f"Falhou: {type(e).__name__}: {e}")
            if args.mostrar:
                raise
            if not ultima:
                print("A próxima rodada tenta de novo.")
                return 0
            resto = len(dias) - n - 1
            enviar_telegram(
                f"❌ <b>Não consegui buscar o ponto de {dia:%d/%m/%Y} no EzPoint Web</b>"
                + (f" (e de mais {resto} dia(s) depois dele)" if resto else "") + "\n"
                f"{escape(type(e).__name__)}: {escape(str(e))}\n\n"
                "Tentei a manhã toda. Confira direto no EzPoint e me avise.")
            return 1

        if args.mostrar:
            for m in mensagens:
                print(m, "\n" + "-" * 40)
            continue
        if dia < ontem:
            # o PC estava desligado ou o EzPoint não respondeu nas rodadas daquele dia
            mensagens[0] = "⏳ <i>Relatório atrasado</i>\n" + mensagens[0]
        for m in mensagens:
            enviar_telegram(m)
        estado.marcar(dia)
        print(f"Enviado: ponto de {dia:%d/%m/%Y} ({len(mensagens)} mensagem(ns))")

    if not args.mostrar and (aviso := aviso_do_token(agora.date())):
        enviar_telegram(aviso)    # junto com o relatório da manhã, uma vez por dia
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
