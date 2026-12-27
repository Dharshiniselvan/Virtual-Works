import argparse

import joblib
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, precision_score, recall_score

parser = argparse.ArgumentParser(description="Train the KAIROS failure prediction model.")
parser.add_argument(
    "--no-save",
    action="store_true",
    help="Run training and print validation metrics without overwriting data/model.joblib.",
)
args = parser.parse_args()

features = pd.read_csv("data/features.csv", parse_dates=["datetime"])
labels = pd.read_csv("data/labelled.csv", parse_dates=["datetime"])[
    ["machineID", "datetime", "label"]
]
df = features.merge(labels, on=["machineID", "datetime"], how="inner")
df = pd.get_dummies(df, columns=["model"])

# 24-hour gap so training labels don't peek into validation
train = df[df["datetime"] < "2015-08-31"]
val = df[(df["datetime"] >= "2015-09-01") & (df["datetime"] < "2015-10-31")]
cols = [c for c in df.columns if c not in ["datetime", "machineID", "label"]]

print("Merged rows:", len(df), "| Train rows:", len(train), "| Val rows:", len(val))

model = HistGradientBoostingClassifier(learning_rate=0.05, max_iter=200,
                                       early_stopping=False, random_state=42)
model.fit(train[cols], train["label"])
risk = model.predict_proba(val[cols])[:, 1]

def report(name, pred):
    print(name, "| precision:", round(precision_score(val["label"], pred), 3),
          "| recall:", round(recall_score(val["label"], pred), 3))

# Simple rule to beat: any error in the past 24 hours means "will fail"
errors = [c for c in cols if c.startswith("error")]
report("Simple rule", val[errors].sum(axis=1) > 0)
report("Model      ", risk >= 0.5)
print("Model PR-AUC:", round(average_precision_score(val["label"], risk), 3))

if args.no_save:
    print("Skipped saving data/model.joblib (--no-save).")
else:
    joblib.dump({"model": model, "columns": cols}, "data/model.joblib")
