"""JSON response contracts for SafeSpace API routes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class ApiResponse(BaseModel):
    model_config = ConfigDict(strict=True)


class UserResponse(ApiResponse):
    id: str
    name: str
    email: str
    role: str


class CommentResponse(ApiResponse):
    id: str
    parent_id: str | None
    replies_count: int
    text: str
    status: str
    author: str
    author_id: str
    created: float
    likes_count: int
    liked_by_me: bool
    saved_by_me: bool
    reposted_by_me: bool
    reposts_count: int


class FeedItem(CommentResponse):
    feed_key: str
    reposted_by: str | None
    reposted_at: float | None


class PredictionResponse(ApiResponse):
    scores: dict[str, float] | None
    model_version: str
    threshold_version: str
    policy_version: int | None
    duration_ms: float
    error: str | None
    mode: str
    thresholds: dict[str, float]
    fallback_used: bool | None


class DecisionResponse(ApiResponse):
    id: str
    action: str
    reason: str
    created: float
    versions: dict


class ReanalysisResult(PredictionResponse):
    release_id: str
    content_version: int
    applied: bool


class ReanalysisResponse(ApiResponse):
    id: str
    status: str
    attempts: int
    next_attempt: float
    error: str | None
    result: ReanalysisResult | None


class CommentDetail(CommentResponse):
    prediction: PredictionResponse | None
    reanalysis: ReanalysisResponse | None = None
    case_id: str | None
    decisions: list[DecisionResponse]


class PolicyClause(ApiResponse):
    id: str
    title: str
    text: str
    labels: list[str]


class CasePolicy(ApiResponse):
    version: int
    clauses: list[PolicyClause]


class PolicyResponse(CasePolicy):
    name: str


class ActivePolicyResponse(PolicyResponse):
    created: float


class NotificationResponse(ApiResponse):
    id: str
    message: str
    comment_id: str
    read: int
    created: float


class RestrictionResponse(ApiResponse):
    banned: bool
    until: float
    reason: str
    action_id: str | None
    version: int


class AccountAppealResponse(ApiResponse):
    id: str
    action_id: str
    reason: str
    outcome: str | None
    resolution_reason: str | None
    created: float
    resolved: float | None


class AccountActionResponse(ApiResponse):
    id: str
    action: str
    reason: str
    created: float
    expires: float | None
    ended_at: float | None
    overturned: bool
    alert_id: str | None
    target_action_id: str | None
    actor: str
    appeal: AccountAppealResponse | None


class AccountModerationResponse(ApiResponse):
    restriction: RestrictionResponse
    actions: list[AccountActionResponse]


class SpamSummaryResponse(ApiResponse):
    open_alerts: int
    pending_appeals: int


class CaseReportResponse(ApiResponse):
    reason: str
    created: float


class CaseAppealResponse(CaseReportResponse):
    id: str
    outcome: str | None


class CaseAlertResponse(ApiResponse):
    id: str
    user_id: str
    reason: str


class BriefResponse(ApiResponse):
    id: str
    context_version: str
    status: str
    provider: str
    model: str
    result: dict | None
    error: str | None
    attempts: int
    duration_ms: float | None
    created: float
    prompt_version: str | None
    is_current: bool


class CaseResponse(ApiResponse):
    id: str
    status: str
    kind: str
    reason: str
    priority: int
    version: int
    context_version: str
    policy_version: int | None
    assigned_to: str | None
    created: float
    comment: CommentDetail | None
    spam_alert: CaseAlertResponse | None
    brief: BriefResponse | None
    policy: CasePolicy | None
    brief_unavailable_reason: Literal["CASE_CLOSED", "POLICY_UNAVAILABLE", "NOT_REQUESTED"] | None
    appeals: list[CaseAppealResponse]
    reports: list[CaseReportResponse]


class OkResponse(ApiResponse):
    ok: Literal[True]


class ReportResponse(OkResponse):
    duplicate: Literal[True] = True


class LikeResponse(OkResponse):
    liked: bool
    likes_count: int


class ReactionResponse(CommentResponse, OkResponse):
    pass


class DeletedCommentResponse(OkResponse):
    id: str
    parent_id: str | None


class ConversationResponse(ApiResponse):
    post: CommentResponse
    ancestors: list[CommentResponse]
    replies: list[CommentResponse]


class PersonalFeedItem(FeedItem):
    # These fields are present for the viewer's own posts and absent for other users' reposts.
    prediction: PredictionResponse | None = None
    reanalysis: ReanalysisResponse | None = None
    case_id: str | None = None
    decisions: list[DecisionResponse] | None = None


class DecisionHistoryItem(DecisionResponse):
    case_id: str
    actor_id: str


class BriefStatusResponse(ApiResponse):
    id: str
    status: str


class AuditItem(ApiResponse):
    id: str
    event: str
    actor_id: str | None
    object_id: str
    details: dict
    created: float


class StatsResponse(ApiResponse):
    counts: dict[str, int]
    total: int
    open_cases: int
    p95_ms: float | None
    ml_mode: str
    llm_provider: str
    job_mode: str


class MlFallbackResponse(ApiResponse):
    enabled: bool
    ready: bool
    model_version: str | None
    error: str | None


class MlCircuitResponse(ApiResponse):
    state: Literal["closed", "open", "half_open"]
    failures: int
    retry_after_seconds: float


class HealthResponse(ApiResponse):
    status: Literal["ok"]
    ml_mode: str
    ml_fallback: MlFallbackResponse
    ml_circuit: MlCircuitResponse
    llm_provider: str
    job_mode: str
    registration_enabled: bool


class DatabaseMetricsResponse(ApiResponse):
    engine: str
    revision: str
    size_bytes: int | None
    wal_bytes: int | None
    wal_bytes_generated: int | None
    wal_buffers_full: int | None
    active_connections: int | None
    deadlocks: int | None


class OperationsResponse(ApiResponse):
    database: DatabaseMetricsResponse
    jobs: dict[str, int]
    oldest_active_job_seconds: float | None
    pending_analysis: int
    deferred_analysis: int
    reanalysis_jobs: dict[str, int]
    ml_fallback: MlFallbackResponse
    ml_circuit: MlCircuitResponse
    expired_worker_leases: int


class SpamAlertResponse(CaseAlertResponse):
    status: str
    rejected_count: int
    created: float
    updated: float
    user_name: str
    evidence_count: int
    restriction: RestrictionResponse


class SpamEvidenceResponse(ApiResponse):
    signals: list[str]
    comment: CommentDetail


class SpamAlertDetail(SpamAlertResponse):
    evidence: list[SpamEvidenceResponse]


class ModerationUser(ApiResponse):
    id: str
    name: str
    role: str


class BannedAccountResponse(ApiResponse):
    user: ModerationUser
    restriction: RestrictionResponse
    created: float | None
    actor: str
    can_manage: bool


class BannedAccountsResponse(ApiResponse):
    items: list[BannedAccountResponse]
    total: int
    server_time: float


class ModerationDecision(ApiResponse):
    action: str
    reason: str
    created: float
    case_id: str
    comment: CommentDetail


class ModerationUserHistory(ApiResponse):
    user: ModerationUser
    restriction: RestrictionResponse
    active_alert_id: str | None
    actions: list[AccountActionResponse]
    pending_appeals: list[AccountActionResponse]
    content_decisions: list[ModerationDecision]


class SanctionResponse(ApiResponse):
    action: AccountActionResponse
    restriction: RestrictionResponse


class PendingAppealItem(AccountAppealResponse):
    user_id: str
    user_name: str
    decision: AccountActionResponse


class AdminAlertResponse(ApiResponse):
    id: str
    key: str
    severity: Literal["INFO", "WARNING", "CRITICAL"]
    title: str
    message: str
    hint: str | None
    details: dict
    count: int
    created: float
    last_seen: float
    acknowledged_at: float | None
    resolved_at: float | None


class AdminAlertSummaryResponse(ApiResponse):
    alerts: list[AdminAlertResponse]
    unacknowledged: int
    critical: int
    server_time: float
