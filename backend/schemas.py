from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

LABELS = ["toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"]
Nonblank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MLResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    scores: dict[str, float]  # JSON integer scores 0/1 are also valid; booleans are not.
    model_version: Nonblank
    threshold_version: Nonblank
    release_id: Nonblank
    content_version: int = Field(ge=1)
    inference_ms: float = Field(ge=0)
    mode: Literal["demo", "baseline", "distilbert"]

    @field_validator("scores", mode="before")
    @classmethod
    def valid_scores(cls, value):
        if not isinstance(value, dict) or set(value) != set(LABELS):
            raise ValueError("Expected exactly six toxicity labels")
        if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in value.values()):
            raise ValueError("Scores must be finite numbers between zero and one")
        return value


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=128)


class Register(Login):
    name: str = Field(min_length=2, max_length=80)

    @field_validator("password")
    @classmethod
    def strong(cls, v):
        if len(v) < 10:
            raise ValueError("Mật khẩu cần ít nhất 10 ký tự.")
        return v

    @field_validator("name")
    @classmethod
    def valid_name(cls, v):
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Họ và tên cần ít nhất 2 ký tự có nội dung.")
        return v


class AccountEmailRequest(BaseModel):
    email: str = Field(min_length=3, max_length=180)


class AccountTokenRequest(BaseModel):
    token: str = Field(min_length=32, max_length=128)


class ResetPassword(AccountTokenRequest):
    new_password: str = Field(min_length=10, max_length=128)


class ChangePassword(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class Submit(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    language: Literal["en"] = "en"


class Reason(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)

    @field_validator("reason")
    @classmethod
    def meaningful(cls, v):
        v = v.strip()
        if len(v) < 5:
            raise ValueError("Lý do cần ít nhất 5 ký tự có nội dung.")
        return v


class Decide(Reason):
    action: Literal["APPROVE", "HIDE", "REQUEST_MORE_REVIEW", "UPHELD", "OVERTURNED"]
    expected_version: int = Field(ge=1)


class Clause(BaseModel):
    id: str = Field(pattern=r"^[A-Z0-9_-]{1,30}$")
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=10, max_length=1000)
    labels: list[
        Literal["toxic", "severe_toxic", "obscene", "threat", "insult", "identity_hate"]
    ] = Field(min_length=1)


class PolicyInput(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    clauses: list[Clause] = Field(min_length=1, max_length=20)
    expected_version: int

    @field_validator("clauses")
    @classmethod
    def unique(cls, v):
        if len({c.id for c in v}) != len(v):
            raise ValueError("Clause IDs must be unique")
        return v


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote: str = Field(min_length=1)
    explanation: Nonblank


class Match(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clause_id: Nonblank
    quote: str = Field(min_length=1)
    explanation: Nonblank


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: Nonblank
    observed_evidence: list[Evidence]
    ai_assessment: Nonblank
    matched_policy_clauses: list[Match]
    suggested_action: Literal["APPROVE", "HIDE", "REQUEST_MORE_REVIEW"]
    points_to_check: list[Nonblank]


def validate_brief(data, snapshot):
    result = Brief.model_validate(data)
    ids = {c["id"] for c in snapshot["policy"]["clauses"]}
    for evidence in [*result.observed_evidence, *result.matched_policy_clauses]:
        if not evidence.quote.strip() or evidence.quote not in snapshot["text"]:
            raise ValueError("Quote not found in original comment")
    if any(c.clause_id not in ids for c in result.matched_policy_clauses):
        raise ValueError("Unknown policy clause")
    if result.suggested_action == "HIDE" and (
        not result.observed_evidence or not result.matched_policy_clauses
    ):
        raise ValueError("A HIDE suggestion requires quoted evidence and a policy match")
    return result.model_dump()
