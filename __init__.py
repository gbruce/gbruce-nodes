# gbruce_nodes - ComfyUI custom node pack
# Minimal package exposing the custom node(s) plus the Krea 2 style catalogue.
__version__ = "0.3.0"

from .minimal_node import EchoNode, VersionNode
from .krea2_styles import NODE_CLASS_MAPPINGS as KREA2_NODES
from .krea2_styles import NODE_DISPLAY_NAME_MAPPINGS as KREA2_DISPLAY

NODE_CLASS_MAPPINGS = {
    "EchoNode": EchoNode,
    "VersionNode": VersionNode,
    **KREA2_NODES,
}

# Frontend: draws each style's example render inside Krea2StyleLoader.
WEB_DIRECTORY = "./web"

NODE_DISPLAY_NAME_MAPPINGS = {
    "EchoNode": "Echo (gbruce)",
    "VersionNode": "gbruce-nodes version",
    **KREA2_DISPLAY,
}

__all__ = [
    "NODE_CLASS_MAPPINGS",
    "NODE_DISPLAY_NAME_MAPPINGS",
    "EchoNode",
    "VersionNode",
    "__version__",
]

