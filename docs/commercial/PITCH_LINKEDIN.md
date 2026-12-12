# DataHarbor — borradores para LinkedIn

> **BORRADORES.** Tres publicaciones para revisar y adaptar antes de publicar.
> No son asesoría legal ni financiera. Los números citados están verificados en
> `docs/PROJECT_FACTS.md` e incluyen el tamaño del dataset cuando corresponde.
> Los precios en USD son **sugerencias del dueño**, no datos de mercado.

## Borrador 1 — El problema no es el tablero

> **Estado: borrador.**

Muchas PyMEs no tienen un problema de visualización: tienen un problema de datos.
La planilla que llega por mail, el ERP que guarda ventas y stock, la API que
nadie documentó. El tablero es la punta del iceberg.

DataHarbor es un mini data warehouse llave en mano. Ingesta archivos, ERP y APIs,
modela capas `raw → staging → core → marts` y deja tableros en español
funcionando. Lo importante no es el gráfico: es que “facturación” signifique lo
mismo en todos lados, que recargar un archivo no duplique totales y que un dato
faltante se vea, no se esconda.

Evidencia verificada: ocho marts y cinco tableros con 17 preguntas guardadas;
`dbt build` con `PASS=168` sobre un dataset determinista de 3.000 líneas de
pedido; y un benchmark sobre 1.000.000 de líneas, donde la consulta anual tarda
una mediana de 134,340 ms en caliente y 182,512 ms en frío.

Si te interesa el enfoque, escribime y te muestro la demo con datos sintéticos.
La demo usa una API mock local para el catálogo de productos: no declara
integraciones con terceros reales.

## Borrador 2 — Lo que suele romperse en un pipeline de datos

> **Estado: borrador.**

Tres cosas rompen un pipeline de datos en una PyME:

1. Recargar el mismo archivo y duplicar totales.
2. Cambiar el significado de un indicador sin avisar.
3. Enterarse de un error cuando el dueño ya tomó una decisión.

DataHarbor resuelve eso con ingesta idempotente (hash de fila y restricciones
únicas), dimensiones históricas SCD2, hechos particionados por mes y conversión
ARS/USD con tipos de cambio mensuales explícitos. La calidad de datos reconcilia
cada mart contra los hechos y detecta frescura y anomalías de volumen.

En la demo de 25.000 líneas, la calidad da `13 pass, 1 warn, 0 fail`; la única
advertencia es un defecto sembrado de clientes faltantes. En el dataset de
1.000.000 de líneas, la consulta anual tiene mediana de 134,340 ms en caliente y
182,512 ms en frío; las consultas de tablero Q7–Q9 quedan por debajo de 1 ms y se
reportan como ruido.

No es magia: es ingeniería reproducible y verificable.

## Borrador 3 — Cómo se implementa y cuánto puede costar

> **Estado: borrador.**

DataHarbor se implementa en fases: diagnóstico, piloto con una fuente
prioritaria, puesta en marcha y acompañamiento. La demo pública usa datos
sintéticos y una API mock local; los conectores reales se implementan contra los
sistemas del cliente.

Rangos de inversión en USD, **sugerencias del dueño y no datos de mercado**:
diagnóstico 150–350; implementación base 600–1.800; conector adicional 150–400;
mantenimiento mensual 80–200; paquete de tableros adicional 120–300; white-label
800–2.000. No incluyen impuestos, licencias de terceros ni infraestructura.

Sobre licencias: el código propio es MIT. Metabase OSS mantiene su licencia
AGPLv3; si se modifica y se expone por red, conviene revisar las obligaciones con
asesoría legal. Para white-label o embebido puede requerirse una licencia
comercial de Metabase.

Si querés una primera reunión de diagnóstico, escribime.
