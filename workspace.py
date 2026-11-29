"""Alcance local de la CLI y registro de cambios en archivos del proyecto."""

from base64 import b64encode
from difflib import unified_diff
from hashlib import sha256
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


def verified_edit_diff(root, path, original, updated):
    """Compara los bytes previos a la edición con los verificados al escribir."""
    relative = path.relative_to(root).as_posix()
    before = (original or b"").decode("utf-8-sig").splitlines(keepends=True)
    after = updated.decode("utf-8-sig").splitlines(keepends=True)
    if original is None and not after:
        return f"--- /dev/null\n+++ b/{relative}\n"
    lines = unified_diff(before, after, fromfile="/dev/null" if original is None else f"a/{relative}",
                         tofile=f"b/{relative}", n=0)
    patch = ""
    for line in lines:
        row = line.rstrip("\r\n") + "\n" if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        if len(patch) + len(row) > 2400:
            return patch + "[Diff abreviado]\n"
        patch += row
    return patch


def verified_edit_delta(original, updated):
    """Guarda el tramo necesario para reconstruir el archivo previo a la edición."""
    if original is None:
        return {"antes": None, "despues": sha256(updated).hexdigest()}
    shared = min(len(original), len(updated))
    start = next((i for i, pair in enumerate(zip(original, updated)) if pair[0] != pair[1]), shared)
    suffix = next((i for i in range(shared - start) if original[-1 - i] != updated[-1 - i]), shared - start)
    old_end = len(original) - suffix
    return {"antes": sha256(original).hexdigest(), "despues": sha256(updated).hexdigest(),
            "inicio": start, "longitud_nueva": len(updated) - suffix - start,
            "tramo_anterior": b64encode(original[start:old_end]).decode("ascii")}


def verified_edit_report(steps):
    patches = [step["workspace_diff"] for step in steps
               if step["status"] == "verificada en disco" and step.get("workspace_diff")]
    if not patches:
        return ""
    patch = "\n".join(patches)
    if len(patch) > 7200:
        patch = patch[:7200].rsplit("\n", 1)[0] + "\n[Diff abreviado]\n"
    return "**Cambios verificados de StoneBot en este encargo**\n\n```diff\n" + patch.rstrip() + "\n```"
