# tests: the automated tests (python -m unittest discover -s tests). They use temporary databases only.
#
# v1.3.0: the portable edition and the public repository leave tests\test_accounts.json out (it holds this laptop's
# account passwords). Without it, the temporary TEST databases get these throwaway passwords instead (the
# portable / public copies of the test files use the same values). They open no real account.
import os

if not os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_accounts.json")):
    os.environ.setdefault("SMART_CLASSROOM_TEACHER_PASSWORD", "tpass4821")
    os.environ.setdefault("SMART_CLASSROOM_ADMIN_PASSWORD", "apass4821")

# True when these tests run inside the PORTABLE edition (it has _portable\ but no .git, scripts\ or full datasets):
# tests about things that exist only in the original project skip there, with a clear reason.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTABLE_EDITION = os.path.isdir(os.path.join(ROOT, "_portable"))

# Without a .env file (portable edition, public repository) the photo-encryption tests would CREATE one in the
# project folder (web/capture_crypto.ensure_key). Give them a throwaway key in memory instead: nothing is written.
if not os.path.exists(os.path.join(ROOT, ".env")) and not os.environ.get("CAPTURE_KEY"):
    import base64
    os.environ["CAPTURE_KEY"] = base64.urlsafe_b64encode(os.urandom(32)).decode()
