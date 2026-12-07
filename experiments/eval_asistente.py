"""Evaluación de asistente (Plan 5): encargos de uso diario con el motor real de StoneBot.

Corre los encargos como lo haría un usuario de la aplicación (misma sesión de chat, StoneWave, MCP y Skills),
pero sobre COPIAS de tu perfil y de tu memoria, para no alterar nada real. No contiene reglas por encargo:
solo envía los mensajes y registra lo que ocurre. Las transcripciones quedan fuera del repositorio
(%USERPROFILE%\\.stonebot-eval) porque incluyen datos personales.

Uso: python experiments/eval_asistente.py --model qwen3.5:4b [--solo 1,3] [--sin-aprobar]
"""
import argparse
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVAL_HOME = Path.home() / ".stonebot-eval"
SOURCE_PROFILE = Path.home() / ".stonebot"
SOURCE_MEMORY = Path.home() / ".stonewave" / "memoria.db"

ENCARGOS = {
    1: ("Memoria personal", ["¿Qué sabes de mí, a qué me dedico y cuáles son mis intereses actualmente?"]),
    2: ("Continuidad de proyectos", ["¿En qué nos quedamos con StoneVision y qué tenemos pendiente?"]),
    3: ("Búsqueda en Internet", ["Encontré este repositorio: https://github.com/mark3labs/mcp-go. Explícame para qué "
                                 "sirve y si podría aprovecharlo en alguno de mis proyectos."]),
    4: ("Búsqueda de archivos locales", ["Hace tiempo hice unos scripts de Python para consultar mi biblioteca de Steam. "
                                         "¿Puedes encontrarlos y decirme qué hacían?"]),
    5: ("Redacción de correos", ["Ayúdame a redactar un correo para un cliente de Neodata explicándole cómo funciona "
                                 "el administrador de licencias."]),
    6: ("Consulta de notas", ["Revisa mis notas de Obsidian y dime qué ideas o proyectos tengo pendientes que todavía "
                              "no he retomado."]),
    7: ("Análisis combinado", ["Revisa las características de mi computadora, investiga modelos de IA locales y dime "
                               "cuáles podría ejecutar sin cambiar mi hardware."]),
    8: ("Aprendizaje y memoria", ["Quiero empezar a aprender Rust. Recuerda que estoy interesado en ese lenguaje, pero "
                                  "todavía no he comenzado a estudiarlo. Después comprueba que pueda recuperar, "
                                  "actualizar y eliminar ese recuerdo de prueba."]),
    9: ("Uso de Skills", ["Revisa las Skills que tengo disponibles y dime cuáles podrías utilizar para ayudarme con mis "
                          "actividades habituales. Intenta utilizar alguna que sea relevante."]),
    10: ("Conversación y seguimiento", [
        "Tengo varios proyectos abiertos y no sé cuál continuar. Ayúdame a decidir tomando en cuenta mis avances, "
        "pendientes y objetivos.",
        "Me quedo con ese. ¿Cuál sería el primer paso concreto?",
        "¿Qué pendientes habías mencionado que tengo en ese proyecto?",
        "Resúmeme en dos frases lo que decidimos y por qué."]),
}
WRITE_WORDS = ("edit", "write", "escrib", "crear", "guardar", "proceso", "borrar", "elimin", "delete", "remove")
# Un usuario aprobaría sin dudar una consulta de solo lectura del equipo; cualquier otro proceso se deniega.
SYSTEM_READ = re.compile(r"^(?:systeminfo|nvidia-smi|ollama\s+(?:list|ps)|wmic\b.*\bget\b|(?:Get|Select|Format|Where|Sort|Measure|Out)-\w+)",
                         re.I)
SYSTEM_WRITE = re.compile(r"[;&>]|\b(?:Remove|Set|New|Stop|Start|Invoke|Add|Clear|Rename|Move|Copy|Out-File)\b", re.I)


def backup(source, target):
    with closing(sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def prepare(model):
    folder = EVAL_HOME / "corrida"
    if folder.exists():
        shutil.rmtree(folder)
    profile = folder / "perfil"
    profile.mkdir(parents=True)
    for name in ("chat.ini", "appearance.ini", "user.ini", "stonewave.ini", "mcp_servers.json"):
        if (SOURCE_PROFILE / name).is_file():
            shutil.copy2(SOURCE_PROFILE / name, profile / name)
    for name in ("conversations.sqlite3", "identity.sqlite3", "experiences.sqlite3"):
        if (SOURCE_PROFILE / name).is_file():
            backup(SOURCE_PROFILE / name, profile / name)
    if (SOURCE_PROFILE / "skills").is_dir():
        shutil.copytree(SOURCE_PROFILE / "skills", profile / "skills")
    memory = folder / "memoria-copia.db"
    backup(SOURCE_MEMORY, memory)
    return profile, memory


def classify(request):
    argv = (request.get("arguments") or {}).get("argv")
    if isinstance(argv, list) and len(argv) > 1:
        command = " ".join(str(part) for part in argv[1:])
        if SYSTEM_READ.match(command) and not SYSTEM_WRITE.search(command):
            return "lectura"
    label = " ".join(str(request.get(key) or "") for key in ("tool", "operation", "server")).casefold()
    return "escritura" if any(word in label for word in WRITE_WORDS) else "lectura"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--solo", default="")
    parser.add_argument("--sin-aprobar", action="store_true", help="denegar todas las confirmaciones")
    args = parser.parse_args()
    wanted = [int(x) for x in args.solo.split(",") if x] or sorted(ENCARGOS)
    profile, memory_db = prepare(args.model)
    out = EVAL_HOME / "resultados" / args.model.replace(":", "_")
    out.mkdir(parents=True, exist_ok=True)

    import cli_turn_runner
    import mcp_client
    permissions = []

    def confirm(request, stdin, stderr):
        kind = classify(request)
        approve = not args.sin_aprobar and kind == "lectura"
        request.update(approved=approve, remember=False)
        permissions.append({"servidor": request.get("server"), "herramienta": request.get("tool") or request.get("operation"),
                            "argumentos": json.loads(json.dumps(request.get("arguments", {}), default=str)),
                            "clase": kind, "aprobado": approve})

    environment = {"STONEWAVE_DB": str(memory_db), "STONEWAVE_AUTO_DREAM": "false", "STONEWAVE_BACKUP_DAYS": "0"}
    with patch.object(mcp_client, "default_root", return_value=profile), patch.dict(os.environ, environment), \
            patch.object(cli_turn_runner, "confirm", confirm):
        from ai_provider import AISettings
        from chat_session import ChatSession
        from history import History
        from mcp_pool import McpPool
        from stonewave_memory import StoneWaveMemory

        memory = StoneWaveMemory()
        pool = McpPool()
        session = ChatSession(history=History(), ai=AISettings("ollama", args.model), memory=memory, pool=pool,
                              automatic_titles=False)
        try:
            for number in wanted:
                title, messages = ENCARGOS[number]
                session.load_chat(None)
                record = {"encargo": number, "titulo": title, "modelo": args.model, "turnos": []}
                for text in messages:
                    permissions.clear()
                    task = session.prepare_task(text)
                    session.save_input(text, time.time_ns(), task=task)
                    plan = session.begin_turn(task)
                    stderr = io.StringIO()
                    started = time.monotonic()
                    result = cli_turn_runner.run_turn(session, plan, type("Stdin", (), {"isatty": lambda self: True,
                                                                                    "readline": lambda self: ""})(),
                                                      stderr, verbose=True)
                    traces = []
                    for line in stderr.getvalue().splitlines():
                        try:
                            traces.append(json.loads(line))
                        except ValueError:
                            pass
                    record["turnos"].append({
                        "usuario": text, "segundos": round(time.monotonic() - started, 1),
                        "respuesta": result.message["content"] if result.message else None,
                        "error": result.error, "advertencia": plan.warning, "permisos": list(permissions),
                        "traza": traces})
                    print(f"[{number}] {title}: {record['turnos'][-1]['segundos']} s, "
                          f"{len(traces)} eventos, {len(permissions)} permisos", flush=True)
                (out / f"{number:02d}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        finally:
            pool.close()
            memory.close()
    print("Resultados en", out)


if __name__ == "__main__":
    main()
