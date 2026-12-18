"""Avvisi via Telegram e/o email per gli eventi che richiedono attenzione.

Le credenziali NON stanno nel codice né in config.yaml (che è su GitHub): si leggono
solo da variabili d'ambiente. Un canale è attivo se tutte le sue variabili sono impostate;
se nessun canale è configurato, notify() non fa nulla e ritorna {}.

  Telegram: TRADINGBOT_TELEGRAM_TOKEN, TRADINGBOT_TELEGRAM_CHAT_ID
  Email:    TRADINGBOT_SMTP_HOST, TRADINGBOT_SMTP_USER, TRADINGBOT_SMTP_PASSWORD,
            TRADINGBOT_MAIL_TO   (facoltative: TRADINGBOT_SMTP_PORT=587, TRADINGBOT_MAIL_FROM)

notify() non solleva mai eccezioni: un avviso che fallisce viene riportato nel risultato,
ma non deve mai cambiare cosa fa il bot (le sicurezze funzionano anche senza rete).

  python -m bot.notify      # invia un messaggio di prova sui canali configurati
"""
from __future__ import annotations

import os
import smtplib
import socket
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Callable, Mapping

TIMEOUT = 10
PREFIX = "[trading-bot]"

TELEGRAM_VARS = ("TRADINGBOT_TELEGRAM_TOKEN", "TRADINGBOT_TELEGRAM_CHAT_ID")
EMAIL_VARS = ("TRADINGBOT_SMTP_HOST", "TRADINGBOT_SMTP_USER", "TRADINGBOT_SMTP_PASSWORD",
              "TRADINGBOT_MAIL_TO")


def _telegram(env: Mapping[str, str], subject: str, body: str) -> None:
    url = f"https://api.telegram.org/bot{env['TRADINGBOT_TELEGRAM_TOKEN']}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": env["TRADINGBOT_TELEGRAM_CHAT_ID"],
                                   "text": f"{PREFIX} {subject}\n\n{body}"[:4000]}).encode()
    with urllib.request.urlopen(url, data=data, timeout=TIMEOUT) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")


def _email(env: Mapping[str, str], subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"{PREFIX} {subject}"
    msg["From"] = env.get("TRADINGBOT_MAIL_FROM") or env["TRADINGBOT_SMTP_USER"]
    msg["To"] = env["TRADINGBOT_MAIL_TO"]
    msg.set_content(body)
    port = int(env.get("TRADINGBOT_SMTP_PORT") or 587)
    with smtplib.SMTP(env["TRADINGBOT_SMTP_HOST"], port, timeout=TIMEOUT) as s:
        s.starttls()
        s.login(env["TRADINGBOT_SMTP_USER"], env["TRADINGBOT_SMTP_PASSWORD"])
        s.send_message(msg)


def channels(env: Mapping[str, str] | None = None) -> dict[str, Callable[[Mapping[str, str], str, str], None]]:
    env = os.environ if env is None else env
    out = {}
    if all(env.get(v) for v in TELEGRAM_VARS):
        out["telegram"] = _telegram
    if all(env.get(v) for v in EMAIL_VARS):
        out["email"] = _email
    return out


def notify(subject: str, body: str = "", env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Invia su tutti i canali configurati. Ritorna {canale: "ok" | "errore: ..."}."""
    env = os.environ if env is None else env
    body = f"{body}\n\nhost: {socket.gethostname()}".strip()
    res = {}
    for name, send in channels(env).items():
        try:
            send(env, subject, body)
            res[name] = "ok"
        except Exception as e:  # noqa: BLE001 - un avviso non deve mai fermare il bot
            res[name] = f"errore: {type(e).__name__}: {e}"
    return res


if __name__ == "__main__":
    r = notify("messaggio di prova", "Se lo leggi, gli avvisi funzionano.")
    print(r or "Nessun canale configurato: imposta le variabili TRADINGBOT_* (vedi bot/notify.py).")
