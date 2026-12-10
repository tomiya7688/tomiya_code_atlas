from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from Src.process.application import ApplicationService, SourceAnalysisRequest


def test_application_service_generates_python_call_graph():
    with TemporaryDirectory() as folder:
        source = Path(folder) / "sample.py"
        source.write_text(
            "def main():\n    helper()\n\ndef helper():\n    return None\n",
            encoding="utf-8",
        )

        result = ApplicationService().generate_call_graph(
            SourceAnalysisRequest(source, "python")
        )

        assert result.format == "mermaid"
        assert "flowchart" in result.content
        assert "main" in result.content
        assert "helper" in result.content


def test_application_service_generates_responsibility_markdown():
    with TemporaryDirectory() as folder:
        source = Path(folder) / "sample.py"
        source.write_text(
            "class ConfigStore:\n    def load(self):\n        return {}\n",
            encoding="utf-8",
        )

        result = ApplicationService().generate_responsibility_table(
            SourceAnalysisRequest(source, "python")
        )

        assert result.format == "markdown"
        assert "| Class | Responsibility |" in result.content
        assert "ConfigStore" in result.content


def test_application_service_generates_and_saves_partitioned_responsibility_tables():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "sample.py"
        source.write_text(
            "class Repo: pass\nclass Service:\n    def run(self): Repo()\nclass Other: pass\n",
            encoding="utf-8",
        )
        service = ApplicationService()

        result = service.generate_responsibility_tables(
            SourceAnalysisRequest(source, "python")
        )
        paths = service.save_diagram_set(
            root / "output",
            result,
            category="responsibility_tables",
        )

        assert len(result.outputs) == 2
        assert all(output.format == "markdown" for output in result.outputs)
        assert all(path.parent.parent.name == "responsibility_tables" for path in paths)
        assert all(path.parent.name.startswith("series_") for path in paths)
        assert not list((root / "output" / "responsibility_tables").glob("*.md"))
        assert all(path.suffix == ".md" and path.is_file() for path in paths)
        assert "| Class | Responsibility |" in paths[0].read_text(encoding="utf-8")


def test_partitioned_responsibility_markdown_and_csv_are_deterministic(tmp_path):
    source = tmp_path / "sample.py"
    source.write_text(
        """class Shared: pass
class First:
    def run(self): Shared()
class Second:
    def run(self): Shared()
class Isolated: pass
""",
        encoding="utf-8",
    )
    service = ApplicationService()
    request = SourceAnalysisRequest(source, "python")

    for output_format, header in (
        ("markdown", "| Class | Responsibility |"),
        ("csv", "Class,Responsibility"),
    ):
        first = service.generate_responsibility_tables(
            request,
            fan_in_threshold=2,
            output_format=output_format,
        )
        second = service.generate_responsibility_tables(
            request,
            fan_in_threshold=2,
            output_format=output_format,
        )

        first_outputs = tuple(
            (item.name, item.content, item.format, item.relative_dir)
            for item in first.outputs
        )
        second_outputs = tuple(
            (item.name, item.content, item.format, item.relative_dir)
            for item in second.outputs
        )
        assert first_outputs == second_outputs
        assert len(first.outputs) == 4
        assert all(item.format == output_format for item in first.outputs)
        assert all(item.content.splitlines()[0] == header for item in first.outputs)
        assert first.statistics["shared_node_count"] == 1
        shared_tables = [
            item for item in first.outputs if item.name.startswith("shared_")
        ]
        assert len(shared_tables) == 1
        assert "Shared" in shared_tables[0].content


def test_application_service_generates_and_saves_partitioned_class_diagrams():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "sample.py"
        source.write_text(
            "class Helper: pass\nclass Service:\n    def run(self): Helper()\n",
            encoding="utf-8",
        )
        service = ApplicationService()

        result = service.generate_class_diagrams(
            SourceAnalysisRequest(source, "python"),
            fan_in_threshold=3,
        )
        paths = service.save_diagram_set(
            root / "output", result, category="class_diagrams"
        )

        assert result.outputs
        assert all(output.format == "mermaid" for output in result.outputs)
        assert all(path.parent.parent.name == "class_diagrams" for path in paths)
        assert all(path.parent.name.startswith("series_") for path in paths)
        assert not list((root / "output" / "class_diagrams").glob("*.mmd"))
        assert all(path.suffix == ".mmd" and path.is_file() for path in paths)
        assert "classDiagram" in paths[0].read_text(encoding="utf-8")


def test_application_service_generates_and_saves_object_diagrams():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "sample.py"
        source.write_text(
            "class Repo: pass\nclass Service: pass\n\ndef build():\n"
            "    repo = Repo()\n    service = Service(name='api')\n    service.repo = repo\n",
            encoding="utf-8",
        )
        service = ApplicationService()

        result = service.generate_object_diagrams(
            SourceAnalysisRequest(source, "python")
        )
        paths = service.save_diagram_set(
            root / "output", result, category="object_diagrams"
        )

        assert result.outputs
        assert all(output.format == "mermaid" for output in result.outputs)
        assert all(path.parent.parent.name == "object_diagrams" for path in paths)
        assert all(path.parent.name.startswith("series_") for path in paths)
        assert not list((root / "output" / "object_diagrams").glob("*.mmd"))
        assert all(path.suffix == ".mmd" and path.is_file() for path in paths)
        content = paths[0].read_text(encoding="utf-8")
        assert "service : Service" in content
        assert "repo : Repo" in content


def test_application_service_generates_and_saves_sequence_diagrams():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        source = root / "sample.py"
        source.write_text(
            "def main():\n    helper()\n\ndef helper():\n    return None\n",
            encoding="utf-8",
        )
        service = ApplicationService()

        result = service.generate_sequence_diagrams(
            SourceAnalysisRequest(source, "python"),
            max_depth=4,
        )
        paths = service.save_diagram_set(
            root / "output", result, category="sequence_diagrams"
        )

        assert result.outputs
        assert all(output.format == "mermaid" for output in result.outputs)
        assert all(path.parent.parent.name == "sequence_diagrams" for path in paths)
        assert all(path.parent.name.startswith("series_") for path in paths)
        assert not list((root / "output" / "sequence_diagrams").glob("*.mmd"))
        assert all(path.suffix == ".mmd" and path.is_file() for path in paths)
        assert "sequenceDiagram" in paths[0].read_text(encoding="utf-8")


def test_python_only_analysis_rejects_other_languages():
    with TemporaryDirectory() as folder:
        source = Path(folder) / "sample.cs"
        source.write_text("class Sample {}", encoding="utf-8")

        with pytest.raises(ValueError, match="Python"):
            ApplicationService().generate_call_graph(
                SourceAnalysisRequest(source, "csharp")
            )
