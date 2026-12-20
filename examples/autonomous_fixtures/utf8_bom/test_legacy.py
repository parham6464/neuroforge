from pathlib import Path
from legacy import answer


def test_answer():
    assert answer() == 42


def test_utf8_without_bom():
    assert not Path('legacy.py').read_bytes().startswith(b'\xef\xbb\xbf')
