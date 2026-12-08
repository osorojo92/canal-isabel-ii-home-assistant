"""Espera entre descargas: un proceso secuencial, sin acceso a la red."""
from __future__ import annotations

import logging
import stat
import sys
import time
from pathlib import Path

from canal_paths import SHARE_DIR

REQUEST_FILE = SHARE_DIR / "solicitar_actualizacion"
COOLDOWN_SECONDS = 300
REQUEST_TTL_SECONDS = 900
POLL_SECONDS = 10
# 20: navegación/servicio temporal; 60: fallo de descarga.
# No reintentar autenticación, cambios de HTML, datos inválidos o errores desconocidos.
RETRYABLE_CODES = frozenset({20, 60})
AUTH_CODES = frozenset({30, 31})
ACCESS_RESTRICTED_CODE = 83
_LOGGER = logging.getLogger("canal-scheduler")


def plan_wait(interval: int, code: int, retry_used: bool) -> tuple[int, str]:
    if not retry_used and code in RETRYABLE_CODES and interval > COOLDOWN_SECONDS:
        return COOLDOWN_SECONDS, "retry"
    return interval, "scheduled"


def consume_request(path: Path, now: float, *, discard: bool = False) -> bool:
    """Consumir solo una señal local vacía y reciente; nunca leer su contenido."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            # No seguir ni eliminar enlaces, carpetas u otros objetos.
            return False
        valid = (info.st_size == 0 and
                 0 <= now - info.st_mtime <= REQUEST_TTL_SECONDS)
        path.unlink()
        return valid and not discard
    except FileNotFoundError:
        return False
    except OSError:
        return False


def wait_for_next(interval: int, code: int, retry_used: bool,
                  path: Path = REQUEST_FILE) -> str:
    """Devuelve el motivo del siguiente ciclo, sin ejecutar descargas."""
    delay, reason = plan_wait(interval, code, retry_used)
    blocked = code in AUTH_CODES or code == ACCESS_RESTRICTED_CODE
    start = time.monotonic()
    if reason == "retry":
        _LOGGER.info("Un único reintento automático en %d segundos.", delay)
    else:
        _LOGGER.info("Próxima ejecución programada en %d segundos.", delay)
    while True:
        elapsed = time.monotonic() - start
        # Durante la espera por autenticación o restricción HTTP no se
        # admiten peticiones manuales. El ciclo normal permanece activo.
        if blocked:
            consume_request(path, time.time(), discard=True)
        if elapsed >= delay:
            # Una petición pendiente queda satisfecha por el ciclo que empieza.
            consume_request(path, time.time(), discard=True)
            return reason
        if not blocked and elapsed >= COOLDOWN_SECONDS:
            if consume_request(path, time.time()):
                _LOGGER.info("Solicitud manual local aceptada.")
                return "manual"
        time.sleep(min(POLL_SECONDS, max(0.0, delay - elapsed)))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print(wait_for_next(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3] == "1"))
