import os
import tempfile
from pathlib import Path

TEST_DIR = Path(tempfile.mkdtemp(prefix="karaoke-tests-"))
os.environ["KARAOKE_BIND_HOST"] = "testserver"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DIR / 'test.db'}"
os.environ["STORAGE_DIR"] = str(TEST_DIR / "storage")
