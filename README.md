# Compresor Documental Universal Pro

Aplicación empresarial multiplataforma (**macOS y Windows**) en **Python 3.11+** para la identificación real, análisis estructural, estimación verificable, optimización controlada y validación estricta de integridad documental.

Orientada a entornos de **Finanzas y contabilidad, Recursos Humanos, Arquitectura e ingeniería, Administración y Gestión Documental** que procesan desde documentos individuales hasta lotes masivos de cientos o miles de archivos.

> **Principio rector:** La confiabilidad e integridad documental tienen prioridad absoluta sobre el porcentaje de reducción. Los archivos originales jamás se modifican ni se eliminan automáticamente, y ningún resultado cuya validación falle llega a publicarse.

---

## Arquitectura y estructura del proyecto

```text
.
├── app/
│   ├── api/                 # API REST FastAPI + servicio transaccional (CompressorService)
│   ├── core/                # Configuración tipada, enums, excepciones, contratos Pydantic y structlog
│   ├── detection/           # File Detection Engine (Magic Bytes, MIME, contenedores ZIP/OLE2/PDF/RIFF/BMFF)
│   ├── analysis/            # File Analysis Engine (estructura, entropía de Shannon, riesgos y bloqueos)
│   ├── estimation/          # Compression Estimator (Modo 1 Rápido, Modo 2 Simulación, Modo 3 Real)
│   ├── compression/         # Compression Engine + adaptadores independientes por categoría
│   │   ├── pdf/             # pikepdf (qpdf C++)
│   │   ├── office/          # DOCX, XLSX, XLSM, PPTX, ODT, ODS, ODP + oxipng para media
│   │   ├── images/          # PNG (pyoxipng Rust), TIFF, GIF, WebP, JPEG (passthrough lossless)
│   │   ├── archives/        # ZIP, GZ, BZ2, XZ, ZST (streaming), TAR
│   │   ├── cad/             # GLTF, GLB, DXF, IFC, STEP, IGES, OBJ, STL ASCII
│   │   ├── audio/           # FLAC/WAV/MP3/AAC (ffmpeg aislado opcional)
│   │   ├── video/           # MP4/MOV/AVI/MKV (remux lossless vía ffmpeg aislado opcional)
│   │   └── structured.py    # JSON, XML y SVG (defusedxml)
│   ├── integrity/           # Integrity Validator (binaria, estructural y semántica) + DocumentPipeline
│   ├── metrics/             # Telemetría real CPU/RAM (psutil) y métricas agregadas del Dashboard
│   ├── audit/               # Registro inmutable append-only de todas las operaciones
│   ├── queue/               # ProcessingQueue asíncrona (ProcessPoolExecutor spawn, cancelación y recuperación)
│   ├── storage/             # Separación física de almacenamiento, publicación atómica y ORM SQLAlchemy
│   ├── security/            # SecurityGuard (Path Traversal, ZIP Bombs, tamaño, permisos, subprocesos sin shell)
│   └── reporting/           # Exportación de informes de auditoría en CSV y JSON
├── frontend/                # Interfaz web empresarial local (100% offline, sin dependencias externas)
├── migrations/              # Entorno Alembic para SQLite (WAL) y PostgreSQL
├── benchmarks/              # Benchmark reproducible de rendimiento, ahorro real y RAM
├── tests/
│   ├── unit/                # Pruebas unitarias de todos los motores y adaptadores
│   ├── integration/         # Flujo completo, integridad/rollback, API REST y ProcessingQueue
│   ├── security/            # ZIP Bombs, Path Traversal, XXE, Billion Laughs, extensiones falsas, permisos
│   ├── performance/         # Verificación automatizada de benchmarks y límites de RAM
│   └── fixtures/            # Generador sintético de documentos empresariales (sin datos confidenciales)
├── docs/architecture.md     # Resumen técnico de la arquitectura modular
└── pyproject.toml           # Dependencias, extras opcionales y configuración de pytest/ruff/mypy
```

---

## Compatibilidad documental

El sistema expone la matriz completa en tiempo real mediante `GET /api/formats`. Nunca se simula compatibilidad con formatos propietarios cerrados ni criptográficos:

| Categoría | Formatos | Estado de soporte | Política aplicada |
|---|---|---|---|
| **Documentos y Office** | `PDF`, `DOCX`, `XLSX`, `XLSM`, `PPTX`, `ODT`, `ODS`, `ODP` | **Soportado Lossless** | Optimización estructural y de streams; bloqueo automático de PDFs cifrados o firmados (`/Sig`); preservación intacta de `vbaProject.bin` (XLSM) y `mimetype` `STORED` (ODF). |
| **Imágenes** | `PNG`, `TIFF`, `GIF`, `WEBP`, `SVG`, `JPEG` | **Soportado Lossless** | `pyoxipng` (Rust) en PNG, Deflate multipágina en TIFF, validación **píxel a píxel** en lossless. En `JPEG`, el modo Lossless hace passthrough (Lossy requiere opt-in explícito). |
| **Archivos y datos** | `ZIP`, `GZ`, `BZ2`, `XZ`, `ZST`, `TAR`, `JSON`, `XML` | **Soportado Lossless** | Streaming por bloques, validación anti-ZIP-Bomb, parseo seguro `defusedxml` y verificación SHA-256 del flujo descomprimido. |
| **CAD / BIM y 3D abiertos** | `GLTF`, `GLB`, `DXF`, `IFC`, `STEP`, `IGES`, `OBJ`, `STL` (ASCII) | **Soportado Lossless** | Minificación JSON/GLB preservando el chunk binario `BIN` bit a bit; normalización conservadora ASCII en DXF/IFC/STEP. |
| **Audio y Video** | `FLAC`, `WAV`, `MP3`, `AAC`, `MP4`, `MOV`, `AVI`, `MKV` | **Plugin opcional (`ffmpeg`)** | Invocación aislada sin `shell=True` y con timeout; degradación explícita si `ffmpeg` no está instalado. |
| **Propietarios cerrados** | `DWG`, `DGN`, `RVT`, `RFA`, `3DS`, `FBX`, `DOC`, `XLS`, `PPT`, `RAR`, `MSG`, `PST` | **Solo lectura (`PROPRIETARY_READONLY`)** | Detección e inspección de cabeceras; modificación in-place bloqueada por seguridad. |
| **Criptográficos** | `PFX`, `P12` | **Protegido (`CRYPTO_PROTECTED`)** | Detección y auditoría únicamente; modificación estrictamente prohibida. |

---

## Seguridad y arquitectura de almacenamiento

- **Entradas no confiables:** protección contra Path Traversal (POSIX y Windows), escape por enlaces simbólicos, límites de tamaño, defensa anti-ZIP-Bomb (ratio, profundidad, entradas y bytes descomprimidos), bloqueo de XML XXE / Billion Laughs (`defusedxml`) y detección de ejecutables disfrazados (`MZ`, `ELF`, `Mach-O`).
- **Procesamiento 100% local:** ningún documento sale del equipo.
- **Separación física de directorios:**
  - `data/originals/`: documentos de entrada (nunca modificados ni borrados automáticamente).
  - `data/staging_temp/`: workspaces aislados por `job_id` con limpieza garantizada (`try/finally` + limpieza de huérfanos al arranque).
  - `data/processed/`: únicamente archivos que superaron el 100% de las validaciones, publicados de forma atómica (`os.replace`).
  - `data/db/`: base de datos local SQLite en modo WAL (o PostgreSQL externo).
  - `data/reports/`: exportaciones de auditoría.

---

## Instalación y ejecución (macOS y Windows)

### Requisitos previos
- **Python 3.11 o superior** (probado con Python 3.12).
- **[uv](https://docs.astral.sh/uv/)** para gestión reproducible del entorno virtual.
- *(Opcional)* `ffmpeg` en el `PATH` si deseas habilitar compresión de Audio/Video.

### Instalación y arranque local

**macOS / Linux:**
```bash
uv sync --extra dev --extra compression --extra api
uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

**Windows (PowerShell):**
```powershell
uv sync --extra dev --extra compression --extra api
uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Abre `http://127.0.0.1:8000` en tu navegador para acceder al Dashboard, Carga (drag-and-drop y carpetas), Tabla de Estimación real, Resultados validados y Auditoría exportable.

### Variables de entorno (`COMPRESOR_*`)

| Variable | Por defecto | Descripción |
|---|---|---|
| `COMPRESOR_DATA_DIR` | `data` | Directorio raíz de almacenamiento separado. |
| `COMPRESOR_DATABASE_URL` | `sqlite:///data/db/compressor.db` | URL SQLAlchemy (soporta PostgreSQL, ej. `postgresql+psycopg://user:pass@host:5432/compresor`). |
| `COMPRESOR_MAX_WORKERS` | `min(cpu - 1, 4)` | Concurrencia máxima de procesos worker (`spawn`). |
| `COMPRESOR_MAX_RAM_PER_WORKER_MB` | `512` | Umbral de RAM RSS por worker (MB). |
| `COMPRESOR_MAX_FILE_SIZE_MB` | `2048` | Tamaño máximo permitido por archivo (MB). |
| `COMPRESOR_JOB_TIMEOUT_SECONDS` | `300` | Timeout máximo por documento (segundos). |
| `COMPRESOR_LOG_LEVEL` | `INFO` | Nivel de logging (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |
| `COMPRESOR_LOG_JSON` | `false` | Activa salida de logs en formato JSON estructurado. |

---

## Endpoints principales de la API REST

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/health` | Estado del servicio. |
| `GET` | `/api/formats` | Matriz completa de formatos, soporte y disponibilidad de `ffmpeg`. |
| `GET` | `/api/dashboard` | Métricas acumuladas reales y telemetría CPU/RAM en vivo. |
| `POST` | `/api/files/upload` | Carga por streaming, detección real, análisis y estimación Modo 1. |
| `GET` | `/api/documents` | Lista de documentos registrados con su última estimación y riesgo. |
| `POST` | `/api/files/estimate/{document_id}?mode=simulation` | Ejecuta simulación real (Modo 2) en staging temporal aislado. |
| `POST` | `/api/process` | Procesa y valida documentos seleccionados de forma síncrona. |
| `POST` | `/api/batches/submit` | Encola un lote masivo en `ProcessingQueue` con prevención de duplicados. |
| `GET` | `/api/batches/{batch_id}` | Consulta progreso y estado individual de un lote asíncrono. |
| `POST` | `/api/batches/{batch_id}/cancel` | Cancela de forma segura un lote en curso o pendiente. |
| `GET` | `/api/results` | Historial de resultados procesados, hashes y estado de integridad. |
| `GET` | `/api/results/{job_id}/download` | Descarga segura (solo si la validación de integridad fue aprobada). |
| `GET` | `/api/audit` | Consulta filtrada de auditoría (`actor`, `detected_format`, `outcome`, fechas). |
| `GET` | `/api/audit/export?format=csv\|json` | Exportación de informes de auditoría. |

---

## Pruebas, calidad, auditoría y benchmarks

```bash
# Suite completa (unitarias, integración, seguridad y rendimiento) con cobertura
uv run pytest --cov=app

# Linter y tipado estático estricto
uv run ruff check app tests benchmarks
uv run mypy app

# Auditoría de vulnerabilidades CVE en dependencias
uv run pip-audit

# Benchmark reproducible de rendimiento, ahorro real y RAM
PYTHONPATH=. uv run python benchmarks/run_benchmark.py
```

### Resultados de verificación y benchmarks medidos

- **Pruebas automatizadas:** `70 passed` · **83% de cobertura global** (100% en `core/models.py`, `detection/engine.py`, `integrity/pipeline.py`, `metrics/engine.py`, `reporting/exporter.py` y `storage/orm.py`).
- **Tipado estático (`mypy --strict`):** 0 errores en 56 archivos fuente.
- **Linter (`ruff`):** 0 advertencias.
- **Auditoría de dependencias (`pip-audit`):** 0 vulnerabilidades conocidas.

| Documento sintético | Formato | Original | Final | Ahorro | Tiempo | RAM RSS | Estado |
|---|---|---:|---:|---:|---:|---:|---|
| Finanzas PDF | `pdf` | 10,078 B | 1,730 B | **82.83%** | 3.55 ms | 109.3 MB | `published` |
| Finanzas XLSX | `xlsx` | 10,856 B | 10,856 B | **0.00%** | 2.53 ms | 109.4 MB | `skipped_already_optimal` |
| RRHH DOCX | `docx` | 37,912 B | 35,144 B | **7.30%** | 21.98 ms | 119.5 MB | `published` |
| Admin PPTX | `pptx` | 31,692 B | 31,008 B | **2.16%** | 21.30 ms | 121.5 MB | `published` |
| Arquitectura PNG | `png` | 922,446 B | 3,061 B | **99.67%** | 71.80 ms | 138.9 MB | `published` |
| Arquitectura TIFF | `tiff` | 240,288 B | 1,744 B | **99.27%** | 4.40 ms | 139.2 MB | `published` |
| Admin ZIP (STORED) | `zip` | 38,826 B | 473 B | **98.78%** | 2.21 ms | 139.2 MB | `published` |
| Admin JSON | `json` | 8,375 B | 3,557 B | **57.53%** | 1.55 ms | 139.2 MB | `published` |
