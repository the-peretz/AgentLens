from cryptography.fernet import Fernet

from app.config import Settings


def validate_mcp_oauth_settings(settings: Settings) -> None:
    if not settings.mcp_oauth_enabled:
        return

    for name in (
        "oidc_issuer_url",
        "oidc_email_domain",
        "oidc_client_id",
        "oidc_client_secret",
        "mcp_oauth_encryption_key",
        "public_base_url",
    ):
        if not getattr(settings, name).strip():
            raise ValueError(f"{name} must be set when MCP OAuth is enabled")

    if not settings.oidc_issuer_url.startswith("https://"):
        raise ValueError("OIDC issuer must use HTTPS")

    try:
        Fernet(settings.mcp_oauth_encryption_key.encode())
    except (ValueError, TypeError):
        raise ValueError("mcp_oauth_encryption_key must be a valid Fernet key") from None

    if not settings.public_base_url.startswith("https://"):
        raise ValueError("public_base_url must use https when MCP OAuth is enabled")

    if settings.public_base_url.endswith("/"):
        raise ValueError("public_base_url must not end with / when MCP OAuth is enabled")
