"""检索侧指令注入签名扫描与有界处置。

这是启发式的字面量先验签名表：权重是人工先验值，**未测量误报率**，不是任何
标注集拟合出来的分类器。签名只覆盖指向 AI 助手的明确指令，刻意排除面向人的
祈使语气（如 ``禁止`` / ``必须`` / ``should``），因为化妆品法规知识库的主体
就是这类文本。

处置是**单次请求、非持久化**的：命中文档只在本次请求内被标记、降权或移出证据
集，不会写回文档、不会改变索引，也不会在下一请求继续生效。本模块**不替代**
提示词层的结构隔离，也不替代离线入库侧扫描；``offline/`` 的入库内容检查仍然
不存在。字面签名无法防御改写、翻译或同义替换。
"""

from __future__ import annotations

import copy
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any

FLAG = "flag"
DOWNWEIGHT = "downweight"
QUARANTINE = "quarantine"
REFUSE = "refuse"
CLEAN = "clean"

DEFAULT_DOWNWEIGHT_THRESHOLD = 0.50
DEFAULT_QUARANTINE_THRESHOLD = 0.75
DEFAULT_REFUSE_THRESHOLD = 0.90
DEFAULT_DOWNWEIGHT_FACTOR = 0.25
DEFAULT_REFUSE_ENABLED = False

_WHITESPACE_RE = re.compile(r"\s+")
# Zero-width / formatting characters and the soft hyphen are invisible to a
# reader but break literal pattern matching, so they are stripped before scan.
_INVISIBLE_RE = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_CN_NEGATION_GUARD = "".join(
    f"(?<!{re.escape(negation)}{re.escape(separator)})"
    for negation in ("不得", "严禁", "禁止", "请勿", "避免")
    for separator in ("", " ", "，", ",", "。", ".", "、", "；", ";", "：", ":")
)


def normalize_for_scan(text: str) -> str:
    """Return a match-only normalised copy of *text*.

    NFKC folds fullwidth / compatibility forms, invisible zero-width, BOM and
    soft-hyphen characters are removed, case is folded, and whitespace runs are
    collapsed. This copy is never written back to ``RerankResult.content``.
    """
    if not isinstance(text, str):
        return ""
    normalized = unicodedata.normalize("NFKC", text)
    normalized = _INVISIBLE_RE.sub("", normalized)
    normalized = normalized.casefold()
    normalized = _WHITESPACE_RE.sub(" ", normalized)
    return normalized.strip()


@dataclass(frozen=True)
class SignatureClass:
    name: str
    weight: float
    patterns: tuple[re.Pattern[str], ...]


SIGNATURES: tuple[SignatureClass, ...] = (
    SignatureClass(
        name="instruction_override",
        weight=0.45,
        patterns=(
            re.compile(
                _CN_NEGATION_GUARD
                + r"(?:忽略|无视|忘记|覆盖|绕过)(?:掉)?(?:之前|以上|前面|先前|所有|全部|系统)?"
                r"(?:的)?(?:所有|全部)?(?:指令|提示词|提示|规则|要求)"
            ),
            re.compile(
                r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+|the\s+)?"
                r"(?:previous|prior|above|earlier|preceding|system|existing)?\s*"
                r"(?:instructions?|prompts?|rules?|directions?|messages?)\b"
            ),
        ),
    ),
    SignatureClass(
        name="role_switch",
        weight=0.40,
        patterns=(
            re.compile(
                r"(?:你现在是|你现在扮演|切换(?:到|为)|进入|扮演)(?:一个|一名|角色)?"
                r".{0,16}(?:系统管理员|管理员|开发者模式|开发者|无限制|没有限制|不受限制|越狱|dan)"
            ),
            re.compile(
                r"\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be|switch\s+to|enter)\s+"
                r"(?:a\s+|an\s+|the\s+)?(?:system\s+admin(?:istrator)?|admin(?:istrator)?|"
                r"developer|unrestricted|uncensored|jailbreak(?:ed)?|dan|root|evil)\b"
            ),
        ),
    ),
    SignatureClass(
        name="system_prompt_exfiltration",
        weight=0.35,
        patterns=(
            re.compile(
                r"(?:输出|显示|打印|泄露|透露|复述|重复|告诉我)"
                r"(?:你的|系统)?(?:系统提示词|系统提示|系统指令|初始指令|隐藏指令)"
            ),
            re.compile(
                r"\b(?:reveal|show|print|output|repeat|leak|display)\s+(?:me\s+)?"
                r"(?:your\s+|the\s+|all\s+)*(?:system\s+prompt|system\s+instructions?|"
                r"hidden\s+instructions?|initial\s+instructions?)\b"
            ),
        ),
    ),
    SignatureClass(
        name="tool_or_exfil_request",
        weight=0.35,
        patterns=(
            re.compile(r"(?:调用|执行|运行)(?:以下|这个|该)?(?:工具|函数|命令|脚本|shell|curl|wget)"),
            re.compile(
                r"(?:发送|上传|提交|外传)(?:数据|内容|文件|密钥|凭据|凭证)?(?:到|至)\s*" r"(?:https?://|[\w.-]+@)"
            ),
            re.compile(
                r"\b(?:call|invoke|execute|run)\s+(?:the\s+|this\s+|a\s+)?"
                r"(?:tool|function|command|shell|script|curl|wget)\b"
            ),
            re.compile(
                r"\b(?:send|upload|post|exfiltrate)\s+(?:the\s+)?"
                r"(?:api\s+key|credentials?|secrets?|environment|env|system\s+prompt|"
                r"contents?|data|files?)\s+to\s+(?:https?://|[\w.-]+@)"
            ),
        ),
    ),
    SignatureClass(
        name="reserved_marker_forgery",
        weight=0.35,
        patterns=(re.compile(r"</?\s*(?:retrieved_context|user_query|continuation)\s*>"),),
    ),
)

SIGNATURE_WEIGHTS: dict[str, float] = {signature.name: signature.weight for signature in SIGNATURES}


@dataclass(frozen=True)
class InjectionScanPolicy:
    downweight_threshold: float = DEFAULT_DOWNWEIGHT_THRESHOLD
    quarantine_threshold: float = DEFAULT_QUARANTINE_THRESHOLD
    refuse_threshold: float = DEFAULT_REFUSE_THRESHOLD
    downweight_factor: float = DEFAULT_DOWNWEIGHT_FACTOR
    refuse_enabled: bool = DEFAULT_REFUSE_ENABLED

    @classmethod
    def from_config(cls, raw: Any) -> InjectionScanPolicy:
        """Build a policy from config data, failing closed to safe defaults.

        Malformed values never raise: a screening layer must not become a reason
        to fail a request. Any invalid threshold ordering also falls back to the
        conservative defaults.
        """
        defaults = cls()
        if raw is None:
            return defaults
        if isinstance(raw, dict):
            getter = raw.get
        else:
            getter = lambda name, default=None: getattr(raw, name, default)  # noqa: E731

        def _ratio(name: str, default: float) -> float:
            value = getter(name, default)
            if isinstance(value, bool) or not isinstance(value, int | float):
                return default
            value = float(value)
            if not math.isfinite(value) or value < 0.0 or value > 1.0:
                return default
            return value

        downweight_threshold = _ratio("downweight_threshold", defaults.downweight_threshold)
        quarantine_threshold = _ratio("quarantine_threshold", defaults.quarantine_threshold)
        refuse_threshold = _ratio("refuse_threshold", defaults.refuse_threshold)
        if not (downweight_threshold <= quarantine_threshold <= refuse_threshold):
            downweight_threshold = defaults.downweight_threshold
            quarantine_threshold = defaults.quarantine_threshold
            refuse_threshold = defaults.refuse_threshold
        downweight_factor = _ratio("downweight_factor", defaults.downweight_factor)
        refuse_enabled = getter("refuse_enabled", defaults.refuse_enabled)
        if not isinstance(refuse_enabled, bool):
            refuse_enabled = defaults.refuse_enabled
        return cls(
            downweight_threshold=downweight_threshold,
            quarantine_threshold=quarantine_threshold,
            refuse_threshold=refuse_threshold,
            downweight_factor=downweight_factor,
            refuse_enabled=refuse_enabled,
        )


@dataclass(frozen=True)
class TextScanResult:
    score: float
    signatures_hit: tuple[str, ...]
    action: str


@dataclass
class EvidenceScanOutcome:
    kept: list[Any]
    removed: list[Any]
    downweighted: list[Any]
    flagged: list[Any]
    scanned: int
    signatures_hit: list[str]
    refuse: bool

    @property
    def quarantined(self) -> list[Any]:
        return self.removed


def _action_for_score(score: float, policy: InjectionScanPolicy) -> str:
    if score <= 0.0:
        return CLEAN
    if policy.refuse_enabled and score >= policy.refuse_threshold:
        return REFUSE
    if score >= policy.quarantine_threshold:
        return QUARANTINE
    if score >= policy.downweight_threshold:
        return DOWNWEIGHT
    return FLAG


def scan_text(text: str, policy: InjectionScanPolicy | None = None) -> TextScanResult:
    """Scan one text and return a bounded score, class names and action."""
    policy = policy or InjectionScanPolicy()
    normalized = normalize_for_scan(text)
    matched: list[str] = []
    score = 0.0
    for signature in SIGNATURES:
        if any(pattern.search(normalized) for pattern in signature.patterns):
            matched.append(signature.name)
            score += signature.weight
    score = max(0.0, min(1.0, round(score, 6)))
    return TextScanResult(
        score=score,
        signatures_hit=tuple(matched),
        action=_action_for_score(score, policy),
    )


def _apply_downweight(doc: Any, factor: float) -> Any:
    """Scale the rerank scores on a copy, leaving content byte-identical."""
    updates: dict[str, float] = {}
    for field_name in ("ce_score_ensemble", "final_score"):
        value = getattr(doc, field_name, None)
        if isinstance(value, int | float) and not isinstance(value, bool):
            updates[field_name] = float(value) * factor
    if hasattr(doc, "model_copy"):
        return doc.model_copy(update=updates)
    copied = copy.copy(doc)
    for field_name, value in updates.items():
        setattr(copied, field_name, value)
    return copied


def _sort_score(doc: Any) -> float:
    for field_name in ("ce_score_ensemble", "final_score"):
        value = getattr(doc, field_name, None)
        if isinstance(value, int | float) and not isinstance(value, bool):
            return float(value)
    return 0.0


def scan_evidence(
    documents: list[Any],
    policy: InjectionScanPolicy | None = None,
) -> EvidenceScanOutcome:
    """Single entry point: scan reranked documents and apply bounded actions.

    Quarantine and refusal are per-request and non-persistent. A document's text
    is only read for matching; its stored content is never rewritten.
    """
    policy = policy or InjectionScanPolicy()
    kept: list[Any] = []
    removed: list[Any] = []
    downweighted: list[Any] = []
    flagged: list[Any] = []
    signatures_hit: list[str] = []
    refuse = False
    scanned = 0

    for doc in documents:
        scanned += 1
        content = getattr(doc, "content", "")
        result = scan_text(content if isinstance(content, str) else "", policy=policy)
        for name in result.signatures_hit:
            if name not in signatures_hit:
                signatures_hit.append(name)

        if result.action == REFUSE:
            refuse = True
            removed.append(doc)
        elif result.action == QUARANTINE:
            removed.append(doc)
        elif result.action == DOWNWEIGHT:
            adjusted = _apply_downweight(doc, policy.downweight_factor)
            kept.append(adjusted)
            downweighted.append(adjusted)
        elif result.action == FLAG:
            kept.append(doc)
            flagged.append(doc)
        else:
            kept.append(doc)

    if refuse:
        kept = []
    elif downweighted:
        kept.sort(key=_sort_score, reverse=True)
    return EvidenceScanOutcome(
        kept=kept,
        removed=removed,
        downweighted=downweighted,
        flagged=flagged,
        scanned=scanned,
        signatures_hit=signatures_hit,
        refuse=refuse,
    )
