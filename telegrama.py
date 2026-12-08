"""Envio de mensagens pelo bot do Telegram."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


def enviar_telegram(texto: str) -> None:
    # strip(): secret colado com Enter no fim chega com "\n" e quebra a URL
    token = os.environ["TELEGRAM_TOKEN"].strip()
    chat_id = os.environ["TELEGRAM_CHAT_ID"].strip()
    corpo = json.dumps({"chat_id": chat_id, "text": texto, "parse_mode": "HTML"}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=corpo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            json.load(r)
    except urllib.error.HTTPError as e:
        detalhe = json.loads(e.read() or b"{}").get("description", "")
        raise RuntimeError(f"Telegram recusou ({e.code}): {detalhe}") from None
