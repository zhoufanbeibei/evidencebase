import runpy
from pathlib import Path


def test_saved_lesson_distinguishes_documents_from_blocks(capsys):
    script = Path(__file__).resolve().parents[1] / "scripts/first_lesson.py"
    runpy.run_path(str(script), run_name="__main__")
    output = capsys.readouterr().out
    rows = [line.split() for line in output.splitlines() if line.endswith("%")]
    assert rows == [[str(i), str(int(i > 1)), recall, "0%"]
                    for i, recall in enumerate(["0%", "50%", "50%", "100%", "100%"], 1)]
    assert "eng007" in output and "知识库中没有足够证据" in output
