"""Verifica che ogni ticker di config.yaml corrisponda su IBKR allo strumento giusto.

Usa lo stesso contratto di bot/live.py (SmartRouting, borsa primaria BVME), si collega in
sola lettura (readonly=True, clientId 99) e confronta l'ISIN con quello atteso.

  python tools/check_ibkr.py      # con TWS o IB Gateway PAPER aperto e API abilitate
"""
import sys
from pathlib import Path

import yaml
from ib_async import IB

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bot.live import _contract, _symbol  # noqa: E402

ISIN_ATTESI = {
    "SWDA": "IE00B4L5Y983", "CSSPX": "IE00B5BMR087", "XMEM": "LU0292107645",
    "PHAU": "JE00B1VS3770", "IEAG": "IE00B3DKXQ41", "XEON": "LU0290358497",
}

cfg = yaml.safe_load(open("config.yaml"))
u, b = cfg["universe"], cfg["broker"]
tickers = list(dict.fromkeys(u["risky"] + [u["defensive"], u["cash"], u["benchmark"]]))
ib = IB()
ib.connect(b["host"], b["port"], clientId=99, readonly=True)
errori = 0
try:
    for t in tickers:
        sym = _symbol(t)
        det = ib.reqContractDetails(_contract(sym, b))
        if len(det) != 1:
            print(f"{sym:6} ERRORE: {len(det)} contratti trovati (serve esattamente 1)")
            errori += 1
            continue
        d = det[0]
        k = d.contract
        isin = next((x.value for x in (d.secIdList or []) if x.tag == "ISIN"), "?")
        atteso = ISIN_ATTESI.get(sym, "?")
        ok = isin == atteso
        errori += not ok
        print(f"{sym:6} {'OK    ' if ok else 'DIVERSO'} ISIN={isin} atteso={atteso} "
              f"conId={k.conId} {k.primaryExchange} {k.currency} {d.longName}")
finally:
    ib.disconnect()
print("\nTutto corrisponde." if not errori else f"\n{errori} problemi: NON usare il bot finché non sono risolti.")
sys.exit(1 if errori else 0)
