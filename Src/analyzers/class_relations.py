"""Language-neutral class relation analysis built from Common IR."""

from __future__ import annotations

from dataclasses import dataclass

from Src.analyzers.call_graph import CallEdge, CallGraph
from Src.analyzers.ir import EntityKind, ModuleIR
from Src.analyzers.ir_queries import classes, qualified_name


@dataclass(frozen=True, slots=True)
class ClassRelationEdge:
    caller: str
    callee: str
    relation: str
    count: int = 1


@dataclass(slots=True)
class ClassRelationGraph:
    nodes: set[str]
    edges: list[ClassRelationEdge]

    @property
    def incoming_class_count(self) -> dict[str, int]:
        """Return unique caller-class counts, independent of relation counts."""
        return self.fan_in()

    @property
    def incoming_call_count(self) -> dict[str, int]:
        """Return invocation totals without counting type or inheritance edges."""
        counts = {node: 0 for node in self.nodes}
        for edge in self.edges:
            if edge.relation in {"instantiation", "method_call"}:
                counts[edge.callee] = counts.get(edge.callee, 0) + edge.count
        return counts

    def _plain_graph(self) -> CallGraph:
        pairs = dict.fromkeys((edge.caller, edge.callee) for edge in self.edges)
        return CallGraph([CallEdge(caller, callee) for caller, callee in pairs])

    def fan_in(self) -> dict[str, int]:
        counts = self._plain_graph().fan_in()
        return {node: counts.get(node, 0) for node in self.nodes}

    def fan_out(self) -> dict[str, int]:
        counts = self._plain_graph().fan_out()
        return {node: counts.get(node, 0) for node in self.nodes}

    def cycles(self) -> list[tuple[str, ...]]:
        return self._plain_graph().cycles()


def build_class_relation_graph(module: ModuleIR) -> ClassRelationGraph:
    """Build inheritance and class-use relations without touching language ASTs."""
    class_entities = classes(module)
    known = {qualified_name(entity): entity for entity in class_entities}
    simple: dict[str, list[str]] = {}
    for name in known:
        simple.setdefault(name.rsplit(".", 1)[-1], []).append(name)

    method_names = {
        (entity.parent, entity.name)
        for entity in module.entities
        if entity.kind is EntityKind.METHOD and entity.parent in known
    }

    def normalize_type_name(reference: str) -> str:
        """Remove parser-preserved wrappers around a direct named type reference."""
        value = reference.strip()
        while True:
            value = value.strip()
            if value.startswith("*"):
                value = value[1:]
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                value = value[1:-1]
                continue
            break
        return value

    def resolve(reference: str) -> str | None:
        reference = normalize_type_name(reference)
        if reference in known:
            return reference
        parts = reference.split(".")
        for end in range(len(parts), 0, -1):
            candidate = ".".join(parts[:end])
            if candidate in known:
                return candidate
            matches = simple.get(parts[end - 1], ())
            if len(matches) == 1:
                return matches[0]
        return None

    edges: list[ClassRelationEdge] = []
    edge_positions: dict[tuple[str, str, str], int] = {}
    external_nodes: set[str] = set()

    def add(source: str, target: str, relation: str, count: int = 1) -> None:
        if source == target:
            return
        key = (source, target, relation)
        position = edge_positions.get(key)
        if position is None:
            edge_positions[key] = len(edges)
            edges.append(ClassRelationEdge(source, target, relation, count))
            return
        previous = edges[position]
        edges[position] = ClassRelationEdge(
            source,
            target,
            relation,
            previous.count + count,
        )

    for entity in class_entities:
        source = qualified_name(entity)
        for base in entity.bases:
            target = resolve(base) or base
            if target and target not in known:
                external_nodes.add(target)
            if target:
                add(source, target, "inheritance")

    for entity in module.entities:
        if (
            entity.kind
            not in {EntityKind.METHOD, EntityKind.FIELD, EntityKind.PROPERTY}
            or not entity.parent
        ):
            continue
        if entity.parent not in known:
            continue

        type_names = [type_name for _, type_name in entity.parameter_types]
        if entity.return_type:
            type_names.append(entity.return_type)
        if entity.type_name:
            type_names.append(entity.type_name)
        for type_name in type_names:
            target = resolve(type_name)
            if target:
                add(entity.parent, target, "type_reference")

        if entity.kind is not EntityKind.METHOD:
            continue
        parameter_types = dict(entity.parameter_types)
        for call in entity.call_sequence or entity.calls:
            target = resolve(call)
            called_name = call.rsplit(".", 1)[-1]
            receiver_name, separator, _ = call.rpartition(".")
            receiver_class = resolve(receiver_name) if separator else None
            if receiver_class is None and separator:
                receiver_type = parameter_types.get(receiver_name.split(".", 1)[0])
                receiver_class = resolve(receiver_type) if receiver_type else None
            if target is None:
                target = receiver_class
            target_name = target.rsplit(".", 1)[-1] if target else ""
            declared_method_call = (
                target is not None
                and (target, called_name) in method_names
                and receiver_class == target
            )
            relation = (
                "instantiation"
                if target and called_name == target_name and not declared_method_call
                else "method_call"
            )
            if target:
                add(entity.parent, target, relation)

    return ClassRelationGraph(set(known) | external_nodes, edges)
