# Pre-v1 compatibility fixture

`receptor-ligand.mol` and the unedited `report.json` come from an isolated export of [b66c5ba2fbf766016d08675022feb7561c4ca6af](https://github.com/Waylon524/Molish/commit/b66c5ba2fbf766016d08675022feb7561c4ca6af). The report includes the exact model, query and result bytes for six questions. Generate it with the old checkout:

```sh
python3 engine/molish.py check examples/author/receptor-ligand.mol -o report.json
```

In v1.0 the offline compatibility check reads the frozen JSON and separately verifies the old witness, closure and missing-writer certificates. The check also rejects a certificate paired with another query. Keep these files fixed when adding fixtures from later releases.
