import json
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_validate
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

df = pd.read_csv("../data/processed/feature_matrix_v2.csv")
X = df.drop(columns=["Type"])
y = df["Type"]

models = {
    "Random Forest": RandomForestClassifier(n_estimators=200, random_state=42, n_jobs=-1),
    "KNN": make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=5)),
    "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
}

folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
scoring = {
    "accuracy": "accuracy",
    "precision": "precision_macro",
    "recall": "recall_macro",
    "f1": "f1_macro",
}

output = []
for name, model in models.items():
    print(f"Cross-validating {name}...")
    scores = cross_validate(model, X, y, cv=folds, scoring=scoring)
    row = {"name": name}
    for metric in scoring:
        values = scores[f"test_{metric}"]
        row[f"{metric}_mean"] = round(float(values.mean()), 4)
        row[f"{metric}_std"] = round(float(values.std()), 4)
    row["fold_accuracies"] = [round(float(v), 4) for v in scores["test_accuracy"]]
    output.append(row)
    print(f"  accuracy {row['accuracy_mean']} +/- {row['accuracy_std']}")
    print(f"  per fold: {row['fold_accuracies']}")

with open("../models/cross_validation.json", "w") as out:
    json.dump(output, out, indent=2)

print("Saved models/cross_validation.json")