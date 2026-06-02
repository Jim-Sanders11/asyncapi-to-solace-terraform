"""asyncapi2tf - Generate Solace PubSub+ Terraform from an AsyncAPI spec.

This package parses an AsyncAPI 2.x or 3.x document, normalizes it into a small
internal model, and renders Terraform (HCL) configuration that uses Solace's
official ``solacebroker`` provider and Terraform modules.
"""

from asyncapi2tf.model import Channel, Operation, Server, Subscription, SolaceModel

__all__ = [
    "Channel",
    "Operation",
    "Server",
    "Subscription",
    "SolaceModel",
    "__version__",
]

__version__ = "0.1.0"
