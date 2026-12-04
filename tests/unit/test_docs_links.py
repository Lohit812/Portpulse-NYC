"""Release QA: Markdown links, anchors and referenced report paths resolve (scripts/check_links.py)."""

import importlib.util

from portpulse.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("check_links", REPO_ROOT / "scripts/check_links.py")
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)


def test_no_broken_links_or_missing_referenced_artifacts():
    assert cl.check() == []


def test_checker_detects_a_broken_link_and_a_missing_anchor(tmp_path, monkeypatch):
    (tmp_path / "a.md").write_text("# Title\n\n[ok](b.md#real-heading) [bad](missing.md) [anchor](b.md#nope)\n")
    (tmp_path / "b.md").write_text("## Real heading\n")
    monkeypatch.setattr(cl, "ROOT", tmp_path)
    probs = cl.check()
    assert any("broken link -> missing.md" in p for p in probs)
    assert any("missing anchor -> b.md#nope" in p for p in probs)
    assert not any("real-heading" in p for p in probs)
