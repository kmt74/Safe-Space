from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator

LABELS = ['toxic','severe_toxic','obscene','threat','insult','identity_hate']
class Login(BaseModel):
    email: str = Field(min_length=3,max_length=180)
    password: str = Field(min_length=1,max_length=128)
class Register(Login):
    name: str = Field(min_length=2,max_length=80)
    @field_validator('password')
    @classmethod
    def strong(cls,v):
        if len(v)<10: raise ValueError('Mật khẩu cần ít nhất 10 ký tự.')
        return v
class Submit(BaseModel):
    text: str = Field(min_length=1,max_length=1000)
    language: Literal['en'] = 'en'
class Reason(BaseModel):
    reason: str = Field(min_length=5,max_length=2000)
    @field_validator('reason')
    @classmethod
    def meaningful(cls,v):
        v=v.strip()
        if len(v)<5: raise ValueError('Lý do cần ít nhất 5 ký tự có nội dung.')
        return v
class Decide(Reason):
    action: Literal['APPROVE','HIDE','REQUEST_MORE_REVIEW','UPHELD','OVERTURNED']
    expected_version: int = Field(ge=1)
class Clause(BaseModel):
    id: str = Field(pattern=r'^[A-Z0-9_-]{1,30}$')
    title: str = Field(min_length=1,max_length=100)
    text: str = Field(min_length=10,max_length=1000)
    labels: list[Literal['toxic','severe_toxic','obscene','threat','insult','identity_hate']] = Field(min_length=1)
class PolicyInput(BaseModel):
    name: str = Field(min_length=3,max_length=120)
    clauses: list[Clause] = Field(min_length=1,max_length=20)
    expected_version: int
    @field_validator('clauses')
    @classmethod
    def unique(cls,v):
        if len({c.id for c in v})!=len(v): raise ValueError('Clause IDs must be unique')
        return v
class Evidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    quote: str
    explanation: str
class Match(BaseModel):
    model_config = ConfigDict(extra='forbid')
    clause_id: str
    quote: str
    explanation: str
class Brief(BaseModel):
    model_config = ConfigDict(extra='forbid')
    summary: str
    observed_evidence: list[Evidence]
    ai_assessment: str
    matched_policy_clauses: list[Match]
    suggested_action: Literal['APPROVE','HIDE','REQUEST_MORE_REVIEW']
    points_to_check: list[str]

def validate_brief(data, snapshot):
    result=Brief.model_validate(data)
    ids={c['id'] for c in snapshot['policy']['clauses']}
    for evidence in [*result.observed_evidence,*result.matched_policy_clauses]:
        if not evidence.quote or evidence.quote not in snapshot['text']: raise ValueError('Quote not found in original comment')
    if any(c.clause_id not in ids for c in result.matched_policy_clauses): raise ValueError('Unknown policy clause')
    return result.model_dump()
