"""Every test run uses a throw-away data folder, never the real data/ (sites, fixes, keys)."""
import os
import tempfile

os.environ["ISIGMA_DATA_DIR"] = tempfile.mkdtemp(prefix="isigma-test-")
