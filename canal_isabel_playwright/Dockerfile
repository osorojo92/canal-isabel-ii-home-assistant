ARG BUILD_VERSION
ARG BUILD_ARCH

FROM ubuntu:24.04

ARG BUILD_VERSION
ARG BUILD_ARCH

ENV ADDON_VERSION="${BUILD_VERSION}"
ENV PYTHONUNBUFFERED=1
ENV TZ=Europe/Madrid
ENV DISPLAY=:99
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        ca-certificates \
        tzdata \
        python3 \
        python3-venv \
        xauth \
        dbus-x11 \
        fonts-liberation \
        nginx \
        openbox \
        websockify \
        x11vnc \
        xvfb \
    && rm -rf /var/lib/apt/lists/*

# Ambos modos usan Chromium visible dentro de Xvfb.
# No instalar Headless Shell, Firefox ni WebKit.
RUN /usr/bin/python3 -m venv "$VIRTUAL_ENV" \
    && python3 -m pip install --no-cache-dir playwright==1.61.0 \
    && DEBIAN_FRONTEND=noninteractive python3 -m playwright install --with-deps --no-shell chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache/pip \
    && apt-get clean

# Prueba de construccion sin acceder a Canal ni al perfil real:
# verifica que Chromium visible funciona en Xvfb con el contexto persistente.
RUN xvfb-run -a python3 -c 'import tempfile; from playwright.sync_api import sync_playwright; t = tempfile.TemporaryDirectory(); p = sync_playwright().start(); c = p.chromium.launch_persistent_context(t.name, headless=False); page = c.pages[0] if c.pages else c.new_page(); page.goto("data:text/html,<title>Canal smoke test</title>"); assert page.title() == "Canal smoke test"; c.close(); p.stop(); t.cleanup()' \
    && rm -rf /root/.cache/fontconfig

# noVNC oficial 1.6.0
RUN python3 - <<'PY'
import tarfile
import urllib.request
from pathlib import Path

url = "https://github.com/novnc/noVNC/archive/refs/tags/v1.6.0.tar.gz"
archive = Path("/tmp/novnc.tar.gz")

urllib.request.urlretrieve(url, archive)

with tarfile.open(archive, "r:gz") as tar:
    tar.extractall("/tmp")

Path("/opt/novnc").mkdir(parents=True, exist_ok=True)

source = Path("/tmp/noVNC-1.6.0")

for item in source.iterdir():
    item.rename(Path("/opt/novnc") / item.name)

archive.unlink()
PY

COPY canal_playwright.py /app/canal_playwright.py
COPY auth_browser.py /app/auth_browser.py
COPY auto_login.py /app/auto_login.py
COPY browser_cache.py /app/browser_cache.py
COPY data_integrity.py /app/data_integrity.py
COPY canal_paths.py /app/canal_paths.py
COPY refresh_scheduler.py /app/refresh_scheduler.py
COPY invoice_download.py /app/invoice_download.py
COPY tests/ /app/tests/

# Pruebas locales, sin credenciales ni acceso a Canal.
RUN python3 -m py_compile /app/canal_playwright.py /app/auth_browser.py /app/auto_login.py /app/browser_cache.py /app/data_integrity.py /app/invoice_download.py /app/canal_paths.py /app/refresh_scheduler.py \
    && python3 -m unittest discover -s /app/tests \
    && test -z "$(find /ms-playwright -maxdepth 1 -name 'chromium_headless_shell-*' -print -quit)"

COPY nginx.conf /etc/nginx/nginx.conf
COPY vnc-ha.html /opt/novnc/vnc-ha.html

COPY run.sh /run.sh

RUN chmod a+x /run.sh

LABEL \
    io.hass.version="${BUILD_VERSION}" \
    io.hass.type="app" \
    io.hass.arch="${BUILD_ARCH}"

CMD ["/run.sh"]