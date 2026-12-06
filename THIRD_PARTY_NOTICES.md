# Third-party notices

This project uses the following third-party datasets, models and software. Each one remains under its own licence or
terms of use. **No dataset images are included in this repository.**

## Datasets (used for training and evaluation; not redistributed)

| Dataset | Use in this project | Citation / terms |
|---|---|---|
| **FER2013** | Training of the base CNN (v3) and evaluation | I. J. Goodfellow et al., "Challenges in Representation Learning: A report on three machine learning contests," *ICONIP 2013*. Distributed via Kaggle under its own terms. |
| **FER+** | New labels for the FER2013 images (not new images); training and evaluation of the fine-tuned models | E. Barsoum, C. Zhang, C. Canton Ferrer and Z. Zhang, "Training Deep Networks for Facial Expression Recognition with Crowd-Sourced Label Distribution," *ACM ICMI 2016*. Labels: github.com/microsoft/FERPlus (MIT licence). |
| **RAF-DB** | Fine-tuning and cross-dataset evaluation (numbers only) | S. Li, W. Deng and J. Du, "Reliable Crowdsourcing and Deep Locality-Preserving Learning for Expression Recognition in the Wild," *CVPR 2017*; S. Li and W. Deng, *IEEE Transactions on Image Processing*, 2019. Academic, non-commercial research use only. |
| **KDEF** | Fine-tuning and evaluation of head-turn and side-face performance (numbers only) | D. Lundqvist, A. Flykt and A. Öhman, *The Karolinska Directed Emotional Faces – KDEF*, Karolinska Institutet, 1998. Non-commercial research use only. |

Models trained on RAF-DB and KDEF are therefore **not** published in this repository.

## Models and detectors

| Component | Licence / source |
|---|---|
| `haarcascade_frontalface_default.xml` (included) | OpenCV, created by Rainer Lienhart. Intel License Agreement for Open Source Computer Vision Library (BSD-style); the full licence text is inside the file. Method: P. Viola and M. Jones, *CVPR 2001*. |
| YuNet face detector (`face_detection_yunet.onnx`, download separately) | OpenCV Zoo, MIT licence. W. Wu, H. Peng and S. Yu, "YuNet: A Tiny Millisecond-level Face Detector," *Machine Intelligence Research*, 2023. |
| Grad-CAM (offline analysis tool) | Method: R. R. Selvaraju et al., "Grad-CAM: Visual Explanations from Deep Networks via Gradient-based Localization," *ICCV 2017*. |

## Software libraries

See `requirements.txt`: TensorFlow (Apache 2.0), OpenCV (Apache 2.0), NumPy (BSD), scikit-learn (BSD), Matplotlib
(PSF-based), Flask and Werkzeug (BSD-3-Clause), bcrypt (Apache 2.0), cryptography (Apache 2.0 / BSD), psutil (BSD),
python-dotenv (BSD), qrcode (BSD), Waitress (ZPL 2.1), ONNX / ONNX Runtime / tf2onnx (Apache 2.0 / MIT). Optional
online AI client libraries (`google-genai`, `anthropic`) are used only when an API key is configured.

## Fonts (bundled, so the dashboard works offline)

| Font | Licence |
|---|---|
| DM Sans (`web/static/fonts/dmsans-*.woff2`) | SIL Open Font License 1.1, Copyright 2014 The DM Sans Project Authors - `web/static/fonts/OFL-DMSans.txt` |
| Noto Sans Arabic (`web/static/fonts/notosansarabic-*.woff2`) | SIL Open Font License 1.1, Copyright 2022 The Noto Project Authors - `web/static/fonts/OFL-NotoSansArabic.txt` |
