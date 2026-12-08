# Changelog

## [1.4.1] - 2026-12-08

### Changed

- Guardar el estado de sesión y rearmar avisos al confirmar una sesión válida, independientemente de las descargas. El perfil persistente sigue siendo la fuente de verdad; una copia JSON ilegible no impide arrancar.
- Validar el origen antes de rellenar/enviar credenciales, ampliar la espera tras un único envío a 45 segundos y conservar la intervención manual para CAPTCHA.
- Separar fallos de navegación, páginas no reconocidas y restricciones HTTP 403/429 de errores de autenticación. Reducir el registro de URLs y eliminar cuerpos POST de diagnóstico.
- Un reintento automático a los cinco minutos para códigos 20 y 60 por ciclo; no repetir rápidamente errores de autenticación, selectores o validación.
- Solicitud local de actualización bajo demanda: fichero vacío solicitar_actualizacion en /share/canal_isabel_ii/. Se consume una única vez, caduca a los 15 minutos, respeta cinco minutos de enfriamiento y no permite ejecuciones simultáneas. Se descarta durante espera por autenticación o restricción HTTP.
- Estado parcial cuando fallan las telelecturas pero se conserva una facturación válida ya consultada hoy.

### Validation

- Pruebas de planificación, peticiones locales y clasificación de sesión. Sin cambios en formatos CSV, históricos, selectores ni opciones existentes.


## [1.4.0] - 2026-12-05

### Changed

- Todos los datos compartidos se organizan en /share/canal_isabel_ii/ con los mismos nombres.
- Migración de los seis archivos al arrancar: comprobación SHA-256, sin sobrescribir destinos distintos y sin duplicados al terminar. Si existe conflicto, se detiene el arranque conservando los datos.
- Evento genérico canal_isabel_ii_event, type: data_refresh, al arrancar y tras cada ejecución automática, incluidos errores, y cambios de estado en modo login.
- Estado de login escrito atómicamente, con información de validez y antigüedad de los archivos disponibles.
- Se conserva el perfil privado, la autenticación, periodicidad y distribución local. No se modifican selectores de descarga.

### Migration

- Adaptar lectores de /share/canal_*.json a /share/canal_isabel_ii/canal_*.json. Ver DOCS.md.
- Pruebas locales de migración, conflictos y reanudación.


## [1.3.9] - 2026-12-05

### Fixed

- Descarga de facturas: priorizar enlaces CSV visibles en lugar del último enlace del HTML, que puede estar oculto.
- Si no se puede pulsar un enlace visible, usar otro equivalente o una solicitud GET de respaldo con las cookies del contexto autenticado.
- Validar que la URL pertenece a la exportación CSV de facturas de Canal; rechazar URLs ambiguas, redirecciones, respuestas HTML/JSON/XML y archivos vacíos.
- Mantener la validación del contenido y publicación atómica de la 1.3.8, sin cambios en la autenticación ni en telelecturas.

### Validation

- Pruebas de enlaces visibles/ocultos, alternativas y respuestas inválidas.
- Prueba del formato real de 18 columnas con datos sintéticos, importes negativos y campos opcionales vacíos.


## [1.3.8] - 2026-12-05

### Fixed

- Descargas a archivos temporales; publicación atómica por fichero tras validar y procesar. Conservación de los archivos previos si falla descarga o validación.
- Los días incompletos no eliminan valores históricos existentes. No se sustituye un resumen por otro más antiguo ni se reconstruye silenciosamente un histórico ilegible.
- Se rechazan CSV de facturas con columnas requeridas ausentes, filas corruptas o regresiones detectables del listado.
- Las facturas se intentan actualizar aunque fallen las telelecturas, comprobando la sesión en su propia página; no se añade otro intento de autenticación.

### Changed

- canal_estado.json distingue resultado de cada flujo, validez y antigüedad. Estado parcial y código 80 cuando una descarga válida no garantiza datos actuales o falta facturación.
- Menos mensajes informativos de x11vnc con -quiet.
- Sin cambios en credenciales, selectores de login, CAPTCHA, opciones, distribución ni periodicidad.

### Validation

- Nuevas pruebas de datos y flujos independientes, ejecutadas durante la construcción local junto a las pruebas de caché.


## [1.3.7] - 2026-12-05

### Changed

- Chromium visible únicamente: instalación con `--no-shell` y eliminación de Git de la imagen (no se utiliza en ejecución).
- Caché de disco de Chromium configurada a 20 MiB en ambos modos.
- Limpieza selectiva de directorios de caché después de confirmar el cierre del contexto. Se omite si el perfil está bloqueado o no se confirma el cierre; no se siguen enlaces simbólicos de las carpetas seleccionadas.
- Se conservan cookies, almacenamiento web, perfiles, archivos de sesión, históricos y facturas. La limpieza de mantenimiento no altera el comportamiento de la prueba explícita de credenciales en modo login.
- JSON compacto sin cambiar rutas ni estructura de datos.
- Nginx conserva avisos y errores, y registra solo peticiones HTTP fallidas en el access log.
- Documentación corregida: ambos modos usan Chromium visible en Xvfb; no se cambia la distribución ni se requiere un registro externo de imágenes.

### Validation

- Pruebas unitarias de limpieza selectiva, perfil bloqueado, enlaces simbólicos, cierre fallido y límite de caché.
- Compilación sintáctica de los módulos Python, comprobación de ausencia de Headless Shell y prueba gráfica existente en la construcción local de la imagen.


## [1.3.6] - 2026-12-05

### Changed

- Imagen base Ubuntu 24.04 LTS en lugar de la imagen completa de Playwright, manteniendo Playwright 1.61.0.
- Instalación exclusiva de Chromium, su headless shell y las dependencias necesarias; Firefox y WebKit dejan de formar parte de la imagen.
- Entorno virtual Python propio y limpieza de cachés de instalación para reducir el tamaño.
- Se conservan noVNC, nginx, Xvfb, la configuración, el perfil persistente y los flujos de autenticación y descarga.

### Validation

- Prueba durante la construcción de Chromium visible con Xvfb y un perfil temporal, sin acceder a Canal ni a datos de usuario.

## [1.3.5] - 2026-10-04

### Fixed

- Gestión explícita de Cookiebot antes de interactuar con el login; se seleccionan solo las cookies necesarias mediante `#CybotCookiebotDialogBodyButtonDecline`.
- Apertura explícita del modal mediante `#btnEntrar` únicamente cuando el formulario todavía no está visible.
- Detección prioritaria del perfil Particular mediante `#radioParticularLoginDesktop` y `value="PARTICULAR"`.
- Detección prioritaria del usuario mediante `#numeroDocumento` y de la contraseña mediante `#passwordFieldHidden`.
- El botón final se localiza dentro del formulario de login mediante `button.btn-login`, incluyendo botones `type="button"`.
- Se evita utilizar el botón `#btnEntrar` de la cabecera como botón de envío del formulario.

## [1.3.4] - 2026-10-04

### Fixed

- La prueba automática de `mode: login` ya no reutiliza cookies ni almacenamiento de la sesión persistente.
- Antes del intento se limpian cookies, `localStorage`, `sessionStorage`, IndexedDB y cachés web del navegador.
- El intento de `mode: login` utiliza exclusivamente `username`, `password` y `user_type` configurados en el add-on.
- No se restauran `canal_session.json` ni `canal_session_storage.json` durante esta prueba.
- Si el login automático funciona, la nueva sesión se detecta y guarda normalmente; si falla, el navegador permanece abierto para continuar manualmente.

## [1.3.3] - 2026-10-04

### Added

- En `mode: login`, si `auto_relogin` está activado, el add-on realiza un único intento automático de autenticación al abrir el navegador.
- El resultado del intento queda reflejado explícitamente en el registro como `ÉXITO` o `SIN ÉXITO`, sin mostrar credenciales.
- Si el intento automático falla, el navegador permanece abierto para que el usuario continúe con el login manual.

### Changed

- El intento realizado en `mode: login` es independiente de la marca persistente usada para limitar los reintentos del modo automático; cambiar manualmente a `mode: login` permite una única prueba nueva al arrancar ese modo.

## [1.3.2] - 2026-10-04

### Fixed

- Corregida la detección de CAPTCHA en la recuperación automática.
- Se eliminan selectores demasiado genéricos que podían interpretar como CAPTCHA contenedores auxiliares presentes en la página de login.
- El flujo localiza primero el formulario de acceso y rellena usuario/contraseña antes de comprobar si existe un CAPTCHA realmente bloqueante.
- Añadido diagnóstico seguro en el log para saber si se localizaron y rellenaron los campos, si se detectó CAPTCHA y si se envió el formulario, sin mostrar credenciales.

## [1.3.0] - 2026-10-03

### Added

- Opción `auto_relogin` para recuperar automáticamente una sesión caducada.
- Campos `username`, `password` y `user_type` en la configuración del add-on.
- La contraseña utiliza el tipo `password` de Home Assistant y se muestra enmascarada.
- Nuevo evento `canal_isabel_ii_event` con `type: auth_recovered` cuando el login automático recupera la sesión.
- Motivos específicos para `auth_required`, incluidos `captcha_required`, `credentials_missing`, `login_form_not_found` y `login_failed`.

### Changed

- El login automático realiza un único intento por incidencia y guarda una marca persistente para evitar reintentos cada hora.
- Si aparece CAPTCHA, se detiene la recuperación automática y se requiere login manual.
- Un login manual correcto rearma tanto el evento de autenticación como el intento automático.
- Las credenciales nunca se escriben en logs, eventos ni ficheros de `/share`.

## [1.2.0] - 2026-10-03

### Added

- Integración con el bus de eventos de Home Assistant mediante la API interna del Supervisor.
- Nuevo evento genérico `canal_isabel_ii_event`.
- Evento `type: auth_required` cuando falta la sesión o deja de ser válida.
- Datos del evento: `reason`, `code`, `message`, `source` y `occurred_at`.
- Protección antirrepetición persistente para emitir un único aviso por incidencia de autenticación.

### Changed

- El add-on declara `homeassistant_api: true`.
- El aviso de autenticación se rearma al guardar una nueva sesión manual o tras una ejecución automática correcta.
- El add-on permanece desacoplado de Telegram, servicios `notify.*` y scripts particulares de cada instalación.

## [1.1.1] - 2026-10-02

### Fixed

- Se conservan facturas extraordinarias o antiguas que no incluyen periodo de facturación.
- Los campos `periodo_desde` y `periodo_hasta` pueden ser nulos sin descartar la factura.
- Se mantienen facturas con consumo 0 m³; su coste efectivo por m³ queda sin valor para evitar divisiones inválidas.

## [1.1.0] - 2026-10-02

### Added

- Descarga automática del CSV de facturas desde Facturas y consumo.
- Nuevo fichero `/share/canal_facturas.csv` con la exportación original de Canal.
- Nuevo fichero `/share/canal_facturas.json` preparado para Home Assistant.
- Datos de última factura, consumo facturado, coste efectivo por m³, periodo y estado.
- Total neto y media de facturas de los últimos 12 meses.
- Histórico compacto de las 24 facturas más recientes para gráficas Lovelace.
- La descarga de facturas se limita a una vez al día.

### Changed

- Los errores de facturación no bloquean la actualización de Telelecturas.

## [1.0.21] - 2026-10-02

### Fixed

- El modo auto vuelve a utilizar el mismo perfil persistente de Chromium que el modo login.
- Se evita reconstruir la sesión exclusivamente en un contexto nuevo a partir del estado guardado.
- Se mantienen los mecanismos complementarios de persistencia de sesión.
- No se modifica la arquitectura de noVNC, nginx ni el flujo de autenticación manual.

## [1.0.20] - 2026-09-03

### Fixed

- Los días con menos de 23 registros horarios ya no se consideran días completos.
- Los días incompletos no se incorporan a `canal_historico_diario.json`.
- Si una versión anterior almacenó un día incompleto, se elimina automáticamente al volver a recibirlo.
- `canal_resumen.json` utiliza ahora el último día completo disponible.
- La recuperación de huecos consulta como mínimo una ventana de 7 días para disponer siempre de días completos anteriores.
- Evitado que un día parcialmente publicado por Canal altere medias, máximos, mínimos y comparativas.

### Changed

- Reducido el diagnóstico de red a las peticiones reales de `/group/ovir/consumo`.
- Eliminados del log los recursos CSS, JavaScript, imágenes, Google Analytics y otros recursos auxiliares de Liferay.
- Se mantiene el cuerpo de las peticiones POST de Telelecturas para verificar fechas y periodicidad.

## [1.0.19] - 2026-09-03

### Fixed

- Corregido el rango temporal utilizado para recuperar el histórico diario.
- Canal restablecía `fechaDesde` y `fechaHasta` al cambiar la periodicidad a Horaria.
- Las fechas se aplican ahora después de seleccionar la periodicidad y justo antes de enviar el formulario.
- Añadida verificación final de `fechaDesde`, `fechaHasta` y periodicidad antes del submit.
- Añadido segundo intento automático si la web modifica nuevamente las fechas.
- La ejecución falla de forma controlada si no es posible conservar el intervalo solicitado.

### Diagnostics

- Añadido log de los valores reales del formulario inmediatamente antes del submit.

## [1.0.18] - 2026-09-02

### Fixed

- Sustituida la descarga de noVNC mediante `git clone` por descarga directa del archivo oficial de la versión 1.6.0.
- Evitado el fallo de construcción del add-on cuando Git no puede acceder de forma anónima a GitHub durante el Docker build.

## [1.0.17] - 2026-09-02

### Added

- Añadida recuperación automática de huecos del histórico diario.
- El add-on solicita datos de días anteriores mediante los filtros
  `fechaDesde` y `fechaHasta` de Telelecturas.
- Añadida carga inicial de hasta 30 días para completar las métricas
  históricas.
- Cuando el histórico está completo, se refrescan los últimos 7 días
  para recoger posibles correcciones posteriores de Canal.
- El día actual queda excluido del histórico hasta que haya finalizado.

### Changed

- La descarga CSV puede contener ahora varios días de telelecturas horarias.
- `canal_historico_diario.json` se autorrepara cuando detecta días ausentes.

## [1.0.16] - 2026-08-29

### Added

- Añadido procesamiento automático del CSV horario descargado.
- Añadido `/share/canal_resumen.json` con métricas preparadas para Home Assistant.
- Añadido `/share/canal_historico_diario.json` para conservar el histórico diario de consumo.
- Añadido cálculo de consumo total diario.
- Añadido cálculo de consumo medio horario.
- Añadido máximo horario y hora de máximo consumo.
- Añadido número de horas recibidas y horas con consumo.
- Añadido desglose de consumo por hora.
- Añadido desglose por franjas: nocturno, mañana, tarde y noche.
- Añadidas medias móviles de 7 y 30 días.
- Añadidos máximo y mínimo diarios de los últimos 30 días.
- Añadidas variaciones porcentuales respecto a las medias de 7 y 30 días.
- Añadido contador de días disponibles en el histórico.
- Añadida escritura atómica de los ficheros JSON para reducir el riesgo de corrupción.

### Changed

- El proceso automático no finaliza al descargar el CSV: ahora también valida, procesa y publica los datos preparados para Home Assistant.

## [1.0.15] - 2026-08-29

### Fixed

- Corregida la detección de sesión autenticada en modo `login`.
- La autenticación ya no depende únicamente de `page.url`.
- Añadida comprobación de la URL real mediante `window.location.href`.
- Añadida detección alternativa mediante elementos del DOM de la zona privada.
- El add-on revisa ahora todas las páginas abiertas del contexto de Chromium.
- Mejorado el diagnóstico del estado de cada página para detectar discrepancias entre Playwright y la navegación visible en noVNC.
- La sesión solo se guarda cuando se confirma de forma fiable que el usuario está dentro de la zona autenticada.

## [1.0.13] - 2026-08-29

### Fixed
- Corregido el cambio de periodicidad para que no se limite a modificar visualmente el selector de frecuencia.
- El add-on envía ahora realmente el formulario de Telelecturas tras seleccionar `Horaria`.
- Reproducido el flujo observado en la Oficina Virtual mediante la acción `/Telelectura/buscarForm`.
- Se espera a que Canal regenere la consulta antes de localizar el enlace de exportación CSV.
- Mejorada la detección del enlace de descarga `export-csv`.
- Añadida validación obligatoria del CSV descargado para confirmar que contiene datos de frecuencia `HORARIA`.
- Añadida lectura tolerante a distintas codificaciones del CSV.
- Mejorados los mensajes de diagnóstico del flujo de consulta y descarga.

## [1.0.12] - 2026-08-29

### Added
- Añadido registro de peticiones y respuestas de red relacionadas con consumo, periodicidad, telelectura y exportación.
- Añadido registro del cuerpo de peticiones POST para facilitar el diagnóstico del cambio de frecuencia.
- Añadida validación del CSV descargado para comprobar que contiene frecuencia `HORARIA`.

### Changed
- El proceso ya no considera correcta una descarga si el CSV no corresponde realmente a frecuencia horaria.

### Fixed
- Evitado que el add-on marque como correcta una descarga diaria cuando se esperaba consumo horario.

## [1.0.11] - 2026-08-29

### Fixed
- Corregida la detección de autenticación manual cuando el flujo de login utiliza una página o pestaña diferente de Chromium.
- El modo `login` comprueba ahora todas las páginas abiertas del contexto persistente de Playwright.
- La sesión se guarda inmediatamente cuando cualquiera de las páginas alcanza la zona privada de la Oficina Virtual.
- Añadido registro de diagnóstico de las URLs abiertas en Chromium para facilitar la detección de cambios en el flujo de autenticación.

## [1.0.10] - 2026-08-29

### Fixed
- Corregida la persistencia de la sesión autenticada entre los modos `login` y `auto`.
- La sesión de Playwright se guarda explícitamente mediante `storage_state` en `/config/canal_session.json`.
- Las cookies de autenticación se guardan inmediatamente al detectar un inicio de sesión correcto, sin depender del cierre limpio de Chromium.
- El modo `auto` restaura las cookies almacenadas antes de acceder a Telelecturas.
- Se mantiene el perfil persistente de Chromium como mecanismo adicional de persistencia.
- Añadido registro de diagnóstico para indicar el número de cookies guardadas y restauradas.

## [1.0.9] - 2026-08-29

### Corregido
- Configurado `vnc-ha.html` directamente como punto de entrada de Home Assistant Ingress.
- Evitada la carga accidental de la interfaz estándar `vnc.html` de noVNC.
- El cliente VNC personalizado pasa a ser la interfaz utilizada directamente por el add-on.
- Añadido control explícito de caché para evitar reutilizar versiones anteriores de la interfaz.

### Técnico
- `ingress_entry` cambia de `/vnc.html` a `/vnc-ha.html`.
- La URL WebSocket se construye exclusivamente mediante el cliente personalizado basado en `RFB`.

## [1.0.8] - 2026-08-29

### Corregido
- Corregida la sintaxis de `nginx.conf`.
- Sustituidos comentarios no válidos de estilo `/* ... */` por comentarios compatibles con nginx.
- Restaurado el arranque del proxy nginx para Home Assistant Ingress.

## [1.0.7] - 2026-08-29

### Corregido
- Sustituida la interfaz completa de noVNC por un cliente VNC mínimo basado directamente en la API `RFB`.
- Eliminada la dependencia de `defaults.json` y `mandatory.json`.
- La URL WebSocket se construye explícitamente utilizando `X-Ingress-Path` proporcionado por Home Assistant.
- Eliminada la resolución incorrecta de `/websockify` contra la raíz de Home Assistant.
- Añadido diagnóstico de la URL WebSocket utilizada en la consola del navegador.

### Técnico
- nginx inyecta dinámicamente el valor de `X-Ingress-Path` en `vnc-ha.html`.
- Se mantiene noVNC únicamente como librería VNC mediante `core/rfb.js`.
- Nueva ruta: Home Assistant Ingress → nginx → websockify → x11vnc.

## [1.0.6] - 2026-08-29

### Corregido
- Reimplementada la integración de noVNC con Home Assistant Ingress.
- La ruta WebSocket deja de inferirse desde la URL del navegador.
- Uso del encabezado oficial `X-Ingress-Path` de Home Assistant para construir dinámicamente el endpoint WebSocket correcto.
- Añadido nginx como proxy frontal para noVNC.
- Separado el servidor HTTP de noVNC del proxy WebSocket.
- websockify pasa a ejecutarse internamente en el puerto 6080.
- nginx expone el puerto 8099 utilizado por Home Assistant Ingress.
- `mandatory.json` se genera dinámicamente para cada petición utilizando la ruta real de Ingress.

### Técnico
- Nueva arquitectura: Home Assistant Ingress → nginx → websockify → x11vnc.
- Eliminados los parches anteriores basados en rutas relativas de noVNC.

## [1.0.5] - 2026-08-29

### Corregido
- Corregida definitivamente la construcción de la URL WebSocket de noVNC bajo Home Assistant Ingress.
- Forzado `host` vacío en noVNC para que la conexión WebSocket se resuelva respecto a la URL actual de Ingress.
- Eliminada la dependencia de una URL WebSocket basada en el host raíz de Home Assistant.

### Técnico
- Configurados `host`, `port` y `path` mediante `mandatory.json`.
- noVNC utiliza ahora su soporte nativo de URLs WebSocket relativas.

## [1.0.4] - 2026-08-29

### Corregido
- Forzada la ruta WebSocket relativa de noVNC mediante `mandatory.json`.
- Evitado que configuraciones persistidas previamente en el navegador sobrescriban la ruta WebSocket requerida por Home Assistant Ingress.
- Configurado `./websockify` como endpoint obligatorio para la conexión VNC.

### Cambiado
- La configuración de noVNC pasa de `defaults.json` a `mandatory.json` para garantizar compatibilidad con Home Assistant Ingress.

## [1.0.3] - 2026-08-29

### Corregido
- Corregida la configuración del WebSocket de noVNC detrás de Home Assistant Ingress.
- Añadida configuración explícita de la ruta relativa `./websockify` mediante `defaults.json`.
- Eliminado el parche anterior sobre `vnc.html`, que no afectaba al flujo real de noVNC 1.6.0.

### Cambiado
- Se mantiene `vnc.html` como punto de entrada de Ingress.
- Simplificado el arranque de noVNC/websockify para usar la configuración nativa de noVNC.

## [1.0.2] - 2026-08-29

### Corregido
- Actualizado noVNC a la versión 1.6.0.
- Corregida la conexión WebSocket de noVNC detrás de Home Assistant Ingress.
- noVNC utiliza ahora rutas WebSocket relativas compatibles con el prefijo dinámico de Ingress.

### Cambiado
- noVNC deja de utilizar el paquete incluido en Ubuntu y se instala desde la versión oficial v1.6.0.

## [1.0.1] - 2026-08-29

### Corregido
- Mejorado el arranque de la interfaz de autenticación mediante noVNC.
- Añadidas comprobaciones de inicio para Xvfb, x11vnc y websockify.
- Mejorado el diagnóstico de errores de conexión entre noVNC y el servidor VNC.

### Cambiado
- Los procesos gráficos muestran ahora su salida directamente en el registro del add-on para facilitar la detección de errores.
- Versión dinámica en el run.sh


## 1.0.0 - 2026-08-29

- Primera versión estable.
- Autenticación manual integrada mediante Chromium visible, noVNC e Ingress.
- CAPTCHA resuelto manualmente por el usuario.
- Perfil Chromium persistente propio del add-on.
- Modo `login` para crear o renovar la sesión.
- Modo `auto` para descargas headless periódicas.
- Selección automática de frecuencia horaria.
- CSV en `/share/canal_consumo_horario.csv`.
- Estado en `/share/canal_estado.json`.
- Detección de sesión caducada sin reintentos agresivos.
