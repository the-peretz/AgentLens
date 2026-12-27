from typing import Protocol

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError


class SlackClient(Protocol):
    def post_message(self, channel: str, blocks: list[dict], text: str) -> None: ...


class WebApiSlackClient:
    """Thin wrapper over slack_sdk.WebClient.chat_postMessage.

    Re-raises SlackApiError as a plain RuntimeError carrying the Slack error
    code, so callers (in particular the CLI's exit-code logic) never need to
    import slack_sdk types.
    """

    def __init__(self, token: str, *, retry: bool = True) -> None:
        if retry:
            self._client = WebClient(token=token)
        else:
            self._client = WebClient(token=token, retry_handlers=[])

    def post_message(self, channel: str, blocks: list[dict], text: str) -> None:
        try:
            self._client.chat_postMessage(channel=channel, blocks=blocks, text=text)
        except SlackApiError as exc:
            code = exc.response.get("error", "unknown_error") if exc.response else "unknown_error"
            raise RuntimeError(f"slack_error: {code}") from exc


class RecordingSlackClient:
    """Test double. Touches no network."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, list[dict], str]] = []

    def post_message(self, channel: str, blocks: list[dict], text: str) -> None:
        self.sent.append((channel, blocks, text))
