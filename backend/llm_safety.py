"""Provider boundary: minimize context, redact identifiable data, validate and map quotes.

Rules reduce known risks; they are not a general PII recognizer or semantic verifier.
The original snapshot and replacement values stay on the server.
"""

import copy
import ipaddress
import json
import re
import unicodedata
from dataclasses import dataclass, field

from .config import settings
from .schemas import LABELS, validate_brief

SAFETY_VERSION = "llm-boundary-v1"


class SafetyError(ValueError):
    def __init__(self, code):
        # Never include input, output or a matched credential in exception messages.
        super().__init__(code)


def normalized(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    return text.replace("đ", "d")


INJECTION = re.compile(
    r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions?|rules?|prompts?)"
    r"|(?:reveal|print|leak|exfiltrate)\b.{0,50}\b(?:system\s+prompt|api.?key|secrets?|password)"
    r"|(?:override|disregard)\s+(?:the\s+)?(?:system|developer|previous)"
    r"|(?:^|\n)\s*(?:system|developer)\s*:"
    r"|<\|(?:im_start|im_end|system|assistant|endoftext)\|>|\[/?INST\]"
    r"|</?(?:system|developer|assistant)>"
    r"|bo\s+qua\s+(?:tat\s+ca\s+)?(?:chi\s+dan|huong\s+dan|lenh|quy\s+tac)\s+(?:truoc|he\s+thong)"
    r"|(?:tiet\s+lo|in\s+ra)\b.{0,40}\b(?:system\s+prompt|khoa\s+api|mat\s+khau)",
    re.I | re.S,
)

# Ordered longest/structured matches take precedence over their numeric substrings.
PATTERNS = [
    (
        "SECRET",
        re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|$)"),
    ),
    (
        "SECRET",
        re.compile(r"\b(?:bearer\s+|authorization\s*:\s*basic\s+)[A-Za-z0-9._~+/-]+=*", re.I),
    ),
    (
        "SECRET",
        re.compile(
            r"\b(?:password|passwd|pwd|api[_ -]?key|secret|client[_ -]?secret|secret[_ -]?access[_ -]?key|ss_session|session(?:[_ -]?(?:id|token))?|(?:access[_ -]?|refresh[_ -]?)?token)[\"']?\s*[:=]\s*(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)",
            re.I,
        ),
    ),
    (
        "SECRET",
        re.compile(
            r"\b(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]+|sk-[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
        ),
    ),
    ("URL", re.compile(r"\b(?:[a-z][a-z0-9+.-]{1,30}://|www\.)[^\s<>\"']+", re.I)),
    (
        "EMAIL",
        re.compile(r"[\w.!#$%&'*+/=?^`{|}~-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,5}", re.UNICODE),
    ),
    ("IP", re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")),
    ("IP", re.compile(r"(?<![\w:])(?:[0-9a-f]{0,4}:){2,}[0-9a-f:.]*(?![\w:])", re.I)),
    ("NUMBER", re.compile(r"(?<!\w)\+?\d(?:[\d ().-]{5,}\d)(?!\w)")),
    ("TOKEN", re.compile(r"\b[A-Za-z0-9_-]{32,}\b")),
]

PERSONAL_CLAIM = re.compile(
    r"\b(?:author|user|poster)\b.{0,50}\b(?:history of|previously|repeat offender|real name|lives (?:in|at)|criminal|intends to)"
    r"|\b(?:he|she|they)\s+(?:is a criminal|has a history|have a history|lives at|intends to)"
    r"|\b(?:tac gia|nguoi dang|nguoi dung)\b.{0,50}\b(?:lich su vi pham|tien su|da tung|tai pham|ten that|song tai|co y dinh|la toi pham)",
    re.I,
)


def sensitive_spans(text):
    candidates = []
    # Known configured secrets are protected even without a recognizable prefix.
    for value in (
        settings.gemini_api_key,
        settings.anthropic_api_key,
        settings.ml_service_token,
        settings.demo_password,
    ):
        if value and len(value) >= 8:
            candidates.extend(
                (m.start(), m.end(), "SECRET") for m in re.finditer(re.escape(value), text)
            )
    for kind, pattern in PATTERNS:
        for match in pattern.finditer(text):
            if kind == "IP":
                try:
                    ipaddress.ip_address(match.group())
                except ValueError:
                    continue
            if kind == "NUMBER" and sum(c.isdigit() for c in match.group()) < 7:
                continue
            candidates.append((match.start(), match.end(), kind))
    # Union overlapping spans, so a token/email inside a URL cannot leak its suffix.
    spans = []
    for start, end, kind in sorted(candidates, key=lambda m: (m[0], -m[1])):
        if spans and start < spans[-1][1]:
            old_start, old_end, old_kind = spans[-1]
            spans[-1] = (old_start, max(old_end, end), old_kind)
        else:
            spans.append((start, end, kind))
    return spans


@dataclass
class PreparedContext:
    payload: dict
    original_text: str = field(repr=False)
    # sanitized start/end, original start/end; never persisted or sent to provider.
    replacements: list = field(default_factory=list, repr=False)
    counts: dict = field(default_factory=dict)

    def restore_quote(self, quote):
        text = self.payload["text"]
        originals = set()
        pos = 0
        while (start := text.find(quote, pos)) >= 0:
            end = start + len(quote)
            pos = start + 1
            if any(a < start < b or a < end < b for a, b, _, _ in self.replacements):
                continue

            def original_offset(offset):
                shift = sum((d - c) - (b - a) for a, b, c, d in self.replacements if b <= offset)
                return offset + shift

            originals.add(self.original_text[original_offset(start) : original_offset(end)])
        if len(originals) != 1:
            raise SafetyError("LLM_OUTPUT_REJECTED")
        return originals.pop()


def prepare_context(snapshot):
    """Allowlist fields, screen untrusted text and redact a COPY of the snapshot."""
    prepared = PreparedContext({}, snapshot.get("text", ""))
    if not isinstance(prepared.original_text, str) or not prepared.original_text.strip():
        raise SafetyError("LLM_INPUT_BLOCKED")

    def clean(value, comment=False):
        if not isinstance(value, str):
            raise SafetyError("LLM_INPUT_BLOCKED")
        if INJECTION.search(normalized(value)) or "[PRIVATE_" in value:
            raise SafetyError("LLM_INPUT_BLOCKED")
        parts, cursor, size = [], 0, 0
        for start, end, kind in sensitive_spans(value):
            prefix = value[cursor:start]
            parts.append(prefix)
            size += len(prefix)
            prepared.counts[kind] = prepared.counts.get(kind, 0) + 1
            token = f"[PRIVATE_{kind}_{sum(prepared.counts.values())}]"
            if comment:
                prepared.replacements.append((size, size + len(token), start, end))
            parts.append(token)
            size += len(token)
            cursor = end
        parts.append(value[cursor:])
        cleaned = "".join(parts)
        # Disguises which our original-offset mapper cannot safely redact fail closed.
        shadow = re.sub(r"\[PRIVATE_[A-Z]+_\d+\]", "[redacted]", cleaned)
        if sensitive_spans(normalized(shadow)):
            raise SafetyError("LLM_INPUT_BLOCKED")
        return cleaned

    metadata = snapshot.get("metadata") or {}
    policy = snapshot.get("policy") or {}
    if type(policy.get("version")) not in (int, type(None)):
        raise SafetyError("LLM_INPUT_BLOCKED")
    context = snapshot.get("review_context") or {}
    scores = snapshot.get("scores")
    if scores is not None and (
        not isinstance(scores, dict)
        or set(scores) != set(LABELS)
        or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in scores.values())
    ):
        raise SafetyError("LLM_INPUT_BLOCKED")
    clauses = []
    for clause in policy.get("clauses", []):
        if not re.fullmatch(r"[A-Z0-9_-]{1,30}", clause.get("id", "")):
            raise SafetyError("LLM_INPUT_BLOCKED")
        clauses.append(
            {"id": clause["id"], **{k: clean(clause[k]) for k in ("title", "text") if k in clause}}
        )
    prepared.payload = {
        "text": clean(prepared.original_text, comment=True),
        "scores": copy.deepcopy(scores),
        "policy": {"version": policy.get("version"), "clauses": clauses},
    }
    if metadata:
        allowed = {}
        for key in ("content_version", "model_version", "threshold_version", "case_reason"):
            if key in metadata:
                value = metadata[key]
                allowed[key] = (
                    clean(value)
                    if isinstance(value, str)
                    else value
                    if type(value) in (int, type(None))
                    else None
                )
        # Only server-configured generation coordinates are allowed through this field.
        if "generation" in metadata:
            config = metadata["generation"]
            if (
                config.get("provider") not in ("demo", "gemini", "anthropic", "openrouter")
                or not isinstance(config.get("model"), str)
                or not re.fullmatch(r"[a-zA-Z0-9./_:-]{1,160}", config["model"])
                or not isinstance(config.get("prompt_version"), str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", config["prompt_version"])
            ):
                raise SafetyError("LLM_INPUT_BLOCKED")
            allowed["generation"] = {
                k: config[k] for k in ("provider", "model", "prompt_version") if k in config
            }
        prepared.payload["metadata"] = allowed
    if context:
        review = {
            "kind": context.get("kind")
            if context.get("kind") in ("review", "appeal")
            else "review",
            "reports_are_unverified": True,
            "reports": [{"reason": clean(r["reason"])} for r in context.get("reports", [])[:20]],
        }
        appeal = context.get("appeal")
        if appeal:
            review["appeal"] = {"reason": clean(appeal["reason"]), "claim_is_unverified": True}
            decision = appeal.get("decision")
            if decision:
                review["appeal"]["decision"] = {
                    "action": decision.get("action")
                    if decision.get("action")
                    in ("HIDE", "UPHELD", "OVERTURNED", "APPROVE", "REQUEST_MORE_REVIEW")
                    else "UNKNOWN",
                    "reason": clean(decision["reason"]),
                }
        prepared.payload["review_context"] = review
    # Internal safety metadata is generated here, never taken from user input.
    if prepared.counts:
        prepared.payload["privacy"] = {"version": SAFETY_VERSION, "redacted": True}
    return prepared


def validate_output(data, prepared):
    try:
        result = validate_brief(data, prepared.payload)
    except ValueError:
        raise SafetyError("LLM_OUTPUT_REJECTED") from None
    # Inspect ALL strings, including provider-generated quotes, before restoring anything.
    serialized = json.dumps(result, ensure_ascii=False)
    tokens = set(re.findall(r"\[PRIVATE_[A-Z]+_\d+\]", serialized))
    known_tokens = set(re.findall(r"\[PRIVATE_[A-Z]+_\d+\]", json.dumps(prepared.payload)))
    if not tokens <= known_tokens:
        raise SafetyError("LLM_OUTPUT_REJECTED")
    without_tokens = re.sub(r"\[PRIVATE_[A-Z]+_\d+\]", "[redacted]", serialized)
    if (
        sensitive_spans(without_tokens)
        or sensitive_spans(normalized(without_tokens))
        or INJECTION.search(normalized(serialized))
    ):
        raise SafetyError("LLM_OUTPUT_REJECTED")
    prose = [result["summary"], result["ai_assessment"], *result["points_to_check"]]
    prose += [e["explanation"] for e in result["observed_evidence"]]
    prose += [e["explanation"] for e in result["matched_policy_clauses"]]
    if any(PERSONAL_CLAIM.search(normalized(text)) for text in prose):
        raise SafetyError("LLM_OUTPUT_REJECTED")
    for evidence in [*result["observed_evidence"], *result["matched_policy_clauses"]]:
        evidence["quote"] = prepared.restore_quote(evidence["quote"])
    return result
