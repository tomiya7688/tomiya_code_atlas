from pathlib import Path

from Src.models.config import AtlasConfig
from Src.process.application import ApplicationService, SourceAnalysisRequest
from Src.process.config_service import resolve_config


def test_design_quality_capability_is_enabled_by_default():
    resolved = resolve_config(AtlasConfig())
    assert "design_quality" in resolved.evaluators


def test_application_service_renders_design_quality_markdown(tmp_path: Path):
    source = tmp_path / "sample.py"
    source.write_text(
        "def first(): shared()\ndef second(): shared()\ndef shared(): pass\n",
        encoding="utf-8",
    )

    result = ApplicationService().evaluate_design_quality(
        SourceAnalysisRequest(source, "python"),
        high_fan_in=2,
    )

    assert result.format == "markdown"
    assert "# Design quality report" in result.content
    assert "high-fan-in" in result.content
    assert "shared" in result.content


# {
#   責務: [
#     test_application_service_renders_responsibility_candidates: 既存評価serviceが責務候補をMarkdownへ出すことを確認する
#   ],
#   処理: [
#     1: 複数領域のmethodを持つPython class fixtureを作る,
#     2: 設計品質評価serviceを実行する,
#     3: findingと根拠methodが出力にあることを確認する
#   ],
#   引数: [],
#   戻り値: []
# }
def test_application_service_renders_responsibility_candidates(tmp_path: Path):
    source = tmp_path / "sample.py"
    source.write_text(
        "class ReportService:\n"
        "    def load_source(self): pass\n"
        "    def validate_source(self): pass\n"
        "    def render_report(self): pass\n",
        encoding="utf-8",
    )

    result = ApplicationService().evaluate_design_quality(
        SourceAnalysisRequest(source, "python")
    )

    assert result.format == "markdown"
    assert "responsibility-overload-candidate" in result.content
    assert "ReportService" in result.content
    assert "data_access: load_source" in result.content
