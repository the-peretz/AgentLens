import ipaddress
import re
import sys
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    monthly_cli_budget_usd: Decimal = Field(
        default=Decimal(0),
        ge=0,
        le=Decimal(str(sys.float_info.max)),  # Keep the JSON number finite.
        allow_inf_nan=False,
        decimal_places=2,
    )
    retention_days: int = Field(default=0, ge=0, le=3650)
    agentlens_demo: bool = False
    database_url: str = ""
    database_password_file: str = ""
    auth_provider: str = "oidc"
    github_org: str = ""
    oidc_email_domain: str = ""
    extension_id: str = Field(default="", pattern=r"^([a-p]{32})?$")
    claude_application: str = Field(default="claude-code", pattern=r"^[a-zA-Z0-9_.-]+$")
    cowork_application: str = Field(default="cowork", pattern=r"^[a-zA-Z0-9_.-]+$")
    coralogix_api_key: str = ""
    coralogix_query_url: str = "https://api.eu1.coralogix.com/api/v1/dataprime/query"
    cache_ttl_live_seconds: int = 300
    cache_ttl_slow_seconds: int = 3600
    mcp_enabled: bool = False
    mcp_bearer_token: str = ""
    mcp_oauth_enabled: bool = False
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    mcp_oauth_encryption_key: str = ""
    oidc_issuer_url: str = ""
    scim_enabled: bool = False
    scim_bearer_token: str = ""
    ingest_bearer_token: str = ""
    otlp_bearer_token: str = ""
    max_body_bytes: int = 5_242_880
    small_body_limit_bytes: int = 65_536
    public_base_url: str = "http://localhost:8000"
    dataprime_max_rows: int = 5_000
    dataprime_max_window_days: int = 90
    multi_seat_idle_days: int = 21
    multi_seat_low_share_pct: float = 5.0
    multi_seat_digest_enabled: bool = False
    rollup_backfill_delay_seconds: float = 2.0
    workspace_org: str = ""
    workspace_team: str = ""
    workspace_members: str = ""
    admin_emails: str = ""
    security_emails: str = ""
    security_internal_domains: str = ""
    security_internal_github_owners: str = ""
    security_allowed_external_emails: str = ""
    security_known_org_ids: str = ""
    jira_base_url: str = ""
    jira_project_keys: str = ""
    dev_viewer_email: str = ""

    def allows_email(self, email: str) -> bool:
        email = email.strip().lower()
        domain = self.oidc_email_domain.strip().lower()
        if not domain or email.count("@") != 1 or not email.endswith("@" + domain):
            return False
        if self.workspace_org or self.workspace_team or self.workspace_members:
            return email in {m.strip().lower() for m in self.workspace_members.split(",")}
        return True

    @model_validator(mode="after")
    def configure(self):
        if self.workspace_org or self.workspace_team:
            if not self.workspace_org.strip() or not self.workspace_team.strip():
                raise ValueError("Supply both workspace identifiers")
            members = self.workspace_members.split(",")
            if any(not self.allows_email(m) or not m.strip().partition("@")[0] for m in members):
                raise ValueError("Supply workspace members in the configured email domain")
        if self.database_password_file:
            password = Path(self.database_password_file).read_text().strip()
            if not password or not password.isalnum():
                raise ValueError("Expected a generated database password")
            self.database_url = f"postgresql+psycopg://agentlens:{password}@db/agentlens"
        if not self.database_url:
            raise ValueError("Supply DATABASE_URL or DATABASE_PASSWORD_FILE")
        credentials = [
            self.scim_bearer_token, self.mcp_bearer_token,
            self.ingest_bearer_token, self.otlp_bearer_token,
        ]
        supplied = [t for t in credentials if t]
        if len(set(supplied)) != len(supplied) or any(t.strip() != t for t in supplied):
            raise ValueError("Tokens must be distinct without whitespace")
        if any(t == "REPLACE_ME" for t in supplied):
            raise ValueError("Do not use placeholder credentials")
        if self.agentlens_demo:
            if supplied or self.coralogix_api_key or self.scim_enabled or self.mcp_enabled:
                raise ValueError("Configure integrations in team mode only")
            self.dev_viewer_email = self.security_emails = self.admin_emails = "demo@example.org"
            self.security_internal_domains = "example.org"
            self.security_internal_github_owners = "example"
        elif self.dev_viewer_email:
            raise ValueError("DEV_VIEWER_EMAIL is not available in team mode")
        if not self.agentlens_demo:
            if self.auth_provider not in {"oidc", "google", "github"}:
                raise ValueError("Unsupported AUTH_PROVIDER")
            if self.auth_provider == "github" and not re.fullmatch(
                r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?", self.github_org
            ):
                raise ValueError("GitHub sign-in requires GITHUB_ORG")
            if self.mcp_oauth_enabled and self.auth_provider != "oidc":
                raise ValueError("MCP OAuth requires the OIDC provider")
            urls = ["public_base_url", "coralogix_query_url"]
            if self.auth_provider == "oidc":
                urls.append("oidc_issuer_url")
            for name in urls:
                value = getattr(self, name)
                parsed = urlsplit(value)
                if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                        or parsed.query or parsed.fragment or any(c.isspace() for c in value)
                        or (name == "public_base_url" and parsed.path)):
                    raise ValueError(f"Invalid HTTPS setting for {name}")
                if name == "public_base_url":
                    if not parsed.netloc.isascii():
                        raise ValueError(
                            "public_base_url needs an ASCII host: use its xn-- form"
                        )
                    # Browsers send Origin with a lowercase host and no default port, and
                    # origin checks compare text.
                    host = parsed.hostname
                    if ":" in host:
                        host = f"[{ipaddress.ip_address(host).compressed}]"
                    port = "" if parsed.port in (None, 443) else f":{parsed.port}"
                    self.public_base_url = f"https://{host}{port}"
            if not re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", self.oidc_email_domain):
                raise ValueError("Supply a single OIDC email domain")
        if self.mcp_oauth_enabled and not self.mcp_enabled:
            raise ValueError("MCP OAuth requires MCP_ENABLED")
        return self

    model_config = {"env_file": ".env", "extra": "ignore", "hide_input_in_errors": True}


@lru_cache
def get_settings() -> Settings:
    return Settings()
