"""Prepara un commit de las ediciones verificadas con un índice desechable."""

from base64 import b64decode
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from native_files import snapshot
from read_tools import read_tool
from stonebot_engine.safety import check_path
from workspace import verified_edit_diff, workspace_path


PREPARE_COMMIT = read_tool(
    "prepare_workspace_commit", "Prepara un commit local con las ediciones verificadas por StoneBot en este encargo. "
    "Crea una referencia de entrega independiente y conserva los cambios preparados por el usuario. Requiere confirmación.",
    {"message": {"type": "string", "minLength": 1, "maxLength": 500}}, ["message"],
)


@dataclass(frozen=True)
class CommitFile:
    path: Path
    relative: str
    mode: str
    original: bytes | None
    content: bytes
    observed: str


@dataclass(frozen=True)
class CommitPlan:
    executable: str
    root: Path
    head: str
    files: tuple[CommitFile, ...]
    message: str

    def preview(self):
        return {"Repositorio": str(self.root), "Base": self.head, "Mensaje": self.message,
                "Archivos": [file.relative for file in self.files], "Diff": "\n".join(
                    verified_edit_diff(self.root, file.path, file.original, file.content) for file in self.files)}


def git(executable, root, *args, stdin=None, index=None, hooks=None):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    config = ["-c", f"core.hooksPath={hooks}"] if hooks is not None else []
    command = [executable, "--no-pager", "--literal-pathspecs", "-c", "core.fsmonitor=false",
               "-c", "core.splitIndex=false", *config, *args]
    try:
        result = subprocess.run(command, cwd=root, env=env, input=stdin if stdin is not None else b"",
                                capture_output=True, timeout=8,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"Git agotó el tiempo para {args[0]}.") from exc
    if result.returncode:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[:400]
        raise ValueError(f"Git no pudo completar {args[0]}. {detail}".strip())
    return result.stdout


def reconstruct(current, deltas, relative):
    content = current
    for delta in reversed(deltas):
        if content is None or sha256(content).hexdigest() != delta["despues"]:
            raise ValueError(f"{relative} cambió fuera de las ediciones registradas.")
        if delta["antes"] is None:
            content = None
            continue
        start = delta["inicio"]
        end = start + delta["longitud_nueva"]
        content = content[:start] + b64decode(delta["tramo_anterior"], validate=True) + content[end:]
        if sha256(content).hexdigest() != delta["antes"]:
            raise ValueError(f"No pude verificar la revisión anterior de {relative}.")
    return content


def merge_edit(executable, root, scratch, relative, head, before, after):
    if head == before or head == after:
        return after
    # Los blobs Git suelen almacenar LF aunque el archivo de Windows use CRLF.
    if b"\r\n" not in head:
        before = before.replace(b"\r\n", b"\n")
        after = after.replace(b"\r\n", b"\n")
    inputs = [scratch / name for name in ("head", "before", "after")]
    for path, data in zip(inputs, (head, before, after)):
        path.write_bytes(data)
    try:
        return git(executable, root, "merge-file", "-p", "--", *map(str, inputs))
    except ValueError as exc:
        raise ValueError(f"Las ediciones de {relative} se solapan con cambios previos.") from exc


def prepare_commit(root, steps, files, message):
    if not (executable := shutil.which("git.exe" if os.name == "nt" else "git")):
        raise ValueError("Git no está disponible en PATH.")
    executable = check_path(executable, reject_hard_links=False)
    if not message.strip() or "\0" in message:
        raise ValueError("Indica un mensaje para el commit.")
    top = Path(git(executable, root, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    if top != root:
        raise ValueError("Abre la CLI en la raíz del repositorio Git.")
    head = git(executable, root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
    edits = {}
    for step in steps:
        if step["tool"] == "edit_local_text" and step["status"] == "verificada en disco" and step.get("workspace_changed"):
            path = workspace_path(root, step["arguments"]["path"])
            if not step.get("workspace_delta"):
                raise ValueError(f"Falta el registro exacto de la edición de {path.name}.")
            edits.setdefault(path, []).append(step["workspace_delta"])
    if not edits:
        raise ValueError("No hay ediciones verificadas en este encargo para preparar un commit.")
    if files.mode("read") not in {"allow", "ask"}:
        raise ValueError("La política de archivos locales impide comprobar las ediciones.")

    changes = []
    with TemporaryDirectory(prefix="stonebot-git-") as tmp:
        for path, deltas in edits.items():
            relative = path.relative_to(root).as_posix()
            after = snapshot(files, path)
            before = reconstruct(after, deltas, relative)
            entry = git(executable, root, "ls-tree", "-z", head, "--", relative)
            original = None
            mode = "100644"
            if entry:
                mode, kind, blob = entry.split(b"\t", 1)[0].decode("ascii").split()
                if kind != "blob" or mode not in {"100644", "100755"} or before is None:
                    raise ValueError(f"{relative} ya tiene una entrada incompatible en la revisión base.")
                original = git(executable, root, "cat-file", "blob", blob)
                original.decode("utf-8-sig")
                after = merge_edit(executable, root, Path(tmp), relative, original, before, after)
            elif before is not None:
                raise ValueError(f"{relative} contiene trabajo previo sin registrar en Git.")
            if after != original:
                changes.append(CommitFile(path, relative, mode, original, after, deltas[-1]["despues"]))
    if not changes:
        raise ValueError("Las ediciones no producen cambios respecto a la revisión base.")
    return CommitPlan(executable, root, head, tuple(changes), message.strip())


def register_commit(plan, files):
    def run(*args, **options):
        return git(plan.executable, plan.root, *args, **options)

    if files.mode("read") not in {"allow", "ask"}:
        raise ValueError("Cambió la política de archivos locales.")
    for file in plan.files:
        if sha256(snapshot(files, file.path)).hexdigest() != file.observed:
            raise ValueError(f"{file.relative} cambió después de preparar el commit.")
    if run("rev-parse", "--verify", "HEAD").decode("ascii").strip() != plan.head:
        raise ValueError("Cambió la revisión base del repositorio.")
    with TemporaryDirectory(prefix="stonebot-git-") as tmp:
        scratch = Path(tmp)
        index = scratch / "index"
        run("read-tree", plan.head, index=index)
        for file in plan.files:
            blob = run("hash-object", "-w", "--stdin", stdin=file.content).decode("ascii").strip()
            run("update-index", "--add", "--cacheinfo", f"{file.mode},{blob},{file.relative}", index=index)
        tree = run("write-tree", index=index).decode("ascii").strip()
        commit = run("commit-tree", tree, "-p", plan.head, "--no-gpg-sign",
                     stdin=plan.message.encode("utf-8")).decode("ascii").strip()
        ref = f"refs/stonebot/entregas/{commit}"
        run("update-ref", "--no-deref", ref, commit, "", hooks=scratch)
        if run("rev-parse", "--verify", ref).decode("ascii").strip() != commit:
            raise ValueError("No pude verificar la referencia de entrega.")
    return commit, ref
