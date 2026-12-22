import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split

df = pd.read_csv("../data/processed/feature_matrix_v2.csv")
X = df.drop(columns=["Type"])
y = df["Type"]

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

model = RandomForestClassifier(n_estimators=200, random_state=42, n_jobs=-1)
model.fit(X_train, y_train)

probabilities = model.predict_proba(X_test)
confidence = probabilities.max(axis=1)
predicted = model.classes_[probabilities.argmax(axis=1)]
correct = predicted == y_test.to_numpy()

rows = []
for threshold in [0.3, 0.4, 0.5, 0.6, 0.7, 0.8]:
    accepted = confidence >= threshold
    rows.append({
        "threshold": threshold,
        "flows_labelled_pct": round(accepted.mean() * 100, 1),
        "accuracy_of_labelled_pct": round(correct[accepted].mean() * 100, 1) if accepted.any() else 0,
        "marked_unclassified": int((~accepted).sum()),
    })

table = pd.DataFrame(rows)
print(table.to_string(index=False))
table.to_csv("../docs/threshold_analysis.csv", index=False)
print("Saved docs/threshold_analysis.csv")