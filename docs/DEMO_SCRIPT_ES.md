# DataHarbor — guion de demo (Español)

Guion para mostrar DataHarbor a una PyME o a un colega. Duración estimada:
15–20 minutos, más el tiempo de arranque del stack.

## Antes de empezar

- Docker con Compose funcionando.
- Repositorio clonado y `.env` creado:

```bash
cp .env.example .env
```

- Arrancar el stack (la primera vez compila imágenes y puede tardar varios
  minutos):

```bash
docker compose up --build
```

Esperar a que el servicio `pipeline` termine y a que Metabase esté sano. Los
tableros se aprovisionan solos al final del pipeline.

URLs y credenciales de demo:

- Dagster: <http://localhost:3001>
- Metabase: <http://localhost:3000>
- API mock: <http://localhost:8099/health>
- Usuario Metabase: `admin@dataharbor.local` / `DataHarbor123!` (sólo demo)

## Guion

### 1. Presentar el problema (2 min)

Mostrar los datos de entrada: planillas de pedidos, clientes y productos, una
base ERP (sucursales e inventario) y una API de catálogo. Señalar que están
sucios a propósito: hay reenvíos, clientes que llegan tarde y precios atípicos.

### 2. Mostrar la orquestación (2 min)

Abrir Dagster en <http://localhost:3001>. Mostrar:

- los assets de ingestión, dbt y calidad;
- el schedule diario y el sensor de archivos entrantes;
- el run de la demo que acaba de terminar.

Mensaje: el pipeline no es un script suelto; tiene dependencias, horarios y
alertas.

### 3. Recorrer los tableros (6 min)

Abrir Metabase con el usuario de demo y mostrar los cinco tableros:

1. **Resumen de ventas:** evolución mensual, ticket promedio, ingresos por
   sucursal y participación de monedas (ARS/USD).
2. **Rentabilidad de productos:** clasificación ABC, top de margen y margen por
   categoría.
3. **Segmentación de clientes:** segmentos RFM, valor por segmento y retención
   por cohorte.
4. **Inventario:** valor por categoría, productos sin stock e inventario por
   sucursal.
5. **Calidad de datos:** estado de controles, alertas recientes, últimas
   ejecuciones y rechazos por motivo.

Aclarar que los tableros están en español y que Metabase usa el locale soportado
`es` (no se declara `es-AR`).

### 4. Explicar la calidad (3 min)

En el tablero de calidad, abrir el control `fact_sales_missing_dimensions`.
Explicar que el dataset sembró clientes que llegan tarde; el control reporta una
advertencia en lugar de romper el pipeline, y la fila queda registrada con su
motivo.

Mostrar el resumen de punta a punta desde la terminal:

```bash
make smoke
```

Salida esperada (demo de 25.000 líneas): conteos por capa, `13 pass, 1 warn,
0 fail` y `SMOKE OK`.

### 5. Demostrar idempotencia (2 min)

Volver a correr la ingestión sobre los mismos archivos y mostrar que no se
duplican filas (el `_row_hash` y la restricción única hacen que recargar sea un
no-op). Las tablas `raw` son append-only y auditables.

### 6. Mostrar cómo se agrega una fuente (2 min)

Abrir un contrato en `contracts/` y explicar que alcanza con un YAML para que la
tabla `raw` se cree y se cargue. Mostrar el ejemplo del README ("Agregar una
fuente en menos de 30 líneas"). Aclarar que para verlo en un tablero se agrega el
modelo de dbt.

### 7. Cierre (2 min)

Resumir: ingesta confiable, modelo claro, calidad visible y tableros listos. La
evidencia de ingeniería (pruebas, CI y benchmark de 1.000.000 de líneas) está en
`docs/PROJECT_FACTS.md`.

## Verificación técnica (opcional)

```bash
make test      # tests unitarios
make lint      # ruff + mypy + sqlfluff
make smoke     # resumen de punta a punta
```

En CI corren además los tests de integración contra PostgreSQL y Metabase, el
build de Docker y el escaneo de secretos.

## Limpieza

```bash
make down
```

Esto baja el stack y borra los volúmenes locales.
