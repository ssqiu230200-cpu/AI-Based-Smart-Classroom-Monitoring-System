# translations/ - English, Kurdish (Sorani) and Malay

| File | What it is |
|---|---|
| `en.json`, `ckb.json`, `ms.json` | The texts the dashboard shows (made by `tools/translations/build_translations.py`) |
| `dashboard_translations.json`, `extra_translations.json` | The sources: one row per text with en / ckb / ms |

Used by `web/i18n.py` (`t()` in the pages, `T()` in the JavaScript; messages of the Python code are translated just
before they are shown). New texts: `tools/translations/add_*_texts.py`, then `build_translations.py`.
The newest Kurdish and Malay texts are drafts to be checked by a native speaker.
