# DataHarbor — one pager

> **BORRADOR.** Resumen para decisores. No es asesoría legal ni financiera. Los
> rangos de precio en USD son **sugerencias del dueño**, no datos de mercado. Los
> números de ingeniería están verificados en `docs/PROJECT_FACTS.md`.

## El problema

Muchas PyMEs ya generan datos —planillas, ERP, sistemas de venta— pero no pueden
usarlos para decidir. Armar un tablero confiable exige cargar datos sucios sin
duplicar, definir una única semántica para cada número y detectar errores en vez
de esconderlos.

## La propuesta

DataHarbor es un mini data warehouse llave en mano: un repositorio reproducible
que ingesta archivos, ERP y APIs, modela capas `raw → staging → core → marts` y
deja tableros en español funcionando. Se levanta con un comando y se opera con
roles de mínimo privilegio.

## Qué incluye

- Ingesta idempotente de CSV/XLSX, ERP y API REST, con contratos y filas
  rechazadas con motivo.
- Modelo estrella con dimensiones históricas (SCD2), miembros inferidos y hechos
  particionados por mes.
- Conversión ARS/USD con tipos de cambio mensuales y semántica explícita.
- Ocho marts de negocio: ventas diarias y mensuales, exposición por moneda,
  margen por producto, ABC, RFM, cohortes e inventario.
- Cinco tableros en español con 17 preguntas guardadas, aprovisionados
  automáticamente.
- Calidad de datos con reconciliación de tableros, frescura y anomalías de
  volumen.
- Orquestación con Dagster: ejecución diaria, sensor de archivos, alertas y
  backfill mensual.
- Multi-tenant: esquemas aislados por cliente.

## Evidencia (números verificados)

- `dbt build`: `PASS=168` sobre el dataset determinista de 3.000 líneas de pedido.
- Demo de 25.000 líneas: calidad de datos `13 pass, 1 warn, 0 fail`; la única
  advertencia es el defecto sembrado de clientes faltantes.
- Benchmark sobre 1.000.000 de líneas: consulta anual con mediana de 134,340 ms
  en caliente y 182,512 ms en frío; Q7–Q9 por debajo de 1 ms, reportadas como
  ruido.
- Facturación de la muestra estándar: 175.521.074,93 ARS totales; las órdenes en
  USD aportan 9.467.711,06 ARS (5,3941%), convertidas a 746,69–862,48 ARS/USD.
- Roles de ingesta, transformación y lectura; secretos por variables de entorno.

## Inversión (USD, sugerencias del dueño)

| Ítem | Rango |
|------|------:|
| Diagnóstico | 150–350 |
| Implementación base | 600–1.800 |
| Conector adicional | 150–400 |
| Mantenimiento mensual | 80–200 |
| Paquete de tableros adicional | 120–300 |
| White-label | 800–2.000 |

No incluye impuestos, licencias de terceros ni infraestructura. Los rangos se
ajustan según alcance y calidad de los datos.

## Licencias

DataHarbor usa licencia MIT. Metabase OSS mantiene su licencia AGPLv3; si se
modifica y se expone por red, revisar las obligaciones con asesoría legal. Para
white-label o embebido puede requerirse una licencia comercial de Metabase.

## Demo y límites

La demo pública usa datos sintéticos y una **API mock local** para el catálogo de
productos. No se declaran integraciones con terceros reales: los conectores se
implementan contra los sistemas del cliente.

## Próximo paso

Una reunión de diagnóstico con una muestra de datos sin información sensible y
la definición del primer tablero que cambiaría una decisión del negocio.
