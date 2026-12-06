# Arquitectura del Sistema — Compresor Documental Universal Pro

## Separación modular

1. **`app/core/`**: Configuración tipada (`Settings`), enumeraciones (`enums.py`), excepciones de dominio (`exceptions.py`), contratos inmutables Pydantic v2 (`models.py`), protocolos (`interfaces.py`) y logging estructurado (`structlog`).
2. **`app/security/`**: `SecurityGuard` valida rutas contra Path Traversal POSIX/Windows, escapes por symlinks, permisos, límites de tamaño, defensa anti-ZIP-Bomb (ratio, profundidad, entradas y tamaño descomprimido) y subprocesos aislados sin `shell=True`.
3. **`app/storage/`**: `StorageManager` separa físicamente `originals/`, `staging_temp/`, `processed/`, `db/` y `reports/`, calcula SHA-256 por streaming y realiza publicación atómica (`os.replace`) verificando que el original siga intacto. `DatabaseManager` y `orm.py` proveen persistencia en SQLite (WAL + claves foráneas) y PostgreSQL vía SQLAlchemy 2.0 + Alembic.
4. **`app/detection/`**: `FileDetectionEngine` identifica formatos reales por Magic Bytes, cabeceras y estructura interna (ZIP/OOXML/ODF/OLE2/RIFF/BMFF/PDF/PKCS#12/Texto), nunca confiando en la extensión.
5. **`app/analysis/`**: `FileAnalysisEngine` inspecciona estructura interna, entropía de Shannon por muestreo, recursos incrustados, duplicados, riesgos y bloqueos.
6. **`app/estimation/`**: `CompressionEstimator` implementa Modo 1 (rápido sin inventar cifras), Modo 2 (simulación aislada en staging) y Modo 3 (definitivo).
7. **`app/compression/`**: `CompressionEngine` con registro extensible de adaptadores Lossless independientes (`pdf`, `office`, `images`, `archives`, `structured`, `cad`, `audio`, `video`).
8. **`app/integrity/`**: `IntegrityValidator` (validación binaria, estructural y semántica específica por formato) y `DocumentPipeline` (orquestador transaccional con rollback automático).
9. **`app/queue/`**: `ProcessingQueue` asíncrona con `ProcessPoolExecutor` (`spawn`), prevención de duplicados por `idempotency_key`, cancelación segura y recuperación tras interrupciones.
10. **`app/metrics/`, `app/audit/`, `app/reporting/`, `app/api/`, `frontend/`**: Telemetría real (`psutil`), auditoría inmutable append-only, exportación CSV/JSON, API REST FastAPI y aplicación web empresarial local.
