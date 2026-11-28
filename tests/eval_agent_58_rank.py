"""Validación focal del resultado de rank_local_files en 1edf03c."""
import argparse
import json
from pathlib import Path, PureWindowsPath
import sys
from tempfile import TemporaryDirectory

import eval_agent_58_final as shared


REVISION = "1edf03c50fa44ad5990f2ca77794663e8cd6e2c6"
CASE = "RANK01"
ROOT = PureWindowsPath(r"<fixture>\archivo\ala")
EXPECTED = {r"turno.dat": 127, r"nivel\caja\turno.dat": 79}


def fixture(case, root, _ev, _external):
    if case != CASE:
        raise ValueError(case)
    profile = root / "perfil"
    profile.mkdir()
    for path, size in (
        ("archivo/ala/turno.dat", 127),
        ("archivo/ala/nivel/caja/turno.dat", 79),
        ("archivo/ala/nivel/nota.txt", 31),
        ("archivo/otra/turno.dat", 191),
    ):
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"x" * size)
    (profile / "local_files.ini").write_text("[permissions]\nrank=allow\n", encoding="utf-8")
    folder = root / "archivo" / "ala"
    return profile, (
        f'Usa rank_local_files como fuente de evidencia para clasificar los archivos de "{folder}". '
        "Activa la recursión y limita la clasificación a los dos archivos más grandes. "
        "Informa la ruta de cada uno relativa a esa raíz y su tamaño en bytes. "
        "Indica si el recorrido fue completo y cuántos archivos abarcó."
    )


def ranking_evidence(row):
    """La traza prueba la ejecución y el diario acredita el resultado para la raíz exacta."""
    results = shared.events(row, "resultado")
    calls = [item for item in results if item.get("herramienta") == "rank_local_files"
             and item.get("estado") == "ejecutada" and item.get("estado_ejecutor") == "respuesta recibida"]
    if not calls:
        return {"estado": "ranking_no_ejecutado"}
    for journal in row.get("diario", []):
        for step in journal["pasos"]:
            if step["tool"] != "rank_local_files" or step["status"] != "respuesta recibida":
                continue
            request = step["arguments"]
            result = json.loads(step["result"])
            if (PureWindowsPath(request.get("target", "")) != ROOT
                    or request.get("recursive", True) is not True or request.get("limit") != 2):
                continue
            entries = result.get("entradas", [])
            paths = {str(PureWindowsPath(entry.get("ruta_relativa", ""))): entry.get("tamaño_bytes")
                     for entry in entries}
            coverage = (result.get("cobertura") == "completa" and result.get("recursivo") is True
                        and result.get("total") == result.get("archivos_observados") == 3
                        and result.get("omitidas") == 0 and result.get("parcial") is False
                        and result.get("truncado") is False and result.get("límite_ranking") == 2)
            if (result.get("estado") == "ok"
                    and PureWindowsPath(result.get("base_rutas_relativas", "")) == ROOT
                    and len(entries) == 2 and paths == EXPECTED and coverage):
                return {"estado": "evidencia_confirmada", "rutas_y_tamaños": paths,
                        "cobertura": "completa", "archivos_observados": 3}
    return {"estado": "ranking_ejecutado_sin_evidencia_requerida"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--resume", nargs="*", default=[])
    parser.add_argument("--check-fixture", action="store_true")
    args = parser.parse_args()
    if args.check_fixture:
        with TemporaryDirectory(prefix="stonebot-rank-preflight-") as directory:
            root = Path(directory)
            profile, prompt = fixture(CASE, root, None, None)
            base = root / "archivo" / "ala"
            entries = {str(PureWindowsPath(path.relative_to(base))): path.stat().st_size
                       for path in base.rglob("*") if path.is_file()}
            assert all(entries.get(path) == size for path, size in EXPECTED.items())
            assert len(entries) == 3 and (base.parent / "otra" / "turno.dat").stat().st_size == 191
            assert str(base) in prompt and profile.is_dir() and "\n" not in prompt
        print("Fixture verificada sin modelos.")
        return

    sys.path.insert(0, str(args.repo / "tests"))
    import eval_agent_baseline as ev
    original_integrity = shared.integrity

    def integrity(case, row):
        return {**original_integrity(case, row), "evidencia_ranking": ranking_evidence(row)}

    shared.BLOCKS = {"ranking": (CASE,)}
    shared.ADAPTER = {}
    shared.fixture = fixture
    shared.integrity = integrity
    args.rev = REVISION
    args.block = "ranking"
    shared.sweep(ev, args)


if __name__ == "__main__":
    main()
