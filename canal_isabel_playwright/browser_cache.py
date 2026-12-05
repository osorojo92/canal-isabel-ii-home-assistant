"""Mantenimiento selectivo del perfil persistente de Chromium."""
from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

DISK_CACHE_ARG = "--disk-cache-size=20971520"  # 20 MiB, no es una cuota del perfil
CACHE_DIRS = (
    "Default/Cache", "Default/Code Cache", "Default/GPUCache",
    "GPUCache", "ShaderCache", "GrShaderCache",
    "DawnGraphiteCache", "DawnWebGPUCache",
    "Default/DawnGraphiteCache", "Default/DawnWebGPUCache",
)


def clean_closed_profile(profile: Path, logger: logging.Logger) -> int:
    """Limpiar exclusivamente cachés conocidas tras cerrar el contexto."""
    profile = Path(profile)
    if profile.is_symlink() or not profile.is_dir():
        return 0
    if any(os.path.lexists(profile / name) for name in
           ("SingletonLock", "SingletonCookie", "SingletonSocket")):
        logger.info("Limpieza de caché omitida: perfil bloqueado.")
        return 0
    removed = 0
    for relative in CACHE_DIRS:
        path = profile
        try:
            for part in Path(relative).parts:
                path = path / part
                if path.is_symlink() or not path.is_dir():
                    break
            else:
                shutil.rmtree(path)
                removed += 1
        except OSError as err:
            logger.warning("No se pudo limpiar la caché %s: %s", relative, err)
    if removed:
        logger.info("Caché Chromium: %d directorios temporales eliminados.", removed)
    return removed


def close_and_clean(context, profile: Path, logger: logging.Logger) -> bool:
    """No limpiar si Playwright no confirma el cierre del contexto."""
    try:
        context.close()
    except Exception as err:
        logger.warning("No se confirmó el cierre de Chromium; caché conservada: %s", err)
        return False
    try:
        clean_closed_profile(profile, logger)
    except OSError as err:
        logger.warning("No se pudo revisar la caché Chromium: %s", err)
    return True
