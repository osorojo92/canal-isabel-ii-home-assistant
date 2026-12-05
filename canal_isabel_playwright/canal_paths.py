"""Rutas compartidas y migración sin sobrescritura de datos existentes."""
from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

LEGACY_SHARE = Path("/share")
DIRECTORY_NAME = "canal_isabel_ii"
SHARE_DIR = LEGACY_SHARE / DIRECTORY_NAME
FILENAMES = (
    "canal_consumo_horario.csv",
    "canal_estado.json",
    "canal_facturas.csv",
    "canal_facturas.json",
    "canal_historico_diario.json",
    "canal_resumen.json",
)
CSV_FILE, STATUS_FILE, FACTURAS_CSV_FILE, FACTURAS_FILE, HISTORICO_FILE, RESUMEN_FILE = (
    SHARE_DIR / name for name in FILENAMES
)
_LOGGER = logging.getLogger("canal")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def migrate_shared_files(root: Path = LEGACY_SHARE) -> int:
    """Ejecutar antes de iniciar los procesos que escriben los datos.

    Enlaces duros en el mismo filesystem: no sobrescriben el destino.
    Si el proceso se interrumpe antes de unlink, se reanuda verificando
    que ambas copias coinciden. No seguir enlaces simbólicos.
    """
    root = Path(root)
    target = root / DIRECTORY_NAME
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise RuntimeError("La carpeta de destino no es un directorio seguro.")
    target.mkdir(exist_ok=True)
    pending = []
    # Comprobar todos los conflictos antes de mover el primer archivo.
    for name in FILENAMES:
        old, new = root / name, target / name
        for path in (old, new):
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise RuntimeError(f"Ruta de datos no regular: {path.name}")
        if old.exists():
            expected = digest(old)
            if new.exists() and digest(new) != expected:
                raise RuntimeError(f"Conflicto de migración: {name}. Se conservan ambos archivos.")
            pending.append((old, new, expected))
    for old, new, expected in pending:
        if not new.exists():
            os.link(old, new, follow_symlinks=False)
        if digest(new) != expected or digest(old) != expected:
            raise RuntimeError(f"Datos cambiaron durante la migración: {old.name}")
        old.unlink()
        _LOGGER.info("Archivo migrado y verificado: %s", old.name)
    return len(pending)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        count = migrate_shared_files()
    except (OSError, RuntimeError) as err:
        _LOGGER.error("Migración detenida para proteger datos: %s", err)
        raise SystemExit(25)
    _LOGGER.info("Carpeta de datos preparada: %s (%d archivos migrados).", SHARE_DIR, count)
