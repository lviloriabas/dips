# Panel de auditoría

## Operación local

Con el entorno de `setup.bat` actualizado, ejecute `panel.bat` o
`.venv\Scripts\python -m dips_audit.panel`. Waitress abre un puerto disponible
en 127.0.0.1. La consola indica la dirección. Ctrl+C detiene el servicio.

1. Cargue un .xlsx de confianza. Se admiten envíos de hasta 32 MiB y libros de
   hasta 150 MiB descomprimidos. Se busca el encabezado en las primeras veinte
   filas de cada hoja o en la hoja indicada. Se conserva la primera aparición de cada barcode.
2. Compruebe la muestra, las columnas ausentes y los duplicados. Una nueva carga
   válida reemplaza la única vista previa en memoria. Cada vista se procesa una vez.
3. Deje la fecha vacía para usar la hora del equipo. El panel usa la misma
   preparación de referencias que la consola, con la opción de usar la copia
   local. Para completar desde ICAM, marque la casilla e inicie sesión en Edge
   si se solicita. Espere en la página hasta que termine la auditoría.
4. Seleccione un estado para filtrar. El detalle de cada barcode separa los
   hallazgos según su etapa. El reporte descargable usa el exportador habitual.
   Las opciones avanzadas de filtrado y comparación manual siguen en la consola.

El panel está pensado para un operador. Evite correr la consola y el panel
simultáneamente contra el mismo perfil de Edge. La base `salida/panel/historial.sqlite3`
y los reportes `salida/panel/Auditoria_<id>.xlsx` contienen datos operativos.
Conserve ambos juntos, con acceso restringido. Se mantienen hasta que el operador
los retire. El historial incluye solo las corridas realizadas desde este panel.
La vista de reglas y la de referencias reflejan la configuración actual.
Consultar una corrida guardada no vuelve a evaluarla.

## Qué cambia al actualizar una referencia

El auditor construye sus catálogos e índices por tipo en cada corrida. El buscador
los construye en cada consulta desde la copia local configurada. Una sincronización
que solo consiga escribir en `data/` puede dejar esa copia desactualizada. Revise los
avisos de la corrida. La consulta de referencias por sí sola no abre SharePoint.

- Para una fila nueva con el esquema habitual, el motor obtiene las palabras de
  DESCRIPTION y la referencia técnica. Para sinónimos propios de una fila, añada
  una entrada con `referencias`, `requiere` y, si corresponde, `excluir` en
  `config/catalogo_others.yaml`. El buscador incluye las frases de `requiere`.
- Si cambia el T/A, se vuelve a interpretar con las reglas del motor. Cuando se
  retire una fila, sus alias locales dejan de asociarla. Si una condición nueva
  requiere lógica adicional, revise sus casos y pruebe el cambio antes de aplicarla.
- Las altas o cambios de referencias y la configuración YAML se vuelven a leer
  sin reiniciar. Los cambios de código Python requieren reiniciar el panel.

## Cómo añadir una verificación

Para ajustar severidad o activación, siga [la guía de reglas](configurar_reglas.md).
Para una condición nueva por DIP en alcance, añada la comprobación dentro de
`revisar` en `dips_audit/reglas_adicionales.py`. Recibe el DIP normalizado, la
entrada asociada si existe, el contexto y el resultado. El motor aplica después el
tratamiento especial de los DIPs declarados por error o duplicados.

Ejemplo ilustrativo, desactivado hasta que se valide el criterio de negocio

```python
if not dip.get("ata"):
    resultado.agregar(ctx, "ejemplo_ata", "Missing Data", "Falta el ATA.")
```

Dentro de `tipos → Missing Data → reglas` en `config/discrepancias.yaml`, agregue

```yaml
ejemplo_ata: {activa: false, severidad: REVISAR}
```

Use un código literal único para que la validación detecte omisiones. Por defecto
la etapa es apertura. Para cierre, registre el código en `CODIGOS_CIERRE` en
`reglas.py`. Pruebe casos aplicables, excluidos y con datos ausentes. Las reglas
entre varios DIPs siguen en la fase de lote del auditor.

```bat
.venv\Scripts\python -m dips_audit validar-reglas
.venv\Scripts\python -m pytest
.venv\Scripts\python -m dips_audit benchmark
.venv\Scripts\python -m tools.evaluar_similitud
```

## Comparación de texto

Para variantes de palabras y frases de dos palabras, `texto.py` consulta un
diccionario después de quitar puntuación y acentos. Las regex siguen siendo útiles
para formatos identificables como fechas, números de serie y códigos. Si crece la
sintaxis de condiciones de T/A, conviene evaluar una [gramática explícita con
Lark](https://lark-parser.readthedocs.io/en/stable/) con casos etiquetados antes
de sustituir el análisis actual.

El buscador usa [fragmentos de caracteres dentro de palabras](https://scikit-learn.org/stable/modules/feature_extraction.html#limitations-of-the-bag-of-words-representation)
de longitud 3 a 5. Pondera por TF-IDF binario y compara por coseno. Cada documento
combina nombre, descripciones y frases del catálogo. El peso depende del catálogo
vigente y puede variar al añadir referencias. Una puntuación alta no verifica
identificadores, exclusiones ni límites. [RapidFuzz token_set_ratio](https://rapidfuzz.github.io/RapidFuzz/reference/fuzz.html#rapidfuzz.fuzz.token_set_ratio)
puede incluso dar 100 cuando un texto contiene todas las palabras del otro.

La prueba reproducible con `tools.evaluar_similitud` toma los casos que
`asociar` deja sin asignar por nombre. En el conjunto inicial de 46 casos, las
reglas acertaron 7 positivos y rechazaron los 18 negativos sin asignar referencias
equivocadas. Quedaron 21 positivos y 18 negativos para probar la búsqueda.
Se cuentan como válidas las equivalencias del benchmark. No se usa el intervalo
declarado para escoger una referencia porque ese intervalo puede estar equivocado.

| Método y umbral exploratorio | Aciertos en primer lugar | Aciertos entre tres | Primeras opciones erróneas |
| --- | ---: | ---: | ---: |
| RapidFuzz sin umbral | 15 | 17 | 24 |
| TF-IDF sin umbral | 16 | 18 | 23 |
| TF-IDF ≥ 0,50 | 10 | 11 | 4 |

Los umbrales son ilustrativos. Esta muestra pequeña no valida la automatización.
La búsqueda se limita a la pantalla Referencias. El auditor conserva sus reglas,
códigos técnicos y criterios de ambigüedad. Al ampliar la tabla, incorpore ejemplos
positivos, negativos y ambiguos en `benchmark/casos_asociacion.yaml` y vuelva a medir.
Para comparar versiones, use el mismo conjunto de etiquetas y referencias.

## Portabilidad a Databricks

La aplicación local usa Flask y plantillas HTML. Para migrar a
[Databricks AppKit](https://docs.databricks.com/aws/en/dev-tools/databricks-apps/app-development),
la propuesta es implementar las pantallas en React y Node.js y conservar en Python
el procesamiento por lote.

- Ingesta. Recibir el archivo en un volumen gobernado. En un trabajo Python,
  cargarlo con `cargar_export` y usar referencias sincronizadas y datos ICAM
  autorizados. La sesión interactiva de Edge depende del escritorio local.
- Cálculo. Usar `Auditor.auditar_lote` sobre el lote completo para conservar los
  controles entre filas. Asociar cada ejecución a versiones de entrada, referencias,
  reglas y código. Mantener el exportador Excel para comparar resultados.
- Persistencia. Reemplazar `Historial` por tablas de auditorías, DIPs y hallazgos
  con claves de ejecución y fila. Usar columnas tipadas para filtros, permisos por
  usuario y un volumen para los reportes. Publicar la ejecución cuando todas sus
  filas estén disponibles. Sustituir la vista previa en memoria por una carga
  identificada por usuario y ejecución.

La rama implementa la versión local. La integración con el espacio de trabajo,
identidad y recursos de Databricks queda pendiente de despliegue.
