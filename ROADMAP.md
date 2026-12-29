---
repo: LightYagamiDeveloper/TgDesktop-multi-account
tags: [roadmap]
---
# Roadmap

## Obiettivo

Costruire una variante Linux di Telegram Desktop con più account simultanei, dal
sorgente upstream dentro un container Docker.

Stato al 2026-11-17. Le voci sotto riassumono i candidati di [SPEC.md](SPEC.md):
proposte senza date né impegni di consegna, da confermare prima di pianificarle.

## Fatto recente

- 2026-11-21: rianalisi senza soppressioni. `py -3 -m unittest -v
  test_telegram_maker.py` con 75 test superati e `py_compile` dei tre moduli con
  exit 0.
- Rimosso il commento di soppressione bandit dal test: l'eccezione finta ora usa
  il modulo `subprocess` già esportato dal codice di produzione.
- Script Python interattivo che compila Telegram Desktop in Docker con un numero
  massimo di account simultanei configurabile (`kMaxAccounts`).

## In corso

- Nessuna PR aperta.
- Allineamento all'ultima release upstream di Telegram Desktop.

## Prossimi passi

1. **Test di compatibilità con Python 3.14+**: mantenere il 100% dei test verdi
   in CI senza dipendenze terze.
2. **Quality Gate Codacy & SonarCloud Grade A**: zero vulnerabilità, zero code
   smell e CCN medio < 3.
3. **Automazione build binari**: generazione containerizzata deterministica di
   pacchetti aggiornati con l'ultima release upstream di Telegram Desktop.
4. **Isolamento delle sessioni**: hardening continuo dei percorsi dati e
   confinamento sicuro delle directory di log (`validation.py`).
5. Ampliare la copertura test per `source_patch.py` e `telegram_maker_multi.py`.
6. Aggiungere una soglia di copertura e l'analisi Sonar.
7. Tenere esplicito e rivisto il pin della versione upstream.
8. Valutare una modalità non interattiva, messaggi utente in inglese e il
   supporto a CentOS Stream 10.

## Problemi noti

- Conteggi dei test non allineati tra i documenti: la ROADMAP citava 103 test,
  la verifica del 21/11 ne ha eseguiti 75, il piano di manutenzione 106. Da
  riallineare.
- La build dipende dalla release upstream di Telegram Desktop.

## Blocchi

- Docker per la build.
- Disponibilità del sorgente upstream alla versione scelta.

## Fuori ambito

- Inclusione di dipendenze Python esterne a runtime (il nucleo resta pura
  libreria standard).

Le proposte non implicano implementazione o supporto oggi. Le alternative di
piattaforma macOS/Linux in `SPEC.md` restano domande di progetto finché la
specifica non dice altro.
