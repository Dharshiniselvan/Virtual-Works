"""One-shot final held-out test evaluation (Nov 1 to Dec 31, 2015).

Loads the saved ``data/model.joblib`` without retraining and evaluates once
on the untouched Nov-Dec 2015 test period at threshold 0.5. Saves the full
report to ``outputs/final_test_results.txt``.
"""

from __future__ import annotations

from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import average_precision_score, precision_score, recall_score

MODEL_PATH = Path("data/model.joblib")
FEATURES_PATH = Path("data/features.csv")
LABELS_PATH = Path("data/labelled.csv")
FAILURES_PATH = Path("data/PdM_failures.csv")
OUTPUT_PATH = Path("outputs/final_test_results.txt")

TEST_START = pd.Timestamp("2015-11-01 00:00:00")
TEST_END = pd.Timestamp("2016-01-01 00:00:00")  # Exclusive: covers through Dec 31, 2015
THRESHOLD = 0.5
LEAD_TARGET_HOURS = 12.0


def evaluate_lead_times(
    test_df: pd.DataFrame,
    risk: pd.Series,
    failures_path: Path,
) -> dict[str, object]:
    """Check how many hours before each real failure event the first alarm fired."""
    failures = pd.read_csv(failures_path, parse_dates=["datetime"])
    events = (
        failures[["machineID", "datetime"]]
        .drop_duplicates()
        .sort_values(["datetime", "machineID"])
    )
    test_events = events[
        (events["datetime"] >= TEST_START) & (events["datetime"] < TEST_END)
    ].reset_index(drop=True)

    scored = test_df[["machineID", "datetime"]].copy()
    scored["alarm"] = risk.to_numpy() >= THRESHOLD

    max_scored_time = test_df["datetime"].max()
    rows: list[dict[str, object]] = []
    start_boundary_count = 0
    end_boundary_count = 0

    for event in test_events.itertuples(index=False):
        machine_id = event.machineID
        fail_time = event.datetime
        window_start = fail_time - pd.Timedelta(hours=24)
        if window_start < TEST_START:
            start_boundary_count += 1
        if fail_time > max_scored_time + pd.Timedelta(hours=1):
            end_boundary_count += 1

        alarms = scored[
            (scored["machineID"] == machine_id)
            & (scored["datetime"] >= window_start)
            & (scored["datetime"] < fail_time)
            & (scored["alarm"])
        ].sort_values("datetime")

        if alarms.empty:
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
            first_alarm = alarms.iloc[0]["datetime"]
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
    total = len(report_df)
    caught_any = int(report_df["first_alarm"].notna().sum()) if total else 0
    caught_12h = int(report_df["caught_12h"].sum()) if total else 0
    caught_leads = report_df["lead_hours"].dropna() if total else pd.Series(dtype=float)

    return {
        "total": total,
        "caught_any": caught_any,
        "caught_12h": caught_12h,
        "missed": total - caught_any,
        "start_boundary_count": start_boundary_count,
        "end_boundary_count": end_boundary_count,
        "min_lead": float(caught_leads.min()) if not caught_leads.empty else None,
        "median_lead": float(caught_leads.median()) if not caught_leads.empty else None,
        "max_lead": float(caught_leads.max()) if not caught_leads.empty else None,
        "short_lead_events": report_df[~report_df["caught_12h"]].copy() if total else report_df,
        "under_24h_events": (
            report_df[report_df["lead_hours"].isna() | (report_df["lead_hours"] < 24.0)].copy()
            if total
            else report_df
        ),
    }


def evaluate_false_alarm_episodes(
    test_df: pd.DataFrame,
    risk: pd.Series,
) -> dict[str, object]:
    """Count false-alarm episodes per machine per month (gap <= 1h merges into 1 episode)."""
    scored = test_df[["machineID", "datetime", "label"]].copy()
    scored["alarm"] = risk.to_numpy() >= THRESHOLD
    scored["false_alarm"] = scored["alarm"] & (scored["label"] == 0)
    scored = scored.sort_values(["machineID", "datetime"])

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
    total_hours = int(len(scored))
    machine_months = total_hours / (24.0 * 30.0)
    rate = total_episodes / machine_months if machine_months else 0.0
    machines_with_fa = int((episodes_per_machine > 0).sum()) if not episodes_per_machine.empty else 0

    return {
        "total_alarm_hours": int(scored["alarm"].sum()),
        "total_fa_hours": int(len(fa)),
        "total_episodes": total_episodes,
        "n_machines": n_machines,
        "total_hours": total_hours,
        "machine_months": machine_months,
        "episodes_per_machine_month": rate,
        "machines_with_fa": machines_with_fa,
        "max_episodes_single_machine": (
            int(episodes_per_machine.max()) if not episodes_per_machine.empty else 0
        ),
    }


def main() -> None:
    artifact = joblib.load(MODEL_PATH)
    model = artifact["model"]
    cols: list[str] = list(artifact["columns"])

    features = pd.read_csv(FEATURES_PATH, parse_dates=["datetime"])
    labels = pd.read_csv(LABELS_PATH, parse_dates=["datetime"])[
        ["machineID", "datetime", "label"]
    ]
    df = features.merge(labels, on=["machineID", "datetime"], how="inner")
    df = pd.get_dummies(df, columns=["model"])
    test_df = df[(df["datetime"] >= TEST_START) & (df["datetime"] < TEST_END)].copy()
    if test_df.empty:
        raise ValueError("No rows found for Nov 1 to Dec 31, 2015 in data/features.csv.")

    base_required = [c for c in cols if not c.startswith("model_")]
    missing_cols = [c for c in base_required if c not in test_df.columns]
    if missing_cols:
        raise ValueError(f"Missing required feature columns in features.csv: {missing_cols}")

    X_test = test_df.reindex(columns=cols, fill_value=0)
    y_test = test_df["label"]

    risk = pd.Series(model.predict_proba(X_test)[:, 1], index=test_df.index)
    model_pred = risk >= THRESHOLD

    # Same simple baseline rule as train.py: any error in the past 24 hours
    error_cols = [c for c in cols if c.startswith("error")]
    rule_pred = X_test[error_cols].sum(axis=1) > 0

    model_precision = float(precision_score(y_test, model_pred, zero_division=0))
    model_recall = float(recall_score(y_test, model_pred, zero_division=0))
    model_pr_auc = float(average_precision_score(y_test, risk))

    rule_precision = float(precision_score(y_test, rule_pred, zero_division=0))
    rule_recall = float(recall_score(y_test, rule_pred, zero_division=0))

    lead = evaluate_lead_times(test_df, risk, FAILURES_PATH)
    fa = evaluate_false_alarm_episodes(test_df, risk)

    total_events = int(lead["total"])
    caught_any = int(lead["caught_any"])
    caught_12h = int(lead["caught_12h"])

    lines = [
        "KAIROS Final Held-Out Test Results (NO Retraining)",
        "=" * 64,
        f"Model artifact: {MODEL_PATH}",
        f"Requested test period: 2015-11-01 to 2015-12-31",
        f"Actual scored rows: {len(test_df):,} ({test_df['datetime'].min()} to {test_df['datetime'].max()})",
        f"Positive rate (label=1): {y_test.mean():.4f} ({int(y_test.sum()):,} positive rows)",
        f"Alarm threshold: risk >= {THRESHOLD}",
        "",
        "1. Classification Metrics (test period)",
        "-" * 64,
        f"Simple rule (any error in 24h) | precision: {rule_precision:.3f} | recall: {rule_recall:.3f}",
        f"Model (azure-hgb-v1)           | precision: {model_precision:.3f} | recall: {model_recall:.3f} | PR-AUC: {model_pr_auc:.3f}",
        "",
        "2. Failure Event Lead Times (24h window before each failure)",
        "-" * 64,
        f"Total real failure events in test period: {total_events}",
        f"Caught (any alarm in 24h before failure): {caught_any}/{total_events} ({(caught_any / total_events * 100) if total_events else 0.0:.1f}%)",
        f"Caught >= 12 hours ahead:                 {caught_12h}/{total_events} ({(caught_12h / total_events * 100) if total_events else 0.0:.1f}%)",
        f"Missed completely:                        {lead['missed']}/{total_events}",
    ]

    if lead["min_lead"] is not None:
        lines.append(
            f"Lead time among caught events:            min={lead['min_lead']:.1f}h, "
            f"median={lead['median_lead']:.1f}h, max={lead['max_lead']:.1f}h"
        )
    if lead["start_boundary_count"]:
        lines.append(
            f"Note: {lead['start_boundary_count']} event(s) fell within the first 24h of Nov 1 "
            "(part of their 24h lookback window occurred before 2015-11-01)."
        )
    if lead["end_boundary_count"]:
        lines.append(
            f"Note: {lead['end_boundary_count']} event(s) occurred after the last scored feature timestamp."
        )

    under_24h = lead["under_24h_events"]
    if not under_24h.empty:
        lines.append("")
        lines.append("Events with lead time < 24.0h (or missed):")
        for row in under_24h.itertuples(index=False):
            alarm_str = (
                row.first_alarm.strftime("%Y-%m-%d %H:%M:%S")
                if pd.notna(row.first_alarm)
                else "MISSED"
            )
            lead_str = f"{row.lead_hours:.1f}h" if pd.notna(row.lead_hours) else "N/A"
            caught_str = "YES" if row.caught_12h else "NO"
            lines.append(
                f"  - M{row.machineID} | failure: {row.failure_time} | "
                f"first alarm: {alarm_str} | lead: {lead_str} | >=12h: {caught_str}"
            )

    lines.extend(
        [
            "",
            "3. False-Alarm Episodes",
            "-" * 64,
            "Episode rule: consecutive false-alarm hours (gap <= 1h) count as 1 episode",
            f"Total test alarm hours:                    {fa['total_alarm_hours']}",
            f"Total false-alarm hours (label=0):         {fa['total_fa_hours']}",
            f"Total false-alarm episodes:                {fa['total_episodes']}",
            f"Test coverage:                             {fa['n_machines']} machines, {fa['total_hours']:,} machine-hours ({fa['machine_months']:.2f} machine-months at 30 days/month)",
            f"False-alarm episodes per machine per month:{fa['episodes_per_machine_month']: .3f}",
            f"Machines with >= 1 false-alarm episode:    {fa['machines_with_fa']}/{fa['n_machines']}",
            f"Max episodes on a single machine:          {fa['max_episodes_single_machine']}",
            "",
        ]
    )

    report_text = "\n".join(lines)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(report_text, encoding="utf-8")
    print(report_text)
    print(f"Saved results to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
