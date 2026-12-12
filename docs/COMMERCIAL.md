# DataHarbor — propuesta comercial (Español)

> Documento para conversar con dueños y dueñas de PyMEs y con colegas que
> revenden implementaciones. Los números de ingeniería citados están verificados
> en `docs/PROJECT_FACTS.md`; no son resultados de un cliente en particular.

## 1. Para quién es

PyMEs que ya generan datos pero no pueden usarlos para decidir:

- venden por mostrador, web o ambos, y la información vive en planillas;
- usan un sistema de gestión (ERP) que guarda ventas, stock y clientes, pero no
  permite cruzar todo con comodidad;
- cobran en pesos y en dólares y necesitan ver la facturación de forma
  consistente;
- no tienen equipo de datos ni quieren contratar una herramienta pesada.

## 2. El problema

Armar un tablero confiable no es "conectar Excel a un gráfico". Hay que resolver
tres problemas que suelen quedar afuera:

1. **Cargar datos sucios sin duplicar.** Planillas con formatos distintos,
   reenvíos y errores de tipeo. Si se recarga el mismo archivo, los totales no
   pueden inflarse.
2. **Modelar con reglas claras.** Un mismo número ("facturación") tiene que
   significar lo mismo en todos los tableros, con moneda, fecha y sucursal bien
   definidas.
3. **Detectar errores en vez de esconderlos.** Si faltan clientes o cambia el
   formato de una columna, hay que enterarse y poder explicarlo.

## 3. Qué entrega DataHarbor

DataHarbor es un mini data warehouse llave en mano: un repositorio reproducible
que se levanta con un comando y deja los tableros funcionando.

- **Ingesta idempotente** de carpetas de archivos (CSV/XLSX), base del ERP y API
  REST, con contratos de datos y filas rechazadas con motivo.
- **Modelo estrella** (capas `raw → staging → core → marts`) con dimensiones
  históricas (SCD2), miembros inferidos y hechos particionados por mes.
- **Conversión ARS/USD** con tipo de cambio diario y semántica explícita.
- **Ocho marts de negocio:** ventas diarias y mensuales, exposición por moneda,
  margen por producto, clasificación ABC, segmentación RFM de clientes,
  retención por cohorte e inventario.
- **Calidad de datos** con reconciliación de tableros contra los hechos,
  frescura, anomalías de volumen y tablero de estado.
- **Cinco tableros en español** en Metabase, aprovisionados automáticamente.
- **Orquestación** con Dagster: ejecución diaria, sensor de archivos entrantes,
  alertas y backfill mensual.
- **Multi-tenant:** bootstrap de esquemas aislados por cliente con roles de
  mínimo privilegio.

## 4. Cómo se implementa

1. **Diagnóstico (1–2 reuniones).** Revisamos de dónde salen los datos, qué
   decisiones se quieren tomar y qué significa cada número para el negocio.
2. **Piloto.** Se conecta una fuente prioritaria, se definen los marts y se
   arma un primer tablero con datos reales. El objetivo es validar definiciones,
   no llenar pantallas.
3. **Puesta en marcha.** Se configuran credenciales, roles, backups y la
   ejecución programada. Se documenta cómo agregar una fuente nueva.
4. **Acompañamiento.** Ajustes de indicadores, nuevas fuentes y capacitación de
   uso. El alcance y el presupuesto se acuerdan por escrito según el caso.

La demo pública usa datos sintéticos (25.000 líneas de pedido) para mostrar el
flujo completo sin exponer información de nadie. La ingeniería se validó además
con un dataset de 1.000.000 de líneas para medir performance.

## 5. Por qué es confiable

- **Reproducible:** un comando levanta todo el stack; la demo y las pruebas usan
  datasets deterministas.
- **Probado:** pruebas unitarias y de integración, pruebas de dbt y reconciliación
  de cada mart contra los hechos.
- **Verificable:** `docs/PROJECT_FACTS.md` guarda cada número con el comando que
  lo produjo; no hay métricas inventadas.
- **Seguro por defecto:** roles separados de ingesta, transformación y lectura;
  secretos por variables de entorno, nunca en el repositorio.

## 6. Licencias y responsabilidades

El código propio de DataHarbor se distribuye bajo licencia MIT. Metabase OSS se
usa sin modificar y mantiene su licencia AGPLv3; si un cliente modifica Metabase
y lo expone por red, debe revisar esas obligaciones con asesoría legal. Este
documento no es asesoría legal.

## 7. Próximo paso

Coordinar una reunión de diagnóstico con una muestra de los datos (sin
información sensible) y definir el primer tablero que cambiaría una decisión del
negocio. A partir de ahí se propone alcance, tiempos y presupuesto.
