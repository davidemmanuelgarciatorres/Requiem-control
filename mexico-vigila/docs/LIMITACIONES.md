# Limitaciones (honestas)

| Tema | Limitación | Qué se hizo / alternativa |
|---|---|---|
| Datos oficiales | No hay API gubernamental en tiempo real; los portales no eran accesibles desde el entorno de desarrollo. | Ingesta reproducible desde los archivos oficiales (`scripts/ingest_sesnsp.py`); datos **ficticios** etiquetados mientras tanto. |
| Desapariciones | El RNPDNO no publica un archivo con el mismo formato que el SESNSP. | Opción `--desapariciones` con CSV normalizado; documentado. |
| Población | Necesaria para tasas; no viene precargada. | CSV de INEGI/CONAPO; sin población el estado se marca «Información insuficiente». |
| Estadísticas municipales | Solo conteos (sin población municipal no hay tasas). | Tabla por municipio al cargar el archivo municipal oficial. |
| Directorio | Solo 911 y 089 se muestran; el resto de contactos está pendiente de verificación humana. Nombres oficiales de fiscalías y comisiones estatales por confirmar. | Flujo `scripts/verify_directory.py`; la API oculta todo lo no verificado. |
| Alertas oficiales | No hay fuente automatizada común. | Carga manual por el equipo editorial con enlace https a la fuente. |
| IA | Reglas y estadística local: puede fallar con redacciones inusuales; no entiende contexto como una persona. | Confianza explícita, citas de página, decisión humana; sin servicios de pago. |
| OCR | PDF escaneados sin texto no se pueden analizar. | Integrar Tesseract (gratuito) en una fase futura. |
| Videos | Metadatos no eliminados. | Aviso previo al usuario; ffmpeg en fase futura. |
| Mapa base | Mosaicos de OpenStreetMap sujetos a su política de uso. | Para tráfico alto, servidor de mosaicos propio o proveedor gratuito compatible. |
| Hospedaje | La plataforma completa necesita un servidor con disco persistente; no hay garantía de un nivel gratuito permanente. | Versión estática gratuita en Pages; guía de despliegue propio. |
| Escala | SQLite y límites en memoria están pensados para un solo servidor. | Migrar a PostgreSQL cuando exista infraestructura gratuita. |
| Idiomas | Solo español. | Contribuciones bienvenidas (lenguas indígenas). |
