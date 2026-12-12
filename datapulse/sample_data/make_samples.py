"""Generate demo data: a clean dataset (v1), a silently corrupted version (v2),
and a small consumer script that reads specific columns.

Run:  python sample_data/make_samples.py
All data is synthetic."""
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
rng = np.random.default_rng(42)
N = 1000

v1 = pd.DataFrame({
    "customer_id": np.arange(1, N + 1),
    "age": rng.integers(18, 70, N),
    "monthly_income": rng.normal(60000, 15000, N).round(0),
    "city": rng.choice(["Islamabad", "Lahore", "Karachi"], N, p=[0.4, 0.35, 0.25]),
    "signup_date": pd.date_range("2025-01-01", periods=N, freq="8h").strftime("%Y-%m-%d"),
    "churned": rng.integers(0, 2, N),
})

v2 = v1.copy()
v2 = v2.rename(columns={"monthly_income": "income_monthly"})            # renamed column
v2["income_monthly"] = (v2["income_monthly"] * 1.35).round(0)           # distribution shift
v2.loc[rng.choice(N, 140, replace=False), "age"] = np.nan              # 14% missing
v2["city"] = v2["city"].replace({"Karachi": "karachi"})                 # casing / new category
v2["signup_date"] = pd.to_datetime(v2["signup_date"]).dt.strftime("%d/%m/%Y")  # format change
v2["churned"] = v2["churned"].map({0: "no", 1: "yes"})                  # type change
v2["referral_code"] = rng.choice(["A1", "B2", "C3"], N)                 # added column
v2 = pd.concat([v2, v2.sample(30, random_state=1)], ignore_index=True)  # duplicate rows

v1.to_csv(OUT / "customers_v1.csv", index=False)
v2.to_csv(OUT / "customers_v2.csv", index=False)

(OUT / "train.py").write_text('''import pandas as pd
from sklearn.linear_model import LogisticRegression

df = pd.read_csv("customers.csv")
df = df.dropna(subset=["age"])
X = df[["age", "monthly_income"]]
X = X.assign(city_code=df["city"].astype("category").cat.codes)
df["signup_date"] = pd.to_datetime(df["signup_date"], format="%Y-%m-%d")
y = df["churned"]
LogisticRegression().fit(X, y)
''')
print("Wrote customers_v1.csv, customers_v2.csv, train.py in", OUT)
