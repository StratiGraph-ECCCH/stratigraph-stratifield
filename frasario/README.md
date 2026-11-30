# Frasario — il repertorio delle intenzioni del nodo da campo

Stato: **bozza di design, 30 novembre 2026**. Questi file non sono ancora letti dal codice:
oggi le frasi vivono in `app/tools.py` (`descriptor.intents`) e la lingua dei comandi è
`intent.COMMAND_LANGUAGE = "it"`. La forma e le ragioni stanno nella nota di design del brain
`progetti/stratigraph/design/em-design-repertorio-intenzioni-nodo-da-campo.md`
(e prima in `em-design-frasario-comandi.md`).

- `intenzioni.csv` — una riga per intenzione: definizione, operazione che la realizza
  (tool di StratiField o rotta di stratigraph-server, verificati nel codice), stato
  (`esiste` · `parziale` · `lacuna`), slot (`nome:tipo:obbligatorio:vocabolario`), che cosa
  chiede il nodo se manca uno slot, regole EM da rispettare.

- `frasi-t73.csv` — la nuvola di frasi di WP7/T7.3 (kit di 6 frasi in 7 lingue, kit di 60 frasi
  in inglese e italiano, scheda A5, documento di consultazione, Content Collector, nota di design),
  **copiate dai file dei partner e mai scritte qui**, ciascuna con la sua fonte, le intenzioni che
  esprime e che cosa fa OGGI il nodo con quella frase (`intent.rules_parse`, senza modello).
  Senza nomi di persona e senza audio (regola di E.D., 30 nov 2026): le fonti dicono il caso di
  studio e il documento, non chi ha parlato.

  Le colonne `oggi_*` le scrive `scripts/misura_frasario.py` (rilanciabile), contro gli esiti
  attesi di `tests/dati/frasi_t73_attese.csv`: `giusta` (scrive subito, strumento e slot attesi),
  `proposta` (dettatura spezzata per campo, chiede conferma), `fermata` (cancellazione o
  negazione, niente scritto), `non capita`, `sbagliata`.

Regola: un frasario in una lingua si scrive con chi parla quella lingua e scava in quel cantiere.
Una cella vuota vuol dire che il nodo non capisce quel comando in quella lingua.
