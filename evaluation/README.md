# evaluation

How well my emotion CNNs work (v1.3.1: moved here from `training\`, files unchanged except their output paths).

- `evaluate_model.py`, `evaluate_v3.py`, `check_v3.py` - evaluation scripts (accuracy, precision, recall, F1,
  confusion matrix).
- `evaluation_report.txt`, `evaluation_report_v2.txt`, `confusion_matrix*.png` - the first evaluation results.
- Later evaluations (overlap-removed test sets, RAF-DB, KDEF, speed) are in `results\` - the AI Model page reads
  them from there and shows their file names as sources, so they stay where they are.

Run a script from the **project folder**, for example:

    venv\Scripts\python.exe evaluation\evaluate_model.py
