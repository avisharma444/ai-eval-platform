"""Application plugins. This is the only place plugins are named.

The core never imports this package; adding an application pattern means adding
a package here and one line in `build_registry`.
"""

from app.core.registry import PluginRegistry
from app.plugins.classifier import ClassifierPlugin
from app.plugins.conversation import ConversationPlugin
from app.plugins.rag import RagPlugin


def build_registry() -> PluginRegistry:
    registry = PluginRegistry()
    registry.register(RagPlugin())
    registry.register(ClassifierPlugin())
    registry.register(ConversationPlugin())
    return registry
