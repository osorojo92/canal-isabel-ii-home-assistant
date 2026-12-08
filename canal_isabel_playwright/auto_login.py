from __future__ import annotations

import json
import logging
from pathlib import Path
from urllib.parse import urlsplit


# ============================================================
# RUTAS
# ============================================================

OPTIONS_FILE = Path("/data/options.json")
CONFIG_DIR = Path("/config")
AUTO_RELOGIN_ATTEMPT_MARKER = (
    CONFIG_DIR / "canal_auto_relogin_attempted.json"
)


# ============================================================
# LOGGING
# ============================================================

_LOGGER = logging.getLogger("canal-auto-login")


# ============================================================
# CONFIGURACIÓN
# ============================================================

def load_auto_relogin_options() -> dict:
    """
    Lee exclusivamente las opciones necesarias para el relogin.

    La contraseña nunca se escribe en logs ni en ficheros auxiliares.
    """

    defaults = {
        "auto_relogin": False,
        "username": "",
        "password": "",
        "user_type": "particular",
    }

    try:

        data = json.loads(
            OPTIONS_FILE.read_text(
                encoding="utf-8"
            )
        )

    except Exception as err:

        _LOGGER.warning(
            "No se pudieron leer las opciones del add-on: %s",
            err,
        )

        return defaults

    return {
        "auto_relogin": bool(
            data.get(
                "auto_relogin",
                defaults["auto_relogin"],
            )
        ),
        "username": str(
            data.get(
                "username",
                defaults["username"],
            )
            or ""
        ),
        "password": str(
            data.get(
                "password",
                defaults["password"],
            )
            or ""
        ),
        "user_type": str(
            data.get(
                "user_type",
                defaults["user_type"],
            )
            or defaults["user_type"]
        ),
    }


# ============================================================
# MARCA: UN INTENTO POR INCIDENCIA
# ============================================================

def auto_relogin_already_attempted() -> bool:

    return AUTO_RELOGIN_ATTEMPT_MARKER.exists()


def mark_auto_relogin_attempt(
    trigger_reason: str,
) -> None:

    CONFIG_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    data = {
        "trigger_reason": trigger_reason,
        "attempted": True,
    }

    temp_file = AUTO_RELOGIN_ATTEMPT_MARKER.with_suffix(
        ".json.tmp"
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
        AUTO_RELOGIN_ATTEMPT_MARKER
    )


def clear_auto_relogin_attempt_marker() -> None:

    if not AUTO_RELOGIN_ATTEMPT_MARKER.exists():
        return

    try:

        AUTO_RELOGIN_ATTEMPT_MARKER.unlink()

        _LOGGER.info(
            "Reintento automático de autenticación rearmado."
        )

    except Exception as err:

        _LOGGER.warning(
            (
                "No se pudo rearmar el intento automático "
                "de autenticación: %s"
            ),
            err,
        )


# ============================================================
# UTILIDADES DE PÁGINA
# ============================================================

def _first_visible(
    page,
    selectors: list[str],
):

    for selector in selectors:

        try:

            locator = page.locator(
                selector
            )

            for index in range(
                locator.count()
            ):

                candidate = locator.nth(
                    index
                )

                if candidate.is_visible():
                    return candidate

        except Exception:
            continue

    return None


def captcha_is_visible(
    page,
) -> bool:
    """
    Detecta CAPTCHA visible. No intenta resolverlo ni interactuar con él.
    """

    # Solo consideramos CAPTCHA cuando existe un reto reconocible.
    # No usamos selectores genéricos como [id*="captcha"] o
    # [class*="captcha"], porque Canal puede cargar contenedores
    # auxiliares aunque no esté exigiendo resolver ningún reto.
    selectors = [
        'iframe[src*="recaptcha"]',
        'iframe[title*="reCAPTCHA"]',
        'iframe[src*="hcaptcha"]',
        'iframe[src*="turnstile"]',
        '.g-recaptcha',
        '.h-captcha',
        '[data-sitekey]',
    ]

    for selector in selectors:

        try:

            locator = page.locator(
                selector
            )

            for index in range(
                locator.count()
            ):

                if locator.nth(
                    index
                ).is_visible():

                    return True

        except Exception:
            continue

    try:

        body_text = (
            page
            .locator("body")
            .inner_text(
                timeout=3000
            )
            .lower()
        )

        captcha_texts = (
            "no soy un robot",
            "i'm not a robot",
        )

        return any(
            text in body_text
            for text in captcha_texts
        )

    except Exception:

        return False


CANAL_HOST = "oficinavirtual.canaldeisabelsegunda.es"


def is_canal_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and parsed.netloc.lower() == CANAL_HOST
    except (TypeError, ValueError, AttributeError):
        return False


def is_private_url(url: str) -> bool:
    if not is_canal_url(url):
        return False
    path = urlsplit(url).path.lower()
    return path.startswith("/group/ovir/") and "login" not in path.split("/")


def page_requires_login(page) -> bool:
    """No enviar credenciales si se llegó a una página ajena o indeterminada."""
    if not is_canal_url(page.url):
        return False
    if "login" in urlsplit(page.url).path.lower().split("/"):
        return True
    try:
        fields = page.locator('input[type="password"]')
        return any(fields.nth(i).is_visible() for i in range(fields.count()))
    except Exception:
        return False


def _session_is_valid(page) -> bool:
    try:
        return is_private_url(page.url) and not page_requires_login(page)
    except Exception:
        return False


def _dismiss_cookie_banner(
    page,
) -> None:
    """Cierra Cookiebot usando solo las cookies necesarias."""

    try:
        button = page.locator(
            "#CybotCookiebotDialogBodyButtonDecline"
        )

        if (
            button.count() > 0
            and button.first.is_visible()
        ):
            _LOGGER.info(
                "Banner de cookies detectado. Seleccionando solo cookies necesarias."
            )

            button.first.click(
                timeout=5000
            )

            page.wait_for_timeout(
                500
            )

            _LOGGER.info(
                "Banner de cookies cerrado."
            )

    except Exception as err:
        _LOGGER.warning(
            "No se pudo cerrar automáticamente el banner de cookies: %s",
            err,
        )


def _ensure_login_form_visible(
    page,
) -> None:
    """Garantiza que el formulario/modal de acceso esté visible."""

    password = _first_visible(
        page,
        [
            "#passwordFieldHidden",
            'input[name$="_password"]',
            'input[type="password"]',
        ],
    )

    if password is not None:
        return

    try:
        open_button = page.locator(
            "#btnEntrar"
        )

        if (
            open_button.count() > 0
            and open_button.first.is_visible()
        ):
            _LOGGER.info(
                "Abriendo el modal de acceso mediante #btnEntrar."
            )

            open_button.first.click(
                timeout=5000
            )

            page.wait_for_timeout(
                700
            )

    except Exception as err:
        _LOGGER.warning(
            "No se pudo abrir el modal de acceso: %s",
            err,
        )


def _select_user_type(
    page,
    user_type: str,
) -> bool:
    """
    Intenta seleccionar el tipo de usuario por el texto visible.

    Se recorre cualquier <select> visible para evitar depender de IDs
    internos de la web. Si no hay select, se prueba con una etiqueta
    o control que contenga el texto configurado.
    """

    wanted = (
        user_type
        .strip()
        .lower()
    )

    if not wanted:
        return True

    if wanted == "particular":

        exact_selectors = [
            "#radioParticularLoginDesktop",
            'input[name$="_tipoUsuario"][value="PARTICULAR"]',
            'input[type="radio"][value="PARTICULAR"]',
        ]

        for selector in exact_selectors:

            try:
                radio = page.locator(
                    selector
                )

                if radio.count() > 0:
                    target = radio.first

                    if target.is_visible():
                        try:
                            target.check(
                                timeout=5000
                            )
                        except Exception:
                            target.click(
                                timeout=5000
                            )

                        _LOGGER.info(
                            "Tipo de usuario seleccionado mediante radio: PARTICULAR."
                        )

                        return True

            except Exception:
                continue

    try:

        selects = page.locator(
            "select"
        )

        for index in range(
            selects.count()
        ):

            select = selects.nth(
                index
            )

            if not select.is_visible():
                continue

            options = select.locator(
                "option"
            )

            for option_index in range(
                options.count()
            ):

                option = options.nth(
                    option_index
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

                if wanted in text:

                    value = option.get_attribute(
                        "value"
                    )

                    if value is not None:

                        select.select_option(
                            value=value
                        )

                    else:

                        select.select_option(
                            label=option.inner_text()
                        )

                    _LOGGER.info(
                        "Tipo de usuario seleccionado."
                    )

                    return True

    except Exception as err:

        _LOGGER.debug(
            "No se pudo seleccionar tipo mediante <select>: %s",
            err,
        )

    try:

        labels = page.locator(
            "label"
        )

        for index in range(
            labels.count()
        ):

            label = labels.nth(
                index
            )

            if not label.is_visible():
                continue

            text = (
                label
                .inner_text()
                .strip()
                .lower()
            )

            if wanted in text:

                label.click()

                _LOGGER.info(
                    "Tipo de usuario seleccionado."
                )

                return True

    except Exception:
        pass

    return False


def _find_submit(
    page,
    password_field,
):

    # Canal usa type="button" en el botón real del formulario.
    # Priorizamos el botón dentro del mismo <form>.
    try:

        form = password_field.locator(
            "xpath=ancestor::form[1]"
        )

        if form.count() > 0:

            scoped_selectors = [
                "button.btn-login",
                'button[aria-label="Entrar"]',
                'button[title="Entrar"]',
                'button[type="submit"]',
                'input[type="submit"]',
            ]

            for selector in scoped_selectors:

                scoped = form.first.locator(
                    selector
                )

                for index in range(
                    scoped.count()
                ):

                    candidate = scoped.nth(
                        index
                    )

                    if candidate.is_visible():

                        _LOGGER.info(
                            "Botón de login localizado dentro del formulario: %s",
                            selector,
                        )

                        return candidate

    except Exception:
        pass

    exact = _first_visible(
        page,
        [
            (
                'form#_com_vass_cyii_ovir_login_module_loginForm '
                'button.btn-login'
            ),
            'form[id$="_loginForm"] button.btn-login',
            'button.btn-login[aria-label="Entrar"]',
        ],
    )

    if exact is not None:
        return exact

    return _first_visible(
        page,
        [
            'button[type="submit"]',
            'input[type="submit"]',
        ],
    )


# ============================================================
# LOGIN AUTOMÁTICO
# ============================================================

def attempt_auto_relogin(
    page,
    trigger_reason: str,
    ignore_attempt_marker: bool = False,
) -> dict:
    """
    Realiza como máximo un intento automático por incidencia.

    Retorna un diccionario con:
      success: bool
      reason: código estable para eventos
      message: texto apto para diagnóstico, sin credenciales
    """

    options = load_auto_relogin_options()

    if not options["auto_relogin"]:

        return {
            "success": False,
            "reason": trigger_reason,
            "message": (
                "La recuperación automática de sesión "
                "está desactivada."
            ),
        }

    if (
        auto_relogin_already_attempted()
        and not ignore_attempt_marker
    ):

        return {
            "success": False,
            "reason": "auto_relogin_already_attempted",
            "message": (
                "Ya se realizó el intento automático "
                "para esta incidencia."
            ),
        }

    if not is_canal_url(page.url):
        return {
            "success": False, "reason": "unexpected_origin",
            "message": "No se enviarán credenciales fuera de la oficina virtual de Canal.",
        }

    username = options["username"]
    password = options["password"]
    user_type = options["user_type"]

    if (
        not username.strip()
        or not password
    ):

        return {
            "success": False,
            "reason": "credentials_missing",
            "message": (
                "Faltan usuario o contraseña para "
                "la recuperación automática."
            ),
        }

    # La marca se crea ANTES de interactuar con la web para que un
    # error o cierre inesperado tampoco provoque intentos repetidos.
    try:

        mark_auto_relogin_attempt(
            trigger_reason
        )

    except Exception as err:

        _LOGGER.warning(
            "No se pudo guardar la marca de intento: %s",
            err,
        )

        return {
            "success": False,
            "reason": "auto_relogin_marker_error",
            "message": (
                "No se pudo garantizar el límite "
                "de un intento automático por incidencia."
            ),
        }

    _LOGGER.info(
        (
            "Sesión no válida. Se realizará un único "
            "intento de autenticación automática."
        )
    )

    _dismiss_cookie_banner(
        page
    )

    _ensure_login_form_visible(
        page
    )

    password_field = _first_visible(
        page,
        [
            "#passwordFieldHidden",
            'input[name$="_password"]',
            'input[type="password"]',
        ],
    )

    username_field = None

    if password_field is not None:

        try:

            form = password_field.locator(
                "xpath=ancestor::form[1]"
            )

            if form.count() > 0:

                selectors = [
                    "#numeroDocumento",
                    'input[name$="_numeroDocumento"]',
                    'input[autocomplete="username"]',
                    'input[name*="usuario"]',
                    'input[id*="usuario"]',
                    'input[name*="user"]',
                    'input[id*="user"]',
                    'input[name*="nif"]',
                    'input[id*="nif"]',
                    'input[name*="document"]',
                    'input[id*="document"]',
                    'input[type="text"]',
                ]

                for selector in selectors:

                    candidates = form.first.locator(
                        selector
                    )

                    for index in range(
                        candidates.count()
                    ):

                        candidate = candidates.nth(
                            index
                        )

                        if candidate.is_visible():

                            username_field = candidate
                            break

                    if username_field is not None:
                        break

        except Exception:
            pass

    if username_field is None:

        username_field = _first_visible(
            page,
            [
                "#numeroDocumento",
                'input[name$="_numeroDocumento"]',
                'input[autocomplete="username"]',
                'input[name*="usuario"]',
                'input[id*="usuario"]',
                'input[name*="user"]',
                'input[id*="user"]',
                'input[name*="nif"]',
                'input[id*="nif"]',
                'input[name*="document"]',
                'input[id*="document"]',
                'input[type="text"]',
            ],
        )

    if (
        username_field is None
        or password_field is None
    ):

        return {
            "success": False,
            "reason": "login_form_not_found",
            "message": (
                "No se ha podido identificar el formulario "
                "de acceso de Canal."
            ),
        }

    _LOGGER.info(
        "Formulario de login localizado."
    )

    user_type_selected = _select_user_type(
        page,
        user_type,
    )

    if (
        user_type.strip()
        and not user_type_selected
    ):

        _LOGGER.warning(
            (
                "No se encontró un selector visible para "
                "el tipo de usuario configurado. "
                "Se continuará con el valor actual de la web."
            )
        )

    try:

        if not is_canal_url(page.url):
            return {
                "success": False, "reason": "unexpected_origin",
                "message": "Se canceló el rellenado por una navegación fuera de Canal.",
            }

        username_field.fill(
            username
        )

        _LOGGER.info(
            "Campo de usuario rellenado."
        )

        password_field.fill(
            password
        )

        _LOGGER.info(
            "Campo de contraseña rellenado."
        )

    except Exception as err:

        _LOGGER.warning(
            "No se pudieron rellenar los campos de acceso: %s",
            err,
        )

        return {
            "success": False,
            "reason": "login_form_fill_failed",
            "message": (
                "No se pudieron rellenar los campos "
                "del formulario de acceso."
            ),
        }

    if captcha_is_visible(
        page
    ):

        _LOGGER.info(
            "CAPTCHA bloqueante detectado antes de enviar el formulario."
        )

        return {
            "success": False,
            "reason": "captcha_required",
            "message": (
                "Canal solicita CAPTCHA. "
                "Es necesaria autenticación manual."
            ),
        }

    _LOGGER.info(
        "No se detecta CAPTCHA bloqueante. Se enviará el formulario."
    )

    submit = _find_submit(
        page,
        password_field,
    )

    if submit is None:

        return {
            "success": False,
            "reason": "login_submit_not_found",
            "message": (
                "No se ha podido identificar el botón "
                "de acceso de Canal."
            ),
        }

    try:

        _dismiss_cookie_banner(
            page
        )

        if not is_canal_url(page.url):
            return {
                "success": False, "reason": "unexpected_origin",
                "message": "Se canceló el envío por una navegación fuera de Canal.",
            }
        if captcha_is_visible(page):
            return {
                "success": False, "reason": "captcha_required",
                "message": "Canal solicita CAPTCHA. Es necesaria autenticación manual.",
            }

        _LOGGER.info(
            "Enviando formulario de autenticación."
        )

        submit.click(
            timeout=10000
        )

    except Exception as err:

        _LOGGER.warning(
            "No se pudo enviar el formulario de acceso: %s",
            err,
        )

        return {
            "success": False,
            "reason": "login_submit_failed",
            "message": (
                "No se pudo enviar el formulario "
                "de autenticación."
            ),
        }

    # Canal puede tardar varios segundos en completar la navegación.
    for _ in range(
        45
    ):

        page.wait_for_timeout(
            1000
        )

        if _session_is_valid(
            page
        ):

            return {
                "success": True,
                "reason": "automatic_login",
                "message": (
                    "La sesión se ha recuperado "
                    "automáticamente."
                ),
            }

        if captcha_is_visible(
            page
        ):

            return {
                "success": False,
                "reason": "captcha_required",
                "message": (
                    "Canal solicita CAPTCHA. "
                    "Es necesaria autenticación manual."
                ),
            }

    return {
        "success": False,
        "reason": "login_failed",
        "message": (
            "El intento automático de autenticación "
            "no consiguió recuperar la sesión."
        ),
    }
