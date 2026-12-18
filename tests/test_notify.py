import bot.notify as nt

TG = {"TRADINGBOT_TELEGRAM_TOKEN": "123:abc", "TRADINGBOT_TELEGRAM_CHAT_ID": "42"}
MAIL = {"TRADINGBOT_SMTP_HOST": "smtp.example.org", "TRADINGBOT_SMTP_USER": "u@example.org",
        "TRADINGBOT_SMTP_PASSWORD": "pw", "TRADINGBOT_MAIL_TO": "me@example.org"}


def test_nessun_canale_non_fa_nulla():
    assert nt.channels({}) == {}
    assert nt.notify("x", env={}) == {}
    assert nt.channels({"TRADINGBOT_TELEGRAM_TOKEN": "t"}) == {}   # configurazione incompleta


def test_telegram(monkeypatch):
    sent = {}

    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(url, data, timeout):
        sent.update(url=url, data=data.decode(), timeout=timeout)
        return Resp()

    monkeypatch.setattr(nt.urllib.request, "urlopen", fake_urlopen)
    assert nt.notify("KILL-SWITCH attivato", "dd 25%", env=TG) == {"telegram": "ok"}
    assert sent["url"].endswith("/bot123:abc/sendMessage")
    assert "chat_id=42" in sent["data"] and "KILL-SWITCH" in sent["data"]
    assert sent["timeout"] == nt.TIMEOUT


def test_email(monkeypatch):
    log = []

    class FakeSMTP:
        def __init__(self, host, port, timeout): log.append(("conn", host, port))
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): log.append(("tls",))
        def login(self, u, p): log.append(("login", u))
        def send_message(self, m): log.append(("send", m["Subject"], m["To"]))

    monkeypatch.setattr(nt.smtplib, "SMTP", FakeSMTP)
    assert nt.notify("ordine fallito", "SWDA", env=MAIL) == {"email": "ok"}
    assert log[0] == ("conn", "smtp.example.org", 587)
    assert ("tls",) in log and log[-1] == ("send", "[trading-bot] ordine fallito", "me@example.org")


def test_errore_di_rete_non_solleva(monkeypatch):
    def boom(*a, **k):
        raise OSError("rete giù")

    monkeypatch.setattr(nt.urllib.request, "urlopen", boom)
    monkeypatch.setattr(nt.smtplib, "SMTP", boom)
    r = nt.notify("x", env={**TG, **MAIL})
    assert r["telegram"].startswith("errore") and r["email"].startswith("errore")
