"""Ayuda de cada función para «Insertar función» y el autocompletado: descripción y argumentos en español e
inglés. Una prueba exige que toda función registrada tenga su ayuda."""

from typing import Any

from app.sheets.calc.functions.base import REGISTRY

# NOMBRE | descripción | description | argumentos (es) | arguments (en)
_TABLE = """
SUM|Suma números.|Adds numbers.|número1; [número2]; …|number1, [number2], …
PRODUCT|Multiplica números.|Multiplies numbers.|número1; [número2]; …|number1, [number2], …
SUBTOTAL|Subtotal de una lista (1 promedio, 2 contar, 3 contara, 4 máx, 5 mín, 6 producto, 7 desvest, 8 desvestp, 9 suma, 10 var, 11 varp) sin las filas que oculta un filtro ni otros subtotales; de 101 a 111 tampoco cuenta las filas ocultas a mano.|Subtotal of a list (1 average, 2 count, 3 counta, 4 max, 5 min, 6 product, 7 stdev, 8 stdevp, 9 sum, 10 var, 11 varp) leaving out rows hidden by a filter and other subtotals; 101 to 111 also leave out rows hidden by hand.|núm_función; ref1; [ref2]; …|function_num, ref1, [ref2], …
SUMSQ|Suma los cuadrados.|Adds the squares.|número1; [número2]; …|number1, [number2], …
ABS|Valor absoluto.|Absolute value.|número|number
SIGN|Signo: 1, 0 o -1.|Sign: 1, 0 or -1.|número|number
INT|Redondea hacia abajo al entero.|Rounds down to an integer.|número|number
TRUNC|Quita los decimales.|Truncates decimals.|número; [decimales]|number, [num_digits]
ROUND|Redondea a los decimales indicados.|Rounds to the given digits.|número; decimales|number, num_digits
ROUNDUP|Redondea alejándose de cero.|Rounds away from zero.|número; decimales|number, num_digits
ROUNDDOWN|Redondea hacia cero.|Rounds toward zero.|número; decimales|number, num_digits
MROUND|Redondea al múltiplo más cercano.|Rounds to the nearest multiple.|número; múltiplo|number, multiple
CEILING|Redondea hacia arriba a un múltiplo.|Rounds up to a multiple.|número; cifra_significativa|number, significance
FLOOR|Redondea hacia abajo a un múltiplo.|Rounds down to a multiple.|número; cifra_significativa|number, significance
CEILING.MATH|Redondea hacia arriba a un múltiplo.|Rounds up to a multiple.|número; [cifra_significativa]; [modo]|number, [significance], [mode]
FLOOR.MATH|Redondea hacia abajo a un múltiplo.|Rounds down to a multiple.|número; [cifra_significativa]; [modo]|number, [significance], [mode]
EVEN|Redondea al par siguiente.|Rounds up to an even integer.|número|number
ODD|Redondea al impar siguiente.|Rounds up to an odd integer.|número|number
MOD|Residuo de una división.|Remainder of a division.|número; divisor|number, divisor
QUOTIENT|Parte entera de una división.|Integer part of a division.|numerador; denominador|numerator, denominator
POWER|Potencia.|Power.|número; potencia|number, power
SQRT|Raíz cuadrada.|Square root.|número|number
EXP|e elevado a un número.|e raised to a power.|número|number
LN|Logaritmo natural.|Natural logarithm.|número|number
LOG|Logaritmo en una base.|Logarithm in a base.|número; [base]|number, [base]
LOG10|Logaritmo base 10.|Base-10 logarithm.|número|number
PI|El número π.|The number π.||
FACT|Factorial.|Factorial.|número|number
COMBIN|Combinaciones sin repetición.|Number of combinations.|número; tamaño|number, number_chosen
GCD|Máximo común divisor.|Greatest common divisor.|número1; [número2]; …|number1, [number2], …
LCM|Mínimo común múltiplo.|Least common multiple.|número1; [número2]; …|number1, [number2], …
RAND|Número aleatorio entre 0 y 1 (cambia con cada cálculo).|Random number between 0 and 1 (changes on every recalculation).||
RANDBETWEEN|Entero aleatorio entre dos números.|Random integer between two numbers.|inferior; superior|bottom, top
SUMPRODUCT|Suma de los productos de rangos.|Sum of the products of ranges.|matriz1; [matriz2]; …|array1, [array2], …
SUMIF|Suma lo que cumple un criterio.|Adds cells that meet a criterion.|rango; criterio; [rango_suma]|range, criteria, [sum_range]
SUMIFS|Suma lo que cumple varios criterios.|Adds cells that meet several criteria.|rango_suma; rango1; criterio1; …|sum_range, criteria_range1, criteria1, …
SIN|Seno (radianes).|Sine (radians).|número|number
COS|Coseno (radianes).|Cosine (radians).|número|number
TAN|Tangente (radianes).|Tangent (radians).|número|number
ASIN|Arco seno.|Arcsine.|número|number
ACOS|Arco coseno.|Arccosine.|número|number
ATAN|Arco tangente.|Arctangent.|número|number
ATAN2|Arco tangente de unas coordenadas.|Arctangent of coordinates.|x; y|x_num, y_num
DEGREES|Radianes a grados.|Radians to degrees.|ángulo|angle
RADIANS|Grados a radianes.|Degrees to radians.|ángulo|angle
AVERAGE|Promedio de números.|Average of numbers.|número1; [número2]; …|number1, [number2], …
AVERAGEA|Promedio contando texto como 0 y lógicos.|Average counting text as 0 and logicals.|valor1; [valor2]; …|value1, [value2], …
COUNT|Cuenta celdas con números.|Counts cells with numbers.|valor1; [valor2]; …|value1, [value2], …
COUNTA|Cuenta celdas no vacías.|Counts non-empty cells.|valor1; [valor2]; …|value1, [value2], …
COUNTBLANK|Cuenta celdas vacías.|Counts empty cells.|rango|range
COUNTIF|Cuenta lo que cumple un criterio.|Counts cells that meet a criterion.|rango; criterio|range, criteria
COUNTIFS|Cuenta lo que cumple varios criterios.|Counts cells that meet several criteria.|rango1; criterio1; …|criteria_range1, criteria1, …
AVERAGEIF|Promedio de lo que cumple un criterio.|Average of cells that meet a criterion.|rango; criterio; [rango_promedio]|range, criteria, [average_range]
AVERAGEIFS|Promedio de lo que cumple varios criterios.|Average of cells that meet several criteria.|rango_promedio; rango1; criterio1; …|average_range, criteria_range1, criteria1, …
MAXIFS|Máximo de lo que cumple varios criterios.|Maximum of cells that meet several criteria.|rango_max; rango1; criterio1; …|max_range, criteria_range1, criteria1, …
MINIFS|Mínimo de lo que cumple varios criterios.|Minimum of cells that meet several criteria.|rango_min; rango1; criterio1; …|min_range, criteria_range1, criteria1, …
MAX|El número mayor.|The largest number.|número1; [número2]; …|number1, [number2], …
MIN|El número menor.|The smallest number.|número1; [número2]; …|number1, [number2], …
MEDIAN|Mediana.|Median.|número1; [número2]; …|number1, [number2], …
MODE|El valor que más se repite.|Most frequent value.|número1; [número2]; …|number1, [number2], …
MODE.SNGL|El valor que más se repite.|Most frequent value.|número1; [número2]; …|number1, [number2], …
LARGE|El k-ésimo mayor.|The k-th largest value.|matriz; k|array, k
SMALL|El k-ésimo menor.|The k-th smallest value.|matriz; k|array, k
RANK|Posición de un número en una lista.|Rank of a number in a list.|número; referencia; [orden]|number, ref, [order]
RANK.EQ|Posición de un número en una lista.|Rank of a number in a list.|número; referencia; [orden]|number, ref, [order]
STDEV|Desviación estándar de una muestra.|Sample standard deviation.|número1; [número2]; …|number1, [number2], …
STDEV.S|Desviación estándar de una muestra.|Sample standard deviation.|número1; [número2]; …|number1, [number2], …
STDEV.P|Desviación estándar de la población.|Population standard deviation.|número1; [número2]; …|number1, [number2], …
STDEVP|Desviación estándar de la población.|Population standard deviation.|número1; [número2]; …|number1, [number2], …
VAR|Varianza de una muestra.|Sample variance.|número1; [número2]; …|number1, [number2], …
VAR.S|Varianza de una muestra.|Sample variance.|número1; [número2]; …|number1, [number2], …
VAR.P|Varianza de la población.|Population variance.|número1; [número2]; …|number1, [number2], …
VARP|Varianza de la población.|Population variance.|número1; [número2]; …|number1, [number2], …
PERCENTILE|Percentil (k entre 0 y 1).|Percentile (k between 0 and 1).|matriz; k|array, k
PERCENTILE.INC|Percentil (k entre 0 y 1).|Percentile (k between 0 and 1).|matriz; k|array, k
QUARTILE|Cuartil (0 a 4).|Quartile (0 to 4).|matriz; cuartil|array, quart
QUARTILE.INC|Cuartil (0 a 4).|Quartile (0 to 4).|matriz; cuartil|array, quart
CORREL|Coeficiente de correlación.|Correlation coefficient.|matriz1; matriz2|array1, array2
IF|Un valor si se cumple la condición y otro si no.|One value if the condition is true, another if false.|prueba_lógica; [valor_si_verdadero]; [valor_si_falso]|logical_test, [value_if_true], [value_if_false]
AND|VERDADERO si todo se cumple.|TRUE if all are true.|lógico1; [lógico2]; …|logical1, [logical2], …
OR|VERDADERO si algo se cumple.|TRUE if any is true.|lógico1; [lógico2]; …|logical1, [logical2], …
XOR|VERDADERO si se cumple un número impar.|TRUE if an odd number are true.|lógico1; [lógico2]; …|logical1, [logical2], …
NOT|Invierte un valor lógico.|Reverses a logical value.|lógico|logical
TRUE|El valor VERDADERO.|The value TRUE.||
FALSE|El valor FALSO.|The value FALSE.||
IFERROR|Otro valor si hay un error.|Another value if there is an error.|valor; valor_si_error|value, value_if_error
IFNA|Otro valor si da #N/A.|Another value if the result is #N/A.|valor; valor_si_nd|value, value_if_na
IFS|El valor de la primera condición que se cumple.|Value of the first true condition.|prueba1; valor1; …|logical_test1, value1, …
SWITCH|Compara con una lista de valores.|Compares against a list of values.|expresión; valor1; resultado1; …; [predeterminado]|expression, value1, result1, …, [default]
CONCATENATE|Une textos.|Joins texts.|texto1; [texto2]; …|text1, [text2], …
CONCAT|Une textos y rangos.|Joins texts and ranges.|texto1; [texto2]; …|text1, [text2], …
TEXTJOIN|Une textos con un separador.|Joins texts with a delimiter.|delimitador; ignorar_vacías; texto1; …|delimiter, ignore_empty, text1, …
LEFT|Caracteres del principio.|Characters from the start.|texto; [núm_caracteres]|text, [num_chars]
RIGHT|Caracteres del final.|Characters from the end.|texto; [núm_caracteres]|text, [num_chars]
MID|Caracteres desde una posición.|Characters from a position.|texto; posición_inicial; núm_caracteres|text, start_num, num_chars
LEN|Número de caracteres.|Number of characters.|texto|text
UPPER|A mayúsculas.|To uppercase.|texto|text
LOWER|A minúsculas.|To lowercase.|texto|text
PROPER|Mayúscula inicial en cada palabra.|Capitalizes each word.|texto|text
TRIM|Quita espacios de más.|Removes extra spaces.|texto|text
CLEAN|Quita caracteres no imprimibles.|Removes non-printable characters.|texto|text
SUBSTITUTE|Reemplaza un texto por otro.|Replaces text with other text.|texto; texto_original; texto_nuevo; [núm_de_instancia]|text, old_text, new_text, [instance_num]
REPLACE|Reemplaza caracteres por posición.|Replaces characters by position.|texto_original; núm_inicial; núm_caracteres; texto_nuevo|old_text, start_num, num_chars, new_text
FIND|Posición de un texto (distingue mayúsculas).|Position of a text (case-sensitive).|texto_buscado; dentro_del_texto; [núm_inicial]|find_text, within_text, [start_num]
SEARCH|Posición de un texto (acepta comodines).|Position of a text (wildcards allowed).|texto_buscado; dentro_del_texto; [núm_inicial]|find_text, within_text, [start_num]
REPT|Repite un texto.|Repeats a text.|texto; núm_de_veces|text, number_times
EXACT|¿Dos textos son idénticos?|Are two texts identical?|texto1; texto2|text1, text2
TEXT|Número con un formato, como texto.|Formats a number as text.|valor; formato|value, format_text
VALUE|Texto a número.|Text to number.|texto|text
CHAR|Carácter de un código.|Character from a code.|número|number
CODE|Código del primer carácter.|Code of the first character.|texto|text
T|El texto, o vacío si no es texto.|The text, or empty if it is not text.|valor|value
TODAY|Fecha de hoy (cambia cada día).|Today's date (changes every day).||
NOW|Fecha y hora actuales.|Current date and time.||
DATE|Fecha a partir de año, mes y día.|Date from year, month and day.|año; mes; día|year, month, day
TIME|Hora a partir de horas, minutos y segundos.|Time from hours, minutes and seconds.|hora; minuto; segundo|hour, minute, second
YEAR|Año de una fecha.|Year of a date.|fecha|serial_number
MONTH|Mes de una fecha.|Month of a date.|fecha|serial_number
DAY|Día de una fecha.|Day of a date.|fecha|serial_number
HOUR|Hora de una fecha u hora.|Hour of a time.|hora|serial_number
MINUTE|Minuto de una hora.|Minute of a time.|hora|serial_number
SECOND|Segundo de una hora.|Second of a time.|hora|serial_number
WEEKDAY|Día de la semana (1 = domingo).|Day of the week (1 = Sunday).|fecha; [tipo]|serial_number, [return_type]
WEEKNUM|Número de semana del año.|Week number of the year.|fecha; [tipo]|serial_number, [return_type]
ISOWEEKNUM|Semana ISO del año.|ISO week of the year.|fecha|date
EDATE|Fecha meses antes o después.|Date months before or after.|fecha_inicial; meses|start_date, months
EOMONTH|Último día del mes, meses antes o después.|Last day of the month, months before or after.|fecha_inicial; meses|start_date, months
DAYS|Días entre dos fechas.|Days between two dates.|fecha_final; fecha_inicial|end_date, start_date
DATEDIF|Diferencia entre fechas en años, meses o días.|Difference between dates in years, months or days.|fecha_inicial; fecha_final; unidad|start_date, end_date, unit
NETWORKDAYS|Días hábiles entre dos fechas.|Working days between two dates.|fecha_inicial; fecha_final; [festivos]|start_date, end_date, [holidays]
WORKDAY|Fecha tras un número de días hábiles.|Date after a number of working days.|fecha_inicial; días; [festivos]|start_date, days, [holidays]
DATEVALUE|Texto de fecha a número de serie.|Date text to serial number.|texto_de_fecha|date_text
TIMEVALUE|Texto de hora a fracción del día.|Time text to a fraction of a day.|texto_de_hora|time_text
VLOOKUP|Busca en la primera columna y devuelve otra.|Looks up the first column and returns another.|valor_buscado; matriz_tabla; indicador_columnas; [rango]|lookup_value, table_array, col_index_num, [range_lookup]
HLOOKUP|Busca en la primera fila y devuelve otra.|Looks up the first row and returns another.|valor_buscado; matriz_tabla; indicador_filas; [rango]|lookup_value, table_array, row_index_num, [range_lookup]
LOOKUP|Busca en un vector ordenado.|Looks up a sorted vector.|valor_buscado; vector_de_búsqueda; [vector_de_resultado]|lookup_value, lookup_vector, [result_vector]
MATCH|Posición de un valor en una lista.|Position of a value in a list.|valor_buscado; matriz_buscada; [tipo_de_coincidencia]|lookup_value, lookup_array, [match_type]
XMATCH|Posición de un valor (búsqueda moderna).|Position of a value (modern lookup).|valor_buscado; matriz_buscada; [modo_coincidencia]; [modo_búsqueda]|lookup_value, lookup_array, [match_mode], [search_mode]
XLOOKUP|Busca un valor y devuelve el de la misma posición.|Looks up a value and returns the matching item.|valor_buscado; matriz_buscada; matriz_devuelta; [si_no_se_encuentra]; [modo_coincidencia]; [modo_búsqueda]|lookup_value, lookup_array, return_array, [if_not_found], [match_mode], [search_mode]
INDEX|Valor en una fila y columna de un rango.|Value at a row and column of a range.|matriz; núm_fila; [núm_columna]|array, row_num, [column_num]
CHOOSE|Elige un valor de una lista.|Chooses a value from a list.|índice; valor1; [valor2]; …|index_num, value1, [value2], …
ROW|Número de fila.|Row number.|[referencia]|[reference]
COLUMN|Número de columna.|Column number.|[referencia]|[reference]
ROWS|Número de filas de un rango.|Number of rows in a range.|matriz|array
COLUMNS|Número de columnas de un rango.|Number of columns in a range.|matriz|array
ADDRESS|Dirección de una celda como texto.|Cell address as text.|fila; columna; [abs]; [a1]; [hoja]|row_num, column_num, [abs_num], [a1], [sheet_text]
INDIRECT|Referencia a partir de un texto.|Reference from text.|ref; [a1]|ref_text, [a1]
OFFSET|Rango desplazado desde otro.|Range offset from another.|ref; filas; columnas; [alto]; [ancho]|reference, rows, cols, [height], [width]
HYPERLINK|Texto de un enlace.|Text of a link.|ubicación; [nombre]|link_location, [friendly_name]
ISBLANK|¿Está vacía?|Is it empty?|valor|value
ISNUMBER|¿Es número?|Is it a number?|valor|value
ISTEXT|¿Es texto?|Is it text?|valor|value
ISNONTEXT|¿No es texto?|Is it not text?|valor|value
ISLOGICAL|¿Es VERDADERO o FALSO?|Is it TRUE or FALSE?|valor|value
ISERROR|¿Es un error?|Is it an error?|valor|value
ISERR|¿Es un error distinto de #N/A?|Is it an error other than #N/A?|valor|value
ISNA|¿Es #N/A?|Is it #N/A?|valor|value
ISREF|¿Es una referencia?|Is it a reference?|valor|value
ISFORMULA|¿La celda tiene fórmula?|Does the cell contain a formula?|referencia|reference
ISEVEN|¿Es par?|Is it even?|número|number
ISODD|¿Es impar?|Is it odd?|número|number
NA|El error #N/A.|The #N/A error.||
TYPE|Tipo de valor (1 número, 2 texto, 4 lógico, 16 error).|Type of value (1 number, 2 text, 4 logical, 16 error).|valor|value
ERROR.TYPE|Número del tipo de error.|Number of the error type.|valor_de_error|error_val
N|Valor como número.|Value as a number.|valor|value
PMT|Pago periódico de un préstamo.|Periodic loan payment.|tasa; nper; va; [vf]; [tipo]|rate, nper, pv, [fv], [type]
FV|Valor futuro de una inversión.|Future value of an investment.|tasa; nper; pago; [va]; [tipo]|rate, nper, pmt, [pv], [type]
PV|Valor actual de una inversión.|Present value of an investment.|tasa; nper; pago; [vf]; [tipo]|rate, nper, pmt, [fv], [type]
NPER|Número de periodos.|Number of periods.|tasa; pago; va; [vf]; [tipo]|rate, pmt, pv, [fv], [type]
RATE|Tasa de interés por periodo.|Interest rate per period.|nper; pago; va; [vf]; [tipo]; [estimar]|nper, pmt, pv, [fv], [type], [guess]
NPV|Valor neto actual de flujos.|Net present value of cash flows.|tasa; valor1; [valor2]; …|rate, value1, [value2], …
IRR|Tasa interna de retorno.|Internal rate of return.|valores; [estimar]|values, [guess]
IPMT|Interés de un pago.|Interest part of a payment.|tasa; periodo; nper; va; [vf]; [tipo]|rate, per, nper, pv, [fv], [type]
PPMT|Capital de un pago.|Principal part of a payment.|tasa; periodo; nper; va; [vf]; [tipo]|rate, per, nper, pv, [fv], [type]
SLN|Depreciación lineal.|Straight-line depreciation.|costo; valor_residual; vida|cost, salvage, life
EFFECT|Tasa efectiva anual.|Effective annual rate.|tasa_nominal; núm_por_año|nominal_rate, npery
NOMINAL|Tasa nominal anual.|Nominal annual rate.|tasa_efectiva; núm_por_año|effect_rate, npery
DSUM|Suma un campo de una base con criterios.|Sums a database field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DAVERAGE|Promedio de un campo con criterios.|Average of a database field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DCOUNT|Cuenta números de un campo con criterios.|Counts numbers in a field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DCOUNTA|Cuenta celdas no vacías de un campo con criterios.|Counts non-empty cells in a field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DMAX|Máximo de un campo con criterios.|Maximum of a field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DMIN|Mínimo de un campo con criterios.|Minimum of a field with criteria.|base_de_datos; campo; criterios|database, field, criteria
DGET|El único valor que cumple los criterios.|The single value that meets the criteria.|base_de_datos; campo; criterios|database, field, criteria
DEC2BIN|Decimal a binario.|Decimal to binary.|número; [posiciones]|number, [places]
DEC2OCT|Decimal a octal.|Decimal to octal.|número; [posiciones]|number, [places]
DEC2HEX|Decimal a hexadecimal.|Decimal to hexadecimal.|número; [posiciones]|number, [places]
BIN2DEC|Binario a decimal.|Binary to decimal.|número|number
OCT2DEC|Octal a decimal.|Octal to decimal.|número|number
HEX2DEC|Hexadecimal a decimal.|Hexadecimal to decimal.|número|number
DELTA|1 si dos números son iguales.|1 if two numbers are equal.|número1; [número2]|number1, [number2]
"""

_HELP: dict[str, tuple[str, str, str, str]] = {}
for _line in _TABLE.strip().splitlines():
    _name, _es, _en, _args_es, _args_en = _line.split("|")
    _HELP[_name] = (_es, _en, _args_es, _args_en)


def catalog() -> list[dict[str, Any]]:
    """Todas las funciones disponibles (la interfaz no muestra ninguna que el servidor no sepa calcular)."""
    out = []
    for name, fn in sorted(REGISTRY.items()):
        es, en, args_es, args_en = _HELP.get(name, ("", "", "", ""))
        out.append(
            {
                "name": name,
                "es": fn.es,
                "family": fn.family,
                "volatile": fn.volatile,
                "description": {"es": es, "en": en},
                "args": {"es": args_es, "en": args_en},
            }
        )
    return out


def missing_help() -> list[str]:
    return sorted(set(REGISTRY) - set(_HELP))
