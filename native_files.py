"""Primitivas de texto local, con la misma política de rutas que LocalFiles."""
import ctypes
import os
import stat
from pathlib import Path

from local_files import local_path, redirected, windows_handles
from read_tools import MAX_OFFSET, PAGE_CHARS, read_tool, read_result
from stonebot_engine.safety import IsolationError

LIMIT = 512 * 1024
READ = read_tool("read_local_text", "Lee texto UTF-8 de un archivo local. Usa la ruta absoluta y sigue desplazamiento_siguiente si hace falta.",
                 {"path": {"type": "string"}, "offset": {"type": "integer", "minimum": 0, "maximum": MAX_OFFSET}}, ["path"])
EDIT = read_tool("edit_local_text", "Crea un archivo de texto nuevo o reemplaza una única coincidencia exacta en uno existente. Requiere autorización. Lee primero el archivo para editarlo. No sobrescribe archivos completos por defecto.",
                 {"path": {"type": "string", "description": "Ruta absoluta local"},
                  "action": {"type": "string", "enum": ["create", "replace"]},
                  "text": {"type": "string", "description": "Contenido nuevo o texto de reemplazo", "maxLength": 120000},
                  "old_text": {"type": "string", "description": "Texto anterior exacto y único, obligatorio para replace", "maxLength": 120000}},
                 ["path", "action", "text"])


def read_page(files, path, offset):
    content, revision = files.read_text(path, offset, PAGE_CHARS + 1)
    more = len(content) > PAGE_CHARS
    return read_result(estado="ok", archivo=str(path), inicio=offset, contenido=content[:PAGE_CHARS],
                       cobertura="parcial" if offset or more else "completa", truncado=more,
                       parcial=bool(offset or more), fin_de_archivo=not more,
                       desplazamiento_siguiente=offset + PAGE_CHARS if more and offset + PAGE_CHARS <= MAX_OFFSET else None), revision


def exclusive_open(path, flags):
    if os.name != "nt":
        raise IsolationError("La edición nativa segura está disponible en Windows.")
    import msvcrt
    create, close = windows_handles()
    # Abrir el objeto sin seguir redirecciones, sin compartir lectura/escritura/borrado.
    handle = create(path, 0xC0000000, 0, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return msvcrt.open_osfhandle(handle, flags)
    except OSError:
        close(handle)
        raise


def check_regular(expected, current):
    if (not stat.S_ISREG(current.st_mode) or redirected(current) or current.st_nlink != 1
            or not os.path.samestat(expected, current)):
        raise IsolationError("El archivo cambió o no es un archivo regular seguro.")


def snapshot(files, path):
    with files.open_text(path) as stream:
        info = os.fstat(stream.fileno())
        if info.st_size > LIMIT:
            raise ValueError("El archivo supera el límite de edición de 512 KiB.")
        # Validar UTF-8 y no permitir binarios. La lectura de bytes conserva BOM y finales de línea.
        raw = stream.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT or b"\0" in raw:
            raise ValueError("Solo se admite texto UTF-8 de hasta 512 KiB.")
        raw.decode("utf-8-sig")
        return raw


def prepare(files, arguments):
    path = local_path(arguments["path"])
    files.check(path)
    if files.mode("read") not in {"ask", "allow"}:
        raise IsolationError("La política de archivos locales deniega el acceso al contenido.")
    text = arguments["text"]
    if "\0" in text or len(text.encode("utf-8")) > LIMIT:
        raise ValueError("El texto supera el límite permitido o contiene datos binarios.")
    action = arguments["action"]
    with files.target(path.parent, directory=True):
        if action == "create":
            if "old_text" in arguments:
                raise ValueError("Para crear usa únicamente path, action y text.")
            if os.path.lexists(path):
                raise ValueError("El archivo ya existe. Usa replace o elige otro nombre.")
            return path, None, text.encode("utf-8")
        if action != "replace":
            raise ValueError("Acción desconocida.")
        old = arguments.get("old_text", "")
        if not old or "\0" in old:
            raise ValueError("Indica el texto anterior exacto.")
        raw = snapshot(files, path)
        # El lector normaliza CRLF; conservar el estilo de salto del archivo.
        newline = "\r\n" if b"\r\n" in raw else "\n"
        old_bytes = old.replace("\r\n", "\n").replace("\n", newline).encode("utf-8")
        new_bytes = text.replace("\r\n", "\n").replace("\n", newline).encode("utf-8")
        if raw.count(old_bytes) != 1:
            raise ValueError("El texto anterior no aparece exactamente una vez. Vuelve a leer el archivo.")
        updated = raw.replace(old_bytes, new_bytes, 1)
        if len(updated) > LIMIT:
            raise ValueError("El resultado supera 512 KiB.")
        return path, raw, updated


def apply(files, path, original, updated):
    files.check(path)
    if files.mode("read") not in {"ask", "allow"}:
        raise IsolationError("La política de archivos locales cambió.")
    with files.target(path.parent, directory=True):
        if original is None:
            # O_EXCL evita sobrescribir incluso si aparece el destino después de confirmar.
            with open(path, "x+b") as stream:
                info = os.fstat(stream.fileno())
                check_regular(info, path.lstat())
                stream.write(updated)
                stream.flush()
                os.fsync(stream.fileno())
                stream.seek(0)
                if stream.read() != updated:
                    raise OSError("No se pudo verificar el contenido escrito.")
            return
        with files.target(path) as expected:
            with open(path, "r+b", opener=exclusive_open) as stream:
                check_regular(expected, os.fstat(stream.fileno()))
                if stream.read(LIMIT + 1) != original:
                    raise ValueError("El archivo cambió después de preparar la edición.")
                stream.seek(0)
                stream.write(updated)
                stream.truncate()
                stream.flush()
                os.fsync(stream.fileno())
                stream.seek(0)
                if stream.read() != updated:
                    raise OSError("No se pudo verificar la edición.")
