import pytest

from portpulse.pipeline import run_all
from tests.conftest import make_small_cfg


@pytest.fixture(scope="session")
def demo_run(tmp_path_factory, demo_cfg_template):
    """The full pipeline on a 45-day synthetic window (runs once per test session)."""
    cfg = make_small_cfg(tmp_path_factory.mktemp("demo"), demo_cfg_template)
    run_all(cfg)
    return cfg


@pytest.fixture
def pilot_cfg(tmp_path):
    """Real-data-mode configuration over a fabricated MarineCadastre-layout fixture (MID 999 MMSIs)."""
    from tests.integration.real_fixture import make_pilot_cfg
    return make_pilot_cfg(tmp_path)
