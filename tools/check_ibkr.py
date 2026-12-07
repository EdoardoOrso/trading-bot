import yaml
from ib_async import IB, Stock
cfg = yaml.safe_load(open("config.yaml"))
u, b = cfg["universe"], cfg["broker"]
tickers = list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"], u["benchmark"]]))
ib = IB()
ib.connect(b["host"], b["port"], clientId=99, readonly=True)
try:
    for t in tickers:
        sym = t.split(".")[0]          # stessa regola di bot/live.py::_symbol
        det = ib.reqContractDetails(Stock(sym, b["exchange"], b["currency"]))
        if not det:
            print(f"{sym:6} NON TROVATO su {b['exchange']}/{b['currency']}"); continue
        for d in det:
            k = d.contract
            isin = next((x.value for x in (d.secIdList or []) if x.tag == "ISIN"), "?")
            print(f"{sym:6} conId={k.conId} {k.primaryExchange} {k.currency} ISIN={isin} {d.longName}")
finally:
    ib.disconnect()
