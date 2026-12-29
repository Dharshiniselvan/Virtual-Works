import pandas as pd

def load(name):
    return pd.read_csv(f"data/{name}.csv", parse_dates=["datetime"])

df = load("PdM_telemetry").sort_values(["machineID", "datetime"])
sensors = ["volt", "rotate", "pressure", "vibration"]

# 1. Sensor average and variation over the past 3 and 24 hours
for hours in [3, 24]:
    roll = df.groupby("machineID")[sensors].rolling(hours)
    for name, values in [("mean", roll.mean()), ("std", roll.std())]:
        values = values.reset_index(level=0, drop=True)
        df = df.join(values.add_suffix(f"_{name}_{hours}h"))

# 2. Number of each error in the past 24 hours
errors = (load("PdM_errors").groupby(["machineID", "datetime", "errorID"])
          .size().unstack(fill_value=0).reset_index())
names = [c for c in errors.columns if c.startswith("error")]
df = df.merge(errors, on=["machineID", "datetime"], how="left")
df[names] = df[names].fillna(0)
counts = df.groupby("machineID")[names].rolling(24, min_periods=1).sum()
df[names] = counts.reset_index(level=0, drop=True)

# 3. Days since each component was last replaced
maint = load("PdM_maint").sort_values("datetime")
df = df.sort_values("datetime")
for comp in ["comp1", "comp2", "comp3", "comp4"]:
    last = maint[maint["comp"] == comp][["machineID", "datetime"]].copy()
    last["last_time"] = last["datetime"]
    df = pd.merge_asof(df, last, on="datetime", by="machineID")
    df[f"days_since_{comp}"] = (df["datetime"] - df.pop("last_time")).dt.total_seconds() / 86400

# 4. Machine details (no labels or failures — keep every hour with complete features)
df = df.merge(pd.read_csv("data/PdM_machines.csv"), on="machineID").dropna()
df = df.sort_values(["machineID", "datetime"]).reset_index(drop=True)

df.to_csv("data/features.csv", index=False)
print("Rows and columns:", df.shape)
print("Date range:", df["datetime"].min(), "to", df["datetime"].max())
