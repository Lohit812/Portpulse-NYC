import copy
from pathlib import Path

import pytest
import yaml
from streamlit.testing.v1 import AppTest

from portpulse.config import REPO_ROOT

REAL_REPORT_PAGES = {"7_Evidence_tiers.py", "8_Empirical_findings.py"}
PAGES = ["Home.py"] + sorted(p.name for p in (REPO_ROOT / "app" / "pages").glob("*.py"))


@pytest.fixture(scope="module")
def app_env(demo_run, tmp_path_factory, monkeypatch_module):
    raw = copy.deepcopy(dict(demo_run))
    raw["root"] = str(demo_run.root)
    path = tmp_path_factory.mktemp("cfg") / "demo_small.yaml"
    path.write_text(yaml.safe_dump(raw))
    monkeypatch_module.setenv("PORTPULSE_CONFIG", str(path))
    monkeypatch_module.syspath_prepend(str(REPO_ROOT / "app"))
    return path


@pytest.fixture(scope="module")
def monkeypatch_module():
    mp = pytest.MonkeyPatch()
    yield mp
    mp.undo()


@pytest.mark.parametrize("name", PAGES)
def test_page_renders_and_declares_synthetic_data(app_env, name):
    file = REPO_ROOT / "app" / (name if name == "Home.py" else Path("pages") / name)
    at = AppTest.from_file(str(file), default_timeout=120).run()
    assert not at.exception, [e.value for e in at.exception]
    if name in REAL_REPORT_PAGES:
        assert any("NOT THE SYNTHETIC DEMO" in e.value and "AIS-inferred" in e.value for e in at.error), \
            "real-report pages must say they are not the demo and that measurements are AIS-inferred"
    else:
        assert any("SYNTHETIC" in e.value for e in at.error), "page must carry the synthetic-data banner"


def test_empirical_findings_page_shows_saved_2023_results_with_labels(app_env):
    at = AppTest.from_file(str(REPO_ROOT / "app/pages/8_Empirical_findings.py"), default_timeout=120).run()
    assert not at.exception
    assert any(m.value == "2.28 h" for m in at.metric), [m.value for m in at.metric]
    assert any("Dwell prediction was not performed" in w.value for w in at.warning)
    assert any("No learned model beat the global-median baseline" in i.value for i in at.info)
    text = " ".join(md.value for md in at.markdown)
    assert "not** a fully evidence-verified vessel identity" in text
