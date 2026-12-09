# Política de seguridad

MÉXICO VIGILA protege información de personas que podrían estar en riesgo. Tomamos cualquier vulnerabilidad con la
máxima seriedad.

## Cómo informar una vulnerabilidad

**No abra un *issue* público, no la comente en redes y no la pruebe contra instancias en producción con datos reales.**

1. Use el **aviso privado de seguridad de GitHub**: pestaña *Security* → *Report a vulnerability* del repositorio
   (GitHub Private Vulnerability Reporting). Solo las personas mantenedoras pueden verlo.
2. Incluya: descripción, pasos para reproducir (en una instalación local con datos ficticios), impacto y, si la tiene,
   una propuesta de corrección.
3. Responderemos en un máximo de **7 días** y acordaremos con usted los tiempos de corrección y de divulgación
   (normalmente hasta 90 días).

No pedimos ni aceptamos datos de reportes reales como parte de un informe. Si accidentalmente obtuvo acceso a
información de terceras personas, no la copie ni la conserve, y avísenos de inmediato.

## Alcance

- Exposición de reportes, evidencias, códigos de seguimiento o identidad de denunciantes.
- Saltos de autenticación o de roles; inyección (SQL, XSS); carga de archivos maliciosos.
- Fallas en el cifrado, la retención o la eliminación de datos.
- Fugas de secretos en el repositorio o en los artefactos de compilación.

## Medidas implementadas (resumen)

Cifrado en reposo (Fernet) de descripciones, ubicaciones, notas y evidencias · validación estricta de entradas ·
consultas parametrizadas · sin HTML crudo en la interfaz y CSP estricta · encabezados de seguridad · control de
acceso por roles · bitácora de auditoría sin contenido sensible · límites de frecuencia en memoria (sin guardar IP) ·
limpieza de metadatos de imágenes y PDF · validación de archivos por contenido · política de retención · revisión de
secretos previa a publicar. Detalle en [docs/SEGURIDAD_Y_PRIVACIDAD.md](docs/SEGURIDAD_Y_PRIVACIDAD.md).

## Versiones con soporte

Solo la rama principal (`main`) recibe correcciones de seguridad.
