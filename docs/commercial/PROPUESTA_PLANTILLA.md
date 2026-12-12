# DataHarbor — plantilla de propuesta comercial

> **BORRADOR.** Esta plantilla se adapta por cliente. No es asesoría legal ni
> financiera. Los rangos de precio en USD son **sugerencias del dueño**, no datos
> de mercado, y se ajustan según alcance, calidad de los datos y esfuerzo. Los
> números de ingeniería citados están verificados en `docs/PROJECT_FACTS.md`.

## 1. Datos generales

| Campo | Valor |
|-------|-------|
| Cliente | [Cliente] |
| Contacto | [Nombre y rol] |
| Fecha | [Fecha] |
| Vigencia de la propuesta | [30 días] |
| Responsable comercial | [Nombre] |

## 2. Contexto y objetivo

[Resumen en 3–5 líneas: de dónde salen los datos, qué decisión se quiere mejorar
y qué duele hoy.]

Objetivo propuesto: [por ejemplo, "un tablero único de facturación y margen por
sucursal, actualizado a diario, con reglas explícitas de moneda y fecha"].

## 3. Alcance

### 3.1 Diagnóstico

Relevamiento de fuentes, definiciones de negocio, calidad de datos y alcance del
piloto. Incluye una o dos reuniones de trabajo y una devolución escrita.

### 3.2 Implementación base

Puesta en marcha con una fuente prioritaria: ingesta, capas `raw → staging →
core → marts`, modelo estrella, tableros base y orquestación. El detalle de
marts y tableros se acuerda en el diagnóstico.

### 3.3 Conectores adicionales

Conector adicional para archivos (CSV/XLSX), base del ERP o API REST, con
contrato de datos, perfilado, carga idempotente y pruebas.

### 3.4 Tableros adicionales

Paquete de tableros sobre los marts existentes, con definiciones y filtros
acordados. No incluye nuevos conectores.

### 3.5 Mantenimiento mensual

Monitoreo de la ejecución, ajustes menores de indicadores, actualización de
dependencias y soporte sobre lo implementado.

### 3.6 White-label

Adaptación de marca en tableros y documentación entregada. No incluye una
licencia comercial de Metabase ni desarrollo de producto a medida.

## 4. Entregables

- Repositorio reproducible con la implementación y la documentación de operación.
- Modelo de datos y definiciones de indicadores por escrito.
- Tableros en español y guía de uso.
- Pruebas de calidad de datos y reconciliación de tableros contra los hechos.
- Manual breve para agregar una fuente nueva.

## 5. Evidencia de ingeniería

- Ocho marts de negocio y cinco tableros en español con 17 preguntas guardadas,
  aprovisionados automáticamente.
- `dbt build` con `PASS=168` sobre el dataset determinista de 3.000 líneas de
  pedido.
- Demo con 25.000 líneas de pedido: calidad de datos `13 pass, 1 warn, 0 fail`;
  la única advertencia es el defecto sembrado de clientes faltantes.
- Benchmark de performance sobre un dataset de 1.000.000 de líneas: la consulta
  de un año completo tarda una mediana de 134,340 ms en caliente y 182,512 ms en
  frío; las consultas de tablero Q7–Q9 quedan por debajo de 1 ms y se reportan
  como ruido de medición.
- Reconciliación de moneda: la facturación total en ARS es 175.521.074,93; las
  órdenes en USD representan 9.467.711,06 ARS (5,3941%) y se convierten con los
  tipos de cambio mensuales sembrados de 746,69 a 862,48 ARS/USD para 2026.
- Roles separados de ingesta, transformación y lectura; secretos por variables
  de entorno, nunca en el repositorio.

## 6. Cronograma

Por fases: diagnóstico, piloto, puesta en marcha y acompañamiento. La duración
de cada fase se acuerda por escrito según disponibilidad de datos, accesos y
alcance.

## 7. Inversión (USD)

| Ítem | Rango sugerido | Notas |
|------|---------------:|-------|
| Diagnóstico | 150–350 | Relevamiento, definiciones y devolución escrita |
| Implementación base | 600–1.800 | Una fuente prioritaria, modelo, marts base, tableros y orquestación |
| Conector adicional | 150–400 | Archivo, ERP o API, con contrato y pruebas |
| Mantenimiento mensual | 80–200 | Monitoreo, ajustes menores y soporte |
| Paquete de tableros adicional | 120–300 | Sobre marts existentes, sin nuevos conectores |
| White-label | 800–2.000 | Marca en tableros y documentación; no incluye licencia comercial de Metabase |

> Los rangos son **sugerencias del dueño**, no datos de mercado. No incluyen
> impuestos, licencias de terceros, infraestructura ni horas fuera de alcance.

## 8. Supuestos y exclusiones

- El cliente provee accesos, una muestra de datos y las definiciones de negocio.
- La demo pública usa datos sintéticos y una **API mock local** para el catálogo
  de productos. No se declaran integraciones con terceros reales; los conectores
  reales se implementan y validan contra los sistemas del cliente.
- La calidad de los datos de origen es responsabilidad del cliente; DataHarbor
  detecta y reporta defectos, no los corrige silenciosamente.
- Fuera de alcance: desarrollo de sistemas de origen, migraciones de ERP,
  licencias de terceros y soporte 24/7.

## 9. Licencias y propiedad intelectual

- El código propio de DataHarbor se distribuye bajo licencia MIT.
- Metabase OSS se usa sin modificar y mantiene su licencia AGPLv3. Si un cliente
  modifica Metabase y lo expone por red, las obligaciones de la AGPL pueden
  alcanzar a esas modificaciones. Para white-label o embebido conviene revisar el
  caso con asesoría legal; también existe la opción de una licencia comercial de
  Metabase.
- Este documento no es asesoría legal.

## 10. Aceptación

| Concepto | Detalle |
|----------|---------|
| Aprobado por | [Nombre y rol] |
| Fecha | [Fecha] |
| Alcance aceptado | [Ítems] |
| Forma de pago | [A acordar] |
| Observaciones | [Libre] |
