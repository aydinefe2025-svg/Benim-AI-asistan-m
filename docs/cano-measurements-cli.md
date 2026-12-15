# CANO measurements without a model or web server

Run from the repository root with Python 3. These commands read only the supplied local files and never call a provider or write a database. Standard output is a single JSON receipt; errors go to standard error. The same calculation functions are used by the owner panel.

```text
python -m scripts.cano_measurements summary measurements.csv
python -m scripts.cano_measurements compare reference.csv repeat.csv --tolerance 0.01
python -m scripts.cano_measurements verify reference.csv repeat.csv receipt.json --tolerance 0.01
```

The summary CSV header is `value,unit` (or `deger;birim`). For a pair, use `id,value,unit` (or `kimlik;deger;birim`), unique identifiers and the same unit in both files. A semicolon delimiter supports decimal commas. The tolerance is absolute and expressed in the same unit.

- **0:** summary computed, or comparison matched within the requested tolerance.
- **3:** comparison produced a valid result but found missing or out-of-tolerance records. It still prints a complete JSON receipt. A valid replay of such a receipt also exits 3.
- **2:** invalid input or verification failed. No result is emitted.

A replay checks the original bytes and deterministic result. It does not certify the instruments, physical sample, signature, or provenance of the underlying measurements.
