"""Parse AsyncAPI 2.x and 3.x documents into the internal :mod:`asyncapi2tf.model`.

The two spec versions differ enough that they need separate handling:

* **2.x** uses ``publish``/``subscribe`` operations nested *inside* each channel,
  where the operation verb is from the *application's* point of view.
* **3.x** moves operations to a top-level ``operations`` map that references
  channels, and renames the verbs to ``send``/``receive``.

We normalize both onto the same model so the generator stays version-agnostic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Union

import yaml

from asyncapi2tf.model import (
    Channel,
    Operation,
    Server,
    SolaceModel,
    Subscription,
)


class AsyncAPIParseError(ValueError):
    """Raised when a document cannot be understood as a supported AsyncAPI spec."""


def load_spec(source: Union[str, Path]) -> Dict[str, Any]:
    """Load a YAML or JSON AsyncAPI document from a file path."""
    path = Path(source)
    if not path.is_file():
        raise AsyncAPIParseError(f"Spec file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        # yaml.safe_load handles JSON too, since JSON is a subset of YAML.
        data = yaml.safe_load(handle)
    if not isinstance(data, dict):
        raise AsyncAPIParseError("Top-level AsyncAPI document must be a mapping.")
    return data


def parse(source: Union[str, Path]) -> SolaceModel:
    """Parse a spec file into a :class:`SolaceModel`."""
    return parse_dict(load_spec(source))


def parse_dict(doc: Dict[str, Any]) -> SolaceModel:
    """Parse an already-loaded AsyncAPI document mapping."""
    version = str(doc.get("asyncapi", "")).strip()
    if not version:
        raise AsyncAPIParseError(
            "Missing required 'asyncapi' version field; is this an AsyncAPI document?"
        )

    major = version.split(".", 1)[0]
    if major == "2":
        return _parse_v2(doc, version)
    if major == "3":
        return _parse_v3(doc, version)
    raise AsyncAPIParseError(
        f"Unsupported AsyncAPI version '{version}'. Supported: 2.x and 3.x."
    )


# --------------------------------------------------------------------------- #
# Shared helpers
# --------------------------------------------------------------------------- #

def _info(doc: Dict[str, Any]) -> Dict[str, Any]:
    info = doc.get("info") or {}
    return info if isinstance(info, dict) else {}


def _vpn_from_doc(doc: Dict[str, Any]) -> str:
    """Allow an optional Solace VPN hint via a vendor extension.

    Operators can set ``x-solace-msg-vpn`` at the document root or under any
    server. Defaults to ``default`` which is the out-of-the-box VPN name.
    """
    if "x-solace-msg-vpn" in doc:
        return str(doc["x-solace-msg-vpn"])
    servers = doc.get("servers") or {}
    if isinstance(servers, dict):
        for server in servers.values():
            if isinstance(server, dict) and "x-solace-msg-vpn" in server:
                return str(server["x-solace-msg-vpn"])
    return "default"


# --------------------------------------------------------------------------- #
# AsyncAPI 2.x
# --------------------------------------------------------------------------- #

def _parse_v2(doc: Dict[str, Any], version: str) -> SolaceModel:
    info = _info(doc)
    model = SolaceModel(
        title=str(info.get("title", "asyncapi")),
        version=str(info.get("version", "")),
        asyncapi_version=version,
        msg_vpn_name=_vpn_from_doc(doc),
    )

    servers = doc.get("servers") or {}
    if isinstance(servers, dict):
        for name, raw in servers.items():
            if not isinstance(raw, dict):
                continue
            model.servers.append(
                Server(
                    name=str(name),
                    protocol=str(raw.get("protocol", "")),
                    host=str(raw.get("url", "")),
                    description=str(raw.get("description", "")),
                )
            )

    channels = doc.get("channels") or {}
    if not isinstance(channels, dict):
        raise AsyncAPIParseError("'channels' must be a mapping in AsyncAPI 2.x.")

    for address, raw in channels.items():
        if not isinstance(raw, dict):
            continue
        channel = Channel(
            name=str(address),
            address=str(address),
            description=str(raw.get("description", "")),
        )
        # In 2.x the channel address itself is the topic the queue subscribes to.
        channel.subscriptions.append(
            Subscription(topic=str(address), description="AsyncAPI channel address")
        )

        # publish: the application publishes -> the broker receives (ingress).
        # subscribe: the application subscribes -> the broker delivers (egress).
        for verb, action in (("publish", "send"), ("subscribe", "receive")):
            op_raw = raw.get(verb)
            if isinstance(op_raw, dict):
                channel.operations.append(
                    Operation(
                        name=str(op_raw.get("operationId", f"{address}_{verb}")),
                        action=action,
                        channel_name=str(address),
                        summary=str(op_raw.get("summary", "")),
                    )
                )

        model.channels.append(channel)

    return model


# --------------------------------------------------------------------------- #
# AsyncAPI 3.x
# --------------------------------------------------------------------------- #

def _resolve_ref(doc: Dict[str, Any], ref: str) -> Dict[str, Any]:
    """Resolve a local JSON ``$ref`` like ``#/channels/orders``."""
    if not ref.startswith("#/"):
        return {}
    node: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return {}
    return node if isinstance(node, dict) else {}


def _channel_key_for_ref(doc: Dict[str, Any], ref: str) -> str:
    """Return the channel map key referenced by ``#/channels/<key>``."""
    prefix = "#/channels/"
    if ref.startswith(prefix):
        return ref[len(prefix):].replace("~1", "/").replace("~0", "~")
    return ref


def _parse_v3(doc: Dict[str, Any], version: str) -> SolaceModel:
    info = _info(doc)
    model = SolaceModel(
        title=str(info.get("title", "asyncapi")),
        version=str(info.get("version", "")),
        asyncapi_version=version,
        msg_vpn_name=_vpn_from_doc(doc),
    )

    servers = doc.get("servers") or {}
    if isinstance(servers, dict):
        for name, raw in servers.items():
            if not isinstance(raw, dict):
                continue
            # 3.x splits the URL into host + pathname.
            host = str(raw.get("host", "")) or str(raw.get("url", ""))
            model.servers.append(
                Server(
                    name=str(name),
                    protocol=str(raw.get("protocol", "")),
                    host=host,
                    description=str(raw.get("description", "")),
                )
            )

    channels_raw = doc.get("channels") or {}
    if not isinstance(channels_raw, dict):
        raise AsyncAPIParseError("'channels' must be a mapping in AsyncAPI 3.x.")

    # Build channels keyed by their map key (operations reference these keys).
    channels: Dict[str, Channel] = {}
    for key, raw in channels_raw.items():
        if not isinstance(raw, dict):
            continue
        address = str(raw.get("address", key))
        channel = Channel(
            name=str(key),
            address=address,
            description=str(raw.get("description", "")),
        )
        channel.subscriptions.append(
            Subscription(topic=address, description="AsyncAPI channel address")
        )
        channels[str(key)] = channel

    # Operations are top-level in 3.x and reference channels via $ref.
    operations_raw = doc.get("operations") or {}
    if isinstance(operations_raw, dict):
        for op_id, raw in operations_raw.items():
            if not isinstance(raw, dict):
                continue
            action = str(raw.get("action", "")).lower()
            if action not in ("send", "receive"):
                continue
            channel_ref = (raw.get("channel") or {})
            ref = channel_ref.get("$ref", "") if isinstance(channel_ref, dict) else ""
            channel_key = _channel_key_for_ref(doc, ref)
            channel = channels.get(channel_key)
            if channel is None:
                continue
            channel.operations.append(
                Operation(
                    name=str(op_id),
                    action=action,
                    channel_name=channel.name,
                    summary=str(raw.get("summary", "")),
                )
            )

    model.channels = list(channels.values())
    return model


__all__ = ["parse", "parse_dict", "load_spec", "AsyncAPIParseError"]
