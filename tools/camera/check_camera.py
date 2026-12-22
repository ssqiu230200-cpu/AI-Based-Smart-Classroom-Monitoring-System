# ============================================================
# SMART CLASSROOM - Which cameras work on this computer?
# Tries camera numbers 0-3 with two Windows camera systems (DirectShow and
# Media Foundation) and reads one picture from each. The picture is only
# checked in memory and thrown away - nothing is saved.
#
#   python tools\camera\check_camera.py
# ============================================================

import os
import time

import cv2

BACKENDS = {"DirectShow (CAP_DSHOW)": cv2.CAP_DSHOW, "Media Foundation (CAP_MSMF)": cv2.CAP_MSMF}


def try_camera(index, backend):
    start = time.time()
    camera = cv2.VideoCapture(index, backend)
    try:
        if not camera.isOpened():
            return "cannot open"
        ok, frame = camera.read()
        if not ok or frame is None:
            return "opens, but gives no picture (busy or blocked?)"
        height, width = frame.shape[:2]
        brightness = frame.mean()
        note = " - picture is completely dark (lens cover or privacy shutter?)" if brightness < 5 else ""
        return f"WORKS: {width}x{height}, opened in {time.time() - start:.1f} s{note}"
    finally:
        camera.release()


def windows_camera_permission():
    """Reads the Windows privacy switches for the camera (Settings > Privacy & security > Camera)."""
    if os.name != "nt":
        return None
    import winreg
    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"
    result = {}
    for name, path in [("Camera access (this user)", base), ("Let desktop apps access your camera", base + r"\NonPackaged")]:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                result[name] = winreg.QueryValueEx(key, "Value")[0]
        except OSError:
            result[name] = "not set (normally means allowed)"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as key:
            result["Camera access (whole computer)"] = winreg.QueryValueEx(key, "Value")[0]
    except OSError:
        result["Camera access (whole computer)"] = "not set (normally means allowed)"
    return result


def main():
    print("Windows privacy settings for the camera:")
    for name, value in (windows_camera_permission() or {}).items():
        warning = "   <-- must be Allow" if value == "Deny" else ""
        print(f"  {name}: {value}{warning}")

    print("\nTrying cameras 0-3 (this can take a few seconds each):")
    working = []
    for index in range(4):
        for name, backend in BACKENDS.items():
            result = try_camera(index, backend)
            print(f"  Camera {index} with {name}: {result}")
            if result.startswith("WORKS"):
                working.append(index)

    print()
    if working:
        print(f"Working camera number(s): {sorted(set(working))}. Choose one on the Settings page.")
    else:
        print("No working camera found. Check:")
        print("  1. Windows Settings > Privacy & security > Camera: 'Camera access' ON and")
        print("     'Let desktop apps access your camera' ON.")
        print("  2. Close Zoom, Teams, the Windows Camera app and any other dashboard window.")
        print("  3. A camera cover / privacy shutter or a keyboard camera key (some laptops have F8/F10).")
        print("  4. USB camera: try another USB port. Device Manager > Cameras: no yellow warning sign.")
        print("Meanwhile you can use a video file or demo mode (Settings page, Camera).")


if __name__ == "__main__":
    main()
