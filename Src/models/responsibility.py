"""Renderer-neutral class responsibility table models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ResponsibilityRow:
    class_name: str
    responsibility: str


@dataclass(frozen=True, slots=True)
class ResponsibilityTable:
    name: str
    rows: tuple[ResponsibilityRow, ...]


# {
#   責務: [
#     ResponsibilityDomainEvidence: 責務候補を判断した操作領域と根拠メソッドを保持する
#   ],
#   フィールド: [
#     domain: Common IRの操作名から分類した領域,
#     methods: その領域へ分類したメソッド名
#   ]
# }
@dataclass(frozen=True, slots=True)
class ResponsibilityDomainEvidence:
    domain: str
    methods: tuple[str, ...]


# {
#   責務: [
#     ResponsibilityCandidate: 複数領域の根拠が見つかったクラス候補を保持する
#   ],
#   フィールド: [
#     class_name: 候補となったクラスのqualified name,
#     line: 同名クラスを区別する宣言行,
#     evidence: 責務領域ごとの根拠
#   ]
# }
@dataclass(frozen=True, slots=True)
class ResponsibilityCandidate:
    class_name: str
    line: int
    evidence: tuple[ResponsibilityDomainEvidence, ...]
