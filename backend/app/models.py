import datetime as dt

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class DailyUserStats(Base):
    __tablename__ = "daily_user_stats"
    __table_args__ = (UniqueConstraint("date", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    prompts: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    subagents: Mapped[int] = mapped_column(Integer, default=0)
    api_errors: Mapped[int] = mapped_column(Integer, default=0)
    models_used: Mapped[dict] = mapped_column(JSON, default=dict)


class DailyModelStats(Base):
    __tablename__ = "daily_model_stats"
    __table_args__ = (UniqueConstraint("date", "model"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    model: Mapped[str] = mapped_column(String(100))
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class DailySkillStats(Base):
    __tablename__ = "daily_skill_stats"
    __table_args__ = (UniqueConstraint("date", "skill_name", "user_email", "source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    skill_name: Mapped[str] = mapped_column(String(200), index=True)
    plugin: Mapped[str] = mapped_column(String(200), default="")
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    source: Mapped[str] = mapped_column(String(40), default="")  # slash_command | tool_invocation
    invocations: Mapped[int] = mapped_column(Integer, default=0)
    successes: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailySkillTokenStats(Base):
    """Turn-attributed API spend per (skill, user, day) — APPROXIMATE.

    Joined from telemetry at prompt-turn grain: skill.result and api.request
    spans share claude.prompt.id, so each skill is credited the FULL token/
    cost total of every turn it ran in. A turn that ran two skills credits
    both (deliberate: this is a usage signal, not an exact meter — there is
    no per-skill token counter in the telemetry). Kept separate from
    DailySkillStats, whose grain includes `source`.
    """

    __tablename__ = "daily_skill_token_stats"
    __table_args__ = (UniqueConstraint("date", "skill_name", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    skill_name: Mapped[str] = mapped_column(String(200), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class DailyRepoStats(Base):
    __tablename__ = "daily_repo_stats"
    __table_args__ = (UniqueConstraint("date", "repo", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    repo: Mapped[str] = mapped_column(String(300), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    reads: Mapped[int] = mapped_column(Integer, default=0)
    edits: Mapped[int] = mapped_column(Integer, default=0)
    top_branch: Mapped[str] = mapped_column(String(300), default="")


class DailyContextStats(Base):
    __tablename__ = "daily_context_stats"
    __table_args__ = (UniqueConstraint("date", "file_path", "memory_type"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    file_path: Mapped[str] = mapped_column(String(500))
    memory_type: Mapped[str] = mapped_column(String(40), default="")
    sessions_loaded: Mapped[int] = mapped_column(Integer, default=0)


class DailyImpactStats(Base):
    __tablename__ = "daily_impact_stats"
    __table_args__ = (UniqueConstraint("date", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    loc_added: Mapped[int] = mapped_column(BigInteger, default=0)
    loc_removed: Mapped[int] = mapped_column(BigInteger, default=0)
    commits: Mapped[int] = mapped_column(Integer, default=0)
    prs: Mapped[int] = mapped_column(Integer, default=0)
    active_user_seconds: Mapped[int] = mapped_column(BigInteger, default=0)
    active_cli_seconds: Mapped[int] = mapped_column(BigInteger, default=0)
    edit_accepts: Mapped[int] = mapped_column(Integer, default=0)
    edit_rejects: Mapped[int] = mapped_column(Integer, default=0)
    sessions_fresh: Mapped[int] = mapped_column(Integer, default=0)
    sessions_resume: Mapped[int] = mapped_column(Integer, default=0)
    sessions_continue: Mapped[int] = mapped_column(Integer, default=0)


class DailyRepoImpactStats(Base):
    """Per-(repo, user, day) contribution counters from Claude Code telemetry.

    Same source metrics as DailyImpactStats, but keeping the
    `claude.repo.name` process tag that the person-level job discards.
    `prs_created` counts PR *creations* via Claude Code — the telemetry has
    no open/closed/merged state, so this is deliberately NOT "open PRs".
    """

    __tablename__ = "daily_repo_impact_stats"
    __table_args__ = (UniqueConstraint("date", "repo", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    repo: Mapped[str] = mapped_column(String(300), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    loc_added: Mapped[int] = mapped_column(BigInteger, default=0)
    loc_removed: Mapped[int] = mapped_column(BigInteger, default=0)
    commits: Mapped[int] = mapped_column(Integer, default=0)
    prs_created: Mapped[int] = mapped_column(Integer, default=0)


class DailySubagentStats(Base):
    """Per-(user, subagent type, repo, day) launch counters.

    `launches` counts `subagent.start` spans whose start falls in `date`, so it
    sums to `daily_user_stats.subagents`. `completed` is the launches that got
    a matching `subagent.stop` (stops with no start are orphans and never
    count). `total_duration_ms` sums stop-minus-start over the completed ones.
    `repo` is '' when the span carried none. `sessions` is distinct sessions for
    this exact key, so it is NOT summable across types.
    """

    __tablename__ = "daily_subagent_stats"
    __table_args__ = (UniqueConstraint("date", "user_email", "subagent_type", "repo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    subagent_type: Mapped[str] = mapped_column(String(200), index=True)
    repo: Mapped[str] = mapped_column(String(300), default="")
    launches: Mapped[int] = mapped_column(Integer, default=0)
    completed: Mapped[int] = mapped_column(Integer, default=0)
    total_duration_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    sessions: Mapped[int] = mapped_column(Integer, default=0)


class DailySubagentSessionStats(Base):
    """Per-(user, repo, day) count of DISTINCT sessions that launched subagents.

    Exists because `DailySubagentStats.sessions` is per type, so summing it
    across types counts a session once per type it used. A session is assigned
    the repo of its first launch of the day, so this table sums exactly across
    users and repos.
    """

    __tablename__ = "daily_subagent_session_stats"
    __table_args__ = (UniqueConstraint("date", "user_email", "repo"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    repo: Mapped[str] = mapped_column(String(300), default="")
    launches: Mapped[int] = mapped_column(Integer, default=0)
    sessions: Mapped[int] = mapped_column(Integer, default=0)


class DailySubagentModelStats(Base):
    """API requests split by the subagent type that made them.

    `attribution` is 'exact' when the api.request span carried
    `claude.subagent.id`, else 'estimated' (inferred from subagent start/stop
    windows). `subagent_type` is a real type or a pseudo type: '(main loop)'
    (no subagent window covers the request), '(ambiguous)' (several windows do)
    or '(unknown)' (tagged with an id whose type is not known). Rows with a
    user_email cover sessions that launched subagents; the one row set with
    user_email '' is the fleet-wide remainder (daily_model_stats minus those),
    which makes each day's rows sum back to daily_model_stats.
    """

    __tablename__ = "daily_subagent_model_stats"
    __table_args__ = (
        UniqueConstraint("date", "user_email", "subagent_type", "model", "attribution"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    subagent_type: Mapped[str] = mapped_column(String(200), index=True)
    model: Mapped[str] = mapped_column(String(100))
    attribution: Mapped[str] = mapped_column(String(16))
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class DailyUserModelConsistency(Base):
    """Whether each user stayed on one model for a whole session.

    APPROXIMATE by construction. `api.request` spans carry no subagent marker,
    so "which model was the user actually talking to" is inferred from prompt
    coverage: the main loop tracks distinct `claude.prompt.id` values closely,
    while subagent fan-out produces a large request count against very few
    prompts. A session counts as single-model when its top model by prompt
    coverage leads the runner-up by `_DOMINANCE_RATIO` (see aggregate.py).

    Real prompt counts are small -- single digits for most sessions -- so this
    is a coarse signal. Read `single_model_sessions / sessions` as a tendency
    across many sessions, never as a verdict on any one session.
    """

    __tablename__ = "daily_user_model_consistency"
    __table_args__ = (UniqueConstraint("date", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    single_model_sessions: Mapped[int] = mapped_column(Integer, default=0)
    dominant_family: Mapped[str] = mapped_column(String(40), default="")


class DailyMcpStats(Base):
    __tablename__ = "daily_mcp_stats"
    __table_args__ = (UniqueConstraint("date", "server_name", "transport"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    server_name: Mapped[str] = mapped_column(String(200), index=True)
    transport: Mapped[str] = mapped_column(String(40), default="")
    connections: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    disconnects: Mapped[int] = mapped_column(Integer, default=0)
    avg_connect_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailyMcpUserStats(Base):
    __tablename__ = "daily_mcp_user_stats"
    __table_args__ = (UniqueConstraint("date", "server_name", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    server_name: Mapped[str] = mapped_column(String(200), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    connections: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)


class SessionSummary(Base):
    __tablename__ = "session_summaries"

    session_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True, default="")
    user_name: Mapped[str] = mapped_column(String(200), default="")
    repo: Mapped[str] = mapped_column(String(300), index=True, default="")
    branch: Mapped[str] = mapped_column(String(300), default="")
    model: Mapped[str] = mapped_column(String(100), default="")
    terminal_type: Mapped[str] = mapped_column(String(40), default="")
    started_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    prompts: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    api_errors: Mapped[int] = mapped_column(Integer, default=0)


Index(
    "ix_session_summaries_user_email_started_at",
    SessionSummary.user_email,
    SessionSummary.started_at.desc().nulls_last(),
)


class ClaudePullRequest(Base):
    __tablename__ = "claude_pull_requests"

    pr_url: Mapped[str] = mapped_column(String(500), primary_key=True)
    repo: Mapped[str] = mapped_column(String(300), index=True)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300), default="")
    head_branch: Mapped[str] = mapped_column(String(300), default="")
    base_branch: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    session_id: Mapped[str] = mapped_column(String(100), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    github_login: Mapped[str] = mapped_column(String(100), default="")
    source: Mapped[str] = mapped_column(String(10), default="")


class SessionModelUsage(Base):
    __tablename__ = "session_model_usage"
    __table_args__ = (UniqueConstraint("date", "session_id", "model"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    session_id: Mapped[str] = mapped_column(String(100), index=True)
    model: Mapped[str] = mapped_column(String(100))
    requests: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class SessionActivity(Base):
    __tablename__ = "session_activity"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)
    active_user_seconds: Mapped[int] = mapped_column(BigInteger, default=0)
    active_cli_seconds: Mapped[int] = mapped_column(BigInteger, default=0)


class DailySessionCounts(Base):
    """What one session did on one day; `session_summaries` holds the totals."""

    __tablename__ = "daily_session_counts"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    session_id: Mapped[str] = mapped_column(String(100), primary_key=True, index=True)
    prompts: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    api_errors: Mapped[int] = mapped_column(Integer, default=0)


class OrgMember(Base):
    __tablename__ = "org_members"

    email: Mapped[str] = mapped_column(String(320), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    seat_tier: Mapped[str] = mapped_column(String(40), default="")
    org_name: Mapped[str] = mapped_column(String(100), default="")
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime)


class MemberSnapshot(Base):
    __tablename__ = "member_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    upload_id: Mapped[str] = mapped_column(String(36), index=True)
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime)
    email: Mapped[str] = mapped_column(String(320), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    seat_tier: Mapped[str] = mapped_column(String(40), default="")
    org_name: Mapped[str] = mapped_column(String(100), default="")


class ExtraUsageUpload(Base):
    """One committed CSV upload of an 'extra usage' export (shared-budget
    overage), for one team plan and EITHER one window (30/60/90 days) OR one
    calendar month -- exactly one of `window_days` / `month` is set.

    Snapshot-history like MemberSnapshot: uploads persist until retention cleanup. Readers
    resolve the latest upload per (org_name, window_days) by max(id) —
    autoincrement id, not uploaded_at, because two uploads can share a
    timestamp (tests reuse one fixed datetime; the API stamps one utcnow()
    per request). Entirely separate from the Coralogix rollup tables.
    """

    __tablename__ = "extra_usage_uploads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_name: Mapped[str] = mapped_column(String(100), index=True)
    window_days: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    month: Mapped[dt.date | None] = mapped_column(Date, nullable=True, index=True)
    uploaded_at: Mapped[dt.datetime] = mapped_column(DateTime)
    row_count: Mapped[int] = mapped_column(Integer, default=0)


class ExtraUsageRow(Base):
    """One member's row from an extra-usage CSV upload."""

    __tablename__ = "extra_usage_rows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("extra_usage_uploads.id"), index=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(40), default="")
    seat_tier: Mapped[str] = mapped_column(String(40), default="")
    last_active: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    days_active: Mapped[int] = mapped_column(Integer, default=0)
    chats: Mapped[int] = mapped_column(Integer, default=0)
    messages: Mapped[int] = mapped_column(Integer, default=0)
    projects_created: Mapped[int] = mapped_column(Integer, default=0)
    projects_used: Mapped[int] = mapped_column(Integer, default=0)
    pull_requests: Mapped[int] = mapped_column(Integer, default=0)
    code_sessions: Mapped[int] = mapped_column(Integer, default=0)
    file_edits: Mapped[int] = mapped_column(Integer, default=0)
    cowork_sessions: Mapped[int] = mapped_column(Integer, default=0)
    cowork_messages: Mapped[int] = mapped_column(Integer, default=0)
    artifacts_created: Mapped[int] = mapped_column(Integer, default=0)
    spend_usd: Mapped[float] = mapped_column(Float, default=0.0)


class OAuthClient(Base):
    __tablename__ = "oauth_clients"

    client_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    client_info: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime)
    last_used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class OAuthPendingLogin(Base):
    __tablename__ = "oauth_pending_logins"

    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(200))
    redirect_uri: Mapped[str] = mapped_column(Text)
    redirect_uri_provided_explicitly: Mapped[bool] = mapped_column(Boolean)
    code_challenge: Mapped[str] = mapped_column(Text)
    client_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes: Mapped[list] = mapped_column(JSON)
    resource: Mapped[str | None] = mapped_column(Text, nullable=True)
    upstream_code_verifier: Mapped[str] = mapped_column(String(128))
    nonce: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)


class OAuthAuthCode(Base):
    __tablename__ = "oauth_auth_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    redirect_uri: Mapped[str] = mapped_column(Text)
    redirect_uri_provided_explicitly: Mapped[bool] = mapped_column(Boolean)
    code_challenge: Mapped[str] = mapped_column(Text)
    scopes: Mapped[list] = mapped_column(JSON)
    resource: Mapped[str | None] = mapped_column(Text, nullable=True)
    upstream_refresh_enc: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)


class OAuthGrant(Base):
    __tablename__ = "oauth_grants"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(200), index=True)
    email: Mapped[str] = mapped_column(String(320))
    upstream_refresh_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    grant_id: Mapped[str] = mapped_column(ForeignKey("oauth_grants.id"), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime)
    used_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class ExtraUsageBudgetSnapshot(Base):
    """Append-only overage budget snapshot.

    ``used_credits`` and ``monthly_credit_limit`` are integer minor currency
    units (cents); ``cap.credits.exponent`` (observed as 2) is the authority
    and remains available in ``raw`` for re-deriving values.
    """

    __tablename__ = "extra_usage_budget_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_name: Mapped[str] = mapped_column(String(100), index=True)
    captured_at: Mapped[dt.datetime] = mapped_column(DateTime)
    period: Mapped[str] = mapped_column(String(40))
    currency: Mapped[str] = mapped_column(String(10))
    used_credits: Mapped[int] = mapped_column(Integer)
    monthly_credit_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean)
    out_of_credits: Mapped[bool] = mapped_column(Boolean)
    raw: Mapped[str] = mapped_column(Text)


class SlackDigestConfig(Base):
    __tablename__ = "slack_digest_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel: Mapped[str] = mapped_column(String(100))
    cron: Mapped[str] = mapped_column(String(50), default="0 8 * * 1")
    enabled: Mapped[bool] = mapped_column(default=True)
    sections: Mapped[dict] = mapped_column(JSON, default=dict)
    last_sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class RollupRun(Base):
    __tablename__ = "rollup_runs"
    __table_args__ = (UniqueConstraint("run_date", "job"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_date: Mapped[dt.date] = mapped_column(Date, index=True)
    job: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))  # completed | failed
    rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class DailyCoworkUserStats(Base):
    """Per-user daily Claude Desktop (Cowork) totals.

    Separate from DailyUserStats rather than a `source` column on it: adding
    `source` would change the grain of every existing row and force
    `WHERE source='cli'` into every current query -- a silent-wrong-number risk
    across the whole app.
    """

    __tablename__ = "daily_cowork_user_stats"
    __table_args__ = (UniqueConstraint("date", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    session_ids_seen: Mapped[int] = mapped_column(Integer, default=0)
    prompts: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    api_errors: Mapped[int] = mapped_column(Integer, default=0)
    models_used: Mapped[dict] = mapped_column(JSON, default=dict)
    effort_mix: Mapped[dict] = mapped_column(JSON, default=dict)
    speed_mix: Mapped[dict] = mapped_column(JSON, default=dict)


class DailyCoworkModelStats(Base):
    __tablename__ = "daily_cowork_model_stats"
    __table_args__ = (UniqueConstraint("date", "model"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    model: Mapped[str] = mapped_column(String(128), index=True)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class DailyCoworkToolStats(Base):
    """Tool accept/reject and success rates. The accept rate is the clearest
    signal of whether people trust the tool."""

    __tablename__ = "daily_cowork_tool_stats"
    __table_args__ = (UniqueConstraint("date", "tool_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    tool_name: Mapped[str] = mapped_column(String(256), index=True)
    decisions: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    results: Mapped[int] = mapped_column(Integer, default=0)
    successes: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailyCoworkHookStats(Base):
    __tablename__ = "daily_cowork_hook_stats"
    __table_args__ = (UniqueConstraint("date", "hook_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    hook_name: Mapped[str] = mapped_column(String(512), index=True)
    hook_event: Mapped[str] = mapped_column(String(64), default="")
    managed_only: Mapped[bool] = mapped_column(Boolean, default=False)
    executions: Mapped[int] = mapped_column(Integer, default=0)
    successes: Mapped[int] = mapped_column(Integer, default=0)
    blocking_errors: Mapped[int] = mapped_column(Integer, default=0)
    cancelled: Mapped[int] = mapped_column(Integer, default=0)
    non_blocking_errors: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailyCoworkPluginStats(Base):
    __tablename__ = "daily_cowork_plugin_stats"
    __table_args__ = (UniqueConstraint("date", "plugin_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    plugin_name: Mapped[str] = mapped_column(String(256), index=True)
    plugin_scope: Mapped[str] = mapped_column(String(64), default="")
    enabled_via: Mapped[str] = mapped_column(String(64), default="")
    marketplace_name: Mapped[str] = mapped_column(String(128), default="")
    loads: Mapped[int] = mapped_column(Integer, default=0)
    users: Mapped[int] = mapped_column(Integer, default=0)
    has_hooks: Mapped[bool] = mapped_column(Boolean, default=False)
    has_mcp: Mapped[bool] = mapped_column(Boolean, default=False)
    skill_path_count: Mapped[int] = mapped_column(Integer, default=0)


class DailyCoworkMcpStats(Base):
    __tablename__ = "daily_cowork_mcp_stats"
    __table_args__ = (UniqueConstraint("date", "server_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    server_name: Mapped[str] = mapped_column(String(256), index=True)
    connections: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    disconnects: Mapped[int] = mapped_column(Integer, default=0)
    avg_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailyCoworkMcpToolStats(Base):
    """Per-MCP-tool cost. Split from DailyCoworkMcpStats because connection
    health (mcp_server_connection) and tool cost (api_request) come from
    different events at different grains; one table would mean columns that are
    always null for half the rows."""

    __tablename__ = "daily_cowork_mcp_tool_stats"
    __table_args__ = (UniqueConstraint("date", "server_name", "tool_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    server_name: Mapped[str] = mapped_column(String(256), index=True)
    tool_name: Mapped[str] = mapped_column(String(256), index=True)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)


class DailyCoworkUserToolStats(Base):
    """Per-(user, tool, day) Desktop tool outcomes and decisions."""

    __tablename__ = "daily_cowork_user_tool_stats"
    __table_args__ = (UniqueConstraint("date", "user_email", "tool_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    tool_name: Mapped[str] = mapped_column(String(256))
    results: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)


class DailyCoworkUserHookStats(Base):
    """Per-(user, hook, managed_only, day). managed_only is a key, not an aggregate."""

    __tablename__ = "daily_cowork_user_hook_stats"
    __table_args__ = (
        UniqueConstraint("date", "user_email", "hook_name", "managed_only"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    hook_name: Mapped[str] = mapped_column(String(512))
    managed_only: Mapped[bool] = mapped_column(Boolean, default=False)
    executions: Mapped[int] = mapped_column(Integer, default=0)
    blocking_errors: Mapped[int] = mapped_column(Integer, default=0)


class DailyCoworkUserMcpStats(Base):
    """Per-(user, MCP server, day) Desktop connection outcomes."""

    __tablename__ = "daily_cowork_user_mcp_stats"
    __table_args__ = (UniqueConstraint("date", "server_name", "user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    server_name: Mapped[str] = mapped_column(String(256), index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    connections: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)


class DailyToolStats(Base):
    """Per-(tool, day) CLI tool outcomes — the CLI mirror of DailyCoworkToolStats."""

    __tablename__ = "daily_tool_stats"
    __table_args__ = (UniqueConstraint("date", "tool_name", "mcp_server_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    tool_name: Mapped[str] = mapped_column(String(256), index=True)
    mcp_server_name: Mapped[str] = mapped_column(String(256), index=True, default="")
    calls: Mapped[int] = mapped_column(Integer, default=0)
    successes: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    accepts: Mapped[int] = mapped_column(Integer, default=0)
    rejects: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_ms: Mapped[float] = mapped_column(Float, default=0.0)


class DailyUserToolStats(Base):
    """Per-(user, tool, day) CLI tool outcomes; the per-user cut of DailyToolStats."""

    __tablename__ = "daily_user_tool_stats"
    __table_args__ = (
        UniqueConstraint("date", "user_email", "tool_name", "mcp_server_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    tool_name: Mapped[str] = mapped_column(String(256))
    mcp_server_name: Mapped[str] = mapped_column(String(256), default="")
    calls: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    accepts: Mapped[int] = mapped_column(Integer, default=0)
    rejects: Mapped[int] = mapped_column(Integer, default=0)


class DailyUserCommandStats(Base):
    """Per-(user, Bash command family, day). Never holds a raw command line.

    `family` is a closed WATCHLIST name or "other". `prod_hint_calls` is an
    integer count, not a boolean. `sessions` is a lower bound (max across the
    raw tokens that mapped to the family).
    """

    __tablename__ = "daily_user_command_stats"
    __table_args__ = (UniqueConstraint("date", "user_email", "family"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(320), index=True)
    family: Mapped[str] = mapped_column(String(32))
    calls: Mapped[int] = mapped_column(Integer, default=0)
    prod_hint_calls: Mapped[int] = mapped_column(Integer, default=0)
    sessions: Mapped[int] = mapped_column(Integer, default=0)


class ScimUser(Base):
    """A user pushed from identity provider over SCIM 2.0.

    `scim_id` (identity provider's UID) is the PK, NOT email: SCIM addresses every
    resource by the id it assigned, and a PATCH naming a member uses that
    UID. Keying on email would make an email change arrive as an update to
    a row we cannot locate, creating a duplicate person instead.

    `email` is the JOIN key to the rest of the dashboard (DailyUserStats.
    user_email, OrgMember.email) and is stored LOWERCASE -- lowercased at the
    SCIM adapter boundary, exactly as app/seats/parser.py does for the CSV.
    One mixed-case email means one person permanently missing from their
    group with no error anywhere.

    Deliberately NOT related to OrgMember: that table is CSV-upload-owned, its
    `org_name` already means "Anthropic team plan" (see app/seats/teams.py),
    and SCIM must be free to know about people who hold no Claude Code seat.
    The two datasets meet only at read time, on lowercased email.
    """

    __tablename__ = "scim_users"

    scim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    user_name: Mapped[str] = mapped_column(String(320), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    deactivated_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime)


class ScimGroup(Base):
    """A identity provider user group.

    `display_name` is mutable on a stable `scim_id`, so a rename in identity provider
    is an UPDATE, not a new group. Consequence: the API filter accepts the
    group NAME for usability but must resolve through `scim_id` internally.
    """

    __tablename__ = "scim_groups"

    scim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200), index=True, unique=True)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime)


class ScimGroupMember(Base):
    """(group, user) membership -- its own table, never a column on ScimUser.

    A person is commonly in several groups. Same lesson app/seats/teams.py
    documents at length: keep person-level counts person-level. A join table
    lets a filtered query constrain rows via `IN` without ever multiplying a
    denominator (seat_adoption's total_seats must stay one-row-per-human).
    """

    __tablename__ = "scim_group_members"

    group_scim_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    user_scim_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)


class DailyOrgUsage(Base):
    __tablename__ = "daily_org_usage"
    __table_args__ = (UniqueConstraint("date", "user_email", "org_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(255), index=True)
    org_id: Mapped[str] = mapped_column(String(36))
    requests: Mapped[int] = mapped_column(Integer, default=0)
    cli_requests: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    cache_creation_tokens: Mapped[int] = mapped_column(BigInteger, default=0)
    limit_errors: Mapped[int] = mapped_column(Integer, default=0)
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    first_ts: Mapped[dt.datetime] = mapped_column(DateTime)
    last_ts: Mapped[dt.datetime] = mapped_column(DateTime)


class OrgSwitch(Base):
    __tablename__ = "org_switches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    user_email: Mapped[str] = mapped_column(String(255))
    ts: Mapped[dt.datetime] = mapped_column(DateTime)
    from_org: Mapped[str] = mapped_column(String(36))
    to_org: Mapped[str] = mapped_column(String(36))
    limit_driven: Mapped[bool] = mapped_column(Boolean)
    limit_kind: Mapped[str | None] = mapped_column(String(20), nullable=True)


class ClaudeOrg(Base):
    __tablename__ = "claude_orgs"

    org_uuid: Mapped[str] = mapped_column(String(36), primary_key=True)
    team_name: Mapped[str] = mapped_column(String(255))
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime)


class CollectorDevice(Base):
    __tablename__ = "collector_devices"
    __table_args__ = (CheckConstraint("slot BETWEEN 1 AND 5", name="ck_collector_device_slot"),)

    owner: Mapped[str] = mapped_column(String(320), primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True, default=1, server_default="1")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), index=True)
    updated_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    report: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (Index("ix_security_events_occurred_at_id", "occurred_at", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    occurred_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    actor: Mapped[str] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(64))
    status: Mapped[int] = mapped_column(Integer)


class NativeObservation(Base):
    __tablename__ = "daily_native_observations"
    __table_args__ = (
        Index("ix_daily_native_observations_signal_occurred_at", "signal", "occurred_at"),
    )

    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    occurred_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    signal: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(48))
    session_hash: Mapped[str | None] = mapped_column(String(64))
    measures: Mapped[dict] = mapped_column(JSONB)


class OtlpDiagnostic(Base):
    __tablename__ = "daily_otlp_diagnostics"

    date: Mapped[dt.date] = mapped_column(Date, primary_key=True)
    signal: Mapped[str] = mapped_column(String(8), primary_key=True)
    last_received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    last_accepted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    exports: Mapped[int] = mapped_column(BigInteger)
    accepted: Mapped[int] = mapped_column(BigInteger)
    rejected: Mapped[int] = mapped_column(BigInteger)
    unsupported: Mapped[int] = mapped_column(BigInteger)
    malformed: Mapped[int] = mapped_column(BigInteger)
    too_large: Mapped[int] = mapped_column(BigInteger)


class AutomationPreferences(Base):
    __tablename__ = "automation_preferences"
    __table_args__ = (CheckConstraint("id = 1"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    preferences: Mapped[dict] = mapped_column(JSONB)
    alert_email_since: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    alert_slack_since: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class AutomationDelivery(Base):
    __tablename__ = "automation_deliveries"

    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    period: Mapped[str] = mapped_column(String(10), primary_key=True)
    channel: Mapped[str] = mapped_column(String(5), primary_key=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(7))
