import re
from pathlib import Path

NEXT = Path(__file__).parent.parent / "next"
HTML = (NEXT / "index.html").read_text(encoding="utf-8")


def test_every_module_is_preloaded():
    listed = re.findall(r'rel="modulepreload" href="([^"]+)"', HTML)
    modules = {path.relative_to(NEXT).as_posix() for path in NEXT.rglob("*.js")}
    assert sorted(listed) == sorted(modules - {"app.js"})


def test_nothing_can_be_sent_or_loaded_from_outside():
    policy = re.search(r'Content-Security-Policy"\s+content="([^"]+)"', HTML).group(1)
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))
    # connect-src가 따로 없으므로 default-src가 막는다
    assert rules["default-src"] == "'none'"
    assert set(rules) == {"default-src", "script-src", "style-src", "img-src", "base-uri", "form-action"}
    assert rules["script-src"] == rules["style-src"] == "'self'"
    assert rules["img-src"] == "data:"
    for path in NEXT.rglob("*.js"):
        assert not re.findall(r"\bfetch\(|XMLHttpRequest|sendBeacon|localStorage|indexedDB", path.read_text(encoding="utf-8")), path
