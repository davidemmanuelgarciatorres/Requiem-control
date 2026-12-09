# Metodología

## 1. Evaluación territorial de riesgo estadístico

**Entrada:** conteos mensuales oficiales por estado e indicador; población por estado.

1. Ventana: los `m` meses que terminan en el periodo elegido (por omisión, los 12 más recientes).
2. Tasa estatal = registros en la ventana ÷ población × 100 000.
3. Tasa nacional de referencia = mismos registros y población, sumando solo estados con población disponible.
4. Razón = tasa estatal ÷ tasa nacional. Con varios indicadores: media geométrica de las razones.
5. Clasificación:

| Razón | Clasificación |
|---|---|
| < 0.75 | Riesgo estadístico bajo |
| 0.75 – 1.5 | Riesgo estadístico moderado |
| > 1.5 | Riesgo estadístico elevado |
| Sin población, < 75 % de meses con datos o < 5 registros | Información insuficiente |

6. Incertidumbre: intervalo de confianza al 95 % por aproximación de Poisson (± 1.96·√registros). Si los extremos del
   intervalo caen en clases distintas, la clasificación se marca como «poco estable».
7. Tendencia: regresión lineal de los conteos mensuales; «sin tendencia clara» si la pendiente no supera dos errores
   estándar.

**Interpretación obligatoria** (se muestra en la interfaz y en la API): ningún territorio se presenta como seguro;
«bajo» significa por debajo de la tasa nacional; los registros oficiales no incluyen la cifra negra; la evaluación no
predice hechos, no ofrece rutas y no califica a las personas que viven en un lugar. La paleta del mapa evita el verde
para no sugerir seguridad.

## 2. Reportes ciudadanos

- Se aceptan **señales iniciales** sin pruebas. El estado del registro distingue: información inicial → pendiente de
  verificación → información corroborada → canalizado a una autoridad → cerrado.
- «Corroborada» significa que el equipo encontró elementos que la sustentan, no que alguien sea culpable.
- «Canalizada» exige registrar a qué autoridad y por qué medio (nota interna).
- El clasificador sugiere una categoría por palabras clave; la decisión es humana.
- Publicación: solo conteos agregados con k-anonimato (k = 5).

## 3. Análisis documental

| Función | Método |
|---|---|
| Extracción | pypdf (PDF con texto), TXT/MD; texto por página. |
| Fechas | Expresiones regulares en español: fechas completas, ISO, dd/mm/aaaa, meses, trimestres, semestres y años. |
| Cifras | Números con separadores, porcentajes, pesos, «mil / millones»; se excluyen años y numeración de listas; se asocian al indicador más cercano (delito específico sobre sustantivos genéricos) y al periodo de la oración. |
| Resumen | Extractivo: oraciones textuales con mayor peso de términos, con su página. No reescribe ni inventa. |
| Clasificación | Palabras clave por tipo de documento, con confianza y términos encontrados. |
| Comparación | Empareja cifras por indicador, unidad y periodo; reporta coincidencias y **posibles** inconsistencias con su confianza. |
| Faltantes | Lista de verificación: fecha, periodo, institución, fuente/metodología, unidad; más campos según el tipo. |

Toda salida lleva la advertencia: *posible inconsistencia ≠ falsedad*.

## 4. Verificación de declaraciones

Pasos obligatorios (la API impide publicar si falta alguno):

1. Afirmación identificada y factual (opiniones y promesas no se califican).
2. Fuente original.
3. Documentos oficiales (al menos una fuente oficial, salvo «Evidencia insuficiente»).
4. Estadísticas comparadas.
5. Periodo revisado.
6. Contradicciones revisadas.
7. Fuentes presentadas con página o apartado.
8. Conclusión explicada (resumen y análisis).

Calificaciones: Verificado · Mayormente verificado · Engañoso · Falso · Fuera de contexto · Evidencia insuficiente
(definiciones en `backend/app/core/catalogs.py`). Las correcciones a verificaciones publicadas requieren nota pública
y quedan en el historial. No existe campo de partido político.

## 5. Transparencia

Comparación nominal entre periodos (sin ajuste por inflación salvo que la fuente lo indique); no se comparan
unidades distintas; varias fuentes para un mismo periodo no se suman. Una variación **no** se interpreta como
irregularidad.

## 6. Límites éticos del análisis automatizado

Prohibidos en código (`analysis/guardrails.py`) y verificados en pruebas: declarar culpables, perfiles individuales,
reconocimiento facial, inferencia por atributos personales, acusaciones automáticas y ayuda para seguir personas.
Cualquier tarea de análisis no incluida en la lista de permitidas es rechazada.
