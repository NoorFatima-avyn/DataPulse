import pandas as pd
from sklearn.linear_model import LogisticRegression

df = pd.read_csv("customers.csv")
df = df.dropna(subset=["age"])
X = df[["age", "monthly_income"]]
X = X.assign(city_code=df["city"].astype("category").cat.codes)
df["signup_date"] = pd.to_datetime(df["signup_date"], format="%Y-%m-%d")
y = df["churned"]
LogisticRegression().fit(X, y)
