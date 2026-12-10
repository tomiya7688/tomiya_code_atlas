import pytest

from Src.analyzers.responsibility_candidates import _first_name_token
from Src.evaluators.design_quality import (
    DesignQualityThresholds,
    evaluate_design_quality,
)
from Src.languages.python import PythonLanguageAdapter
from Src.renderers.design_quality_markdown import render_design_quality_markdown


@pytest.mark.parametrize(
    ("method_name", "expected"),
    [
        ("load_source", "load"),
        ("loadSource", "load"),
        ("HTTPResponse", "http"),
        ("_validateInput", "validate"),
        ("---", ""),
    ],
)
def test_first_name_token_preserves_snake_camel_and_acronym_prefixes(
    method_name, expected
):
    assert _first_name_token(method_name) == expected


def _report(source: str, **thresholds):
    module = PythonLanguageAdapter().parse(source)
    return evaluate_design_quality(
        module, thresholds=DesignQualityThresholds(**thresholds)
    )


def test_design_quality_reports_call_cycle_with_evidence():
    report = _report(
        """
def a(): b()
def b(): a()
""",
        high_fan_in=10,
        high_fan_out=10,
        large_series=10,
    )

    finding = next(item for item in report.findings if item.code == "call-cycle")
    assert finding.severity == "warning"
    assert "a" in finding.subject and "b" in finding.subject
    assert "cycle" in finding.interpretation.lower()
    assert any(
        metric.name == "cycle_count" and metric.value == 1 for metric in report.metrics
    )


def test_high_fan_in_is_informational_and_explains_legitimate_hubs():
    report = _report(
        """
def first(): shared()
def second(): shared()
def third(): shared()
def shared(): pass
""",
        high_fan_in=3,
        high_fan_out=10,
        large_series=10,
    )

    finding = next(
        item
        for item in report.findings
        if item.code == "high-fan-in" and item.subject == "shared"
    )
    assert finding.severity == "info"
    assert "fan-in = 3" in finding.evidence
    assert "Logging" in finding.note


def test_high_fan_out_and_large_partition_are_warnings():
    report = _report(
        """
def main():
    one()
    two()
    three()
def one(): pass
def two(): pass
def three(): pass
""",
        high_fan_in=10,
        high_fan_out=3,
        large_series=4,
    )

    codes = {item.code for item in report.findings}
    assert "high-fan-out" in codes
    assert "large-series" in codes


def test_multiple_responsibility_domains_are_reported_as_review_candidates():
    report = _report(
        """
class ReportService:
    def load_source(self): pass
    def validate_source(self): pass
    def render_report(self): pass
""",
        high_fan_in=10,
        high_fan_out=10,
        large_series=10,
    )

    finding = next(
        item
        for item in report.findings
        if item.code == "responsibility-overload-candidate"
    )
    assert "ReportService" in finding.subject
    assert "line 2" in finding.subject
    assert finding.severity == "info"
    assert "data_access: load_source" in finding.evidence
    assert "presentation: render_report" in finding.evidence
    assert "validation: validate_source" in finding.evidence
    assert "method names only" in finding.note


def test_one_responsibility_domain_does_not_create_a_candidate():
    report = _report(
        """
class ConfigStore:
    def load_config(self): pass
    def save_config(self): pass
""",
        high_fan_in=10,
        high_fan_out=10,
        large_series=10,
    )

    assert not any(
        item.code == "responsibility-overload-candidate" for item in report.findings
    )


def test_same_named_class_declarations_keep_responsibility_evidence_separate():
    report = _report(
        """
class Processor:
    def load_data(self): pass
    def save_data(self): pass

class Processor:
    def validate_input(self): pass
    def render_output(self): pass
""",
        high_fan_in=10,
        high_fan_out=10,
        large_series=10,
    )

    finding = next(
        item
        for item in report.findings
        if item.code == "responsibility-overload-candidate"
    )
    assert "line 6" in finding.subject
    assert "validate_input" in finding.evidence
    assert "render_output" in finding.evidence
    assert "load_data" not in finding.evidence


def test_responsibility_domain_threshold_requires_multiple_domains():
    module = PythonLanguageAdapter().parse("")

    with pytest.raises(ValueError, match="responsibility_domains must be >= 2"):
        evaluate_design_quality(
            module,
            thresholds=DesignQualityThresholds(responsibility_domains=1),
        )


def test_markdown_renderer_includes_metrics_findings_and_notes():
    report = _report(
        """
def one(): shared()
def two(): shared()
def shared(): pass
""",
        high_fan_in=2,
        high_fan_out=10,
        large_series=10,
    )
    rendered = render_design_quality_markdown(report)

    assert rendered.startswith("# Design quality report\n")
    assert "## Metrics" in rendered
    assert "## Findings" in rendered
    assert "high-fan-in" in rendered
    assert "Evidence:" in rendered
    assert "Note:" in rendered
