from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "generate_slo",
    ROOT / "scripts" / "generate_slo.py",
)
assert SPEC is not None and SPEC.loader is not None
GENERATOR = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = GENERATOR
SPEC.loader.exec_module(GENERATOR)


def test_generated_rules_cover_all_error_budget_burn_windows() -> None:
    content = GENERATOR.render(GENERATOR.load_spec(ROOT / "slo" / "preferences.json"))
    assert "slo:customer_preferences:burn_rate:5m" in content
    assert "slo:customer_preferences:burn_rate:1h" in content
    assert "slo:customer_preferences:burn_rate:30m" in content
    assert "slo:customer_preferences:burn_rate:6h" in content
    assert "slo:customer_preferences:burn_rate:3d" in content
    assert "MoramangPreferencesFastBurn" in content
    assert "MoramangPreferencesSlowBurn" in content
    assert 'le="0.4"' in content


def test_cli_check_detects_stale_generated_rules(tmp_path: Path) -> None:
    spec = ROOT / "slo" / "preferences.json"
    output = tmp_path / "rules.yml"
    output.write_text("stale", encoding="utf-8")
    assert GENERATOR.check_generated(spec, output) is False
    assert GENERATOR.check_generated(spec, output, write=True) is True
    assert output.read_text(encoding="utf-8") == GENERATOR.render(GENERATOR.load_spec(spec))
