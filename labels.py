import pandas as pd

tel = pd.read_csv("data/PdM_telemetry.csv", parse_dates=["datetime"])
fail = pd.read_csv("data/PdM_failures.csv", parse_dates=["datetime"])

tel = tel.sort_values("datetime")
fail = (fail[["machineID", "datetime"]].drop_duplicates()
        .rename(columns={"datetime": "failure_time"})
        .sort_values("failure_time"))

# For each reading, find the same machine's next failure within 24 hours
df = pd.merge_asof(tel, fail, left_on="datetime", right_on="failure_time",
                   by="machineID", direction="forward",
                   allow_exact_matches=False,
                   tolerance=pd.Timedelta(hours=24))
df["label"] = df["failure_time"].notna().astype(int)

# Drop the last 24 hours, where we can't see the full future
df = df[df["datetime"] <= tel["datetime"].max() - pd.Timedelta(hours=24)]

# Drop readings taken at the moment of a failure
keys = pd.MultiIndex.from_frame(df[["machineID", "datetime"]])
df = df[~keys.isin(pd.MultiIndex.from_frame(fail))]

df.drop(columns="failure_time").to_csv("data/labelled.csv", index=False)
print(df["label"].value_counts())
print("Failure share:", round(df["label"].mean() * 100, 2), "%")

