"""Pure path-selection helpers for multi-root model compatibility links."""
from pathlib import Path, PureWindowsPath


def compatibility_link_path(source, roots, subdirectory, filename, supports_multiple_roots):
    """Choose a same-volume destination for a compatibility hardlink.

    Legacy Tela only sees the primary model root, so it must keep using that
    root. The patched multi-root engine can also see the source root, allowing
    a cross-drive alternative model to receive its standard-name hardlink
    beside the original without copying or moving any model data.
    """
    source_path = PureWindowsPath(str(source))
    root_paths = [PureWindowsPath(str(root)) for root in roots]
    if not root_paths:
        raise ValueError("at least one model root is required")
    destination = root_paths[0] / subdirectory / filename
    if source_path.drive.casefold() != destination.drive.casefold() and supports_multiple_roots:
        owner = next((root for root in root_paths
                      if source_path == root or root in source_path.parents), None)
        if owner is not None:
            destination = owner / subdirectory / filename
    return Path(str(destination))
