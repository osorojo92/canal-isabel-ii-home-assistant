"""Publicación de datos validados y comprobación de antigüedad."""
from __future__ import annotations

import json
import os
import stat
import tempfile
from contextlib import ExitStack, contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path


@contextmanager
def temporary_peer(destination: Path):
    destination = Path(destination)
    fd, name = tempfile.mkstemp(prefix="." + destination.name + ".", suffix=".tmp",
                                dir=destination.parent)
    os.close(fd)
    path = Path(name)
    try:
        # Mantener permisos del fichero compartido anterior; en instalaciones
        # nuevas, el mismo modo habitual de los JSON/CSV de /share.
        try:
            mode = stat.S_IMODE(destination.stat().st_mode)
        except FileNotFoundError:
            mode = 0o644
        path.chmod(mode)
        yield path
    finally:
        path.unlink(missing_ok=True)


def publish_validated(candidate: Path | None, target: Path | None,
                      outputs: dict[Path, dict]) -> None:
    """Preparar todos los JSON antes de sustituir cada fichero atómicamente.
    No constituye una transacción multifichero.
    """
    with ExitStack() as stack:
        prepared = []
        for destination, data in outputs.items():
            temp = stack.enter_context(temporary_peer(destination))
            temp.write_text(json.dumps(data, ensure_ascii=False,
                                       separators=(",", ":"), allow_nan=False),
                            encoding="utf-8")
            prepared.append((temp, destination))
        for temp, destination in prepared:
            temp.replace(destination)
        if candidate is not None and target is not None:
            candidate.replace(target)


def read_valid_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("estado") == "ok" else None
    except (OSError, ValueError):
        return None


def data_freshness(path: Path, kind: str, result: str, now: datetime | None = None) -> dict:
    now = now or datetime.now().astimezone()
    data = read_valid_json(path)
    output = {"resultado": result, "datos_validos": False,
              "desactualizados": None, "fecha_datos": None,
              "ultima_actualizacion": None, "antiguedad_dias": None}
    if not data:
        return output
    try:
        updated = datetime.fromisoformat(data["ultima_actualizacion"])
        updated = updated.astimezone(now.tzinfo)
        if updated > now:
            return output
        if kind == "telelecturas":
            day = date.fromisoformat(data["fecha"])
            if day > now.date() or int(data["horas_recibidas"]) < 23:
                return output
            stale = day < now.date() - timedelta(days=1)
        elif kind == "facturas":
            day = date.fromisoformat(data["fecha_ultima_factura"])
            if day > now.date() or not isinstance(data["facturas"], list) or not data["facturas"]:
                return output
            stale = updated.date() < now.date()
        else:
            raise ValueError("Tipo de datos desconocido")
        output.update(datos_validos=True, desactualizados=stale,
                      fecha_datos=day.isoformat(),
                      ultima_actualizacion=data["ultima_actualizacion"],
                      antiguedad_dias=(now.date() - day).days)
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return output
