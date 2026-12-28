"""Query routing for the graph retrieval path.

The router decides whether a question is a *graph* question at all. The rule
is deliberately conservative: an ordinary document question must keep the
existing retrieval path, so the router only claims a question when it can
actually link an entity from the question text.

Routing is deterministic. It uses the same domain keyword vocabulary that the
rest of the repository already uses, plus the entity index, and it does not
call a language model.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum


class GraphQueryType(str, Enum):
    """The kinds of question the graph path is for."""

    #: Ordinary document question — the graph path is not used.
    NONE = "NONE"
    #: "What is the rinse-off limit for 1,2-butanediol?"
    ENTITY_PROPERTY = "ENTITY_PROPERTY"
    #: "Which regulation clause covers hydrogen quinone?"
    ENTITY_RELATION = "ENTITY_RELATION"
    #: "Which ingredient does the clause about new ingredients refer to?"
    MULTI_HOP = "MULTI_HOP"
    #: "Which clauses changed for this ingredient?"
    REGULATION_IMPACT = "REGULATION_IMPACT"
    #: "Does this formula satisfy the reviewed restriction rules?"
    RULE_CHECK = "RULE_CHECK"


#: Keyword groups used to recognise the intent of a question.
_RULE_KEYWORDS: tuple[str, ...] = (
    "是否满足",
    "是否合规",
    "是否符合",
    "校验",
    "验证",
    "合规判定",
    "限量",
    "浓度是否",
    "能否使用",
    "可以用吗",
)

_RELATION_KEYWORDS: tuple[str, ...] = (
    "关联",
    "关系",
    "属于",
    "依据",
    "出自",
    "来自",
    "对应",
    "哪一条",
    "哪条",
    "哪些条款",
    "哪些法规",
    "受什么",
)

_MULTI_HOP_KEYWORDS: tuple[str, ...] = (
    "追溯",
    "原始条款",
    "证据",
    "出处",
    "来源",
    "经过",
    "链路",
    "关联到",
)

_IMPACT_KEYWORDS: tuple[str, ...] = (
    "影响",
    "波及",
    "哪些产品",
    "哪些配方",
    "变更",
    "调整",
    "新版",
)

_PROPERTY_KEYWORDS: tuple[str, ...] = (
    "限量",
    "最高使用量",
    "最大",
    "浓度",
    "是多少",
    "什么是",
    "编号",
    "名称",
    "cas",
)


@dataclass(frozen=True)
class RouteDecision:
    """The router's decision for one query."""

    query_type: GraphQueryType
    reasons: tuple[str, ...] = ()
    matched_entities: tuple[str, ...] = ()
    #: True when the router could not reach the graph at all, as opposed to
    #: deciding that the question does not need it.
    degraded: bool = False
    degraded_reason: str = ""

    @property
    def uses_graph(self) -> bool:
        return self.query_type is not GraphQueryType.NONE

    def as_dict(self) -> dict:
        return {
            "query_type": self.query_type.value,
            "reasons": list(self.reasons),
            "matched_entities": list(self.matched_entities),
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
        }


def _contains_any(text: str, keywords: Sequence[str]) -> list[str]:
    return [keyword for keyword in keywords if keyword in text]


def classify_query(
    query: str,
    *,
    linked_entities: Sequence[str] = (),
    has_formula_context: bool = False,
) -> RouteDecision:
    """Classify ``query`` into a graph query type.

    ``linked_entities`` are the entity ids the linker resolved from the
    question text. Without a linked entity the router answers ``NONE``:
    an unlinked question is an ordinary document question.
    """
    if not isinstance(query, str) or not query.strip():
        return RouteDecision(GraphQueryType.NONE, ("empty query",))

    text = query.strip()
    reasons: list[str] = []

    if has_formula_context:
        reasons.append("formula context supplied")
        return RouteDecision(GraphQueryType.RULE_CHECK, tuple(reasons), tuple(linked_entities))

    rule_hits = _contains_any(text, _RULE_KEYWORDS)
    if rule_hits and linked_entities:
        reasons.append(f"rule keywords: {rule_hits}")
        return RouteDecision(GraphQueryType.RULE_CHECK, tuple(reasons), tuple(linked_entities))

    if not linked_entities:
        return RouteDecision(GraphQueryType.NONE, ("no entity could be linked from the question",), ())
    reasons.append(f"linked entities: {list(linked_entities)}")

    impact_hits = _contains_any(text, _IMPACT_KEYWORDS)
    if impact_hits:
        reasons.append(f"impact keywords: {impact_hits}")
        return RouteDecision(GraphQueryType.REGULATION_IMPACT, tuple(reasons), tuple(linked_entities))

    multi_hop_hits = _contains_any(text, _MULTI_HOP_KEYWORDS)
    if multi_hop_hits:
        reasons.append(f"multi-hop keywords: {multi_hop_hits}")
        return RouteDecision(GraphQueryType.MULTI_HOP, tuple(reasons), tuple(linked_entities))

    relation_hits = _contains_any(text, _RELATION_KEYWORDS)
    if relation_hits:
        reasons.append(f"relation keywords: {relation_hits}")
        return RouteDecision(GraphQueryType.ENTITY_RELATION, tuple(reasons), tuple(linked_entities))

    property_hits = _contains_any(text, _PROPERTY_KEYWORDS)
    if property_hits:
        reasons.append(f"property keywords: {property_hits}")
        return RouteDecision(GraphQueryType.ENTITY_PROPERTY, tuple(reasons), tuple(linked_entities))

    # A linked entity with no distinguishing keyword is still an entity
    # question: the user named something that exists in the graph.
    reasons.append("entity linked without a more specific intent keyword")
    return RouteDecision(GraphQueryType.ENTITY_PROPERTY, tuple(reasons), tuple(linked_entities))


#: Relation types the graph path is allowed to traverse, per query type.
#:
#: The whitelist is the primary defence against unbounded traversal: an
#: unknown relation type is never queried even if a caller asks for it.
ALLOWED_RELATIONS: dict[GraphQueryType, tuple[str, ...]] = {
    GraphQueryType.NONE: (),
    GraphQueryType.ENTITY_PROPERTY: (
        "REGULATED_BY",
        "BELONGS_TO",
        "APPLIES_TO",
        "DERIVED_FROM",
    ),
    GraphQueryType.ENTITY_RELATION: (
        "BELONGS_TO",
        "SUPPORTED_BY",
        "DERIVED_FROM",
        "APPLIES_TO",
        "REGULATED_BY",
        "HAS_CHUNK",
    ),
    GraphQueryType.MULTI_HOP: (
        "BELONGS_TO",
        "SUPPORTED_BY",
        "DERIVED_FROM",
        "APPLIES_TO",
        "REGULATED_BY",
        "HAS_CHUNK",
    ),
    GraphQueryType.REGULATION_IMPACT: (
        "APPLIES_TO",
        "DERIVED_FROM",
        "BELONGS_TO",
        "SUPPORTED_BY",
        "REGULATED_BY",
        "HAS_CHUNK",
    ),
    GraphQueryType.RULE_CHECK: (
        "APPLIES_TO",
        "DERIVED_FROM",
    ),
}

#: Maximum traversal depth per query type.
MAX_DEPTH: dict[GraphQueryType, int] = {
    GraphQueryType.NONE: 0,
    GraphQueryType.ENTITY_PROPERTY: 1,
    GraphQueryType.ENTITY_RELATION: 2,
    GraphQueryType.MULTI_HOP: 3,
    GraphQueryType.REGULATION_IMPACT: 3,
    GraphQueryType.RULE_CHECK: 2,
}


#: Characters that may appear inside an entity name. The full-width
#: parentheses are included because the catalogue writes a botanical name as
#: "白池花（LIMNANTHES ALBA）籽油" — splitting on them would make the name
#: impossible to link.
_NAME_CHAR_RE = re.compile(r"[A-Za-z0-9一-鿿（）()．.\-％%,\s]")

#: Longest mention considered by the n-gram sweep.
_MAX_MENTION_LENGTH = 32
#: Shortest mention considered. One-character names are not linkable.
_MIN_MENTION_LENGTH = 2

#: Delimiters that are trimmed from the edges of a candidate. They separate a
#: name from the surrounding sentence and are never part of the name itself.
_TRIM_CHARS = "「」『』《》【】〔〕“”\"'‘’·、。；;:：～*#…—\n\r\t 　"


def candidate_mentions(query: str, *, max_length: int = _MAX_MENTION_LENGTH) -> list[str]:
    """Extract candidate entity mentions from a question.

    The sweep runs over the **raw question text** rather than over tokenised
    runs, because a catalogue name may contain spaces and full-width
    parentheses ("白池花（LIMNANTHES ALBA）籽油"). Splitting on those would
    make the name impossible to link. Delimiters such as 「」 are trimmed from
    the edges of a candidate rather than splitting it.

    The list is deliberately over-generous — the linker decides whether a
    candidate is a real entity — but it is bounded: only substrings whose
    characters are all name characters are produced, and the length is capped.
    """
    if not isinstance(query, str) or not query.strip():
        return []
    text = query.strip()
    candidates: list[str] = []
    seen: set[str] = set()
    length_limit = min(max_length, _MAX_MENTION_LENGTH)
    for start in range(len(text)):
        for end in range(start + _MIN_MENTION_LENGTH, min(len(text), start + length_limit) + 1):
            piece = text[start:end].strip(_TRIM_CHARS)
            if len(piece) < _MIN_MENTION_LENGTH or piece in seen:
                continue
            if not all(_NAME_CHAR_RE.match(char) for char in piece):
                continue
            seen.add(piece)
            candidates.append(piece)
    return candidates
