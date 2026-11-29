"""Alcance local elegido explícitamente al abrir la CLI."""

from pathlib import Path

from local_files import LocalFiles, load_settings, local_path, path_identity
from stonebot_engine.safety import IsolationError


def open_workspace(value):
    path = local_path(Path(value).absolute())
    files = LocalFiles(load_settings())
    with files.target(path, directory=True):
        return path_identity(path)


def workspace_path(root, value):
    path = local_path(value)
    if root is not None and not path.is_relative_to(root):
        raise IsolationError("La ruta queda fuera de la carpeta de trabajo de la CLI.")
    return path
