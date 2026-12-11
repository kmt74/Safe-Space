REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ss_api, ss_worker;

ALTER DEFAULT PRIVILEGES FOR ROLE ss_owner IN SCHEMA public REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE ss_owner IN SCHEMA public GRANT SELECT ON TABLES TO ss_api;
ALTER DEFAULT PRIVILEGES FOR ROLE ss_owner IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO ss_api;

GRANT SELECT ON ALL TABLES IN SCHEMA public TO ss_api;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ss_api;
GRANT SELECT, INSERT ON users TO ss_api;
GRANT UPDATE (password_hash, email_verified) ON users TO ss_api;
GRANT UPDATE (moderation_version, posting_banned_until, posting_ban_reason, posting_ban_id)
    ON users TO ss_api;
GRANT SELECT, INSERT ON spam_alerts, spam_evidence, account_actions, account_appeals TO ss_api;
GRANT UPDATE (active_user_id, status, rejected_count, updated) ON spam_alerts TO ss_api;
GRANT UPDATE (ended_at, overturned) ON account_actions TO ss_api;
GRANT UPDATE (outcome, resolution_reason, resolved) ON account_appeals TO ss_api;
GRANT SELECT, INSERT, DELETE ON sessions TO ss_api;
GRANT SELECT, INSERT ON account_tokens, account_emails TO ss_api;
GRANT UPDATE (used_at) ON account_tokens TO ss_api;
GRANT UPDATE (status, attempts, next_attempt, lease, lease_until, error) ON account_emails TO ss_api;
GRANT SELECT, INSERT ON policies TO ss_api;
GRANT UPDATE (name) ON policies TO ss_api;
GRANT SELECT, INSERT ON comments TO ss_api;
GRANT UPDATE (status, deleted_at, analysis_attempts, analysis_next_attempt) ON comments TO ss_api;
GRANT SELECT, INSERT ON predictions TO ss_api;
GRANT SELECT, INSERT ON reanalysis_jobs TO ss_api;
GRANT UPDATE (status, attempts, next_attempt, lease, result, error, updated)
    ON reanalysis_jobs TO ss_api;
GRANT SELECT, INSERT ON review_cases TO ss_api;
GRANT UPDATE (status, kind, reason, priority, version, context_version, policy_version, assigned_to)
    ON review_cases TO ss_api;
GRANT SELECT, INSERT ON decisions TO ss_api;
GRANT SELECT, INSERT ON appeals TO ss_api;
GRANT UPDATE (outcome) ON appeals TO ss_api;
GRANT SELECT, INSERT ON reports TO ss_api;
GRANT SELECT, INSERT ON brief_jobs TO ss_api;
GRANT UPDATE (snapshot, provider, model, status, attempts, error, lease, updated) ON brief_jobs TO ss_api;
GRANT SELECT, INSERT ON outbox TO ss_api;
GRANT UPDATE (last_sent) ON outbox TO ss_api;
GRANT SELECT, INSERT ON audit TO ss_api;
GRANT SELECT, INSERT ON notifications TO ss_api;
GRANT UPDATE (read) ON notifications TO ss_api;
GRANT SELECT, INSERT, DELETE ON comment_likes, comment_saves, comment_reposts TO ss_api;
GRANT SELECT, INSERT ON admin_alerts TO ss_api, ss_worker;
GRANT UPDATE (severity, details, count, last_seen, acknowledged_at, acknowledged_by)
    ON admin_alerts TO ss_api, ss_worker;
GRANT UPDATE (resolved_at) ON admin_alerts TO ss_api;

GRANT SELECT ON review_cases, brief_jobs TO ss_worker;
GRANT UPDATE (status, attempts, lease, updated, result, error, model, duration_ms, provider, snapshot)
    ON brief_jobs TO ss_worker;
