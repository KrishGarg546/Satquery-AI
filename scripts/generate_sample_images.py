"""(Re)generate the two synthetic sample scenes in data/samples (also happens automatically at startup)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.services.samples import ensure_samples  # noqa: E402

for s in ensure_samples(get_settings()):
    print(s["name"], "-", s["description"])
