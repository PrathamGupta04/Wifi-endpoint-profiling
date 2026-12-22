import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, classification_report,
                             confusion_matrix, f1_score, precision_score,
                             recall_score)
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

df = pd.read_csv("../data/processed/feature_matrix_v2.csv")
X = df.drop(columns=["Type"])
y = df["Type"]

X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

models = {
    "Random Forest": RandomForestClassifier(n_estimators=200, random_state=42, n_jobs=-1),
    "KNN": make_pipeline(StandardScaler(), KNeighborsClassifier(n_neighbors=5)),
    "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
}

labels = sorted(y.unique())
results = []

for name, model in models.items():
    print(f"Training {name}...")
    model.fit(X_train, y_train)
    predictions = model.predict(X_test)

    results.append({
        "name": name,
        "accuracy": round(accuracy_score(y_test, predictions), 4),
        "precision": round(precision_score(y_test, predictions, average="macro", zero_division=0), 4),
        "recall": round(recall_score(y_test, predictions, average="macro", zero_division=0), 4),
        "f1": round(f1_score(y_test, predictions, average="macro", zero_division=0), 4),
    })

    matrix = confusion_matrix(y_test, predictions, labels=labels)
    plt.figure(figsize=(12, 10))
    sns.heatmap(matrix, cmap="Blues", xticklabels=labels, yticklabels=labels)
    plt.title(f"Confusion matrix - {name}")
    plt.xlabel("Predicted")
    plt.ylabel("Actual")
    plt.xticks(rotation=90)
    plt.tight_layout()
    file_name = name.replace(" ", "_")
    plt.savefig(f"../docs/confusion_matrix_{file_name}.png", dpi=150)
    plt.close()

    with open(f"../docs/classification_report_{file_name}.txt", "w") as report_file:
        report_file.write(classification_report(y_test, predictions, zero_division=0))

    print(results[-1])

with open("../models/model_comparison.json", "w") as out:
    json.dump({
        "dataset": f"{len(labels)} device classes, {len(df):,} flows, 80/20 stratified split ({len(y_test):,} test flows)",
        "models": results,
    }, out, indent=2)

print("Saved models/model_comparison.json and the docs/ files")