"""Every test run uses a throw-away data folder, never the real data/ (sites, fixes, keys)."""
import os
import tempfile

os.environ["ISIGMA_DATA_DIR"] = tempfile.mkdtemp(prefix="isigma-test-")
# keep the fix loops fast; tests that need the real browser switch it on for themselves
os.environ["ISIGMA_BROWSER_CHECKS"] = "false"
# accounts are tested in test_accounts.py; everywhere else the API acts as the single owner, as before 2.2
os.environ["ISIGMA_LOGIN"] = "false"
