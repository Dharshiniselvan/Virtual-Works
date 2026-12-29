# Risk Signal Module

**Owner:** Janani (Risk Signal / ML & Model Evaluation)

This module predicts the probability (from `0` to `1`) that a machine will fail within the next **24 hours**, and packages every result into a shared `RiskSignal` format for the rest of the KAIROS team.

## What this module does

- **`schema.py`** — Defines the `RiskSignal` contract and validates fields (score range `0.0–1.0`, valid `source`, non-empty IDs, non-negative integer `time_step` and `horizon`).
- **`mock.py`** — Generates reproducible, seeded **mock** risk signals (`source="mock"`, `model_version="mock-v0"`) so teammates can build and test without the dataset or trained model.
- **`evaluate.py`** — Validates `RiskSignal` DataFrames, computes simple summary counts (including `is_mock_only`), and provides a placeholder hook for `scikit-learn` metrics.
- **`features.py`** builds features from telemetry, errors, maintenance, and machines **only** (no labels or failures), keeping every hour with complete features.
- **`train.py`**, **`leakage_check.py`**, and **`final_test.py`** merge `data/labelled.csv` themselves.
- **`predict.py`** — Loads the saved model (`data/model.joblib`) and precomputed features (`data/features.csv`), scores **only the exact row at the requested time**, and returns `RiskSignal` objects with `source="model"`, `horizon=24`, `model_version="azure-hgb-v1"`, and machine IDs like `"M1"`. A missing machine-hour is **unavailable**, never treated as zero risk.

> **Note:** For teammates who only need example outputs right away, `outputs/sample_signals.csv` contains real model predictions for 5 machines (`M1`–`M5`) over 48 hours starting `2015-09-01 00:00:00` (exported prior to decoupling `features.py` from `labels.py`, so it has 239 rows with `M1` at `time_step=30` omitted; rebuilt `data/features.csv` now includes complete failure-moment hours too).

## How to run it

Run these commands from the project root folder (using your virtual environment):

### 1. Install dependencies
```powershell
pip install -r requirements.txt
```

### 2. Run unit and real-model tests
```powershell
pytest -v
```
- `tests/test_predict.py` and `tests/test_risk_signal.py` work **without** the `data/` folder.
- `tests/test_real_model.py` tests the real saved model and automatically skips if `data/model.joblib` or `data/features.csv` is absent.

### 3. Generate mock signals (no data or model needed)
```python
from risk_signal import generate_mock_dataframe

df = generate_mock_dataframe(
    machine_ids=["M1", "M2"],
    scenario_id="SCENARIO_01",
    time_steps=3,
    seed=42,
    horizon=24,
)
print(df)
```

### 4. Predict real signals from the saved model
```python
from risk_signal.predict import predict_risk_signals

signals = predict_risk_signals(
    machine_ids=["M1", "M2", "M3"],
    at_time="2015-09-01 06:00:00",
    start_time="2015-09-01 00:00:00",
)
```

To regenerate the teammate sample CSV (`outputs/sample_signals.csv`):
```powershell
python -m risk_signal.predict
```

### 5. Full pipeline order (only needed if rebuilding data or model)
```powershell
python labels.py            # creates data/labelled.csv (needs PdM_failures.csv)
python features.py          # creates label-free data/features.csv (keeps all complete hours)
python train.py --no-save   # check training without overwriting data/model.joblib
python train.py             # trains and saves data/model.joblib (merges labelled.csv)
python leakage_check.py     # checks for leakage on validation (before Nov 2015)
python final_test.py        # one-shot final evaluation on Nov-Dec 2015
```

## Input and output fields

### Input to `predict_risk_signals(...)`
| Field | Example | Meaning |
|---|---|---|
| `machine_ids` | `["M1", "M2"]` or `[1, 2]` | Machines to score |
| `at_time` | `"2015-09-01 06:00:00"` | Exact timestamp whose single feature row is scored |
| `start_time` | `"2015-09-01 00:00:00"` | Reference start time for `time_step` (defaults to `at_time`, giving `0`) |
| `scenario_id` | `"azure-pdm-val"` | Label attached to every emitted signal |
| `skip_missing` | `False` (default) | If `False`, raise `ValueError` ("unavailable") if a row is missing; if `True`, omit unavailable rows (never zero risk) |

### Output (`RiskSignal`)
| Field | Type | Meaning |
|---|---|---|
| `machine_id` | `str` | Stable machine ID formatted like `"M1"` |
| `risk_score` | `float` | Predicted failure risk in `[0.0, 1.0]` |
| `time_step` | `int` | **Hours** elapsed since `start_time` (starts at `0`) |
| `scenario_id` | `str` | Scenario identifier |
| `horizon` | `int \| None` | Prediction window in hours (`24` for the trained model) |
| `source` | `"mock" \| "model"` | Clearly marks mock outputs vs. real model outputs |
| `model_version` | `str` | Generator/model version (`"mock-v0"` or `"azure-hgb-v1"`) |

> **`time_step` unit:** `time_step` is measured in **whole hours** since the chosen `start_time`. For example, if `start_time` is `2015-09-01 00:00:00`, then `2015-09-01 06:00:00` has `time_step = 6`.

### Sample input (matches the sample output below)
```json
{
  "machine_ids": ["M1"],
  "at_time": "2015-09-01 06:00:00",
  "start_time": "2015-09-01 00:00:00",
  "scenario_id": "azure-pdm-val",
  "skip_missing": false
}
```

### Sample output row (from `outputs/sample_signals.csv`)
Machine `M1` at `2015-09-01 06:00:00` (`start_time = 2015-09-01 00:00:00`):

```json
{
  "machine_id": "M1",
  "risk_score": 0.9999502341093384,
  "time_step": 6,
  "scenario_id": "azure-pdm-val",
  "horizon": 24,
  "source": "model",
  "model_version": "azure-hgb-v1"
}
```

## Data split

Time-based splitting is used so future data never leaks into training:

| Split | Date range | Purpose |
|---|---|---|
| Training | Before `2015-08-31` | Train `HistGradientBoostingClassifier` (`train.py`) |
| Gap | `2015-08-31` (24 hours) | Prevent training 24h labels from overlapping validation |
| Validation | `2015-09-01` to `2015-10-30` | Model comparison and leakage checks (`leakage_check.py`) |
| Final Test | `2015-11-01` to `2015-12-31` | One-shot held-out evaluation (`final_test.py`) |

*(In `data/features.csv`, the actual scored final test rows run from `2015-11-01 00:00:00` to `2015-12-31 06:00:00` because the final 24 hours of raw telemetry cannot form a complete 24-hour future label.)*

## Final test results (from `outputs/final_test_results.txt`)

Evaluated once on the held-out **Nov 1 to Dec 31, 2015** period with the saved `data/model.joblib` (**no retraining**), at alarm threshold **`risk >= 0.5`**:

- **Actual scored rows:** `144,586` (`2015-11-01 00:00:00` to `2015-12-31 06:00:00`)
- **Positive rate (`label=1`):** `0.0185` (`2,682` positive rows)

| Method | Precision | Recall | PR-AUC |
|---|---:|---:|---:|
| Simple rule (any error in past 24h) | `0.205` | `1.000` | — |
| Model (`azure-hgb-v1`, threshold `0.5`) | `0.986` | `0.995` | `0.998` |

- **Real failure events in test period:** `114`
- **Caught (any alarm in the 24h before failure):** `114/114` (`100.0%`)
- **Caught at least 12 hours ahead:** `111/114` (`97.4%`)
- **Missed completely:** `0/114`
- **Lead time among caught events:** min `6.0h`, median `24.0h`, max `24.0h`
  - The 3 events under 12 hours (`M15`, `M69`, `M90` on `2015-11-01 06:00:00`) all occurred 6 hours into the test window, so part of their 24-hour lookback window was before `2015-11-01`.
  - The other 2 events under 24 hours were `M92` (`2015-12-01 06:00:00`, `19.0h` lead) and `M64` (`2015-12-31 06:00:00`, `21.0h` lead).
- **False-alarm episodes:** `5` total episodes (`37` false-alarm hours out of `2,705` alarm hours), across `5/100` machines (max `1` episode on a single machine)
- **Test coverage:** `100` machines, `144,586` machine-hours (`200.81` machine-months at 30 days/month)
- **False-alarm episodes per machine per month:** `0.025` (consecutive false-alarm hours with gap `<= 1h` count as 1 episode)

## How to get the Azure PdM data

1. Search for the public **Microsoft Azure Predictive Maintenance** dataset (commonly mirrored on Kaggle).
2. Download the 5 CSV files and place them in the `data/` folder at the repository root:
   - `data/PdM_telemetry.csv`
   - `data/PdM_errors.csv`
   - `data/PdM_maint.csv`
   - `data/PdM_failures.csv`
   - `data/PdM_machines.csv`
3. Run `labels.py`, `features.py`, and `train.py` (in that order) to regenerate `data/labelled.csv`, `data/features.csv`, and `data/model.joblib`.

## Related Round 1 rules

See [ROUND_1_SPEC.md](../docs/ROUND_1_SPEC.md) for the team's agreed Round 1 simulation and integration assumptions (including keeping replayed risk scores unchanged, post-maintenance alert suppression until the suppressed failure timestamp passes, shared configurable four-component PM duration, failure-file isolation, counterfactual labelling, and the open false-alarm alert item).

## Limitations

- **Simulated data:** The Azure PdM dataset is a simulated benchmark with very clean, regular patterns (for example, failures appear at `06:00:00` with sharp 24-hour warning signals). Real factory machines are much noisier, so real-world performance would likely be lower than these scores.
- **Some hours can't be scored (treated as unavailable, never zero risk):**
  - Early warm-up rows with missing rolling sensor values or missing prior maintenance history are dropped by `features.py`.
  - When calling `predict_risk_signals(...)`, any absent machine-hour raises `ValueError` (default `skip_missing=False`) or is omitted (`skip_missing=True`)—it is **never** returned as `0.0`.
  - During training/evaluation, `labels.py` drops exact failure-moment rows and the final 24 hours of telemetry (where the full 24h future label cannot be seen). Those rows stay available in label-free `data/features.csv` for scoring if their features are complete.
- **Data and model files are not in GitHub:** The large CSVs in `data/` and the trained model file `data/model.joblib` are excluded from the repository. Anyone wanting to run real predictions must download the dataset and run the pipeline locally (or use `mock.py` / `outputs/sample_signals.csv` instead).
- **Fixed threshold in evaluation:** Metrics above use `risk >= 0.5`. Final maintenance decision thresholds and downstream policy rules still belong to team integration decisions.

## Quick debugging note for teammates

- **Machine ID format:** `predict_risk_signals(...)` accepts `"M1"` or `1` (case-insensitive for `"m1"`), and always outputs `"M1"`. Other formats (like `"X1"`, `"M0"`, `0`, or negative numbers) raise a `ValueError`. Duplicate IDs in one call (like `["M1", 1]`) also raise a `ValueError`.
- **`time_step` errors:** `time_step` is whole hours elapsed since `start_time`. If `at_time` is earlier than `start_time`, or not on an exact whole-hour boundary (e.g. `00:30:00`), a `ValueError` is raised.
- **Missing hours:** Early warm-up rows with incomplete rolling/maintenance features are not in `data/features.csv`. A missing machine-hour is **unavailable**, never zero risk. With the default `skip_missing=False`, `predict_risk_signals(...)` raises a `ValueError`; pass `skip_missing=True` to omit unavailable rows instead.
- **Missing data or model files:** `data/*.csv` and `data/model.joblib` are not in GitHub, so calling `predict_risk_signals(...)` without them raises a `FileNotFoundError`. Use `mock.py` or `outputs/sample_signals.csv` instead, or download the 5 Azure PdM CSVs and run `labels.py` → `features.py` → `train.py`. Running `pytest -v` still works without `data/` (real-model tests auto-skip).
