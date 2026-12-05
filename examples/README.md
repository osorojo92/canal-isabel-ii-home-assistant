# Entidades y dashboards de ejemplo

Configuraciones opcionales e independientes de Canal Isabel II Playwright. No se instalan ni actualizan automáticamente con el add-on y no se modifica la configuración existente de Home Assistant.

## 1. Entidades

Descarga [canal_isabel_ii_entidades.yaml](packages/canal_isabel_ii_entidades.yaml) y cópialo en `/config/packages/`. Si ya tienes un package CI2, no instales ambos: contienen entidades con los mismos identificadores.

Si no tienes configurados los packages, añade al bloque existente `homeassistant:` de `configuration.yaml`:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

Comprueba la configuración y reinicia Home Assistant. El ejemplo lee los JSON de `/share/canal_isabel_ii/` (con respaldo de las rutas anteriores) y crea sensores de consumo, histórico, facturación, vigencia y estado, así como un sensor acumulativo para el panel de Energía. Ejecuta el add-on previamente para disponer de datos.

Las entidades usan el prefijo `ci2_`. Si Home Assistant asigna identificadores distintos por colisiones o renombrados, adapta las tarjetas.

## 2. Dashboard

Instala mediante HACS las siguientes dependencias para reproducir el panel original:

- [Mushroom](https://github.com/piitaya/lovelace-mushroom)
- [ApexCharts Card](https://github.com/RomRider/apexcharts-card)
- [Browser Mod](https://github.com/thomasloven/hass-browser_mod) (ventanas emergentes; completa también su configuración como integración).

Crea un dashboard vacío, entra en edición y abre el editor de configuración en bruto. Pega el contenido de [dashboard_completo.yaml](dashboards/dashboard_completo.yaml). No reemplaces la configuración de un dashboard existente que quieras conservar.

También puedes añadir tarjetas individuales mediante la tarjeta manual y pegar el YAML correspondiente:

- [consumo](dashboards/consumo.yaml)
- [distribucion consumo](dashboards/distribucion_consumo.yaml)
- [perfil horario](dashboards/perfil_horario.yaml)
- [analisis](dashboards/analisis.yaml)
- [historico](dashboards/historico.yaml)
- [comparativas](dashboards/comparativas.yaml)
- [estado](dashboards/estado.yaml)
- [facturas](dashboards/facturas.yaml)
- [ultima factura](dashboards/ultima_factura.yaml)

El dashboard reproduce el panel de referencia, incluidas las dos variantes de distribución y comparativas; puedes quitar las que no necesites.

## 3. Actualización de datos

El package conserva la lectura periódica de respaldo (86400 segundos). El dashboard permite releer los archivos manualmente. Para actualizar tras cada ejecución del add-on, se puede crear **opcionalmente** una automatización basada en el evento `canal_isabel_ii_event` con `type: data_refresh`; consulta [DOCS.md](../canal_isabel_playwright/DOCS.md) y añade también `sensor.ci2_estado_ejecucion` a los sensores del ejemplo. No es una actualización del package.

## 4. Capturas

Las imágenes se incorporarán en [screenshots/](screenshots/).

Estos ejemplos son copias estáticas y personalizables. Las actualizaciones del add-on no sobrescriben los YAML instalados por el usuario.
