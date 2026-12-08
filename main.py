"""Teste local com um PDF salvo no computador.

    python main.py exemplos\\EspelhoDePontos_2026-10-21.pdf            # só mostra
    python main.py exemplos\\EspelhoDePontos_2026-10-21.pdf --enviar   # manda no Telegram

Para enviar, defina TELEGRAM_TOKEN e TELEGRAM_CHAT_ID no ambiente.
O agente diário é o agente.py.
"""
from __future__ import annotations

import argparse
import sys

from espelho import ler_espelho
from relatorio import montar_mensagens
from telegrama import enviar_telegram


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--enviar", action="store_true", help="manda no Telegram")
    args = ap.parse_args()

    mensagens = montar_mensagens(ler_espelho(args.pdf))
    for m in mensagens:
        if args.enviar:
            enviar_telegram(m)
        else:
            print(m, "\n" + "-" * 40)
    if args.enviar:
        print(f"{len(mensagens)} mensagem(ns) enviada(s).")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
