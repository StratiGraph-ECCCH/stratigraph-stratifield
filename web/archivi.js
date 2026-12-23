/* I DATABASE DI STRATIFIELD SUL DISPOSITIVO, col prefisso (23 dicembre 2026,
 * MICRO i residui della prova in Chrome, punto 5; il perché è in `memoria.js`).
 *
 * Fino a dev6 si chiamavano `sg-photos` e `sg-voce`; adesso `stratifield:photos`
 * e `stratifield:voce`. Dentro ci sono byte che non sono ancora al sicuro (una
 * foto non consegnata, l'audio del diario), quindi la migrazione COPIA prima di
 * cancellare: si apre il nuovo, si leggono tutti i record del vecchio, si
 * scrivono nel nuovo, e solo a scrittura finita il vecchio si cancella. Una
 * volta per pagina e per database (`aperti`).
 *
 * Un database vecchio che non c'è non si crea per guardarci dentro: si apre
 * solo se `indexedDB.databases()` lo elenca (Chrome 71, Safari 14, Firefox
 * 126), e se aprirlo chiedesse comunque di crearlo la richiesta si annulla. Un
 * browser che non sa elencare i database non migra: le foto restano nel
 * database vecchio, intatte, e non si perde niente. */

const aperti = new Map();

function req2p(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

/** Il database vecchio, se c'è; null se non c'è (e non lo si crea). */
function openOld(name) {
  return new Promise((resolve) => {
    let req;
    try { req = indexedDB.open(name); } catch { resolve(null); return; }
    req.onupgradeneeded = () => req.transaction.abort();
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => resolve(null);
    req.onblocked = () => resolve(null);
  });
}

/** Copia i record di `store` da `old` a `db`, poi cancella `old`. */
async function moveFrom(db, oldName, store) {
  if (typeof indexedDB.databases !== "function") return 0;
  const elencati = await indexedDB.databases();
  if (!elencati.some((d) => d && d.name === oldName)) return 0;
  const old = await openOld(oldName);
  if (!old) return 0;
  let records = [];
  try {
    if (old.objectStoreNames.contains(store)) {
      records = await req2p(old.transaction(store).objectStore(store).getAll());
    }
  } finally { old.close(); }
  if (records.length) {
    await new Promise((resolve, reject) => {
      const tx = db.transaction(store, "readwrite");
      const s = tx.objectStore(store);
      for (const r of records) s.put(r);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  }
  // SOLO ADESSO: i record sono nel nuovo
  await new Promise((resolve) => {
    const del = indexedDB.deleteDatabase(oldName);
    del.onsuccess = del.onerror = del.onblocked = () => resolve();
  });
  return records.length;
}

/** Apre `name` (versione `version`, uno store con `keyPath`), portandoci
 *  dentro una volta i record di `old`. */
export function openDb({ name, old, version = 1, store, keyPath = "id" }) {
  if (aperti.has(name)) return aperti.get(name);
  const p = (async () => {
    const req = indexedDB.open(name, version);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(store)) {
        req.result.createObjectStore(store, { keyPath });
      }
    };
    const db = await req2p(req);
    if (old) {
      try { await moveFrom(db, old, store); }
      catch { /* il vecchio resta dov'è, e si riprova alla prossima pagina */ }
    }
    return db;
  })();
  aperti.set(name, p);
  p.catch(() => aperti.delete(name));
  return p;
}
