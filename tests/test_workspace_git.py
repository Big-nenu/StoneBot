"""Verifica la entrega selectiva sobre un repositorio Git temporal y real."""

from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from local_files import FileSettings, LocalFiles
from workspace import verified_edit_delta
from workspace_git import prepare_commit, prepare_integration, register_commit, register_integration


def expect_error(action, expected):
    try:
        action()
    except ValueError as exc:
        assert expected in str(exc), str(exc)
    else:
        raise AssertionError(f"Se esperaba un error que incluyera {expected!r}.")


def checked_edit(path, before, after):
    path.write_bytes(after)
    return {"tool": "edit_local_text", "status": "verificada en disco", "workspace_changed": True,
            "arguments": {"path": str(path)}, "workspace_delta": verified_edit_delta(before, after)}


def test_selective(root, executable):
    def run(*args):
        return subprocess.run([executable, *args], cwd=root, check=True, capture_output=True).stdout

    run("init", "-q")
    run("config", "user.name", "StoneBot fixture")
    run("config", "user.email", "fixture@example.invalid")
    run("config", "core.autocrlf", "false")
    price = root / "price.py"
    order = root / "order.py"
    readme = root / "README.md"
    old_price = b"def price(total):\n    return total + 1\n\n\n# original\n"
    price.write_bytes(old_price)
    order.write_bytes(b"amounts[:-1]\n")
    readme.write_bytes(b"Original\n")
    run("add", "--", "price.py", "order.py", "README.md")
    run("commit", "-qm", "Base")
    head = run("rev-parse", "HEAD")
    original_branch = run("branch", "--show-current").decode().strip()
    run("checkout", "-qb", "base-avanzada")
    price.write_bytes(old_price.replace(b"# original", b"# cambio de la rama base"))
    run("add", "--", "price.py")
    run("commit", "-qm", "Cambia un comentario")
    advanced = run("rev-parse", "HEAD")
    run("checkout", "-q", original_branch)
    run("checkout", "-qb", "base-incompatible")
    price.write_bytes(old_price.replace(b"total + 1", b"total - 1"))
    run("add", "--", "price.py")
    run("commit", "-qm", "Cambia la misma línea")
    run("checkout", "-q", original_branch)

    staged_price = old_price.replace(b"# original", b"# staged by user")
    price.write_bytes(staged_price)
    readme.write_bytes(b"Staged by user\n")
    run("add", "--", "price.py", "README.md")
    staged = run("diff", "--cached")
    index = (root / ".git" / "index").read_bytes()
    price_before = b"# unstaged by user\n" + staged_price
    price_after = price_before.replace(b"total + 1", b"total")
    steps = [checked_edit(price, price_before, price_after),
             checked_edit(order, b"amounts[:-1]\n", b"amounts\n")]
    files = LocalFiles(FileSettings({"read": "allow"}))
    plan = prepare_commit(root, steps, files, "Corrige los totales")
    assert {file.relative for file in plan.files} == {"price.py", "order.py"}
    assert "staged by user" not in plan.preview()["Diff"]
    assert not run("for-each-ref", "refs/stonebot/entregas")

    price.write_bytes(price_after + b"# cambio posterior\n")
    try:
        register_commit(plan, files)
    except ValueError as exc:
        assert "cambió" in str(exc)
    else:
        raise AssertionError("Debe bloquearse un plan desactualizado.")
    assert not run("for-each-ref", "refs/stonebot/entregas")
    price.write_bytes(price_after)

    commit, ref = register_commit(plan, files)
    assert run("rev-parse", ref).strip().decode() == commit
    assert run("rev-parse", "HEAD") == head
    assert (root / ".git" / "index").read_bytes() == index
    assert run("diff", "--cached") == staged
    assert price.read_bytes() == price_after
    assert run("show", f"{ref}:price.py") == old_price.replace(b"total + 1", b"total")
    assert run("show", f"{ref}:order.py") == b"amounts\n"
    assert run("show", f"{ref}:README.md") == b"Original\n"

    direct = prepare_integration(root, ref, "revision-directa")
    assert register_integration(direct) == commit
    assert run("rev-parse", direct.branch_ref).strip().decode() == commit
    assert run("rev-parse", "HEAD") == head

    integration = prepare_integration(root, ref, "revision", "base-avanzada")
    assert set(integration.preview()["Archivos"]) == {"price.py", "order.py"}
    assert "staged by user" not in integration.preview()["Diff"]
    assert "cambio de la rama base" not in integration.preview()["Diff"]
    run("update-ref", "refs/heads/base-avanzada", head.strip().decode())
    expect_error(lambda: register_integration(integration), "update-ref")
    assert not run("for-each-ref", "refs/heads/revision")
    run("update-ref", "refs/heads/base-avanzada", advanced.strip().decode())
    integrated = register_integration(integration)
    assert run("rev-parse", integration.branch_ref).strip().decode() == integrated
    assert run("rev-parse", f"{integrated}^") == advanced
    assert run("show", f"{integrated}:price.py") == old_price.replace(
        b"total + 1", b"total").replace(b"# original", b"# cambio de la rama base")
    assert run("show", f"{integrated}:order.py") == b"amounts\n"
    expect_error(lambda: prepare_integration(root, ref, "revision"), "ya existe")
    expect_error(lambda: prepare_integration(root, ref, "revision-conflicto", "base-incompatible"), "price.py")
    assert not run("for-each-ref", "refs/heads/revision-conflicto")
    assert run("rev-parse", "HEAD") == head
    assert run("branch", "--show-current").decode().strip() == original_branch
    assert (root / ".git" / "index").read_bytes() == index
    assert run("diff", "--cached") == staged
    assert price.read_bytes() == price_after
    assert readme.read_bytes() == b"Staged by user\n"

    conflict = [checked_edit(price, old_price.replace(b"+ 1", b"+ 2"), old_price.replace(b"+ 1", b"+ 3"))]
    try:
        prepare_commit(root, conflict, files, "Conflicto")
    except ValueError as exc:
        assert "solapan" in str(exc)
    else:
        raise AssertionError("Debe bloquearse una edición solapada con el usuario.")


if __name__ == "__main__":
    executable = shutil.which("git")
    if not executable:
        raise SystemExit("La verificación requiere Git.")
    with TemporaryDirectory(prefix="sb-prueba-git-") as directory:
        test_selective(Path(directory).resolve(), executable)
    print("PASS entrega selectiva, integración limpia y con conflicto, índice y revisiones desactualizadas")
