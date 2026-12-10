"""Deterministic responsibility candidates derived from language-neutral IR."""

from __future__ import annotations

from collections import defaultdict
from heapq import heappop, heappush

from Src.analyzers.ir import CodeEntity, EntityKind, ModuleIR
from Src.analyzers.ir_queries import qualified_name
from Src.models.responsibility import (
    ResponsibilityCandidate,
    ResponsibilityDomainEvidence,
)

_ACTION_DOMAINS = {
    "calculate": "transformation",
    "check": "validation",
    "compute": "transformation",
    "convert": "transformation",
    "delete": "data_access",
    "display": "presentation",
    "ensure": "validation",
    "fetch": "data_access",
    "format": "presentation",
    "load": "data_access",
    "parse": "transformation",
    "persist": "data_access",
    "print": "presentation",
    "query": "data_access",
    "read": "data_access",
    "render": "presentation",
    "save": "data_access",
    "show": "presentation",
    "store": "data_access",
    "transform": "transformation",
    "validate": "validation",
    "verify": "validation",
    "write": "data_access",
}


# {
#   責務: [
#     _first_name_token: snake_caseやcamelCaseの先頭操作語を返す
#   ],
#   処理: [
#     1: 最初のASCII英数字の連続区間を見つける,
#     2: 先頭からcamelCaseまたはacronymの境界まで走査する,
#     3: 先頭tokenを小文字で返す
#   ],
#   引数: [
#     method_name: Common IRにあるメソッド名
#   ],
#   戻り値: [
#     token: 操作語。名前を分割できない場合は空文字
#   ]
# }
def _first_name_token(method_name: str) -> str:
    name_length = len(method_name)
    start = 0
    while start < name_length and not (
        "A" <= method_name[start] <= "Z"
        or "a" <= method_name[start] <= "z"
        or "0" <= method_name[start] <= "9"
    ):
        start += 1
    if start == name_length:
        return ""

    end = start + 1
    while end < name_length:
        character = method_name[end]
        if not (
            "A" <= character <= "Z"
            or "a" <= character <= "z"
            or "0" <= character <= "9"
        ):
            break
        previous = method_name[end - 1]
        next_character = method_name[end + 1] if end + 1 < name_length else ""
        camel_boundary = "A" <= character <= "Z" and (
            "a" <= previous <= "z" or "0" <= previous <= "9"
        )
        acronym_boundary = (
            "A" <= character <= "Z"
            and "A" <= previous <= "Z"
            and "a" <= next_character <= "z"
        )
        if camel_boundary or acronym_boundary:
            break
        end += 1
    return method_name[start:end].lower()


# {
#   責務: [
#     detect_responsibility_candidates: Common IRのメソッド名から複数責務領域のクラス候補を返す
#   ],
#   処理: [
#     1: class methodだけをqualified nameごとに集約する,
#     2: 既知の先頭操作語を責務領域へ分類する,
#     3: 指定数以上の領域があるクラスに根拠を付ける
#   ],
#   引数: [
#     module: 言語adapterが生成したCommon IR,
#     minimum_domains: 候補として返す責務領域数の最小値
#   ],
#   戻り値: [
#     candidates: クラス名と領域別の根拠を持つ候補一覧
#   ]
# }
def detect_responsibility_candidates(
    module: ModuleIR,
    *,
    minimum_domains: int = 2,
) -> tuple[ResponsibilityCandidate, ...]:
    if minimum_domains < 2:
        raise ValueError("minimum_domains must be >= 2")

    class_entries: dict[str, list[tuple[int, CodeEntity]]] = defaultdict(list)
    method_entries: list[tuple[int, int, CodeEntity]] = []
    for index, entity in enumerate(module.entities):
        if entity.kind is EntityKind.CLASS:
            class_entries[qualified_name(entity)].append((index, entity))
        elif entity.kind is EntityKind.METHOD and entity.parent is not None:
            method_entries.append((entity.line, index, entity))

    methods_by_class: dict[tuple[str, int], list[tuple[str, str]]] = defaultdict(list)
    # Parser固有情報ではなく、Common IRのmethod名とownerだけを分類根拠にする。
    ordered_classes = sorted(
        (
            (class_entity.line, index, class_name, class_entity)
            for class_name, entries in class_entries.items()
            for index, class_entity in entries
        ),
        key=lambda item: (item[0], item[1]),
    )
    # 開始行順にactive classを追加し、宣言順heapの先頭からownerを選ぶ。
    active_classes: dict[str, list[tuple[int, int, CodeEntity]]] = defaultdict(list)
    next_class = 0
    for line, _, entity in sorted(method_entries, key=lambda item: (item[0], item[1])):
        while (
            next_class < len(ordered_classes) and ordered_classes[next_class][0] <= line
        ):
            _, class_index, class_name, class_entity = ordered_classes[next_class]
            heappush(
                active_classes[class_name],
                (class_index, class_entity.end_line, class_entity),
            )
            next_class += 1
        domain = _ACTION_DOMAINS.get(_first_name_token(entity.name))
        if domain is not None:
            owners = active_classes.get(entity.parent, [])
            while owners and owners[0][1] < line:
                heappop(owners)
            if owners:
                owner = owners[0][2]
                class_identity = (qualified_name(owner), owner.line)
                methods_by_class[class_identity].append((domain, entity.name))

    candidates: list[ResponsibilityCandidate] = []
    # 宣言行で同名classを区別し、method名の重複を除いて根拠を安定させる。
    for (class_name, class_line), classified_methods in sorted(
        methods_by_class.items()
    ):
        methods_by_domain: dict[str, set[str]] = defaultdict(set)
        for domain, method_name in classified_methods:
            methods_by_domain[domain].add(method_name)
        if len(methods_by_domain) < minimum_domains:
            continue
        evidence = tuple(
            ResponsibilityDomainEvidence(domain, tuple(sorted(methods)))
            for domain, methods in sorted(methods_by_domain.items())
        )
        candidates.append(ResponsibilityCandidate(class_name, class_line, evidence))
    return tuple(candidates)
