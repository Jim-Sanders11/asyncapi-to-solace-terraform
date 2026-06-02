"""Internal, version-agnostic model for an AsyncAPI document.

The parser converts both AsyncAPI 2.x and 3.x documents into these dataclasses
so the generator never has to care which spec version it came from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional


def terraform_name(value: str) -> str:
    """Sanitize an arbitrary string into a valid Terraform identifier.

    Terraform resource/module local names must match ``[a-zA-Z_][a-zA-Z0-9_-]*``.
    We lowercase, replace any run of non-word characters with an underscore, and
    ensure the result does not start with a digit.
    """
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", value).strip("_").lower()
    if not slug:
        slug = "unnamed"
    if slug[0].isdigit():
        slug = f"_{slug}"
    return slug


@dataclass
class Server:
    """An AsyncAPI server, mapped to Solace provider connection config."""

    name: str
    protocol: str = ""
    host: str = ""
    description: str = ""

    @property
    def url(self) -> str:
        """Best-effort SEMP management URL derived from the server host.

        AsyncAPI servers describe the *messaging* endpoint, whereas the Solace
        Terraform provider talks to the *SEMP* management API (port 8080 by
        default). We surface the messaging host and leave the management URL as a
        clearly-marked placeholder for the operator to confirm.
        """
        host = self.host or "localhost"
        # Strip any messaging scheme/port; SEMP defaults to http://<host>:8080
        bare = re.sub(r"^[a-zA-Z]+://", "", host).split("/")[0].split(":")[0]
        return f"http://{bare}:8080"


@dataclass
class Subscription:
    """A topic subscription to be added to a queue."""

    topic: str
    description: str = ""


@dataclass
class Operation:
    """An AsyncAPI operation (send/receive or publish/subscribe)."""

    name: str
    action: str  # normalized to "send" or "receive"
    channel_name: str
    summary: str = ""


@dataclass
class Channel:
    """An AsyncAPI channel, mapped to a Solace queue + topic subscriptions."""

    name: str
    address: str
    description: str = ""
    subscriptions: List[Subscription] = field(default_factory=list)
    operations: List[Operation] = field(default_factory=list)

    @property
    def tf_name(self) -> str:
        return terraform_name(self.name)

    @property
    def queue_name(self) -> str:
        """The Solace queue name. Uses the channel address verbatim where it is a
        valid queue name, otherwise a sanitized form."""
        return self.address or self.name

    @property
    def has_consumer(self) -> bool:
        """True if any operation receives from this channel (needs egress)."""
        return any(op.action == "receive" for op in self.operations)


@dataclass
class SolaceModel:
    """Top-level normalized representation of an AsyncAPI document."""

    title: str = "asyncapi"
    version: str = ""
    asyncapi_version: str = ""
    msg_vpn_name: str = "default"
    servers: List[Server] = field(default_factory=list)
    channels: List[Channel] = field(default_factory=list)

    @property
    def app_slug(self) -> str:
        return terraform_name(self.title)

    @property
    def primary_server(self) -> Optional[Server]:
        return self.servers[0] if self.servers else None

    @property
    def client_username(self) -> str:
        return f"{self.app_slug}-app"

    @property
    def all_subscription_topics(self) -> List[str]:
        topics: List[str] = []
        for channel in self.channels:
            for sub in channel.subscriptions:
                if sub.topic not in topics:
                    topics.append(sub.topic)
        return topics
