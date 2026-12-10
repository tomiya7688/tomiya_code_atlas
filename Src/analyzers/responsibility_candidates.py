"""Deterministic responsibility candidates derived from language-neutral IR."""

from __future__ import annotations

import re
from collections import defaultdict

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
#     1: 大文字境界を空白へ変換する,
#     2: 英数字以外で分割する,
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
    separated = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", method_name)
    separated = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", separated)
    tokens = re.findall(r"[A-Za-z0-9]+", separated)
    return tokens[0].lower() if tokens else ""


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

    classes_by_name: dict[str, list[CodeEntity]] = defaultdict(list)
    for entity in module.entities:
        if entity.kind is EntityKind.CLASS:
            classes_by_name[qualified_name(entity)].append(entity)

    methods_by_class: dict[tuple[str, int], list[tuple[str, str]]] = defaultdict(list)
    # Parser固有情報ではなく、Common IRのmethod名とownerだけを分類根拠にする。
    for entity in module.entities:
        if entity.kind != EntityKind.METHOD or entity.parent is None:
            continue
        domain = _ACTION_DOMAINS.get(_first_name_token(entity.name))
        if domain is not None:
            owner = next(
                (
                    class_entity
                    for class_entity in classes_by_name.get(entity.parent, ())
                    if class_entity.line <= entity.line <= class_entity.end_line
                ),
                None,
            )
            if owner is not None:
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
