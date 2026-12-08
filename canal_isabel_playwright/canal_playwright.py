from __future__ import annotations

import csv
import io
import json
import logging
import os
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from playwright.sync_api import (
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from browser_cache import DISK_CACHE_ARG, close_and_clean
from data_integrity import data_freshness, publish_validated, read_valid_json, temporary_peer
from invoice_download import download_invoice_csv

from auto_login import (
    attempt_auto_relogin,
    clear_auto_relogin_attempt_marker,
    load_auto_relogin_options,
    is_canal_url, is_private_url, page_requires_login,
)


# ============================================================
# RUTAS
# ============================================================

CONFIG_DIR = Path("/config")
PROFILE_DIR = CONFIG_DIR / "browser_profile"
# Los archivos compartidos se migran antes de arrancar el navegador.
from canal_paths import (
    SHARE_DIR, CSV_FILE, STATUS_FILE, RESUMEN_FILE, HISTORICO_FILE,
    FACTURAS_CSV_FILE, FACTURAS_FILE,
)

SESSION_FILE = CONFIG_DIR / "canal_session.json"
SESSION_STORAGE_FILE = CONFIG_DIR / "canal_session_storage.json"
AUTH_EVENT_MARKER = CONFIG_DIR / "canal_auth_required_event_sent.json"

HA_EVENT_TYPE = "canal_isabel_ii_event"
HA_EVENT_URL = (
    "http://supervisor/core/api/events/"
    + HA_EVENT_TYPE
)

HISTORY_BOOTSTRAP_DAYS = 30
HISTORY_REFRESH_DAYS = 7

# Un día se considera completo cuando Canal entrega
# al menos 23 registros horarios.
MIN_COMPLETE_HOURS = 23

# ============================================================
# URL
# ============================================================

CONSUMO_URL = (
    "https://oficinavirtual.canaldeisabelsegunda.es/"
    "group/ovir/consumo"
)

FACTURAS_URL = (
    "https://oficinavirtual.canaldeisabelsegunda.es/"
    "group/ovir/facturas-y-consumo"
)


# ============================================================
# LOGGING
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

_LOGGER = logging.getLogger("canal")


# ============================================================
# UTILIDADES JSON
# ============================================================

def write_json_atomic(
    path: Path,
    data: dict,
) -> None:
    """
    Escribe un JSON de forma atómica.

    Primero genera un fichero temporal y después lo sustituye,
    reduciendo el riesgo de dejar un JSON corrupto si el add-on
    se detiene durante la escritura.
    """

    temp_file = path.with_suffix(
        path.suffix + ".tmp"
    )

    temp_file.write_text(
        json.dumps(
            data,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    temp_file.replace(
        path
    )


# ============================================================
# ESTADO HOME ASSISTANT
# ============================================================

def write_status(
    state: str,
    message: str,
    code: int = 0,
    csv_bytes: int | None = None,
    telelecturas_resultado: str = "no_ejecutado",
    facturas_resultado: str = "no_ejecutado",
) -> None:

    data = {
        "estado": state,
        "mensaje": message,
        "codigo": code,
        "ultima_ejecucion": (
            datetime
            .now()
            .astimezone()
            .isoformat()
        ),
        "modo": "auto",
        "telelecturas": data_freshness(RESUMEN_FILE, "telelecturas", telelecturas_resultado),
        "facturas": data_freshness(FACTURAS_FILE, "facturas", facturas_resultado),
    }

    if csv_bytes is not None:
        data["csv_bytes"] = csv_bytes

    try:
        write_json_atomic(
            STATUS_FILE,
            data,
        )

    except Exception as err:
        _LOGGER.warning(
            "No se pudo escribir canal_estado.json: %s",
            err,
        )


# ============================================================
# EVENTOS HOME ASSISTANT
# ============================================================

def fire_home_assistant_event(
    event_data: dict,
) -> bool:
    """
    Publica un evento genérico en el bus de Home Assistant.

    El add-on no decide cómo notificar al usuario. Cada instalación
    puede reaccionar al evento con sus propias automatizaciones.
    """

    token = os.environ.get(
        "SUPERVISOR_TOKEN"
    )

    if not token:
        _LOGGER.warning(
            (
                "No existe SUPERVISOR_TOKEN; "
                "no se puede publicar el evento %s."
            ),
            HA_EVENT_TYPE,
        )
        return False

    payload = json.dumps(
        event_data,
        ensure_ascii=False,
    ).encode(
        "utf-8"
    )

    request = urllib.request.Request(
        HA_EVENT_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=10,
        ) as response:

            status = getattr(
                response,
                "status",
                200,
            )

            if 200 <= status < 300:

                _LOGGER.info(
                    "Evento Home Assistant publicado: %s",
                    HA_EVENT_TYPE,
                )

                return True

            _LOGGER.warning(
                (
                    "Home Assistant respondió %s "
                    "al publicar el evento %s."
                ),
                status,
                HA_EVENT_TYPE,
            )

    except urllib.error.HTTPError as err:

        _LOGGER.warning(
            (
                "Error HTTP publicando evento "
                "Home Assistant: %s"
            ),
            err,
        )

    except Exception as err:

        _LOGGER.warning(
            (
                "No se pudo publicar evento "
                "Home Assistant: %s"
            ),
            err,
        )

    return False


def notify_data_refresh(reason: str = "auto_finished") -> None:
    """Avisar a HA tras cerrar el proceso; no se envían datos personales."""
    fire_home_assistant_event({
        "type": "data_refresh",
        "source": "canal_isabel_ii_playwright",
        "reason": reason,
    })


def emit_auth_required_once(
    code: int,
    message: str,
    reason: str = "session_expired",
) -> None:
    """
    Emite una sola vez el evento auth_required mientras persista
    el mismo incidente de autenticación.

    La marca se guarda en addon_config para sobrevivir a reinicios
    y a las ejecuciones periódicas del add-on.
    """

    if AUTH_EVENT_MARKER.exists():

        _LOGGER.info(
            (
                "El evento de autenticación requerida "
                "ya fue emitido; no se repetirá."
            )
        )

        return

    event_data = {
        "type": "auth_required",
        "reason": reason,
        "code": code,
        "message": message,
        "source": "canal_isabel_ii_playwright",
        "occurred_at": (
            datetime
            .now()
            .astimezone()
            .isoformat()
        ),
    }

    if not fire_home_assistant_event(
        event_data
    ):
        return

    try:

        write_json_atomic(
            AUTH_EVENT_MARKER,
            event_data,
        )

    except Exception as err:

        _LOGGER.warning(
            (
                "Evento emitido, pero no se pudo "
                "guardar la marca antirrepetición: %s"
            ),
            err,
        )


def emit_auth_recovered(
    trigger_reason: str,
) -> None:
    """
    Informa de que una sesión inválida se recuperó automáticamente.
    """

    fire_home_assistant_event(
        {
            "type": "auth_recovered",
            "reason": "automatic_login",
            "trigger_reason": trigger_reason,
            "message": (
                "La sesión de Canal Isabel II se ha "
                "recuperado automáticamente."
            ),
            "source": "canal_isabel_ii_playwright",
            "occurred_at": (
                datetime
                .now()
                .astimezone()
                .isoformat()
            ),
        }
    )


def clear_auth_required_event_marker() -> None:
    """
    Rearma el aviso después de recuperar una sesión válida.
    """

    if not AUTH_EVENT_MARKER.exists():
        return

    try:

        AUTH_EVENT_MARKER.unlink()

        _LOGGER.info(
            "Aviso de autenticación rearmado."
        )

    except Exception as err:

        _LOGGER.warning(
            (
                "No se pudo rearmar el aviso "
                "de autenticación: %s"
            ),
            err,
        )


# ============================================================
# ERROR CONTROLADO
# ============================================================

def fail(
    context,
    code: int,
    message: str,
    auth: bool = False,
    auth_reason: str = "session_expired",
) -> None:

    _LOGGER.error(
        message
    )

    write_status(
        (
            "reautenticacion_requerida"
            if auth
            else "error"
        ),
        message,
        code,
    )

    if auth:

        emit_auth_required_once(
            code,
            message,
            reason=auth_reason,
        )

    # El finally de main cierra el contexto y limpia la caché.
    raise SystemExit(
        code
    )


# ============================================================
# SESSION STORAGE
# ============================================================

def load_session_storage() -> dict:

    if not SESSION_STORAGE_FILE.exists():

        _LOGGER.info(
            (
                "No existe sessionStorage "
                "guardado. Se continuará."
            )
        )

        return {}

    try:

        data = json.loads(
            SESSION_STORAGE_FILE.read_text(
                encoding="utf-8"
            )
        )

        _LOGGER.info(
            "sessionStorage cargado para %s origins.",
            len(data),
        )

        return data

    except Exception as err:

        _LOGGER.warning(
            "No se pudo cargar sessionStorage: %s",
            err,
        )

        return {}


def install_session_storage(
    context,
    session_storage: dict,
) -> None:

    if not session_storage:
        return

    storage_json = json.dumps(
        session_storage,
        ensure_ascii=False,
    )

    context.add_init_script(
        script=f"""
        (() => {{
            const storageByOrigin = {storage_json};

            try {{
                const data =
                    storageByOrigin[
                        window.location.origin
                    ];

                if (!data) {{
                    return;
                }}

                for (
                    const [key, value]
                    of Object.entries(data)
                ) {{
                    sessionStorage.setItem(
                        key,
                        value
                    );
                }}

            }} catch (error) {{
                console.error(
                    "Error restaurando sessionStorage:",
                    error
                );
            }}
        }})();
        """
    )


# ============================================================
# ACTUALIZAR SESIÓN
# ============================================================

def save_updated_session(
    context,
    page,
) -> None:

    try:

        # ----------------------------------------------------
        # Cookies + localStorage + IndexedDB
        # ----------------------------------------------------

        try:

            state = context.storage_state(
                indexed_db=True
            )

        except TypeError:

            state = context.storage_state()

        write_json_atomic(
            SESSION_FILE,
            state,
        )

        # ----------------------------------------------------
        # sessionStorage actual
        # ----------------------------------------------------

        session_storage = {}

        try:

            origin = page.evaluate(
                "() => window.location.origin"
            )

            storage = page.evaluate(
                """
                () => {

                    const data = {};

                    for (
                        let i = 0;
                        i < sessionStorage.length;
                        i++
                    ) {

                        const key =
                            sessionStorage.key(i);

                        data[key] =
                            sessionStorage.getItem(key);
                    }

                    return data;
                }
                """
            )

            if origin and storage:

                session_storage[
                    origin
                ] = storage

        except Exception:
            pass

        if session_storage:

            write_json_atomic(
                SESSION_STORAGE_FILE,
                session_storage,
            )

        _LOGGER.info(
            "Estado de sesión actualizado."
        )

    except Exception as err:

        _LOGGER.warning(
            "No se pudo actualizar el estado de sesión: %s",
            err,
        )


# ============================================================
# COMPROBAR SESIÓN
# ============================================================

def session_is_valid(page) -> bool:
    return is_private_url(page.url) and not page_requires_login(page)


def classify_navigation(response) -> int:
    """Distinguir restricciones del servidor de fallos recuperables."""
    if response is None:
        return 20
    status = response.status
    if status in (403, 429):
        return 83
    if status >= 500 or status == 408:
        return 20
    if status >= 400:
        return 82
    return 0


# ============================================================
# DIAGNÓSTICO DE RED
# ============================================================

def is_relevant_network_url(
    raw_url: str,
) -> bool:
    """
    Solo registra las peticiones reales al flujo de consumo
    de Canal.

    Excluye:
    - CSS
    - JavaScript
    - imágenes
    - Google Analytics
    - recursos auxiliares de Liferay
    """

    url = raw_url.lower()

    return url.startswith(
        (
            "https://oficinavirtual."
            "canaldeisabelsegunda.es/"
            "group/ovir/consumo"
        )
    )


def log_request(request) -> None:
    if is_relevant_network_url(request.url):
        # No registrar parámetros, cuerpos POST, cookies ni tokens.
        _LOGGER.info("REQUEST %s %s", request.method, urlsplit(request.url).path)


def log_response(response) -> None:
    if is_relevant_network_url(response.url):
        _LOGGER.info("RESPONSE %s %s", response.status, urlsplit(response.url).path)


# ============================================================
# ABRIR FILTROS
# ============================================================

def open_filters(
    page,
) -> None:

    try:

        show_filters = (
            page
            .get_by_text(
                "Mostrar filtros",
                exact=False,
            )
        )

        if (
            show_filters.count() > 0
            and show_filters.first.is_visible()
        ):

            _LOGGER.info(
                "Abriendo filtros..."
            )

            show_filters.first.click()

            page.wait_for_timeout(
                1000
            )

    except Exception as err:

        _LOGGER.warning(
            "No se pudieron abrir los filtros: %s",
            err,
        )


# ============================================================
# SELECTOR PERIODICIDAD
# ============================================================

def find_periodicity_selector(
    page,
):

    periodicity = page.locator(
        "select#selectPeriodicidad"
    )

    if periodicity.count() == 0:

        periodicity = page.locator(
            'select[id*="selectPeriodicidad"]'
        )

    return periodicity


# ============================================================
# APLICAR HORARIA
# ============================================================

def select_and_apply_hourly(
    page,
    context,
    start_date: date,
    end_date: date,
) -> None:

    _LOGGER.info(
        "Buscando selector de periodicidad..."
    )

    periodicity = (
        find_periodicity_selector(
            page
        )
    )

    if periodicity.count() == 0:

        fail(
            context,
            40,
            (
                "No se encuentra el selector "
                "de periodicidad."
            ),
        )

    periodicity = periodicity.first

    _LOGGER.info(
        (
            "Selector encontrado. "
            "Seleccionando frecuencia HORARIA..."
        )
    )

    selected = False

    # --------------------------------------------------------
    # Por label
    # --------------------------------------------------------

    try:

        periodicity.select_option(
            label="Horaria"
        )

        selected = True

    except Exception:
        pass

    # --------------------------------------------------------
    # Por value
    # --------------------------------------------------------

    if not selected:

        try:

            periodicity.select_option(
                value="Horaria"
            )

            selected = True

        except Exception:
            pass

    # --------------------------------------------------------
    # Buscar opción por texto
    # --------------------------------------------------------

    if not selected:

        options = periodicity.locator(
            "option"
        )

        for index in range(
            options.count()
        ):

            option = options.nth(
                index
            )

            try:

                text = (
                    option
                    .inner_text()
                    .strip()
                    .lower()
                )

            except Exception:
                continue

            if "horaria" in text:

                value = (
                    option
                    .get_attribute(
                        "value"
                    )
                )

                periodicity.select_option(
                    value=value
                )

                selected = True

                break

    if not selected:

        fail(
            context,
            41,
            (
                "Se encontró el selector, "
                "pero no la opción Horaria."
            ),
        )

    # --------------------------------------------------------
    # Verificar selector
    # --------------------------------------------------------

    try:

        selected_text = (
            periodicity
            .locator(
                "option:checked"
            )
            .inner_text()
            .strip()
        )

        _LOGGER.info(
            "Periodicidad actualmente seleccionada: %s",
            selected_text,
        )

        if (
            "horaria"
            not in selected_text.lower()
        ):

            fail(
                context,
                42,
                (
                    "El selector no quedó "
                    "realmente en Horaria."
                ),
            )

    except SystemExit:
        raise

    except Exception as err:

        _LOGGER.warning(
            "No se pudo verificar el selector: %s",
            err,
        )

    # --------------------------------------------------------
    # IMPORTANTE:
    # Canal modifica las fechas al cambiar periodicidad.
    # Esperamos a que termine su Javascript y SOLO DESPUÉS
    # aplicamos nuestro rango.
    # --------------------------------------------------------

    _LOGGER.info(
        (
            "Esperando estabilización del formulario "
            "tras seleccionar Horaria..."
        )
    )

    page.wait_for_timeout(
        1000
    )

    set_date_range(
        page,
        context,
        start_date,
        end_date,
    )

    # --------------------------------------------------------
    # Verificación final de fechas
    # justo antes del submit
    # --------------------------------------------------------

    fecha_desde_field = (
        page
        .locator(
            'input[name$="fechaDesde"]'
        )
        .first
    )

    fecha_hasta_field = (
        page
        .locator(
            'input[name$="fechaHasta"]'
        )
        .first
    )

    fecha_desde_final = (
        fecha_desde_field
        .input_value()
    )

    fecha_hasta_final = (
        fecha_hasta_field
        .input_value()
    )

    periodicidad_final = (
        periodicity
        .locator(
            "option:checked"
        )
        .inner_text()
        .strip()
    )

    _LOGGER.info(
        "Valores finales ANTES DEL SUBMIT:"
    )

    _LOGGER.info(
        "  fechaDesde = %s",
        fecha_desde_final,
    )

    _LOGGER.info(
        "  fechaHasta = %s",
        fecha_hasta_final,
    )

    _LOGGER.info(
        "  periodicidad = %s",
        periodicidad_final,
    )

    expected_start = (
        start_date.isoformat()
    )

    expected_end = (
        end_date.isoformat()
    )

    if (
        fecha_desde_final
        != expected_start
        or fecha_hasta_final
        != expected_end
    ):

        _LOGGER.warning(
            (
                "Canal volvió a modificar las fechas. "
                "Se intentará restaurarlas una vez más."
            )
        )

        set_date_range(
            page,
            context,
            start_date,
            end_date,
        )

        fecha_desde_final = (
            fecha_desde_field
            .input_value()
        )

        fecha_hasta_final = (
            fecha_hasta_field
            .input_value()
        )

        _LOGGER.info(
            "Valores tras segundo ajuste:"
        )

        _LOGGER.info(
            "  fechaDesde = %s",
            fecha_desde_final,
        )

        _LOGGER.info(
            "  fechaHasta = %s",
            fecha_hasta_final,
        )

    if (
        fecha_desde_final
        != expected_start
        or fecha_hasta_final
        != expected_end
    ):

        fail(
            context,
            47,
            (
                "Las fechas no permanecen configuradas "
                "antes de enviar el formulario. "
                f"Esperado={expected_start}->{expected_end}, "
                f"actual={fecha_desde_final}->{fecha_hasta_final}"
            ),
        )

    # --------------------------------------------------------
    # Formulario
    # --------------------------------------------------------

    form = periodicity.locator(
        "xpath=ancestor::form[1]"
    )

    if form.count() == 0:

        fail(
            context,
            43,
            (
                "No se encontró el formulario "
                "asociado al selector."
            ),
        )

    form = form.first

    try:

        _LOGGER.info(
            "Formulario Telelecturas: method=%s action=%s",
            form.get_attribute(
                "method"
            ),
            form.get_attribute(
                "action"
            ),
        )

    except Exception:
        pass

    _LOGGER.info(
        (
            "Enviando formulario de Telelecturas "
            "con periodicidad HORARIA..."
        )
    )

    # --------------------------------------------------------
    # Submit real
    # --------------------------------------------------------

    try:

        form.evaluate(
            """
            form => {

                if (
                    typeof form.requestSubmit
                    === 'function'
                ) {

                    form.requestSubmit();

                } else {

                    form.submit();

                }
            }
            """
        )

    except Exception as err:

        fail(
            context,
            44,
            (
                "Error enviando formulario "
                f"de Telelecturas: {err}"
            ),
        )

    # --------------------------------------------------------
    # Esperar actualización
    # --------------------------------------------------------

    page.wait_for_timeout(
        7000
    )

    if not session_is_valid(
        page
    ):

        fail(
            context,
            31,
            (
                "La sesión se perdió al aplicar "
                "la periodicidad Horaria."
            ),
            auth=True,
        )

    # --------------------------------------------------------
    # Confirmar texto
    # --------------------------------------------------------

    try:

        body_text = (
            page
            .locator("body")
            .inner_text(
                timeout=10000
            )
        )

    except Exception:

        body_text = ""

    normalized = re.sub(
        r"\s+",
        " ",
        body_text,
    ).upper()

    if (
        "FRECUENCIA HORARIA"
        in normalized
    ):

        _LOGGER.info(
            "Consulta HORARIA aplicada correctamente."
        )

    else:

        _LOGGER.warning(
            (
                "No se encontró FRECUENCIA HORARIA "
                "en la página. "
                "El CSV será validado."
            )
        )

# ============================================================
# BUSCAR ENLACE CSV
# ============================================================

def find_csv_link(
    page,
    context,
):

    _LOGGER.info(
        "Buscando enlace de exportación CSV..."
    )

    selectors = [

        'a[href*="export-csv"]',

        (
            'a[href*='
            '"Telelecturas%2Fexport-csv"]'
        ),

        (
            'a[href*='
            '"Telelecturas/export-csv"]'
        ),

        'a[href*="fileFormat=CSV"]',

        (
            'a[href*='
            '"fileFormat%3DCSV"]'
        ),
    ]

    for selector in selectors:

        links = page.locator(
            selector
        )

        if links.count() > 0:

            _LOGGER.info(
                "Enlace CSV encontrado con selector: %s",
                selector,
            )

            try:

                _LOGGER.info(
                    "URL exportación CSV: %s",
                    links.first.get_attribute(
                        "href"
                    ),
                )

            except Exception:
                pass

            return links.first

    fail(
        context,
        50,
        (
            "No se encuentra el enlace "
            "de exportación CSV."
        ),
    )


# ============================================================
# DESCARGAR CSV
# ============================================================

def download_csv(
    page,
    context,
    destination: Path,
) -> int:

    csv_link = find_csv_link(
        page,
        context,
    )

    _LOGGER.info(
        "Descargando CSV horario..."
    )

    try:

        with page.expect_download(
            timeout=60000
        ) as download_info:

            csv_link.click()

        download = (
            download_info.value
        )

        _LOGGER.info(
            "Nombre sugerido por Canal: %s",
            download.suggested_filename,
        )

        download.save_as(
            str(destination)
        )

    except Exception as err:

        fail(
            context,
            60,
            (
                "Error descargando CSV: "
                f"{err}"
            ),
        )

    if not destination.exists():

        fail(
            context,
            61,
            (
                "La descarga terminó "
                "pero el CSV no existe."
            ),
        )

    size = (
        destination
        .stat()
        .st_size
    )

    if size == 0:

        fail(
            context,
            62,
            "El CSV descargado está vacío.",
        )

    return size


# ============================================================
# LEER CSV
# ============================================================

def read_csv_text(
    context,
    source: Path,
) -> str:

    try:

        raw = source.read_bytes()

    except Exception as err:

        fail(
            context,
            63,
            (
                "No se puede leer "
                f"el CSV: {err}"
            ),
        )

    for encoding in (
        "utf-8-sig",
        "utf-8",
        "cp1252",
        "latin-1",
    ):

        try:

            text = raw.decode(
                encoding
            )

            _LOGGER.info(
                "CSV leído usando codificación %s.",
                encoding,
            )

            return text

        except UnicodeDecodeError:
            continue

    fail(
        context,
        63,
        (
            "No se pudo determinar "
            "la codificación del CSV."
        ),
    )


# ============================================================
# VALIDAR CSV HORARIO
# ============================================================

def validate_hourly_csv(
    context,
    source: Path,
) -> str:

    content = read_csv_text(context, source)

    upper_content = (
        content.upper()
    )

    if (
        "HORARIA"
        not in upper_content
    ):

        fail(
            context,
            64,
            (
                "El CSV descargado no contiene "
                "frecuencia HORARIA."
            ),
        )

    lines = [
        line
        for line
        in content.splitlines()
        if line.strip()
    ]

    _LOGGER.info(
        "CSV horario validado: %s líneas no vacías.",
        len(lines),
    )

    _LOGGER.info(
        (
            "Validación CSV correcta: "
            "frecuencia HORARIA confirmada."
        )
    )

    return content


# ============================================================
# PARSEAR CONSUMO HORARIO
# ============================================================

def parse_decimal(
    value: str,
) -> Decimal:

    value = (
        str(value)
        .strip()
        .replace(",", ".")
    )

    try:
        number = Decimal(value)
        if not number.is_finite():
            raise ValueError("Valor de consumo no finito.")
        return number

    except InvalidOperation:
        raise ValueError(
            f"Valor de consumo no válido: {value}"
        )


def parse_hourly_csv(
    context,
    content: str,
) -> dict:

    reader = csv.DictReader(
        io.StringIO(content),
        strict=True,
    )

    required_columns = {
        "Contrato",
        "Contador",
        "Frecuencia",
        "Fecha/Hora",
        "Consumo (litros)",
    }

    fieldnames = set(
        reader.fieldnames or []
    )

    missing = (
        required_columns
        - fieldnames
    )

    if missing:

        fail(
            context,
            70,
            (
                "Faltan columnas obligatorias "
                f"en el CSV: {sorted(missing)}"
            ),
        )

    # --------------------------------------------------------
    # Estructura:
    #
    # dias["2026-08-28"]["horas"]["09"] = Decimal(...)
    # --------------------------------------------------------

    dias = {}

    contrato = None
    contador = None

    total_rows = 0

    for row in reader:

        if None in row or any(row.get(key) is None for key in required_columns):
            fail(context, 70, "Fila incompleta o con columnas adicionales en CSV horario.")

        frecuencia = (
            row
            .get(
                "Frecuencia",
                ""
            )
            .strip()
            .upper()
        )

        if frecuencia != "HORARIA":
            continue

        fecha_hora = (
            row
            .get(
                "Fecha/Hora",
                ""
            )
            .strip()
        )

        consumo_text = (
            row
            .get(
                "Consumo (litros)",
                ""
            )
            .strip()
        )

        if not fecha_hora:
            fail(context, 71, "Fecha/Hora vacía en una fila horaria.")

        parts = (
            fecha_hora
            .rsplit(
                " ",
                1
            )
        )

        if len(parts) != 2:

            fail(
                context,
                71,
                (
                    "Formato Fecha/Hora inesperado "
                    f"en el CSV: {fecha_hora}"
                ),
            )

        fecha_text = parts[0]
        hora_text = parts[1]

        try:

            fecha_obj = datetime.strptime(
                fecha_text,
                "%d/%m/%Y",
            ).date()

        except ValueError:

            fail(
                context,
                72,
                (
                    "Fecha no válida en el CSV: "
                    f"{fecha_text}"
                ),
            )

        try:

            hora_num = int(
                hora_text
            )

        except ValueError:

            fail(
                context,
                73,
                (
                    "Hora no válida en el CSV: "
                    f"{hora_text}"
                ),
            )

        if (
            hora_num < 0
            or hora_num > 24
        ):

            fail(
                context,
                74,
                (
                    "Hora fuera de rango en el CSV: "
                    f"{hora_num}"
                ),
            )

        try:
            consumo = parse_decimal(consumo_text)
        except ValueError:
            fail(context, 75, "Valor de consumo no válido en el CSV horario.")

        fecha_iso = (
            fecha_obj
            .isoformat()
        )

        hora_key = (
            f"{hora_num:02d}"
        )

        day_data = dias.setdefault(
            fecha_iso,
            {
                "fecha": fecha_iso,
                "horas": {},
            },
        )

        # Si hubiera dos registros para una misma hora,
        # se suman en lugar de perder datos.
        day_data[
            "horas"
        ][
            hora_key
        ] = (
            day_data[
                "horas"
            ].get(
                hora_key,
                Decimal("0"),
            )
            + consumo
        )

        contrato = (
            contrato
            or row.get(
                "Contrato"
            )
        )

        contador = (
            contador
            or row.get(
                "Contador"
            )
        )

        total_rows += 1

    if not dias:

        fail(
            context,
            75,
            (
                "No se encontraron registros "
                "HORARIOS válidos en el CSV."
            ),
        )

    _LOGGER.info(
        (
            "CSV parseado correctamente: "
            "%s registros horarios, %s días."
        ),
        total_rows,
        len(dias),
    )

    fechas_recibidas = sorted(
        dias.keys()
    )

    _LOGGER.info(
        (
            "Rango realmente recibido en CSV: "
            "%s -> %s."
        ),
        fechas_recibidas[0],
        fechas_recibidas[-1],
    )

    return {
        "contrato": contrato,
        "contador": contador,
        "dias": dias,
    }


# ============================================================
# RESUMEN DE UN DÍA
# ============================================================

def decimal_to_float(
    value: Decimal,
) -> float:

    return float(
        value.quantize(
            Decimal("0.01")
        )
    )


def build_day_summary(
    fecha_iso: str,
    horas: dict,
) -> dict:

    values = list(
        horas.values()
    )

    total = sum(
        values,
        Decimal("0"),
    )

    horas_recibidas = len(
        horas
    )

    if horas_recibidas > 0:

        media = (
            total
            / Decimal(
                horas_recibidas
            )
        )

    else:

        media = Decimal(
            "0"
        )

    horas_con_consumo = sum(
        1
        for value in values
        if value > 0
    )

    # --------------------------------------------------------
    # Máximo horario
    # --------------------------------------------------------

    hora_maximo = None
    maximo = Decimal(
        "0"
    )

    if horas:

        hora_maximo, maximo = max(
            horas.items(),
            key=lambda item: (
                item[1],
                -int(item[0]),
            ),
        )

    # --------------------------------------------------------
    # Franjas
    #
    # 00-06 -> nocturno
    # 07-12 -> mañana
    # 13-18 -> tarde
    # 19-24 -> noche
    #
    # Canal actualmente entrega 01..23 en el CSV observado,
    # pero soportamos también 00 y 24 por si apareciesen.
    # --------------------------------------------------------

    consumo_nocturno = Decimal(
        "0"
    )

    consumo_manana = Decimal(
        "0"
    )

    consumo_tarde = Decimal(
        "0"
    )

    consumo_noche = Decimal(
        "0"
    )

    for hour_key, consumo in horas.items():

        hour = int(
            hour_key
        )

        if 0 <= hour <= 6:

            consumo_nocturno += consumo

        elif 7 <= hour <= 12:

            consumo_manana += consumo

        elif 13 <= hour <= 18:

            consumo_tarde += consumo

        else:

            consumo_noche += consumo

    return {
        "fecha": fecha_iso,

        "consumo_total_l": decimal_to_float(
            total
        ),

        "media_horaria_l": decimal_to_float(
            media
        ),

        "maximo_horario_l": decimal_to_float(
            maximo
        ),

        "hora_maximo": hora_maximo,

        "horas_con_consumo": (
            horas_con_consumo
        ),

        "horas_recibidas": (
            horas_recibidas
        ),

        "consumo_nocturno_l": decimal_to_float(
            consumo_nocturno
        ),

        "consumo_manana_l": decimal_to_float(
            consumo_manana
        ),

        "consumo_tarde_l": decimal_to_float(
            consumo_tarde
        ),

        "consumo_noche_l": decimal_to_float(
            consumo_noche
        ),

        "consumo_por_hora": {
            key: decimal_to_float(
                value
            )
            for key, value
            in sorted(
                horas.items()
            )
        },
    }


# ============================================================
# HISTÓRICO DIARIO
# ============================================================

def load_history() -> dict:
    if not HISTORICO_FILE.exists():
        return {"ultima_actualizacion": None, "dias": {}}
    try:
        data = json.loads(HISTORICO_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("dias"), dict):
            raise ValueError("Formato histórico inválido.")
        return data
    except (OSError, ValueError) as err:
        raise RuntimeError("Histórico existente ilegible; se conserva sin cambios.") from err


def update_history(
    parsed_data: dict,
    *,
    persist: bool = True,
) -> dict:

    history = load_history()

    days = history.setdefault(
        "dias",
        {},
    )

    previous_count = len(
        days
    )

    received_count = len(
        parsed_data[
            "dias"
        ]
    )

    new_days = 0
    updated_days = 0

    incomplete_days = 0
    preserved_incomplete_days = 0

    for fecha_iso, data in (
        parsed_data[
            "dias"
        ].items()
    ):

        horas = data.get(
            "horas",
            {},
        )

        horas_recibidas = len(
            horas
        )

        # ----------------------------------------------------
        # NO guardar días incompletos
        # ----------------------------------------------------

        if (
            horas_recibidas
            < MIN_COMPLETE_HOURS
        ):

            incomplete_days += 1

            if fecha_iso in days:
                preserved_incomplete_days += 1
                _LOGGER.warning("Día %s incompleto (%s horas): se conserva el valor previo.",
                                fecha_iso, horas_recibidas)
            else:
                _LOGGER.warning("Día %s ignorado: solo contiene %s horas.",
                                fecha_iso, horas_recibidas)

            continue

        # ----------------------------------------------------
        # Día completo
        # ----------------------------------------------------

        summary = build_day_summary(
            fecha_iso,
            horas,
        )

        if fecha_iso in days:

            updated_days += 1

        else:

            new_days += 1

        days[
            fecha_iso
        ] = summary[
            "consumo_total_l"
        ]

    # --------------------------------------------------------
    # Orden cronológico
    # --------------------------------------------------------

    history[
        "dias"
    ] = dict(
        sorted(
            days.items()
        )
    )

    history[
        "ultima_actualizacion"
    ] = (
        datetime
        .now()
        .astimezone()
        .isoformat()
    )

    if persist:
        write_json_atomic(HISTORICO_FILE, history)

    final_count = len(
        history[
            "dias"
        ]
    )

    _LOGGER.info(
        "Actualización del histórico:"
    )

    _LOGGER.info(
        "  Días almacenados anteriormente: %s",
        previous_count,
    )

    _LOGGER.info(
        "  Días recibidos en esta ejecución: %s",
        received_count,
    )

    _LOGGER.info(
        "  Días nuevos añadidos: %s",
        new_days,
    )

    _LOGGER.info(
        "  Días existentes actualizados: %s",
        updated_days,
    )

    _LOGGER.info(
        "  Días incompletos ignorados: %s",
        incomplete_days,
    )

    _LOGGER.info(
        (
            "  Días incompletos con valor anterior conservado: %s"
        ),
        preserved_incomplete_days,
    )

    _LOGGER.info(
        "  Total de días almacenados: %s",
        final_count,
    )

    return history

# ============================================================
# MÉTRICAS HISTÓRICAS
# ============================================================

def get_history_window(
    history: dict,
    reference_date: date,
    days_count: int,
) -> list[float]:

    start_date = (
        reference_date
        - timedelta(
            days=days_count - 1
        )
    )

    values = []

    for fecha_iso, value in (
        history
        .get(
            "dias",
            {}
        )
        .items()
    ):

        try:

            fecha = date.fromisoformat(
                fecha_iso
            )

        except ValueError:
            continue

        if (
            start_date
            <= fecha
            <= reference_date
        ):

            try:

                values.append(
                    float(
                        value
                    )
                )

            except (
                TypeError,
                ValueError,
            ):
                continue

    return values


def average(
    values: list[float],
) -> float | None:

    if not values:
        return None

    return round(
        sum(values)
        / len(values),
        2,
    )


def variation_percent(
    current: float,
    average_value: float | None,
) -> float | None:

    if (
        average_value is None
        or average_value == 0
    ):

        return None

    return round(
        (
            (
                current
                - average_value
            )
            / average_value
        )
        * 100,
        1,
    )


# ============================================================
# GENERAR RESUMEN JSON
# ============================================================
def log_history_integrity(
    history: dict,
    reference_date: date,
) -> None:

    existing_dates = set()

    for fecha_iso in (
        history
        .get(
            "dias",
            {},
        )
        .keys()
    ):

        try:

            existing_dates.add(
                date.fromisoformat(
                    fecha_iso
                )
            )

        except ValueError:
            continue

    for days_count in (
        7,
        30,
    ):

        start_date = (
            reference_date
            - timedelta(
                days=days_count - 1
            )
        )

        expected = [
            start_date
            + timedelta(days=i)
            for i in range(
                days_count
            )
        ]

        available = sum(
            1
            for current_date in expected
            if current_date in existing_dates
        )

        missing = [
            current_date
            for current_date in expected
            if current_date
            not in existing_dates
        ]

        _LOGGER.info(
            (
                "Integridad últimos %s días: "
                "%s/%s disponibles."
            ),
            days_count,
            available,
            days_count,
        )

        if missing:

            _LOGGER.warning(
                (
                    "Quedan %s huecos "
                    "en los últimos %s días."
                ),
                len(missing),
                days_count,
            )

            if len(missing) <= 10:

                _LOGGER.warning(
                    "Huecos: %s",
                    ", ".join(
                        current_date.isoformat()
                        for current_date
                        in missing
                    ),
                )

def generate_summary_files(
    context,
    parsed_data: dict,
    csv_candidate: Path | None = None,
) -> dict:

    # ------------------------------------------------------------
    # Solo utilizar días completos para canal_resumen.json
    # ------------------------------------------------------------

    complete_days = {

        fecha_iso: data

        for fecha_iso, data
        in parsed_data[
            "dias"
        ].items()

        if len(
            data.get(
                "horas",
                {},
            )
        ) >= MIN_COMPLETE_HOURS
    }

    if not complete_days:

        fail(
            context,
            76,
            (
                "El CSV no contiene ningún día "
                f"con al menos {MIN_COMPLETE_HOURS} "
                "horas de datos."
            ),
        )

    latest_received_date_iso = max(
        parsed_data[
            "dias"
        ].keys()
    )

    latest_date_iso = max(
        complete_days.keys()
    )

    previous = read_valid_json(RESUMEN_FILE)
    if previous and isinstance(previous.get("fecha"), str) and previous["fecha"] > latest_date_iso:
        fail(context, 76, "La descarga es anterior al último resumen válido; se conservan los datos.")
    history = update_history(parsed_data, persist=False)

    if (
        latest_received_date_iso
        != latest_date_iso
    ):

        latest_received_hours = len(
            parsed_data[
                "dias"
            ][
                latest_received_date_iso
            ]
            .get(
                "horas",
                {},
            )
        )

        _LOGGER.warning(
            (
                "El último día recibido (%s) "
                "está incompleto: %s horas. "
                "El resumen utilizará el último "
                "día completo: %s."
            ),
            latest_received_date_iso,
            latest_received_hours,
            latest_date_iso,
        )

    latest_data = (
        complete_days[
            latest_date_iso
        ]
    )

    summary = build_day_summary(
        latest_date_iso,
        latest_data[
            "horas"
        ],
    )

    reference_date = (
        date.fromisoformat(
            latest_date_iso
        )
    )
    
    log_history_integrity(
        history,
        reference_date,
    )

    values_7d = get_history_window(
        history,
        reference_date,
        7,
    )

    values_30d = get_history_window(
        history,
        reference_date,
        30,
    )

    media_7d = average(
        values_7d
    )

    media_30d = average(
        values_30d
    )

    consumo_total = (
        summary[
            "consumo_total_l"
        ]
    )

    summary.update(
        {
            "estado": "ok",

            "ultima_actualizacion": (
                datetime
                .now()
                .astimezone()
                .isoformat()
            ),

            "contrato": (
                parsed_data
                .get(
                    "contrato"
                )
            ),

            "contador": (
                parsed_data
                .get(
                    "contador"
                )
            ),

            "media_7d_l": media_7d,

            "media_30d_l": media_30d,

            "maximo_30d_l": (
                round(
                    max(
                        values_30d
                    ),
                    2,
                )
                if values_30d
                else None
            ),

            "minimo_30d_l": (
                round(
                    min(
                        values_30d
                    ),
                    2,
                )
                if values_30d
                else None
            ),

            "variacion_7d_pct": (
                variation_percent(
                    consumo_total,
                    media_7d,
                )
            ),

            "variacion_30d_pct": (
                variation_percent(
                    consumo_total,
                    media_30d,
                )
            ),

            "dias_media_7d": len(
                values_7d
            ),

            "dias_media_30d": len(
                values_30d
            ),

            "dias_historico": len(
                history[
                    "dias"
                ]
            ),
        }
    )

    publish_validated(csv_candidate, CSV_FILE if csv_candidate else None,
                      {HISTORICO_FILE: history, RESUMEN_FILE: summary})

    _LOGGER.info(
        (
            "Resumen generado: "
            "%s - %.2f L - %s horas recibidas."
        ),
        summary[
            "fecha"
        ],
        summary[
            "consumo_total_l"
        ],
        summary[
            "horas_recibidas"
        ],
    )

    _LOGGER.info(
        "JSON resumen guardado en: %s",
        RESUMEN_FILE,
    )

    _LOGGER.info(
        "JSON histórico guardado en: %s",
        HISTORICO_FILE,
    )

    return summary

# Determinar Intervalo
def get_history_query_range() -> tuple[date, date]:

    end_date = (
        date.today()
        - timedelta(days=1)
    )

    history = load_history()

    history_days = (
        history
        .get(
            "dias",
            {},
        )
    )

    existing_dates = set()

    for fecha_iso in history_days.keys():

        try:

            existing_dates.add(
                date.fromisoformat(
                    fecha_iso
                )
            )

        except ValueError:
            continue

    _LOGGER.info(
        "Histórico existente: %s días.",
        len(existing_dates),
    )

    _LOGGER.info(
        "Último día completo consultable: %s.",
        end_date,
    )

    start_window = (
        end_date
        - timedelta(
            days=HISTORY_BOOTSTRAP_DAYS - 1
        )
    )

    expected_dates = [
        start_window
        + timedelta(days=i)
        for i in range(
            HISTORY_BOOTSTRAP_DAYS
        )
    ]

    missing_dates = [
        current_date
        for current_date
        in expected_dates
        if current_date
        not in existing_dates
    ]

    _LOGGER.info(
        (
            "Analizando histórico de los últimos %s días: "
            "%s esperados, %s existentes, %s ausentes."
        ),
        HISTORY_BOOTSTRAP_DAYS,
        len(expected_dates),
        sum(
            1
            for current_date in expected_dates
            if current_date in existing_dates
        ),
        len(missing_dates),
    )

    if missing_dates:

        first_missing_date = min(
            missing_dates
        )

        refresh_start_date = (
            end_date
            - timedelta(
                days=HISTORY_REFRESH_DAYS - 1
            )
        )

        # Aunque solo falte ayer, solicitamos como mínimo
        # la ventana de refresco. De esta forma siempre
        # disponemos también de días completos anteriores.
        start_date = min(
            first_missing_date,
            refresh_start_date,
        )

        _LOGGER.info(
            "Modo histórico: RECUPERACIÓN."
        )

        _LOGGER.info(
            (
                "Primer hueco: %s. "
                "Último hueco: %s."
            ),
            min(missing_dates),
            max(missing_dates),
        )

        _LOGGER.info(
            (
                "Se solicitará como mínimo una ventana "
                "de %s días para mantener datos completos."
            ),
            HISTORY_REFRESH_DAYS,
        )

        if len(missing_dates) <= 10:

            _LOGGER.info(
                "Días ausentes: %s",
                ", ".join(
                    current_date.isoformat()
                    for current_date
                    in missing_dates
                ),
            )

    else:

        start_date = (
            end_date
            - timedelta(
                days=HISTORY_REFRESH_DAYS - 1
            )
        )

        _LOGGER.info(
            "Modo histórico: REFRESCO."
        )

        _LOGGER.info(
            (
                "No hay huecos en los últimos %s días. "
                "Se refrescarán los últimos %s días."
            ),
            HISTORY_BOOTSTRAP_DAYS,
            HISTORY_REFRESH_DAYS,
        )

    _LOGGER.info(
        (
            "Intervalo que se solicitará a Canal: "
            "%s -> %s."
        ),
        start_date,
        end_date,
    )

    return (
        start_date,
        end_date,
    )

#introduzca esas fechas en el formulario de Canal
def set_date_range(
    page,
    context,
    start_date: date,
    end_date: date,
) -> None:

    fields = {
        "fechaDesde": start_date.isoformat(),
        "fechaHasta": end_date.isoformat(),
    }

    for field_name, value in (
        fields.items()
    ):

        selectors = [
            f'input[name="{field_name}"]',
            f'input[name$="{field_name}"]',
            f'input[id="{field_name}"]',
            f'input[id$="{field_name}"]',
        ]

        field = None

        for selector in selectors:

            candidate = page.locator(
                selector
            )

            if candidate.count() > 0:

                field = candidate.first

                _LOGGER.info(
                    (
                        "Campo %s encontrado "
                        "con selector: %s"
                    ),
                    field_name,
                    selector,
                )

                break

        if field is None:

            fail(
                context,
                45,
                (
                    "No se encuentra el campo "
                    f"{field_name}."
                ),
            )

        try:

            field.fill(
                value
            )

        except Exception:

            field.evaluate(
                """
                (element, value) => {

                    element.removeAttribute(
                        'readonly'
                    );

                    element.value = value;

                    element.dispatchEvent(
                        new Event(
                            'input',
                            {
                                bubbles: true
                            }
                        )
                    );

                    element.dispatchEvent(
                        new Event(
                            'change',
                            {
                                bubbles: true
                            }
                        )
                    );
                }
                """,
                value,
            )

        actual_value = (
            field.input_value()
        )

        if actual_value != value:

            fail(
                context,
                46,
                (
                    f"{field_name} no quedó "
                    f"configurado correctamente. "
                    f"Esperado={value}, "
                    f"actual={actual_value}"
                ),
            )

        _LOGGER.info(
            "%s configurada correctamente: %s",
            field_name,
            actual_value,
        )

    _LOGGER.info(
        (
            "Intervalo de Telelecturas "
            "configurado correctamente: "
            "%s -> %s."
        ),
        start_date,
        end_date,
    )

# ============================================================
# FACTURACIÓN
# ============================================================

def should_refresh_invoices() -> bool:
    """Actualizar como máximo una vez al día si hay datos válidos."""
    freshness = data_freshness(FACTURAS_FILE, "facturas", "omitido")
    try:
        csv_present = FACTURAS_CSV_FILE.stat().st_size > 0
    except OSError:
        csv_present = False
    return not csv_present or not freshness["datos_validos"] or bool(freshness["desactualizados"])


def parse_invoice_date(value: str) -> date:
    return datetime.strptime(
        value.strip(),
        "%d/%m/%Y",
    ).date()


def parse_optional_invoice_date(
    value: str,
) -> date | None:
    """Convierte una fecha de factura permitiendo campos vacíos."""

    raw = str(
        value or ""
    ).strip()

    if not raw:
        return None

    return parse_invoice_date(
        raw
    )


def parse_invoice_decimal(value: str) -> float:
    raw = (
        str(value)
        .strip()
        .replace("€", "")
        .replace(" ", "")
    )

    if "," in raw and "." not in raw:
        raw = raw.replace(",", ".")

    number = Decimal(raw)
    if not number.is_finite():
        raise ValueError("Importe o consumo de factura no finito.")
    return float(number)


def build_invoices_json(
    content: str,
) -> dict:
    """Convierte Facturas.csv en un JSON compacto para Home Assistant."""

    reader = csv.DictReader(io.StringIO(content), strict=True)
    required = {"FACTURA", "FECHA", "IMPORTE", "CONSUMO"}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Faltan columnas obligatorias en Facturas.csv.")

    invoices = []

    for row in reader:

        if None in row or any(row.get(key) is None for key in required) or not row["FACTURA"].strip():
            raise ValueError("Fila de factura incompleta.")
        try:
            invoice_date = parse_invoice_date(
                row.get("FECHA", "")
            )

            amount = parse_invoice_decimal(
                row.get("IMPORTE", "0")
            )

            consumption = parse_invoice_decimal(
                row.get("CONSUMO", "0")
            )

            period_from = parse_optional_invoice_date(
                row.get("PERIODO DESDE", "")
            )

            period_to = parse_optional_invoice_date(
                row.get("PERIODO HASTA", "")
            )

        except (ValueError, InvalidOperation) as err:
            raise ValueError("Factura con formato no válido; se rechaza la descarga completa.") from err

        effective_cost = (
            round(
                amount / consumption,
                4,
            )
            if consumption
            else None
        )

        invoices.append(
            {
                "factura": row.get(
                    "FACTURA",
                    "",
                ).strip(),
                "fecha": invoice_date.isoformat(),
                "importe_eur": round(
                    amount,
                    2,
                ),
                "consumo_m3": round(
                    consumption,
                    3,
                ),
                "coste_efectivo_m3_eur": effective_cost,
                "periodo_desde": (
                    period_from.isoformat()
                    if period_from
                    else None
                ),
                "periodo_hasta": (
                    period_to.isoformat()
                    if period_to
                    else None
                ),
                "estado": row.get(
                    "ESTADO",
                    "",
                ).strip(),
                "tipo_calculo": row.get(
                    "TIPO CALCULO",
                    "",
                ).strip(),
            }
        )

    if not invoices:
        raise ValueError(
            "El CSV de facturas no contiene facturas válidas."
        )

    invoices.sort(
        key=lambda item: (
            item["fecha"],
            item["factura"],
        ),
        reverse=True,
    )

    latest = invoices[0]

    today = datetime.now().astimezone().date()
    cutoff = today - timedelta(days=365)

    invoices_12m = [
        item
        for item in invoices
        if date.fromisoformat(
            item["fecha"]
        ) >= cutoff
    ]

    total_12m = round(
        sum(
            item["importe_eur"]
            for item in invoices_12m
        ),
        2,
    )

    average_12m = round(
        (
            total_12m
            / len(invoices_12m)
        ),
        2,
    ) if invoices_12m else 0.0

    return {
        "estado": "ok",
        "ultima_actualizacion": (
            datetime.now()
            .astimezone()
            .isoformat()
        ),
        "fecha_ultima_factura": latest["fecha"],
        "importe_ultima_factura_eur": latest["importe_eur"],
        "consumo_ultima_factura_m3": latest["consumo_m3"],
        "coste_efectivo_m3_ultima_factura_eur": (
            latest["coste_efectivo_m3_eur"]
        ),
        "numero_ultima_factura": latest["factura"],
        "estado_ultima_factura": latest["estado"],
        "periodo_desde_ultima_factura": latest["periodo_desde"],
        "periodo_hasta_ultima_factura": latest["periodo_hasta"],
        "total_facturado_12m_eur": total_12m,
        "media_facturas_12m_eur": average_12m,
        "numero_facturas_12m": len(invoices_12m),
        "numero_facturas_total": len(invoices),
        # Limitamos atributos en HA a las 24 facturas más recientes.
        "facturas": invoices[:24],
    }


class AccessRestricted(RuntimeError):
    """El servidor pide no continuar con peticiones rápidas."""


def download_and_process_invoices(
    page,
) -> str:
    """Descarga y procesa Facturas.csv una vez al día."""

    if not should_refresh_invoices():
        _LOGGER.info(
            "Facturas ya actualizadas hoy. Se omite la descarga."
        )
        return "omitido"

    _LOGGER.info(
        "Actualizando histórico de facturas..."
    )

    response = page.goto(
        FACTURAS_URL,
        wait_until="domcontentloaded",
        timeout=60000,
    )

    page.wait_for_timeout(
        3000
    )

    code = classify_navigation(response)
    if code == 83:
        raise AccessRestricted("Canal ha restringido el acceso a Facturas (HTTP 403/429).")
    if code:
        raise RuntimeError("No se pudo abrir la página de Facturas.")
    if not session_is_valid(page):
        raise RuntimeError(
            "La sesión dejó de ser válida al abrir Facturas."
        )

    with temporary_peer(FACTURAS_CSV_FILE) as candidate:
        download_invoice_csv(page, candidate)
        raw = candidate.read_bytes()
        content = None
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                content = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if not content:
            raise ValueError("Facturas.csv vacío o ilegible.")
        data = build_invoices_json(content)
        previous = read_valid_json(FACTURAS_FILE)
        if previous:
            if previous.get("fecha_ultima_factura", "") > data["fecha_ultima_factura"]:
                raise ValueError("Descarga de facturas anterior al último listado válido.")
            current_ids = {item["factura"] for item in data["facturas"]}
            oldest = min(item["fecha"] for item in data["facturas"])
            if any(item.get("fecha", "") >= oldest and item.get("factura") not in current_ids
                   for item in previous.get("facturas", []) if isinstance(item, dict)):
                raise ValueError("Faltan facturas previamente conocidas en el rango recibido.")
        publish_validated(candidate, FACTURAS_CSV_FILE, {FACTURAS_FILE: data})

    _LOGGER.info(
        (
            "Facturas actualizadas: %s registros. "
            "Última factura: %s - %.2f EUR."
        ),
        data["numero_facturas_total"],
        data["fecha_ultima_factura"],
        data["importe_ultima_factura_eur"],
    )
    return "actualizado"


def process_hourly(page, context) -> tuple[int, dict]:
    open_filters(page)
    start, end = get_history_query_range()
    select_and_apply_hourly(page, context, start, end)
    with temporary_peer(CSV_FILE) as candidate:
        size = download_csv(page, context, candidate)
        parsed = parse_hourly_csv(context, validate_hourly_csv(context, candidate))
        if any(not start.isoformat() <= day <= end.isoformat() for day in parsed["dias"]):
            fail(context, 76, "El CSV contiene fechas fuera del intervalo solicitado.")
        summary = generate_summary_files(context, parsed, candidate)
    return size, summary


def finish_data_updates(page, context, initial_error: int = 0) -> None:
    """Aislar ambos flujos tras autenticación o fallo de acceso a consumo."""
    hourly_code = initial_error
    hourly_detail = {20: "Fallo temporal abriendo consumo.", 82: "No se pudo verificar la página de consumo."}.get(initial_error, "")
    hourly_result = "error" if initial_error else "no_ejecutado"
    invoices_result = "no_ejecutado"
    size = None
    if not initial_error:
        try:
            size, summary = process_hourly(page, context)
            hourly_result = "actualizado"
            _LOGGER.info("Consumo del día %s: %.2f L", summary["fecha"], summary["consumo_total_l"])
            if session_is_valid(page):
                save_updated_session(context, page)
        except SystemExit as err:
            if err.code in (30, 31):
                raise
            hourly_code = err.code if isinstance(err.code, int) and err.code else 99
            hourly_result = "error"
            try:
                status = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
                if status.get("codigo") == hourly_code:
                    hourly_detail = status.get("mensaje", "")
            except (OSError, ValueError, AttributeError):
                pass
        except Exception:
            _LOGGER.exception("No se pudieron actualizar las telelecturas.")
            hourly_code = 99
            hourly_result = "error"
            hourly_detail = "Error procesando las telelecturas; consultar el registro."
    try:
        invoices_result = download_and_process_invoices(page)
        if invoices_result == "actualizado":
            save_updated_session(context, page)
    except AccessRestricted:
        _LOGGER.warning("Canal ha restringido el acceso a Facturas; sin reintento rápido.")
        hourly_code = 83
        invoices_result = "error"
    except Exception:
        _LOGGER.exception("No se pudieron actualizar las facturas.")
        invoices_result = "error"
    hourly = data_freshness(RESUMEN_FILE, "telelecturas", hourly_result)
    invoices = data_freshness(FACTURAS_FILE, "facturas", invoices_result)
    if hourly_code:
        state = ("parcial" if hourly_result == "actualizado" or invoices_result == "actualizado"
                 or (invoices_result == "omitido" and invoices["datos_validos"])
                 else "error")
        code = hourly_code
    elif (hourly["desactualizados"] or not hourly["datos_validos"]
          or invoices_result == "error" or not invoices["datos_validos"]
          or invoices["desactualizados"]):
        state, code = "parcial", 80
    else:
        state, code = "ok", 0
    message = (
        f"Telelecturas: {hourly_result}; facturas: {invoices_result}. "
        "Consultar antigüedad y validez de cada conjunto en canal_estado.json."
    )
    if hourly_detail:
        message += " " + hourly_detail
    write_status(state, message, code, size, hourly_result, invoices_result)
    _LOGGER.info("%s Estado global: %s (código %s).", message, state, code)
    if code:
        raise SystemExit(code)


# ============================================================
# MAIN
# ============================================================

def main() -> None:

    CONFIG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    SHARE_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # --------------------------------------------------------
    # Configuración de recuperación automática
    # --------------------------------------------------------

    auto_relogin_options = (
        load_auto_relogin_options()
    )

    session_file_exists = (
        SESSION_FILE.exists()
    )

    if not session_file_exists:

        _LOGGER.warning(
            "No existe sesión guardada."
        )

    with sync_playwright() as p:

        _LOGGER.info(
            (
                "Abriendo Telelecturas "
                "con Chromium automático..."
            )
        )

        # ----------------------------------------------------
        # Chromium visible dentro de Xvfb.
        # ----------------------------------------------------

        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            viewport={
                "width": 1360,
                "height": 850,
            },
            accept_downloads=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                DISK_CACHE_ARG,
            ],
        )

        _LOGGER.info(
            "Perfil Chromium persistente cargado: %s",
            PROFILE_DIR,
        )

        try:

            # ------------------------------------------------
            # RESTAURAR sessionStorage
            # ------------------------------------------------

            session_storage = (
                load_session_storage()
            )

            install_session_storage(
                context,
                session_storage,
            )

            if session_file_exists:

                # El perfil persistente es la fuente de verdad: no
                # reinyectar cookies de una captura potencialmente antigua.
                try:
                    state = json.loads(SESSION_FILE.read_text(encoding="utf-8"))
                    if not isinstance(state, dict):
                        raise ValueError("Formato no válido")
                    _LOGGER.info("Copia de sesión disponible; se utiliza el perfil persistente.")
                except (OSError, ValueError):
                    _LOGGER.warning("Copia de sesión ilegible; se conserva el perfil persistente.")

            else:

                _LOGGER.info(
                    (
                        "Se continuará sin storage_state "
                        "guardado para comprobar si puede "
                        "recuperarse la sesión automáticamente."
                    )
                )

            # ------------------------------------------------
            # Página
            # ------------------------------------------------

            page = context.pages[0] if context.pages else context.new_page()

            page.on(
                "request",
                log_request,
            )

            page.on(
                "response",
                log_response,
            )

            # ------------------------------------------------
            # Abrir Telelecturas
            # ------------------------------------------------

            try:

                response = page.goto(
                    CONSUMO_URL,
                    wait_until="domcontentloaded",
                    timeout=60000,
                )

                page.wait_for_timeout(
                    5000
                )

            except Exception:
                _LOGGER.exception("No se pudo abrir la página de consumo.")
                finish_data_updates(page, context, initial_error=20)
                return

            code = classify_navigation(response)
            if code == 83:
                fail(context, 83, "Canal ha restringido el acceso (HTTP 403/429); sin reintento rápido.")
            if code:
                finish_data_updates(page, context, initial_error=code)
                return

            _LOGGER.info("Página de consumo: %s", urlsplit(page.url).path)

            # ------------------------------------------------
            # Validar autenticación
            # ------------------------------------------------

            if not session_is_valid(page):

                if not page_requires_login(page):
                    if is_canal_url(page.url):
                        finish_data_updates(page, context, initial_error=82)
                        return
                    fail(context, 82, "Navegación fuera de Canal; no se enviarán credenciales.")

                trigger_reason = (
                    "session_expired"
                    if session_file_exists
                    else "session_missing"
                )

                if auto_relogin_options.get(
                    "auto_relogin",
                    False,
                ):

                    result = attempt_auto_relogin(
                        page,
                        trigger_reason,
                    )

                    if result.get(
                        "success",
                        False,
                    ):

                        _LOGGER.info(
                            (
                                "Login automático aceptado. "
                                "Validando acceso de nuevo "
                                "a Telelecturas..."
                            )
                        )

                        try:

                            recovery_response = page.goto(
                                CONSUMO_URL,
                                wait_until="domcontentloaded",
                                timeout=60000,
                            )

                            page.wait_for_timeout(
                                3000
                            )

                        except PlaywrightTimeoutError:
                            finish_data_updates(page, context, initial_error=20)
                            return

                        code = classify_navigation(recovery_response)
                        if code == 83:
                            fail(context, 83, "Canal ha restringido el acceso (HTTP 403/429).")
                        if code:
                            finish_data_updates(page, context, initial_error=code)
                            return

                        if not session_is_valid(
                            page
                        ):

                            if not page_requires_login(page):
                                fail(context, 82, "No se pudo confirmar la sesión tras volver a Telelecturas.")
                            fail(
                                context,
                                30,
                                (
                                    "El login automático no dejó "
                                    "una sesión válida al volver "
                                    "a Telelecturas."
                                ),
                                auth=True,
                                auth_reason=(
                                    "auth_recovery_validation_failed"
                                ),
                            )

                        _LOGGER.info(
                            (
                                "Sesión recuperada "
                                "automáticamente y validada."
                            )
                        )

                        save_updated_session(
                            context,
                            page,
                        )

                        clear_auto_relogin_attempt_marker()
                        clear_auth_required_event_marker()

                        emit_auth_recovered(
                            trigger_reason
                        )

                    else:

                        reason = result.get(
                            "reason",
                            trigger_reason,
                        )

                        detail = result.get(
                            "message",
                            (
                                "No se pudo recuperar "
                                "la sesión automáticamente."
                            ),
                        )

                        fail(
                            context,
                            30,
                            (
                                f"{detail} "
                                "Cambia mode a login y vuelve "
                                "a autenticarte manualmente."
                            ),
                            auth=True,
                            auth_reason=reason,
                        )

                else:

                    fail(
                        context,
                        30,
                        (
                            "La sesión guardada ya no es válida. "
                            "Cambia mode a login y vuelve "
                            "a autenticarte."
                        ),
                        auth=True,
                        auth_reason=trigger_reason,
                    )

            _LOGGER.info(
                "Sesión autenticada correctamente."
            )

            # Guardar y rearmar al confirmar la sesión, aunque después
            # fallen las telelecturas o la facturación.
            save_updated_session(context, page)
            clear_auth_required_event_marker()
            clear_auto_relogin_attempt_marker()
            finish_data_updates(page, context)

        finally:
            close_and_clean(context, PROFILE_DIR, _LOGGER)


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:

        main()

    except SystemExit:

        raise

    except Exception as err:

        _LOGGER.exception(
            "Error inesperado: %s",
            err,
        )

        write_status(
            "error",
            (
                "Error inesperado: "
                f"{err}"
            ),
            99,
        )

        sys.exit(
            99
        )

    finally:
        notify_data_refresh()