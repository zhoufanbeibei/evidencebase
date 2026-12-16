import importlib.util
from pathlib import Path


def test_ui_module_is_importable() -> None:
    module_path = Path("src/evidencebase/ui.py")
    assert module_path.exists()
    assert importlib.util.spec_from_file_location("evidencebase.ui", module_path)
