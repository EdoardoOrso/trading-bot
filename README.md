# trading-bot: dual momentum su ETF UCITS, misurato onestamente

Bot di trading in Python per una strategia *dual momentum* mensile su ETF quotati su Borsa
Italiana, con esecuzione su Interactive Brokers. Lo scopo non era "fare soldi", ma rispondere
con dati onesti a una domanda: **con 1000 €, questa strategia batte un ETF comprato e tenuto,
al netto dei costi reali?**

**Risposta: no.** Nel test out-of-sample (walk-forward 2016–2023) la strategia ha reso
l'1,9% annuo contro il 10,8% del buy & hold su SWDA, con uno Sharpe tre volte peggiore.
Il bot non è mai stato usato con soldi veri, e questo README spiega perché.

![Equity out-of-sample: strategia contro buy & hold](docs/equity.png)

## Risultati

Walk-forward 2016-06 → 2023-12, 1000 € iniziali, al netto di commissioni e slippage:

| | Strategia (walk-forward) | Buy & hold SWDA |
|---|---:|---:|
| Capitale finale | 1153 € | 2155 € |
| CAGR | 1,91% | 10,75% |
| Volatilità annua | 11,77% | 15,27% |
| Sharpe | 0,22 | 0,74 |
| Max drawdown | -22,6% | -33,0% |
| Calmar | 0,08 | 0,33 |
| Commissioni pagate | 304 € | ~4 € |

Anche con i parametri fissi, che sono ottimistici per costruzione perché scelti guardando
i dati, la strategia perde: 4,2% contro 11,7% annuo (2011–2023, 77 operazioni, 308 € di commissioni).

### Scenario ipotetico: 100.000 €

Stesso test con 100.000 € e costi reali con SmartRouting (0,05%, minimo 3 €), dove il minimo per
ordine diventa irrilevante. Previsione scritta prima di lanciarlo: "non passa lo stesso".

| Walk-forward 2016–2023 | Strategia | Buy & hold SWDA |
|---|---:|---:|
| CAGR | 6,40% | 11,02% |
| Sharpe | 0,57 | 0,74 |
| Max drawdown | -19,4% | -33,6% |
| Commissioni | 2.867 € (~0,3% l'anno) | |

Con 1000 € i costi si mangiano circa 4,5 punti l'anno (1,9% contro 6,4%), ma anche quasi senza
costi restano 4,6 punti di distacco: il problema è la strategia in questo periodo, non solo le
commissioni. Il drawdown è molto più basso, ma con uno Sharpe inferiore un mix di SWDA e
liquidità con la stessa volatilità avrebbe reso di più.

**Criterio di successo, fissato prima di vedere i risultati:** CAGR walk-forward ≥ buy & hold,
oppure al massimo 1 punto sotto con un max drawdown migliore di almeno 10 punti.
Risultato: 8,8 punti sotto. **Non superato.**

### Perché non funziona (lettura dei numeri)

- **Non è "meno rendimento per meno rischio".** Il drawdown è più basso, ma Sharpe e Calmar
  sono 3–4 volte peggiori: la strategia perde anche corretta per il rischio.
- **I costi pesano, ma non spiegano tutto.** Con 1000 € il minimo di 4 € per ordine vale circa
  il 3–4% annuo. Anche togliendolo del tutto, la strategia resterebbe diversi punti sotto.
- **Nessun segnale stabile.** Il walk-forward sceglie quasi ogni anno parametri diversi
  (lookback 12, 9, 3 mesi...): l'ottimizzazione insegue il rumore.
- **Contesto:** 2016–2023 è stato in gran parte un mercato rialzista con crolli brevi e
  rimbalzi a V (2020), lo scenario peggiore per il momentum. È un limite del test, non un
  motivo per cercare la variante che "funziona" sugli stessi dati.

## Metodo

- **Strategia** (`bot/strategy.py`): ogni fine mese ordina gli ETF rischiosi per rendimento
  sugli ultimi N mesi, prende i migliori `top_n` e li compra solo se battono la liquidità;
  altrimenti va sull'obbligazionario (se batte la liquidità) o sul monetario.
- **Niente lookahead** (`bot/backtest.py`): il segnale usa solo i prezzi fino alla chiusura
  dell'ultimo giorno del mese, e gli ordini si eseguono all'apertura del giorno successivo.
  Un test verifica che cambiare i prezzi futuri non cambi le decisioni passate.
- **Costi realistici:** quote intere, commissione con minimo per ordine
  (0,10%, minimo 4 €: piano IBKR Fixed con ordine diretto su BVME, ipotesi prudente),
  slippage di 10 bp per lato, nessun ordine sotto 50 €.
- **Walk-forward** (`bot/walkforward.py`): parametri ottimizzati (Sharpe) su 5 anni,
  applicati all'anno successivo mai visto; si concatenano solo i risultati out-of-sample.
  Griglia: lookback 3/6/9/12 mesi × top_n 1/2.
- **Holdout:** i dati dal 2024 sono tenuti da parte e **non sono mai stati usati**.
  Usarli per "salvare" una strategia bocciata non avrebbe senso.
- **Universo** scelto solo in base alla disponibilità di storico, prima di qualsiasi risultato
  (la prima scelta, con AGGH/EIMI/SGLD, non lasciava nemmeno un anno di walk-forward):

| Ruolo | Ticker Yahoo | ETF | ISIN |
|---|---|---|---|
| rischioso | SWDA.MI | iShares Core MSCI World | IE00B4L5Y983 |
| rischioso | CSSPX.MI | iShares Core S&P 500 | IE00B5BMR087 |
| rischioso | XMEM.MI | Xtrackers MSCI Emerging Markets 1C | LU0292107645 |
| rischioso | PHAU.MI | WisdomTree Physical Gold (ETC) | JE00B1VS3770 |
| difensivo | IEAG.MI | iShares Core € Aggregate Bond | IE00B3DKXQ41 |
| liquidità | XEON.MI | Xtrackers EUR Overnight Rate Swap | LU0290358497 |
| benchmark | SWDA.MI | buy & hold | |

## Limiti noti

- Prezzi da Yahoo Finance: nei primi anni alcuni ETF hanno giorni senza scambi (prezzi fermi,
  per esempio SWDA nell'agosto 2011), e il backtest assume esecuzioni che allora non sarebbero
  state realistiche.
- Un solo periodo storico, una sola valuta, nessuna tassazione modellata.
- Il backtest usa commissioni da ordine diretto (minimo 4 €), mentre `bot/live.py` ora
  invia ordini con SmartRouting (minimo 3 € con il piano Fixed): i costi simulati sono
  leggermente pessimisti. Con circa 1 € in meno a ordine il verdetto non cambia.
- La corrispondenza ticker → ISIN su IBKR va verificata con `tools/check_ibkr.py` prima di
  qualsiasi uso, anche paper.

## Riprodurre i risultati

```bash
git clone <questo repository> && cd trading-bot
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q                         # 62 test
python run_backtest.py            # tabelle a terminale + report/ + dashboard.html
xdg-open dashboard.html           # dashboard a schede (file HTML unico, funziona offline)
```

I dati vengono scaricati da Yahoo al primo avvio e salvati in `data/`. Yahoo può correggere
i prezzi storici, quindi numeri leggermente diversi da quelli sopra sono normali.

Ogni esecuzione registra la propria impronta (`bot/provenance.py`): sha256 dei prezzi usati,
sha256 del config, commit git e se c'erano modifiche locali, versioni di Python e pandas.
Il backtest la scrive in `report*/meta.json` e in fondo a `report.md`, il paper simulato
aggiunge una riga a `paper/runs.jsonl`. Se due run danno numeri diversi, gli hash dicono
subito se sono cambiati i dati o il codice.

## Paper trading simulato (senza broker)

`run_paper.py` simula un conto in locale, in avanti nel tempo, dal giorno dopo il primo avvio:
stesse regole e stessi costi del backtest (un test verifica che le due cose coincidano),
più un conto buy & hold di confronto con lo stesso capitale. Si lancia quando si vuole e
recupera da solo i giorni mancanti e aggiorna la scheda "Paper simulato" della dashboard.
Non può partire nel passato, quindi l'holdout resta intatto.

```bash
python run_paper.py --config config_100k.yaml    # scenario ipotetico da 100.000 €
```

Con un ribilanciamento al mese servono anni di simulazione prima che il confronto significhi qualcosa.

Prima di modificare lo stato, ogni esecuzione archivia `paper/` in `backups/` (ultimi 30,
cambiabili con `--keep` e `--backup-dir`), anche prima di un `--reset`; `state.json` viene
scritto in modo atomico. Ripristino: `tar -xzf backups/paper-<data>.tar.gz`.

## Esecuzione su IBKR (presente ma non usata)

Il codice di esecuzione esiste ed è pensato per essere sicuro per default: DRY-RUN se non
si passa `--execute`, rifiuto delle porte live finché `allow_live: false`, kill-switch su
drawdown del 20% o equity sotto 700 € (crea il file `KILL`), al massimo un ribilanciamento al
mese e 6 ordini per esecuzione, solo ordini limit con SmartRouting, log in `logs/`. Il bot si collega a TWS o
IB Gateway dove l'utente fa login: nel codice non ci sono credenziali.

Gestione degli ordini: se sul conto ci sono ordini ancora aperti (run precedente, `--force`,
ordini manuali) il bot non pianifica nulla, per non duplicarli. Dopo ogni ordine aspetta lo
stato finale fino a `order_timeout_s` secondi (60); se l'ordine non è eseguito per intero lo
cancella e si ferma, così un acquisto non parte mai se la vendita prima non è andata a buon
fine. Il mese viene segnato come ribilanciato solo se tutti gli ordini sono eseguiti; altrimenti
il run successivo ripianifica dalle posizioni reali. Va quindi lanciato a borsa aperta (BVME
9:00–17:30): fuori orario gli ordini restano in attesa e vengono cancellati allo scadere.

Avvisi (`bot/notify.py`): se scatta il kill-switch, se il piano supera il limite di ordini, se
ci sono ordini aperti o se un ordine non viene eseguito per intero o va in errore, il bot manda
un messaggio su Telegram e/o via email. Le credenziali si leggono solo da variabili d'ambiente
(`TRADINGBOT_TELEGRAM_*`, `TRADINGBOT_SMTP_*`, `TRADINGBOT_MAIL_TO`); `python -m bot.notify`
invia un messaggio di prova. Un avviso che fallisce viene scritto nel log e non cambia mai
cosa fa il bot. Le sicurezze sono coperte da test con un finto `ib_async` (`tests/test_live_safety.py`).

## App desktop (facoltativa)

`run_gui.py` apre una finestra Qt (PySide6), con tema scuro o chiaro, divisa in pagine:
panoramica (stato con porta paper/reale e KILL, numeri chiave, azioni), paper simulato, conto
IBKR, backtest, log e attività. I grafici, con i valori al passaggio del mouse, mostrano equity e
drawdown del paper simulato contro il buy & hold, il walk-forward di ogni report e l'equity del
conto IBKR letta da `logs/bot.log` a ogni esecuzione. Si aggiorna ogni 30 secondi.

I pulsanti lanciano gli script esistenti come processi separati, uno alla volta, con l'output
nella pagina "Attività": aggiorna paper, backtest (mai `--holdout`), dry-run IBKR, attiva KILL.
"Esegui ordini (paper)" lancia `run_live.py --execute` solo dopo un dry-run riuscito con lo
stesso config, mostra il piano e chiede conferma, ed è disattivato se la porta non è paper,
anche con `allow_live: true`. L'app non parla con IBKR e non tocca le sicurezze di
`bot/live.py`; non cancella KILL e non cambia porta o `allow_live`. Le posizioni reali su IBKR
non sono salvate su file: le mostra l'output del dry-run.

```bash
pip install -r requirements-gui.txt
python run_gui.py
sh tools/install_desktop.sh       # voce "trading-bot" nel menu delle applicazioni
```

Dopo `install_desktop.sh` l'app si apre dal menu, con la sua icona, senza terminale. Aperta dal
menu non vede le variabili definite in `~/.zshrc`: se lì ci sono quelle degli avvisi
(`TRADINGBOT_*`), gli script lanciati dall'app non mandano avvisi. Per averle anche lì vanno in
`~/.config/environment.d/trading-bot.conf` (righe `NOME=valore`, poi rifare il login).

## Struttura

```
bot/data.py          download e cache dei prezzi (Yahoo)
bot/strategy.py      dual momentum e buy & hold
bot/backtest.py      quote intere, commissioni minime, slippage, esecuzione all'open del giorno dopo
bot/walkforward.py   ottimizzazione su finestre passate, test su quelle future
bot/metrics.py       CAGR, volatilità, Sharpe, max drawdown, Calmar
bot/dashboard.py     dashboard HTML a schede: backtest per scenario e paper simulato
bot/paper.py         paper trading simulato in locale
bot/live.py          esecuzione IBKR con kill-switch (non usata)
bot/notify.py        avvisi Telegram / email (credenziali solo da variabili d'ambiente)
bot/provenance.py    hash dei dati, del config e commit di ogni esecuzione
bot/storage.py       scrittura atomica e backup a rotazione di paper/
bot/status.py        stato del bot letto dai file, senza scrivere niente (per l'app)
bot/actions.py       azioni permesse all'app: quali script lancia e con quali controlli
bot/gui.py           app desktop PySide6 (run_gui.py, dipendenza opzionale)
bot/charts.py        grafico a linee per l'app, disegnato con QPainter
bot/theme.py         temi scuro e chiaro dell'app
tools/               controllo dei ticker su Yahoo e degli ISIN su IBKR, launcher del menu
tests/               niente lookahead, costi, liquidità mai negativa, criterio, dashboard, SmartRouting, paper,
                     sicurezze live (dry-run, porta, kill-switch, limite ordini, ordini aperti e non eseguiti), avvisi, backup, hash,
                     lettura dello stato, azioni e temi dell'app
```

## Cosa ho imparato

1. Decidere il criterio di successo **prima** di guardare i risultati è la parte più importante.
2. Con poco capitale le commissioni minime cambiano completamente il conto.
3. Un backtest a parametri fissi è quasi sempre ottimista: conta il walk-forward.
4. "Non usare il bot" è un risultato valido.

*Progetto didattico. Non è una consulenza finanziaria.*
