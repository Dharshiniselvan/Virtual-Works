"""Leakage and sanity checks for the KAIROS failure prediction model.

Uses only data before 2015-11-01 (no Nov or Dec 2015 data) and does not
modify any existing files or saved models.

Checks reported on the validation period (2015-09-01 to 2015-10-30):
1. Future-data cutoff test: rebuild features with all data after a chosen
   cutoff removed and confirm earlier feature rows do not change.
2. Feature ablation: validation scores without error features and without
   maintenance features.
3. Shuffled training labels: validation scores when training labels are
   randomly shuffled.
4. Per-event lead time: for each real failure event in validation, hours
   between the first alarm and the failure, and how many were caught >= 12h ahead.
5. False alarm episodes per machine per month.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, precision_score, recall_score

DATA_DIR = "data"
MAX_DATE = pd.Timestamp("2015-11-01")  # Strictly exclude Nov and Dec 2015
TRAIN_END = pd.Timestamp("2015-08-31")
VAL_START = pd.Timestamp("2015-09-01")
VAL_END = pd.Timestamp("2015-10-31")  # Exclusive (matches train.py)
CUTOFF = pd.Timestamp("2015-10-01 00:00:00")
ALARM_THRESHOLD = 0.5
LEAD_TARGET_HOURS = 12.0
RANDOM_STATE = 42
SENSORS = ["volt", "rotate", "pressure", "vibration"]
COMPONENTS = ["comp1", "comp2", "comp3", "comp4"]


def load_csv_before_nov(name: str) -> pd.DataFrame:
    """Load a dated CSV and drop everything from Nov 2015 onward."""
    df = pd.read_csv(f"{DATA_DIR}/{name}.csv", parse_dates=["datetime"])
    return df[df["datetime"] < MAX_DATE].copy()


def build_features(
    tel: pd.DataFrame,
    errors_raw: pd.DataFrame,
    maint_raw: pd.DataFrame,
    machines: pd.DataFrame,
    error_cols: list[str],
) -> pd.DataFrame:
    """Rebuild the same features as features.py in memory (without labels)."""
    df = tel.sort_values(["machineID", "datetime"]).copy()

    # 1. Sensor mean and std over the past 3 and 24 hours
    for hours in [3, 24]:
        roll = df.groupby("machineID")[SENSORS].rolling(hours)
        for stat_name, values in [("mean", roll.mean()), ("std", roll.std())]:
            values = values.reset_index(level=0, drop=True)
            df = df.join(values.add_suffix(f"_{stat_name}_{hours}h"))

    # 2. Count of each error in the past 24 hours
    errors = (
        errors_raw.groupby(["machineID", "datetime", "errorID"])
        .size()
        .unstack(fill_value=0)
        .reset_index()
    )
    for col in error_cols:
        if col not in errors.columns:
            errors[col] = 0
    errors = errors[["machineID", "datetime"] + error_cols]

    df = df.merge(errors, on=["machineID", "datetime"], how="left")
    df[error_cols] = df[error_cols].fillna(0)
    counts = df.groupby("machineID")[error_cols].rolling(24, min_periods=1).sum()
    df[error_cols] = counts.reset_index(level=0, drop=True)

    # 3. Days since each component was last replaced
    maint = maint_raw.sort_values("datetime")
    df = df.sort_values("datetime")
    for comp in COMPONENTS:
        last = maint[maint["comp"] == comp][["machineID", "datetime"]].copy()
        last["last_time"] = last["datetime"]
        df = pd.merge_asof(df, last, on="datetime", by="machineID")
        df[f"days_since_{comp}"] = (
            df["datetime"] - df.pop("last_time")
        ).dt.total_seconds() / 86400

    # 4. Machine metadata and drop rows with missing warm-up values
    df = df.merge(machines, on="machineID").dropna()
    df = df.sort_values(["machineID", "datetime"]).reset_index(drop=True)
    return df


def make_model() -> HistGradientBoostingClassifier:
    """Create the same classifier configuration used in train.py."""
    return HistGradientBoostingClassifier(
        learning_rate=0.05,
        max_iter=200,
        early_stopping=False,
        random_state=RANDOM_STATE,
    )


def score_model(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    cols: list[str],
    y_train: np.ndarray | pd.Series | None = None,
) -> tuple[np.ndarray, dict[str, float]]:
    """Train on train_df[cols] and return probabilities and metrics on val_df."""
    labels_train = train_df["label"] if y_train is None else y_train
    model = make_model()
    model.fit(train_df[cols], labels_train)
    risk = model.predict_proba(val_df[cols])[:, 1]
    pred = risk >= ALARM_THRESHOLD
    metrics = {
        "precision": float(precision_score(val_df["label"], pred, zero_division=0)),
        "recall": float(recall_score(val_df["label"], pred, zero_division=0)),
        "pr_auc": float(average_precision_score(val_df["label"], risk)),
    }
    return risk, metrics


def print_metrics(label: str, metrics: dict[str, float]) -> None:
    print(
        f"  {label:<28} | precision: {metrics['precision']:.3f}"
        f" | recall: {metrics['recall']:.3f}"
        f" | PR-AUC: {metrics['pr_auc']:.3f}"
    )


def check_1_future_cutoff() -> None:
    print("\n" + "=" * 72)
    print("CHECK 1: Future-data cutoff test (no future information in features)")
    print("=" * 72)

    tel = load_csv_before_nov("PdM_telemetry")
    errors_raw = load_csv_before_nov("PdM_errors")
    maint_raw = load_csv_before_nov("PdM_maint")
    machines = pd.read_csv(f"{DATA_DIR}/PdM_machines.csv")
    error_cols = sorted(errors_raw["errorID"].unique().tolist())

    full = build_features(tel, errors_raw, maint_raw, machines, error_cols)
    truncated = build_features(
        tel[tel["datetime"] <= CUTOFF],
        errors_raw[errors_raw["datetime"] <= CUTOFF],
        maint_raw[maint_raw["datetime"] <= CUTOFF],
        machines,
        error_cols,
    )

    full_upto = (
        full[full["datetime"] <= CUTOFF]
        .sort_values(["machineID", "datetime"])
        .reset_index(drop=True)
    )
    trunc_upto = (
        truncated.sort_values(["machineID", "datetime"]).reset_index(drop=True)
    )

    keys_match = full_upto[["machineID", "datetime"]].equals(
        trunc_upto[["machineID", "datetime"]]
    )
    print(f"Cutoff time: {CUTOFF}")
    print(f"Full data kept strictly before: {MAX_DATE}")
    print(f"Rows compared (<= cutoff): {len(full_upto)} vs {len(trunc_upto)}")
    print(f"Machine/timestamp keys match exactly: {keys_match}")

    if not keys_match:
        print("RESULT: FAIL - Row keys do not match after removing future data.")
        return

    feature_cols = [c for c in full_upto.columns if c not in ["machineID", "datetime"]]
    mismatched_cols: list[tuple[str, str]] = []
    max_numeric_diff = 0.0

    for col in feature_cols:
        a = full_upto[col]
        b = trunc_upto[col]
        if pd.api.types.is_numeric_dtype(a):
            arr_a = a.to_numpy(dtype=float)
            arr_b = b.to_numpy(dtype=float)
            same = np.allclose(arr_a, arr_b, rtol=0.0, atol=1e-12, equal_nan=True)
            diff = float(np.nanmax(np.abs(arr_a - arr_b))) if len(arr_a) else 0.0
            max_numeric_diff = max(max_numeric_diff, diff)
            if not same:
                mismatched_cols.append((col, f"max diff = {diff}"))
        else:
            if not a.equals(b):
                mismatched_cols.append((col, "values differ"))

    print(f"Feature columns compared: {len(feature_cols)}")
    print(f"Max absolute numeric difference: {max_numeric_diff:.3e}")
    if not mismatched_cols:
        print("RESULT: PASS - All features up to the cutoff stay identical.")
    else:
        print("RESULT: FAIL - Some features changed when future data was removed:")
        for col, reason in mismatched_cols:
            print(f"  - {col}: {reason}")


def check_2_ablation(
    train_df: pd.DataFrame, val_df: pd.DataFrame, all_cols: list[str]
) -> np.ndarray:
    print("\n" + "=" * 72)
    print("CHECK 2: Feature ablation on validation period")
    print("=" * 72)

    error_cols = [c for c in all_cols if c.startswith("error")]
    maint_cols = [c for c in all_cols if c.startswith("days_since_")]
    no_error_cols = [c for c in all_cols if c not in error_cols]
    no_maint_cols = [c for c in all_cols if c not in maint_cols]

    print(f"Error features dropped ({len(error_cols)}): {error_cols}")
    print(f"Maintenance features dropped ({len(maint_cols)}): {maint_cols}\n")

    baseline_risk, baseline_metrics = score_model(train_df, val_df, all_cols)
    _, no_err_metrics = score_model(train_df, val_df, no_error_cols)
    _, no_maint_metrics = score_model(train_df, val_df, no_maint_cols)

    print_metrics("All features (baseline)", baseline_metrics)
    print_metrics("Without error features", no_err_metrics)
    print_metrics("Without maint features", no_maint_metrics)

    return baseline_risk


def check_3_shuffled_labels(
    train_df: pd.DataFrame, val_df: pd.DataFrame, all_cols: list[str]
) -> None:
    print("\n" + "=" * 72)
    print("CHECK 3: Shuffled training labels sanity check")
    print("=" * 72)

    rng = np.random.default_rng(RANDOM_STATE)
    shuffled_y = rng.permutation(train_df["label"].to_numpy())

    _, shuffled_metrics = score_model(train_df, val_df, all_cols, y_train=shuffled_y)
    chance_pr_auc = float(val_df["label"].mean())

    print(f"Validation positive rate (random-chance PR-AUC): {chance_pr_auc:.3f}")
    print_metrics("Shuffled training labels", shuffled_metrics)


def check_4_lead_time(val_df: pd.DataFrame, risk: np.ndarray) -> None:
    print("\n" + "=" * 72)
    print("CHECK 4: First alarm lead time for each real validation failure event")
    print("=" * 72)

    failures = load_csv_before_nov("PdM_failures")
    events = (
        failures[["machineID", "datetime"]]
        .drop_duplicates()
        .sort_values(["datetime", "machineID"])
    )
    val_events = events[
        (events["datetime"] >= VAL_START) & (events["datetime"] < VAL_END)
    ].reset_index(drop=True)

    scored = val_df[["machineID", "datetime"]].copy()
    scored["risk"] = risk
    scored["alarm"] = scored["risk"] >= ALARM_THRESHOLD

    rows: list[dict[str, object]] = []
    early_boundary_count = 0

    for event in val_events.itertuples(index=False):
        machine_id = event.machineID
        fail_time = event.datetime
        window_start = fail_time - pd.Timedelta(hours=24)
        if window_start < VAL_START:
            early_boundary_count += 1

        window = scored[
            (scored["machineID"] == machine_id)
            & (scored["datetime"] >= window_start)
            & (scored["datetime"] < fail_time)
            & (scored["alarm"])
        ].sort_values("datetime")

        if window.empty:
            rows.append(
                {
                    "machineID": machine_id,
                    "failure_time": fail_time,
                    "first_alarm": None,
                    "lead_hours": None,
                    "caught_12h": False,
                }
            )
        else:
            first_alarm = window.iloc[0]["datetime"]
            lead_hours = (fail_time - first_alarm).total_seconds() / 3600.0
            rows.append(
                {
                    "machineID": machine_id,
                    "failure_time": fail_time,
                    "first_alarm": first_alarm,
                    "lead_hours": lead_hours,
                    "caught_12h": lead_hours >= LEAD_TARGET_HOURS,
                }
            )

    report_df = pd.DataFrame(rows)
    total_events = len(report_df)
    caught_any = int(report_df["first_alarm"].notna().sum()) if total_events else 0
    caught_12h = int(report_df["caught_12h"].sum()) if total_events else 0
    missed = total_events - caught_any

    print(
        f"Alarm threshold: risk >= {ALARM_THRESHOLD} "
        f"| Lookback window: 24 hours before failure\n"
    )
    print(
        f"{'machineID':>9} | {'failure_time':<19} | {'first_alarm':<19} "
        f"| {'lead_h':>6} | {'caught>=12h':<11}"
    )
    print("-" * 76)
    for row in report_df.itertuples(index=False):
        alarm_str = (
            row.first_alarm.strftime("%Y-%m-%d %H:%M:%S")
            if pd.notna(row.first_alarm)
            else "MISSED"
        )
        lead_str = f"{row.lead_hours:6.1f}" if pd.notna(row.lead_hours) else "   -  "
        caught_str = "YES" if row.caught_12h else "NO"
        print(
            f"{row.machineID:>9} | {row.failure_time.strftime('%Y-%m-%d %H:%M:%S'):<19} "
            f"| {alarm_str:<19} | {lead_str} | {caught_str:<11}"
        )

    print("\nLead-time summary:")
    print(f"  Total real failure events in validation: {total_events}")
    if early_boundary_count:
        print(
            f"  (Note: {early_boundary_count} event(s) fall within the first 24h of validation, "
            "so part of their lookback window is before 2015-09-01.)"
        )
    print(
        f"  Caught (any alarm in 24h before failure): "
        f"{caught_any}/{total_events} ({caught_any / total_events * 100:.1f}%)"
    )
    print(
        f"  Caught >= {int(LEAD_TARGET_HOURS)} hours ahead: "
        f"{caught_12h}/{total_events} ({caught_12h / total_events * 100:.1f}%)"
    )
    print(f"  Missed completely: {missed}/{total_events}")

    caught_leads = report_df["lead_hours"].dropna()
    if not caught_leads.empty:
        print(
            f"  Among caught events: min={caught_leads.min():.1f}h, "
            f"median={caught_leads.median():.1f}h, max={caught_leads.max():.1f}h"
        )


def check_5_false_alarm_episodes(val_df: pd.DataFrame, risk: np.ndarray) -> None:
    print("\n" + "=" * 72)
    print("CHECK 5: False alarm episodes per machine per month")
    print("=" * 72)

    scored = val_df[["machineID", "datetime", "label"]].copy()
    scored["risk"] = risk
    scored["alarm"] = scored["risk"] >= ALARM_THRESHOLD
    scored["false_alarm"] = scored["alarm"] & (scored["label"] == 0)
    scored = scored.sort_values(["machineID", "datetime"])

    # A new episode starts whenever a false-alarm hour is > 1 hour after
    # the previous false-alarm hour on the same machine.
    fa = scored[scored["false_alarm"]].copy()
    if fa.empty:
        total_episodes = 0
        episodes_per_machine = pd.Series(dtype=int)
    else:
        fa["gap_hours"] = (
            fa.groupby("machineID")["datetime"].diff().dt.total_seconds() / 3600.0
        )
        fa["new_episode"] = fa["gap_hours"].isna() | (fa["gap_hours"] > 1.0)
        total_episodes = int(fa["new_episode"].sum())
        episodes_per_machine = fa.groupby("machineID")["new_episode"].sum()

    n_machines = int(scored["machineID"].nunique())
    total_val_hours = int(len(scored))
    machine_months = total_val_hours / (24.0 * 30.0)
    episodes_per_machine_month = total_episodes / machine_months if machine_months else 0.0
    machines_with_fa = int((episodes_per_machine > 0).sum()) if not episodes_per_machine.empty else 0

    print(f"Alarm threshold: risk >= {ALARM_THRESHOLD}")
    print(f"Episode rule: consecutive false-alarm hours (gap <= 1h) count as 1 episode")
    print(f"Total validation alarm hours: {int(scored['alarm'].sum())}")
    print(f"Total false-alarm hours (alarm with label=0): {len(fa)}")
    print(f"Total false-alarm episodes: {total_episodes}")
    print(f"Validation coverage: {n_machines} machines, {total_val_hours} machine-hours ({machine_months:.2f} machine-months at 30 days/month)")
    print(f"False alarm episodes per machine per month: {episodes_per_machine_month:.3f}")
    print(
        f"Machines with >= 1 false-alarm episode: {machines_with_fa}/{n_machines}"
    )
    if not episodes_per_machine.empty:
        print(
            f"Max false-alarm episodes on a single machine (full validation period): "
            f"{int(episodes_per_machine.max())}"
        )


def main() -> None:
    print("KAIROS Leakage & Sanity Checks (strictly before 2015-11-01)")
    print(f"Train: < {TRAIN_END.date()} | Validation: {VAL_START.date()} to {(VAL_END - pd.Timedelta(days=1)).date()}")

    # Check 1 rebuilds features directly from raw CSVs (< 2015-11-01)
    check_1_future_cutoff()

    # Checks 2-5 merge features.csv and labelled.csv (< 2015-11-01) like train.py
    features = load_csv_before_nov("features")
    labels = load_csv_before_nov("labelled")[["machineID", "datetime", "label"]]
    df = features.merge(labels, on=["machineID", "datetime"], how="inner")
    df = pd.get_dummies(df, columns=["model"])
    train_df = df[df["datetime"] < TRAIN_END].copy()
    val_df = df[(df["datetime"] >= VAL_START) & (df["datetime"] < VAL_END)].copy()
    all_cols = [c for c in df.columns if c not in ["datetime", "machineID", "label"]]

    baseline_risk = check_2_ablation(train_df, val_df, all_cols)
    check_3_shuffled_labels(train_df, val_df, all_cols)
    check_4_lead_time(val_df, baseline_risk)
    check_5_false_alarm_episodes(val_df, baseline_risk)


if __name__ == "__main__":
    main()
