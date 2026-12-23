/* LA MEMORIA LOCALE DI STRATIFIELD HA UN PREFISSO SUO (MICRO i residui della
 * prova in Chrome, 23 dicembre 2026, punto 5).
 *
 * `em.localhost` è anche l'indirizzo di EMStudio nel browser, e la memoria di
 * un'origine è una sola: svuotando quella di StratiField per provare la firma
 * si sono svuotate anche le preferenze di EMStudio (finestre, workspace, file
 * recenti). Adesso ogni chiave di StratiField in `localStorage` e
 * `sessionStorage` comincia con `stratifield:`, e i suoi database IndexedDB
 * pure (`stratifield:photos`, `stratifield:voce`: la migrazione dei byte è in
 * `archivi.js`). Chi pulisce StratiField pulisce solo quello che comincia così
 * (`SGMemoria.clearOwn`), e una chiave di EMStudio (`emstudio.*`) non si tocca.
 *
 * Resta fuori, di proposito, `sg-skin`: la scrive `brand/skin.js`, vendorizzato
 * da stratigraph-brand, ed è LA STESSA chiave su ogni faccia dell'origine (il
 * browser delle stanze, le porte del server, la console del nodo, StratiField).
 *
 * LA MIGRAZIONE: uno script classico, prima di ogni altro che legge la memoria
 * (la pagina lo carica subito dopo `skin.js`). Le chiavi vecchie `sg.<nome>`
 * diventano `stratifield:<nome>`, una volta: spostate, non copiate. Se la nuova
 * c'è già vince la nuova, e la vecchia esce lo stesso. Le chiavi `sg.*` sono
 * tutte di StratiField: EMStudio scrive `emstudio.*` (misurato sul suo
 * sorgente il 23 dicembre).
 */
(function () {
  var PREFIX = "stratifield:";
  var OLD = "sg.";

  function keysOf(storage) {
    var out = [];
    for (var i = 0; i < storage.length; i++) {
      var k = storage.key(i);
      if (k !== null) out.push(k);
    }
    return out;
  }

  /** Sposta le chiavi `sg.*` sotto il prefisso. Torna quante ne ha spostate. */
  function migrate(storage) {
    var moved = 0;
    try {
      keysOf(storage).forEach(function (k) {
        if (k.indexOf(OLD) !== 0) return;
        var nuova = PREFIX + k.slice(OLD.length);
        if (storage.getItem(nuova) === null) storage.setItem(nuova, storage.getItem(k));
        storage.removeItem(k);
        moved++;
      });
    } catch (e) { /* memoria piena o negata: si legge quello che c'è */ }
    return moved;
  }

  /** Toglie solo le chiavi di StratiField. Torna quante ne ha tolte. */
  function clearOwn(storage) {
    var gone = 0;
    try {
      keysOf(storage).forEach(function (k) {
        if (k.indexOf(PREFIX) === 0) { storage.removeItem(k); gone++; }
      });
    } catch (e) { /* niente da togliere */ }
    return gone;
  }

  var stores = [];
  try { stores.push(window.localStorage); } catch (e) { /* negata */ }
  try { stores.push(window.sessionStorage); } catch (e) { /* negata */ }
  stores.forEach(migrate);

  window.SGMemoria = {
    PREFIX: PREFIX,
    key: function (name) { return PREFIX + name; },
    migrate: migrate,
    clearOwn: clearOwn,
    /** Pulisci StratiField su questo dispositivo: le sue chiavi, nelle due
     *  memorie, e i suoi database. Niente di EMStudio. */
    clearAll: function () {
      stores.forEach(clearOwn);
      try {
        ["stratifield:photos", "stratifield:voce"].forEach(function (db) {
          indexedDB.deleteDatabase(db);
        });
      } catch (e) { /* niente IndexedDB */ }
    }
  };
})();
