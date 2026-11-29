"""Prepara e integra entregas verificadas de Git con un índice desechable."""

from base64 import b64decode
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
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
INTEGRATE_DELIVERY = read_tool(
    "integrate_workspace_delivery", "Integra una entrega local de StoneBot en una rama nueva sin cambiar de rama. "
    "Usa la referencia de entrega y el nombre de rama indicados por el usuario. Requiere confirmación.",
    {"delivery": {"type": "string", "description": "Referencia completa refs/stonebot/entregas/<id>"},
     "branch": {"type": "string", "description": "Nombre de la rama nueva, sin refs/heads/"},
     "base": {"type": "string", "description": "Rama local base, sin refs/heads/. Por defecto, HEAD."}},
    ["delivery", "branch"],
)
DELIVERY_TOOLS = (PREPARE_COMMIT, INTEGRATE_DELIVERY)
DELIVERY_NAMES = {tool.function.name for tool in DELIVERY_TOOLS}


class MergeConflict(ValueError):
    pass


@dataclass(frozen=True)
class CommitFile:
    path: Path
    relative: str
    mode: str
    original: bytes | None
    content: bytes
    observed: str | None = None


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


@dataclass(frozen=True)
class IntegrationPlan:
    commit: CommitPlan
    source: str
    delivery: str
    base_ref: str
    branch_ref: str
    parent: str

    def preview(self):
        return {**self.commit.preview(), "Referencia base": self.base_ref, "Entrega": self.source,
                "Rama nueva": self.branch_ref.removeprefix("refs/heads/")}


def git(executable, root, *args, stdin=None, index=None, hooks=None):
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1",
               GIT_NO_REPLACE_OBJECTS="1")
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
        if args[0] == "merge-file" and 0 < result.returncode < 128:
            raise MergeConflict(detail)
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
    inputs = [scratch / name for name in ("head", "before", "after")]
    for path, data in zip(inputs, (head, before, after)):
        path.write_bytes(data)
    try:
        return git(executable, root, "merge-file", "-p", "--", *map(str, inputs))
    except MergeConflict as exc:
        raise MergeConflict(f"Las ediciones de {relative} se solapan con cambios previos.") from exc


def repository_git(root):
    if not (executable := shutil.which("git.exe" if os.name == "nt" else "git")):
        raise ValueError("Git no está disponible en PATH.")
    executable = check_path(executable, reject_hard_links=False)
    top = Path(git(executable, root, "rev-parse", "--show-toplevel").decode("utf-8").strip()).resolve()
    if top != root:
        raise ValueError("Abre la CLI en la raíz del repositorio Git.")
    return executable


def prepare_commit(root, steps, files, message):
    executable = repository_git(root)
    if not message.strip() or "\0" in message:
        raise ValueError("Indica un mensaje para el commit.")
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
                if original not in (before, after) and b"\r\n" not in original:
                    # Adapta la edición de Windows al formato del blob base.
                    before = before.replace(b"\r\n", b"\n")
                    after = after.replace(b"\r\n", b"\n")
                after = merge_edit(executable, root, Path(tmp), relative, original, before, after)
            elif before is not None:
                raise ValueError(f"{relative} contiene trabajo previo sin registrar en Git.")
            if after != original:
                changes.append(CommitFile(path, relative, mode, original, after, deltas[-1]["despues"]))
    if not changes:
        raise ValueError("Las ediciones no producen cambios respecto a la revisión base.")
    return CommitPlan(executable, root, head, tuple(changes), message.strip())


def write_commit(plan, scratch):
    index = scratch / "index"

    def run(*args, **options):
        return git(plan.executable, plan.root, *args, **options)

    run("read-tree", plan.head, index=index)
    for file in plan.files:
        blob = run("hash-object", "-w", "--stdin", stdin=file.content).decode("ascii").strip()
        run("update-index", "--add", "--cacheinfo", f"{file.mode},{blob},{file.relative}", index=index)
    tree = run("write-tree", index=index).decode("ascii").strip()
    return run("commit-tree", tree, "-p", plan.head, "--no-gpg-sign",
               stdin=plan.message.encode("utf-8")).decode("ascii").strip()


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
        commit = write_commit(plan, scratch)
        ref = f"refs/stonebot/entregas/{commit}"
        run("update-ref", "--no-deref", ref, commit, "", hooks=scratch)
        if run("rev-parse", "--verify", ref).decode("ascii").strip() != commit:
            raise ValueError("No pude verificar la referencia de entrega.")
    return commit, ref


def local_branch(run, name):
    if not name or name.startswith(("-", "refs/")):
        raise ValueError("Indica un nombre de rama local válido.")
    ref = f"refs/heads/{name}"
    run("check-ref-format", ref)
    return ref


def require_new_branch(run, ref):
    branches = run("for-each-ref", "--format=%(refname)", "refs/heads").decode("utf-8").splitlines()
    worktrees = run("worktree", "list", "--porcelain", "-z").decode("utf-8").split("\0")
    branches.extend(field.removeprefix("branch ") for field in worktrees if field.startswith("branch "))
    if any(branch.casefold() == ref.casefold() for branch in branches):
        raise ValueError(f"La rama {ref.removeprefix('refs/heads/')} ya existe o está activa en un árbol de trabajo.")


def tree_file(run, revision, relative):
    entry = run("ls-tree", "-z", revision, "--", relative)
    if not entry:
        return None, None
    mode, kind, blob = entry.split(b"\t", 1)[0].decode("ascii").split()
    if kind != "blob" or mode not in {"100644", "100755"}:
        raise MergeConflict(f"La entrada {relative} es incompatible con una entrega de archivos de texto.")
    content = run("cat-file", "blob", blob)
    try:
        content.decode("utf-8-sig")
    except UnicodeError as exc:
        raise MergeConflict(f"{relative} contiene datos incompatibles con una edición de texto UTF-8.") from exc
    return mode, content


def prepare_integration(root, source, branch, base=None):
    executable = repository_git(root)

    def run(*args, **options):
        return git(executable, root, *args, **options)

    match = re.fullmatch(r"refs/stonebot/entregas/([0-9a-f]{40}|[0-9a-f]{64})", source)
    if not match or run("rev-parse", "--verify", source).decode("ascii").strip() != match[1]:
        raise ValueError("Indica la referencia completa de una entrega local verificada de StoneBot.")
    delivery = match[1]
    ancestry = run("rev-list", "--parents", "-n", "1", delivery).decode("ascii").split()
    if len(ancestry) != 2 or ancestry[0] != delivery:
        raise ValueError("La entrega debe tener un único commit base.")
    parent = ancestry[1]
    base_ref = local_branch(run, base) if base is not None else "HEAD"
    branch_ref = local_branch(run, branch)
    require_new_branch(run, branch_ref)
    head = run("rev-parse", "--verify", f"{base_ref}^{{commit}}").decode("ascii").strip()
    if run("merge-base", head, parent).decode("ascii").strip() != parent:
        raise ValueError("La rama base debe contener el commit desde el que se preparó la entrega.")
    paths = run("diff-tree", "-r", "--name-only", "--no-renames", "-z", parent, delivery).decode("utf-8")
    changes = []
    with TemporaryDirectory(prefix="stonebot-git-") as tmp:
        for relative in filter(None, paths.split("\0")):
            path = root / relative
            before_mode, before = tree_file(run, parent, relative)
            after_mode, after = tree_file(run, delivery, relative)
            head_mode, current = tree_file(run, head, relative)
            if after is None or (before_mode is not None and after_mode != before_mode):
                raise ValueError(f"La entrega contiene una eliminación o un cambio de permisos en {relative}.")
            if (head_mode, current) == (after_mode, after):
                continue
            if (head_mode, current) == (before_mode, before):
                if current is None:
                    for directory in Path(relative).parents:
                        if directory != Path("."):
                            entry = run("ls-tree", "-z", head, "--", directory.as_posix())
                            if entry and not entry.startswith(b"040000 tree "):
                                raise MergeConflict(f"La rama base tiene una entrada incompatible en {directory}.")
                content = after
            elif before is not None and current is not None:
                content = merge_edit(executable, root, Path(tmp), relative, current, before, after)
            else:
                raise MergeConflict(f"La entrega entra en conflicto con la rama base en {relative}.")
            if content != current:
                changes.append(CommitFile(path, relative, head_mode or after_mode, current, content))
    if not changes:
        raise ValueError("La rama base ya contiene los cambios de la entrega.")
    message = run("show", "-s", "--format=%B", delivery).decode("utf-8").rstrip()
    commit = CommitPlan(executable, root, head, tuple(changes), message)
    return IntegrationPlan(commit, source, delivery, base_ref, branch_ref, parent)


def register_integration(plan):
    def run(*args, **options):
        return git(plan.commit.executable, plan.commit.root, *args, **options)

    require_new_branch(run, plan.branch_ref)
    with TemporaryDirectory(prefix="stonebot-git-") as tmp:
        scratch = Path(tmp)
        commit = plan.delivery if plan.commit.head == plan.parent else write_commit(plan.commit, scratch)
        commands = (f"verify {plan.base_ref} {plan.commit.head}\n"
                    f"verify {plan.source} {plan.delivery}\n"
                    f"option no-deref\ncreate {plan.branch_ref} {commit}\n")
        run("update-ref", "--stdin", stdin=commands.encode("utf-8"), hooks=scratch)
        if run("rev-parse", "--verify", plan.branch_ref).decode("ascii").strip() != commit:
            raise ValueError("No pude verificar la rama de integración.")
    return commit
