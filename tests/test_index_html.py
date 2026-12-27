import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
HTML = (ROOT / "index.html").read_text(encoding="utf-8")


def test_every_app_file_is_loaded_by_stlite():
    listed = set(re.findall(r'"([\w/]+\.py)"', HTML))
    sources = [*ROOT.glob("*.py"), *ROOT.glob("ride/**/*.py")]
    expected = {path.relative_to(ROOT).as_posix() for path in sources}
    assert listed == expected


def test_fitdecode_version_matches_requirements():
    pinned = re.search(r"fitdecode==[\d.]+", (ROOT / "requirements.txt").read_text(encoding="utf-8"))
    assert pinned.group() in HTML


def test_connections_are_limited_to_package_servers():
    allowed = re.search(r'content="connect-src ([^"]+)"', HTML).group(1).split()
    assert set(allowed) == {
        "'self'",
        "blob:",
        "data:",
        "https://cdn.jsdelivr.net",
        "https://pypi.org",
        "https://files.pythonhosted.org",
    }
