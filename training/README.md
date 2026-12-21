# training

How my emotion CNNs were trained (the full training history of the project). v1.3.1: the evaluation
scripts and first evaluation results are in `evaluation\`.

- `train_model.py` … `train_model_v6b.py`, `train_v31.py` - training scripts, oldest first.
- Training logs, curves and later evaluations are in `results/model_v3` … `results/model_v6b`.

Run a script from the **project folder** (not from inside `training\`), for example:

    venv\Scripts\python.exe training\train_model_v6b.py

The scripts read `dataset\` and write models to `models\`. Training again is NOT needed to run the dashboard:
the 14 trained model files are in `models\` and must not be changed (their SHA-256 checksums are tested).
