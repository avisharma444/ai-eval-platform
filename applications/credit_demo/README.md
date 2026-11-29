# German Credit benchmark target

Option C uses two independently fitted classifiers on the symbolic Statlog German Credit
dataset. The data and endpoints are for historical benchmark evaluation only.

Hans Hofmann (1994), *Statlog (German Credit Data)*, UCI Machine Learning Repository,
DOI `10.24432/C5NC77`. UCI publishes the dataset under CC BY 4.0. The vendored
`source/german.data` is the unmodified symbolic file, with SHA-256
`b21f3d81db8071257d5ff1deaeba1fd4303b62712e6fcc9715c7a86202cb5871`.
[Dataset and column definitions](https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data) ·
[Official raw file](https://archive.ics.uci.edu/ml/machine-learning-databases/statlog/german/german.data) ·
[License](https://creativecommons.org/licenses/by/4.0/)

## Splits and provenance

The split first assigns 400 rows to a stratified holdout, then stratifies that holdout into
equal validation and test sets. Both operations use seed 42 and stratify on the binary label.
Each split is ordered by ascending one-based line number from the raw file. Row identities,
split SHA-256 digests, model settings, build environment, validation metrics, and output hashes
are in [`artifacts/provenance.json`](artifacts/provenance.json). The split digests hash the
UTF-8 compact JSON arrays of source line numbers, with no trailing newline.

The models learn separate categorical vocabularies from the same 600 training rows. Logistic
regression also standardizes its encoded columns. The random forest fits 64 trees on bootstrapped
training rows. Each model's 200 probabilities in `artifacts/validation_scores.json` follow
validation split order and can serve as that model's PSI reference distribution.

UCI class `1` (good credit) maps to label `1`. UCI class `2` maps to label `0`. The inference
schema accepts the 18 retained source features, with the published codes for categorical columns.
Age and the combined personal status/sex column are excluded. Original age is used only to
derive `metadata.age_group` (`under_30` for age under 30 and `30_plus` otherwise). The JSONL
draft contains the 200 held-out rows. Import it as `UNREVIEWED` with the source attribution above.
Send only each case's `input` to the target. Other source features, including the foreign-worker
indicator, can correlate with demographics. The benchmark's age-group checks do not establish
fairness in other groups or suitability for lending.

## Mounting and packaging

Install `applications/credit_demo` and mount `credit_demo.app:router` on the FastAPI host.
`POST /predict/logistic` and `POST /predict/forest` each take `{"features": {...}}`. Each returns
`score`, `model_id`, and `model_version`. `score` is the fitted model's probability for label `1`.
Expose `credit_demo.app.MODEL_VERSIONS` in the host's health response. The values are the same
`sha256:<hex>` identifiers emitted by the endpoints, computed from the packaged model bytes.

The wheel includes only the model JSON files as model data. The endpoints load them once at
import and score them with Python arithmetic. The host needs no scikit-learn, NumPy, raw data,
validation data, or network access to load the models or serve a prediction.

## Rebuild and test

Byte-for-byte rebuilds were verified on macOS ARM64 with Python 3.12.15 and the numerical
backends recorded in `artifacts/provenance.json`. On release candidate `d8432cf`, CI run
`46305026708` used Ubuntu amd64 and Python 3.11.18 with the same pinned libraries. Its forest
refit differed from the frozen reference by more than `1e-11` on 106 of 200 validation scores,
with a maximum absolute difference of `0.0141369`. Byte parity is scoped to the recorded
training environment.

On every test environment, the suite compares fresh exports with their local sklearn refits
on validation and test rows. It checks the bundled endpoints against the frozen validation
probabilities and against the corresponding bundled artifacts on test rows. When the rebuild
environment matches provenance, it also checks artifact bytes and compares the bundled
endpoints directly with the sklearn refits on both splits. All score comparisons use an absolute
tolerance of `1e-11` and zero relative tolerance.

Run the following from the repository root in the recorded environment to reproduce the bundle.

```sh
python3.12 -m venv /tmp/credit-rebuild-venv
. /tmp/credit-rebuild-venv/bin/activate
python -m pip install -r applications/credit_demo/requirements-training.txt \
  -e 'applications/credit_demo[dev]'
rebuild_dir=$(mktemp -d)
python applications/credit_demo/train.py --output "$rebuild_dir"
python -m credit_demo.dataset applications/credit_demo/source/german.data \
  "$rebuild_dir/german-credit-test-v1.jsonl"
diff -r applications/credit_demo/artifacts "$rebuild_dir/artifacts"
diff -r applications/credit_demo/credit_demo/models "$rebuild_dir/credit_demo/models"
cmp data/testsets/german-credit-test-v1.jsonl "$rebuild_dir/german-credit-test-v1.jsonl"
(cd applications/credit_demo && python -m pytest -q)
```
