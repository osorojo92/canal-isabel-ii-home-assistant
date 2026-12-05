# Canal Isabel II Home Assistant

Add-on para Home Assistant que descarga automáticamente las telelecturas del Canal de Isabel II usando Chromium y Playwright.

## Características

- Chromium real mediante Playwright.
- Autenticación manual integrada mediante noVNC + Home Assistant Ingress.
- El CAPTCHA, cuando aparece, se resuelve manualmente por el usuario.
- Perfil de navegador persistente dentro del `addon_config`.
- Ejecución automática con Chromium visible dentro de Xvfb, sin intervención habitual.
- Selección automática de consumo horario.
- CSV en `/share/canal_isabel_ii/canal_consumo_horario.csv`.
- Estado en `/share/canal_isabel_ii/canal_estado.json`.
- Evento genérico de Home Assistant cuando es necesario volver a autenticarse.
- El aviso de autenticación se emite una sola vez por incidencia, aunque el proceso se ejecute periódicamente.
- Recuperación automática opcional de sesiones caducadas con un único intento por incidencia.
- Evento `auth_recovered` cuando la sesión se recupera automáticamente.

## Instalación

Añade este repositorio a la tienda de aplicaciones de Home Assistant:

`https://github.com/osorojo92/canal-isabel-ii-home-assistant`

Instala **Canal Isabel II Playwright**.

## Primera autenticación

1. Configura `mode: login`.
2. Inicia o reinicia el add-on.
3. Pulsa **Abrir interfaz web**.
4. En noVNC, pulsa **Connect** si fuese necesario.
5. Inicia sesión normalmente en la Oficina Virtual.
6. Si aparece CAPTCHA, resuélvelo manualmente.
7. Cuando estés dentro de la zona privada, cambia `mode` a `auto`.
8. Reinicia el add-on.

No es necesario copiar `JSESSIONID` ni `canal_state.json`.

## Funcionamiento automático

En modo `auto` el add-on abre Telelecturas con Chromium visible dentro de Xvfb, selecciona frecuencia horaria, descarga el CSV y espera el intervalo configurado.

Si la sesión caduca y `auto_relogin` está activado, el add-on realiza un único intento automático de login usando las credenciales configuradas. Si funciona, renueva la sesión, continúa la descarga y publica `canal_isabel_ii_event` con `type: auth_recovered`.

Si aparece CAPTCHA o el intento automático falla, no vuelve a insistir en las siguientes ejecuciones de esa misma incidencia. Publica `type: auth_required` una sola vez para que el usuario pueda reaccionar mediante una automatización propia. El CAPTCHA nunca se intenta resolver ni eludir automáticamente.

Las credenciales se configuran en las opciones del add-on mediante `username`, `password` y `user_type`. La contraseña se muestra enmascarada en la interfaz.

## Organización de datos

Desde 1.4.0 los seis archivos compartidos se migran automáticamente a `/share/canal_isabel_ii/`. Actualizar las rutas de lectura en Home Assistant; consultar DOCS.md para migración y el evento genérico `data_refresh`. No hay cambios en el perfil privado ni nuevas dependencias externas.

## Descarga de facturas

El complemento prioriza los enlaces CSV visibles y, si no puede pulsarlos, utiliza como respaldo una URL de exportación CSV válida obtenida de la página de facturas, con la misma sesión autenticada. Se conservan las comprobaciones de integridad y los datos anteriores ante errores.

## Protección de datos

Las descargas se validan antes de sustituir los ficheros previos. Los días incompletos no eliminan valores históricos válidos. La facturación se intenta independientemente de las telelecturas si la sesión lo permite. El estado de ejecución indica validez y antigüedad por separado; consultar DOCS.md.

## Almacenamiento

Solo se instala Chromium completo. La caché de disco se configura a 20 MiB y las carpetas regenerables conocidas se limpian tras el cierre correcto del navegador, preservando la sesión y el almacenamiento web. No se requiere ningún registro externo de imágenes.

## Seguridad

El perfil del navegador contiene una sesión autenticada. Se guarda en el directorio privado `addon_config` del add-on y no debe publicarse ni subirse a GitHub.

Si se activa `auto_relogin`, las credenciales se almacenan en la configuración privada del add-on. El código no las escribe en logs, eventos ni ficheros de `/share`.

## Entidades y dashboards de ejemplo

En [examples/](examples/) se incluye un package YAML de entidades y un dashboard de agua completo, además de tarjetas individuales. Son recursos opcionales de instalación manual; el add-on no instala, actualiza ni sobrescribe estos archivos.

Consulta las [instrucciones de instalación y dependencias](examples/README.md).

## Aviso

Proyecto no oficial y no afiliado al Canal de Isabel II.
