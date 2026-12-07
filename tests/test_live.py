from bot.live import _contract

BROKER = {"exchange": "BVME", "currency": "EUR"}


def test_contratto_usa_smartrouting():
    """Gli ordini devono passare da SmartRouting: un ordine diretto su BVME
    con il piano Fixed costa 4 EUR di minimo invece di 3."""
    c = _contract("SWDA", BROKER)
    assert c.exchange == "SMART"
    assert c.primaryExchange == "BVME"
    assert c.currency == "EUR"
    assert c.symbol == "SWDA"
    assert c.secType == "STK"
