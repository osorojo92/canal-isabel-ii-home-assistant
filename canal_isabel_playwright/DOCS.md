# Canal Isabel II Playwright

## Primera autenticación

1. Configura `mode: login`.
2. Reinicia el add-on.
3. Pulsa **Abrir interfaz web**.
4. En noVNC, pulsa **Connect** si fuese necesario.
5. Inicia sesión normalmente.
6. Si aparece CAPTCHA, resuélvelo manualmente.
7. Cuando estés dentro de la zona privada, cambia `mode` a `auto`.
8. Reinicia el add-on.

## Modo automático

El add-on reutiliza el mismo perfil persistente y descarga las telelecturas con Chromium visible dentro de Xvfb, sin requerir intervención del usuario.

Archivos de salida:

- `/share/canal_isabel_ii/canal_consumo_horario.csv`
- `/share/canal_isabel_ii/canal_estado.json`

## Renovar sesión

El add-on puede intentar recuperar automáticamente una sesión caducada.

Opciones disponibles:

- `auto_relogin`: activa o desactiva la recuperación automática.
- `username`: usuario de acceso.
- `password`: contraseña de acceso; Home Assistant la muestra enmascarada.
- `user_type`: texto del tipo de usuario que debe seleccionar el formulario; por defecto `particular`.

Cuando `auto_relogin: true` y la sesión no es válida:

1. El add-on realiza **un único intento automático por incidencia**.
2. Si el login funciona, guarda la nueva sesión, continúa la ejecución y publica `type: auth_recovered`.
3. Si aparece CAPTCHA, no intenta resolverlo. Publica `type: auth_required` y exige autenticación manual.
4. Si el login falla por cualquier otro motivo, tampoco vuelve a intentarlo en las siguientes ejecuciones de esa misma incidencia.
5. Al completar un login manual correcto en `mode: login`, se rearma el mecanismo para futuras incidencias.

Si `auto_relogin: false`, se mantiene el comportamiento manual: cuando la sesión caduque, cambia temporalmente a `mode: login`, vuelve a autenticarte y regresa después a `mode: auto`.

No es necesario copiar cookies, `JSESSIONID` ni `canal_state.json`.


## Eventos de Home Assistant

El add-on publica eventos genéricos en el bus de Home Assistant para que cada instalación decida cómo reaccionar.

Cuando la sesión requiere intervención manual se publica:

- Evento: `canal_isabel_ii_event`
- `type: auth_required`
- `reason`: causa concreta, por ejemplo `session_expired`, `captcha_required`, `credentials_missing` o `login_failed`
- `code`: código interno del error
- `message`: descripción
- `source: canal_isabel_ii_playwright`

Cuando el add-on recupera por sí mismo una sesión caducada se publica:

- Evento: `canal_isabel_ii_event`
- `type: auth_recovered`
- `reason: automatic_login`
- `trigger_reason`: `session_expired` o `session_missing`
- `message`: descripción
- `source: canal_isabel_ii_playwright`

El evento de autenticación se emite **una sola vez por incidencia**. La marca persiste entre reinicios y ejecuciones periódicas. Se rearma al completar correctamente una ejecución automática o al guardar una nueva sesión en `mode: login`.

Ejemplo de automatización:

```yaml
alias: Canal Isabel II - Requiere autenticación
triggers:
  - trigger: event
    event_type: canal_isabel_ii_event
    event_data:
      type: auth_required

actions:
  - action: notify.notify
    data:
      title: "Canal Isabel II"
      message: "{{ trigger.event.data.message }}"
```

El add-on no llama a ningún servicio de notificación concreto ni depende de scripts personalizados del usuario.


## Prueba automática en modo login

Si `auto_relogin: true` y el add-on se inicia con `mode: login`, se realiza un único intento automático de autenticación al abrir la página de Canal.

El registro indica expresamente si el intento termina con `ÉXITO` o `SIN ÉXITO`. Si falla, no se repite en bucle: Chromium permanece visible para continuar manualmente desde noVNC. Este intento de `mode: login` es independiente del límite de un intento por incidencia utilizado por el modo automático.


## Prueba limpia de credenciales en modo login

Desde la versión 1.3.4, cuando `mode: login` y `auto_relogin: true`, el intento automático se realiza **sin reutilizar la sesión guardada**.

Antes de probar las credenciales, el add-on elimina las cookies y el almacenamiento web del perfil de Chromium para esa prueba. No restaura `canal_session.json` ni `canal_session_storage.json`. El acceso se intenta exclusivamente con `username`, `password` y `user_type` de la configuración.

Si el intento tiene éxito, la nueva sesión se guarda mediante el flujo normal. Si falla, el navegador permanece abierto para completar el login manualmente.


## Selectores específicos del login

Desde la versión 1.3.5 el login automático prioriza selectores confirmados de la Oficina Virtual: `#btnEntrar` para abrir el modal, `#radioParticularLoginDesktop` para el perfil Particular, `#numeroDocumento` para el usuario, `#passwordFieldHidden` para la contraseña y `button.btn-login` dentro del formulario para enviar el acceso.

Si aparece Cookiebot, el add-on selecciona `Solo usar cookies necesarias` antes de interactuar con el formulario para evitar que el banner intercepte los clics.


## Almacenamiento del navegador

Desde la versión 1.3.7 se instala únicamente Chromium completo (sin Headless Shell). Ambos modos solicitan un límite de caché de disco de 20 MiB; no es una cuota de todo el perfil. Tras cerrar correctamente el contexto se eliminan únicamente carpetas de caché regenerables conocidas. No se eliminan cookies, Local Storage, Session Storage, IndexedDB, Service Worker, preferencias ni archivos de sesión por esta limpieza. Si el perfil está bloqueado o el cierre falla, se omite. La prueba limpia de credenciales en modo login conserva su comportamiento anterior.

La imagen se sigue construyendo e instalando localmente mediante Home Assistant, sin registro adicional de imágenes.


## Integridad y frescura de datos (1.3.8)

Los CSV se descargan a temporales en /share y solo se publican tras superar la validación y preparar los JSON. Cada fichero se sustituye de forma atómica; no existe una transacción conjunta. Los días incompletos conservan su valor histórico previo y los resúmenes no retroceden de fecha. Si el histórico existente no se puede leer, se conserva para revisión. El listado de facturas se valida y se comprueba que no desaparezcan facturas conocidas dentro del rango de las 24 más recientes. No se cambia la ventana histórica anterior ni el formato de los sensores.

La facturación se intenta aunque falle la descarga horaria, salvo que se haya detectado una autenticación requerida; sigue limitada a una actualización válida al día; si falta el CSV o el JSON no es válido, se reintenta. No realiza un segundo login. En `/share/canal_isabel_ii/canal_estado.json` se añaden los objetos `telelecturas` y `facturas`, con `resultado` (actualizado, omitido, error, no_ejecutado), `datos_validos`, `desactualizados`, `fecha_datos`, `ultima_actualizacion` y `antiguedad_dias`. La frescura de consumo se compara con ayer y la de facturas con la fecha de consulta, no con la fecha de emisión. La antigüedad de la factura describe la fecha de emisión. Los indicadores describen el momento de la última ejecución; no se recalculan mientras el add-on duerme. Un dato válido puede estar desactualizado. Los archivos de datos anteriores conservan sus estados y marcas de actualización para compatibilidad. Estado parcial y código 80 si la telelectura se procesa pero queda antigua o la facturación no está disponible/actualizada; los códigos de error de consumo y autenticación se mantienen. El complemento no modifica sensores de Home Assistant.


## Descarga de facturas (1.3.9)

Se priorizan los enlaces CSV de exportación de facturas visibles. Si no puede pulsarse ninguno, se admite una solicitud GET de respaldo mediante el contexto autenticado, exclusivamente a una URL de exportación CSV válida e inequívoca obtenida de la propia página. No se siguen redirecciones ni se intenta resolver CAPTCHA. Cualquier respuesta inválida se rechaza; el CSV sigue pasando por la validación de datos y la publicación atómica de la versión 1.3.8. No se cambia la frecuencia de descarga ni se requieren opciones adicionales.


## Migración y eventos de datos (1.4.0)

Los seis ficheros compartidos se trasladan automáticamente a `/share/canal_isabel_ii/`. No se deben mover mientras se ejecuta la aplicación. Antes de arrancar Chromium se comprueban los conflictos; los archivos se enlazan en el mismo sistema de ficheros, se verifica SHA-256 y se retira la ruta original. Si no se puede migrar o hay dos archivos distintos con el mismo nombre, se detiene el arranque (código 25) conservando ambos. Se puede reanudar una migración interrumpida. El perfil y la sesión permanecen en /config. Adaptar los consumidores antes de actualizar; durante la transición pueden leer primero la nueva ruta y usar la antigua si no existe.

Evento `canal_isabel_ii_event` con `type: data_refresh`, `source: canal_isabel_ii_playwright` y `reason` (startup, auto_finished o login_status). Se emite al iniciar, tras finalizar un intento automático incluso si falla y cuando cambia el estado de login. No contiene facturas, credenciales ni datos de consumo. Es una señal para releer los archivos, no garantiza que haya datos nuevos. Se mantienen los eventos auth_required y auth_recovered.

Ejemplo de actualización de sensores (adaptar los entity_id a cada instalación):

```yaml
alias: Canal Isabel II - Actualizar sensores
triggers:
  - trigger: event
    event_type: canal_isabel_ii_event
    event_data:
      type: data_refresh
      source: canal_isabel_ii_playwright
  - trigger: homeassistant
    event: start
actions:
  - action: homeassistant.update_entity
    target:
      entity_id:
        - sensor.ci2_datos
        - sensor.ci2_historico_diario
        - sensor.ci2_facturas
mode: queued
```

Conservar una lectura periódica de respaldo (scan_interval: 86400) para eventos perdidos. Los indicadores de frescura del JSON describen la última ejecución; calcular la fecha actual en HA para detectar datos que envejecen entre ejecuciones.


## Estabilidad y descarga bajo demanda (1.4.1)

Se guarda la sesión al confirmar acceso privado, incluso si las descargas fallan. No se reinyectan cookies antiguas desde el JSON ni se intenta resolver CAPTCHA. El único envío automático de credenciales espera hasta 45 segundos y se limita a la oficina virtual de Canal. La respuesta 403/429 en navegación se trata como restricción de acceso (83); una página indeterminada no implica por sí sola que la sesión haya caducado (82).

El bucle realiza un único reintento automático a los cinco minutos tras códigos 20 o 60; el resto conserva el intervalo configurado. No se reintentan rápidamente errores de autenticación, estructura o validación. Los eventos data_refresh se mantienen.

Para pedir una descarga real, en modo auto, crear un fichero vacío en /share/canal_isabel_ii/solicitar_actualizacion (por ejemplo, con touch). No contiene datos ni comandos. El bucle lo consume si es reciente (15 minutos), después de cinco minutos desde el fin de la ejecución anterior. Se agrupan peticiones, no se abre otro Chromium, no se fuerza otra autenticación y se conserva la frecuencia máxima diaria de facturas. Durante una espera por autenticación o HTTP 403/429 se descarta la solicitud. El ciclo programado permanece activo. No es un endpoint HTTP ni exige GitHub Actions. En modo login no se ejecutan descargas bajo demanda.
