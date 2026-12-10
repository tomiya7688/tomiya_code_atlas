from Src.analyzers.class_relations import build_class_relation_graph
from Src.analyzers.ir import Visibility
from Src.analyzers.ir_queries import qualified_name
from Src.generators.class_diagram import ClassDiagramOptions, build_class_diagram_bundle
from Src.languages.python import PythonLanguageAdapter
from Src.renderers.mermaid_class_diagram import render_class_diagram


def _module(source: str):
    return PythonLanguageAdapter().parse(source)


def test_python_adapter_normalizes_bases_and_visibility():
    module = _module(
        """
class Base: pass
class _Child(Base):
    def public(self): pass
    def _protected(self): pass
    def __private(self): pass
"""
    )
    by_name = {qualified_name(entity): entity for entity in module.entities}

    assert by_name["_Child"].bases == ("Base",)
    assert by_name["_Child"].visibility is Visibility.PROTECTED
    assert by_name["_Child.public"].visibility is Visibility.PUBLIC
    assert by_name["_Child._protected"].visibility is Visibility.PROTECTED
    assert by_name["_Child.__private"].visibility is Visibility.PRIVATE


def test_class_relation_graph_collects_inheritance_and_instantiation():
    graph = build_class_relation_graph(
        _module(
            """
class Base: pass
class Helper: pass
class Service(Base):
    def run(self):
        Helper()
"""
        )
    )

    assert {(edge.caller, edge.callee, edge.relation) for edge in graph.edges} == {
        ("Service", "Base", "inheritance"),
        ("Service", "Helper", "instantiation"),
    }


def test_class_relation_graph_separates_incoming_classes_from_call_totals():
    graph = build_class_relation_graph(
        _module(
            """
class Base: pass
class Dependency: pass
class Service(Base):
    def run(self, dependency: Dependency) -> Base:
        Dependency()
        Dependency.load()
        Dependency.load()
        dependency.load()
"""
        )
    )

    assert graph.incoming_class_count["Dependency"] == 1
    assert graph.incoming_call_count["Dependency"] == 4
    assert graph.incoming_class_count["Base"] == 1
    assert graph.incoming_call_count["Base"] == 0
    assert {(edge.caller, edge.callee, edge.relation) for edge in graph.edges} == {
        ("Service", "Base", "inheritance"),
        ("Service", "Base", "type_reference"),
        ("Service", "Dependency", "type_reference"),
        ("Service", "Dependency", "instantiation"),
        ("Service", "Dependency", "method_call"),
    }
    dependency_calls = next(
        edge
        for edge in graph.edges
        if edge.callee == "Dependency" and edge.relation == "method_call"
    )
    assert dependency_calls.count == 3


def test_class_relation_graph_normalizes_wrapped_types_and_same_named_methods():
    graph = build_class_relation_graph(
        _module(
            """
class Dependency:
    def Dependency(self): pass
class Service:
    def run(self, pointer: Dependency, forward: '* *Dependency'):
        Dependency()
        Dependency.Dependency()
        pointer.Dependency()
        module.Dependency()
"""
        )
    )

    edges = {(edge.callee, edge.relation, edge.count) for edge in graph.edges}
    assert ("Dependency", "type_reference", 2) in edges
    assert ("Dependency", "instantiation", 2) in edges
    assert ("Dependency", "method_call", 2) in edges
    assert graph.fan_out()["Service"] == 1
    assert graph.incoming_call_count["Dependency"] == 4


def test_class_diagram_uses_shared_partition_for_high_fan_in_class():
    bundle = build_class_diagram_bundle(
        _module(
            """
class Shared: pass
class First:
    def run(self): Shared()
class Second:
    def run(self): Shared()
"""
        ),
        fan_in_threshold=2,
    )

    assert bundle.statistics["shared_node_count"] == 1
    shared = next(
        diagram
        for diagram in bundle.diagrams
        if diagram.name.startswith("shared_") and diagram.name.endswith("_Shared")
    )
    assert {node.name for node in shared.nodes} == {"First", "Second", "Shared"}
    assert {(relation.source, relation.target) for relation in shared.relations} == {
        ("First", "Shared"),
        ("Second", "Shared"),
    }


def test_visibility_options_filter_members_before_rendering():
    bundle = build_class_diagram_bundle(
        _module(
            """
class Service:
    def public(self): pass
    def _protected(self): pass
    def __private(self): pass
"""
        ),
        options=ClassDiagramOptions(
            include_public=True,
            include_protected=False,
            include_private=False,
        ),
    )
    rendered = render_class_diagram(bundle.diagrams[0])

    assert "+public(self)" in rendered
    assert "_protected" not in rendered
    assert "__private" not in rendered


def test_mermaid_renderer_draws_inheritance_without_owning_partition_logic():
    bundle = build_class_diagram_bundle(
        _module(
            """
class Base: pass
class Child(Base): pass
"""
        )
    )

    rendered = render_class_diagram(bundle.diagrams[0])
    assert rendered.startswith("classDiagram\n")
    assert "<|--" in rendered
    assert '"Base"' in rendered
    assert '"Child"' in rendered


def test_mermaid_renderer_preserves_class_relation_kinds():
    bundle = build_class_diagram_bundle(
        _module(
            """
class Dependency: pass
class Service:
    def run(self, dependency: Dependency) -> Dependency:
        Dependency()
        Dependency.load()
"""
        )
    )

    rendered = render_class_diagram(bundle.diagrams[0])

    assert ": typed as" in rendered
    assert ": creates" in rendered
    assert ": calls" in rendered


def test_class_diagram_use_filter_keeps_only_inheritance_when_disabled():
    bundle = build_class_diagram_bundle(
        _module(
            """
class Base: pass
class Dependency: pass
class Service(Base):
    def run(self, dependency: Dependency) -> Base:
        Dependency()
        Dependency.load()
"""
        ),
        options=ClassDiagramOptions(include_uses=False),
    )

    relations = {
        relation.kind for diagram in bundle.diagrams for relation in diagram.relations
    }

    assert relations == {"inheritance"}
