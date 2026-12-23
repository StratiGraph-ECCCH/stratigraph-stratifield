# `<model-viewer>`, vendorizzato

Il visore glTF della sezione «Modelli 3D» (MICRO la serie vista dall'iPad,
23 dicembre 2026). È nel repo, e non preso da un CDN, perché il nodo da campo
lavora senza internet: lo serve il nodo stesso, e il service worker lo mette
nella conchiglia come ogni altro file di `web/` (`app/main.py::_shell_files`).
La pagina lo carica solo quando c'è un modello da mostrare (`web/modelli.js`).

| | |
|---|---|
| Pacchetto | `@google/model-viewer` 4.4.0 (npm) |
| File | `dist/model-viewer.min.js`, copiato senza modifiche |
| SHA-256 | `18b2e711035aa4705ee281530a55dc2338ff05eed3d70ae16d54105282a75ed5` |
| Licenza | Apache-2.0 — `LICENSE` (Copyright Google LLC) |
| Sorgente | <https://github.com/google/model-viewer> |

## Ciò che il file porta dentro

Il bundle `model-viewer.min.js` contiene già le sue dipendenze, ciascuna con la
sua licenza, i cui testi stanno accanto:

| Dipendenza | Licenza | Testo |
|---|---|---|
| three.js r183 (`three` 0.183.0) | MIT | `LICENSE.three` |
| lit 3.x (Google LLC) | BSD-3-Clause | `LICENSE.lit` |
| `@monogrid/gainmap-js` 3.x | MIT | `LICENSE.gainmap-js` |

## Che cosa chiederebbe a internet

Niente, per un glb semplice come quelli che il server scrive dalla
ricostruzione. Solo un glb **compresso** con Draco, KTX2 o meshopt farebbe
chiedere al visore i decodificatori a `www.gstatic.com`; sul nodo da campo,
senza rete, quel modello non si vedrebbe. Se servirà, i decodificatori si
vendorizzano accanto a questo file e si indicano con
`ModelViewerElement.dracoDecoderLocation` / `ktx2TranscoderLocation`.

## Aggiornarlo

```sh
npm pack @google/model-viewer@<versione>
tar -xzf google-model-viewer-<versione>.tgz
cp package/dist/model-viewer.min.js package/LICENSE web/vendor/model-viewer/
shasum -a 256 web/vendor/model-viewer/model-viewer.min.js   # e qui sopra
```
