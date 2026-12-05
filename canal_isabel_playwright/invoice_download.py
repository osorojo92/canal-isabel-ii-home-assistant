"""Descarga de facturas desde los enlaces publicados por Canal."""
from __future__ import annotations

import logging
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import Error as PlaywrightError

INVOICE_PAGE = "https://oficinavirtual.canaldeisabelsegunda.es/group/ovir/facturas-y-consumo"
SELECTORS = (
    'a[href*="listadoFacturasConsumo"][href*="export"], '
    'a[href*="export"][href*="fileFormat=CSV"], '
    'a:has-text("CSV")'
)
_LOGGER = logging.getLogger("canal")


def invoice_export_url(href: str | None, base: str) -> str | None:
    """Aceptar exclusivamente la exportación CSV de facturas de Canal."""
    if not href:
        return None
    try:
        url = urljoin(base, href)
        parsed = urlsplit(url)
        expected = urlsplit(INVOICE_PAGE)
        if (parsed.scheme != "https" or parsed.netloc.lower() != expected.netloc
                or parsed.path != expected.path or parsed.fragment):
            return None
        query = parse_qs(parsed.query, keep_blank_values=True)
        formats = [value for key, values in query.items()
                   if key == "fileFormat" or key.endswith("_fileFormat")
                   for value in values]
        if (query.get("p_p_lifecycle") != ["2"]
                or query.get("p_p_resource_id") != ["/listadoFacturasConsumo/export"]
                or formats != ["CSV"]):
            return None
        return url
    except ValueError:
        return None


def on_invoice_page(page) -> bool:
    try:
        current = urlsplit(page.url)
        expected = urlsplit(INVOICE_PAGE)
        return (current.scheme == "https"
                and current.netloc.lower() == expected.netloc
                and current.path == expected.path)
    except ValueError:
        return False


def download_invoice_csv(page, destination: Path) -> None:
    """Preferir enlaces visibles; respaldo GET autenticado si es inequívoco.

    El llamante comprueba la sesión y valida el CSV antes de publicarlo.
    Nunca crear URLs de exportación ni resolver CAPTCHA.
    """
    if not on_invoice_page(page):
        raise RuntimeError("No estamos en la página de facturas autenticada.")

    links = page.locator(SELECTORS)
    links.first.wait_for(state="attached", timeout=10000)
    visible = []
    urls = set()
    for index in range(links.count()):
        link = links.nth(index)
        try:
            url = invoice_export_url(link.get_attribute("href", timeout=3000), page.url)
            if not url:
                continue
            urls.add(url)
            if link.is_visible():
                visible.append((link, url))
        except PlaywrightError:
            continue

    _LOGGER.info("Exportación CSV de facturas: %d enlaces visibles válidos, %d URLs válidas.",
                 len(visible), len(urls))
    # Si hay distintas exportaciones visibles, no elegir un listado arbitrario.
    visible_urls = {url for _, url in visible}
    if len(visible_urls) > 1:
        raise RuntimeError("Hay varias exportaciones CSV visibles diferentes; selección ambigua.")

    for link, _ in visible[:2]:
        try:
            with page.expect_download(timeout=20000) as info:
                link.click(timeout=5000)
            info.value.save_as(str(destination))
            _LOGGER.info("CSV de facturas descargado mediante enlace visible.")
            return
        except PlaywrightError:
            _LOGGER.warning("No se pudo descargar mediante el enlace visible.")

    # Usar el enlace visible seleccionado, o una única URL válida si todos
    # los enlaces están ocultos. No seguir redirecciones a login u otros sitios.
    fallback_urls = visible_urls or urls
    if len(fallback_urls) != 1 or not on_invoice_page(page):
        raise RuntimeError("No hay una URL de exportación CSV inequívoca en Facturas.")

    _LOGGER.info("Intentando exportación CSV mediante solicitud autenticada de respaldo.")
    response = page.context.request.get(
        next(iter(fallback_urls)),
        headers={"Referer": page.url, "Accept": "text/csv,application/octet-stream,*/*"},
        timeout=30000,
        max_redirects=0,
        fail_on_status_code=False,
    )
    try:
        if response.status != 200:
            raise RuntimeError(f"Exportación de facturas rechazada (HTTP {response.status}).")
        content_type = response.headers.get("content-type", "").lower()
        if any(kind in content_type for kind in ("text/html", "application/xhtml", "application/json", "xml")):
            raise ValueError("La exportación de facturas no devolvió un CSV.")
        raw = response.body()
        if not raw:
            raise ValueError("La exportación de facturas devolvió un archivo vacío.")
        destination.write_bytes(raw)
        _LOGGER.info("CSV de facturas recibido mediante solicitud autenticada de respaldo.")
    finally:
        response.dispose()
