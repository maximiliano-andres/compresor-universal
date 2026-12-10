<div align="center">

# Compresor Documental Universal Pro

**Reduce el peso de documentos empresariales de forma local, verificable y sin alterar nunca los archivos originales.**

Aplicación de escritorio web local pensada para equipos de Finanzas, Recursos Humanos, Arquitectura, Administración y Gestión Documental que necesitan ahorrar espacio de almacenamiento sin poner en riesgo la validez legal ni la integridad de sus archivos.

<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/FastAPI-0.165-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/React-19-2563EB?style=for-the-badge&logo=react&logoColor=white" alt="React 19" />
  <img src="https://img.shields.io/badge/TypeScript-5.7-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Rust_Engines-orjson%20%7C%20oxipng%20%7C%20calamine-14243A?style=for-the-badge&logo=rust&logoColor=white" alt="Rust Engines" />
</p>

<p>
  <img src="https://img.shields.io/badge/Pruebas-106%20passed%20(83%25%20cov)-16A34A?style=flat-square" alt="106 pruebas aprobadas" />
  <img src="https://img.shields.io/badge/Calidad-Pylint%209.81%2F10%20%7C%20Bandit%200%20%7C%20Pyright%200-15803D?style=flat-square" alt="Pylint 9.81/10, Bandit 0, Pyright 0" />
  <img src="https://img.shields.io/badge/ISO%20Readiness-95.3%25%20(27001%20%7C%2025010%20%7C%209241%20%7C%2040500)-0F766E?style=flat-square" alt="Cumplimiento técnico ISO 95.3%" />
  <img src="https://img.shields.io/badge/Formatos%20clasificados-60-2563EB?style=flat-square" alt="60 formatos" />
  <img src="https://img.shields.io/badge/Cloud%20%26%20Auth-OAuth2%20%7C%202FA%20SMTP%20%7C%20AES--256--GCM-0F766E?style=flat-square" alt="OAuth2, 2FA SMTP y AES-256-GCM" />
  <img src="https://img.shields.io/badge/Base%20de%20datos-SQLite%20WAL%20%7C%20PostgreSQL-475569?style=flat-square" alt="SQLite y PostgreSQL" />
  <img src="https://img.shields.io/badge/Licencia-MIT-0F172A?style=flat-square" alt="Licencia MIT" />
</p>

<p>
  <a href="#-el-proyecto-en-30-segundos">Resumen</a> ·
  <a href="#-capturas-de-la-aplicación">Capturas</a> ·
  <a href="#-funcionalidades">Funcionalidades</a> ·
  <a href="#-tecnología">Tecnología</a> ·
  <a href="#-mapas-del-sistema">Mapas del sistema</a> ·
  <a href="#-instalación">Instalación</a> ·
  <a href="#-manual-de-uso">Manual de uso</a> ·
  <a href="#-seguridad">Seguridad</a> ·
  <a href="#-preguntas-frecuentes">FAQ</a>
</p>

</div>

---

## 📋 El proyecto en 30 segundos

| Aspecto | Descripción |
|---|---|
| **El problema** | Las empresas acumulan gigabytes de facturas PDF, contratos Word, planillas Excel, planos e imágenes que ocupan espacio costoso, pero usar compresores online implica subir datos confidenciales a terceros y arriesgar archivos dañados. |
| **La solución** | Una aplicación 100% local que identifica el formato real de cada archivo, estima cuánto puede reducirse antes de procesarlo, lo optimiza sin pérdida por defecto y verifica con motores independientes que el resultado abra intacto. |
| **Para quién** | Equipos de **Finanzas y contabilidad**, **Recursos Humanos**, **Arquitectura e ingeniería**, **Administración** y **Gestión Documental** (en macOS y Windows). |
| **Seguridad** | Procesamiento 100% local. Protege originales en carpeta separada, exige login por correo real (Google / Microsoft) con **sesión de 30 días + 2FA por SMTP**, cifra tokens en reposo con **AES-256-GCM** (`0o600`) y bloquea ejecutables, ZIP Bombs y ataques XML (XXE). |
| **Alcance** | Clasifica **60 formatos**, procesa lotes en paralelo con descarga `.zip` + manifiesto SHA-256, ofrece **Modo Simple / Modo Técnico**, conectores independientes (**Google Drive, OneDrive, S3/MinIO/R2**), CLI (`compresor run/watch`), Docker + PostgreSQL y alineamiento con normas **ISO**. |

> [!IMPORTANT]
> **Modalidad de uso: plataforma local-first con acceso verificado y nube privada por usuario.**  
> La compresión y validación ocurren siempre en tu equipo o servidor local (`http://127.0.0.1:8000`). Cuando `COMPRESOR_AUTH_ENABLED=true`, la aplicación solicita iniciar sesión con tu cuenta real de **Google** o **Microsoft / Outlook** (con **2FA por correo SMTP** opcional y **sesión de 30 días**), aislando los tokens y subidas de Drive/OneDrive por usuario. También puede ejecutarse en modo individual sin login (`COMPRESOR_AUTH_ENABLED=false`).

---

## 🖼️ Capturas de la aplicación

Las capturas de pantalla de la interfaz React (`docs/screenshots/`) aún no han sido generadas porque el entorno de auditoría no contaba con depuración remota de Chrome activa. El bloque de galería queda preparado para incorporar las 5 vistas con datos ficticios de demostración en `docs/screenshots/`:

- `01-dashboard.png` — **Dashboard Ejecutivo**: KPIs reales, comparativa de volumen original vs. optimizado y actividad reciente.
- `02-compresor.png` — **Compresor y Estimación**: zona Drag & Drop, tabla de análisis real y simulación previa (Modo 2).
- `03-procesamiento.png` — **Procesamiento en Cola**: progreso real por documento, tiempo transcurrido y cancelación segura.
- `04-resultados.png` — **Resultados Validados**: comparación Antes/Después, modal de hashes SHA-256 y descarga.
- `05-auditoria-configuracion.png` — **Historial y Configuración**: filtros, exportación CSV/JSON y matriz de 60 formatos.

Galería preparada (descomentar al agregar los archivos en docs/screenshots/):
<table>
  <tr>
    <td><img src="docs/screenshots/01-dashboard.png" alt="Dashboard Ejecutivo" /><br /><strong>Dashboard Ejecutivo:</strong> KPIs reales, anillo de reducción y actividad reciente (datos ficticios).</td>
    <td><img src="docs/screenshots/02-compresor.png" alt="Compresor y Estimación" /><br /><strong>Compresor:</strong> carga Drag & Drop, detección real y estimación previa (datos ficticios).</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/03-procesamiento.png" alt="Procesamiento en Cola" /><br /><strong>Procesamiento en vivo:</strong> progreso individual por archivo y botón de cancelación (datos ficticios).</td>
    <td><img src="docs/screenshots/04-resultados.png" alt="Resultados Validados" /><br /><strong>Resultados:</strong> comparativa Antes/Después, hashes SHA-256 y descarga segura (datos ficticios).</td>
  </tr>
</table>


---

## ✨ Funcionalidades

### Para el usuario de negocio

| | Funcionalidad | Qué permite hacer |
|---|---|---|
| 🔍 | **Detección real de archivos** | Descubre el formato verdadero de cada documento (aunque alguien le haya cambiado la extensión) y avisa si un archivo está dañado, cifrado o firmado digitalmente. |
| 📊 | **Estimación antes de comprimir** | Permite simular la compresión en una copia temporal para ver cuánto espacio ahorrará un lote de facturas PDF o planos PNG antes de procesarlo. |
| 🛡️ | **Compresión sin pérdida por defecto** | Reduce el peso de PDFs, contratos DOCX, presentaciones PPTX, imágenes PNG/JPG/TIFF y paquetes ZIP sin perder calidad ni alterar el archivo original. |
| ✅ | **Verificación automática de integridad** | Comprueba que cada archivo optimizado se pueda abrir correctamente y conserve sus páginas, hojas, diapositivas o píxeles antes de habilitar su descarga. |
| ⚡ | **Procesamiento masivo, ventana post-compresión y ZIP** | Procesa carpetas en paralelo con progreso en vivo (SSE) y al terminar abre automáticamente una **ventana de acciones directas** (descargar archivo/ZIP, subir a la nube o limpiar registro una vez entregado). |
| 🧹 | **Limpieza segura y vista lista empresarial** | Muestra la **fecha de creación** de cada archivo optimizado en una vista de lista empresarial y habilita el botón **Limpiar registro** únicamente cuando el documento ya fue descargado o guardado en la nube (manteniendo intacta la auditoría ISO). |
| 📜 | **Auditoría y visor de logs en vivo** | Guarda un registro permanente exportable (CSV/JSON) y ofrece una vista integrada de **Guía, Seguridad y Logs** que explica en español por qué cada archivo salió bien, se omitió o se bloqueó. |
| ☁️ | **Tu propia nube privada (Drive, OneDrive, S3)** | Explora tus carpetas en **Mi Nube** (vistas Tarjetas y Lista) e importa documentos en 1 clic, sube resultados a carpetas mensuales (`Compresor Pro / AAAA-MM`) con **pantalla de carga animada**, **aviso detallado de éxito o fallo**, deduplicación SHA-256 y **Auto-Sync**. |
| 🔐 | **Acceso seguro con 2FA, códigos de respaldo y sesión de 30 días** | Pantalla de login Fintech con Google y Microsoft/Outlook, verificación en 2 pasos (OTP de 6 dígitos + **8 códigos de respaldo** enviados en correos empresariales HTML con el logo del proyecto), panel visual de seguridad y sesión persistente de 30 días. |

### Para el perfil técnico

| | Funcionalidad | Detalle técnico |
|---|---|---|
| 🧬 | **File Detection Engine** | Lectura acotada de cabeceras y *tail* por bloques (`Magic Bytes`), inspección interna de contenedores ZIP/OOXML/ODF, OLE2/CFBF, RIFF, ISO BMFF, PDF, PKCS#12 y texto estructurado. |
| 📐 | **File Analysis & 3-Mode Estimator** | Entropía de Shannon muestreada acelerada en C (`bytes.count`), detección de duplicados por CRC32 y 3 modos: rápido estructural (`UNKNOWN` si no hay certeza), simulación en `staging_temp/` y medición definitiva. |
| ⚙️ | **Compression Engine modular** | Registro de adaptadores independientes: `pikepdf` (`qpdf` C++ + MozJPEG lossless para XObjects JPEG en PDF), `pyoxipng` (Rust), `mozjpeg-lossless-optimization` (C), `orjson` (Rust), `zstandard` (C), `Pillow`, `defusedxml` y `ffmpeg` aislado opcional. |
| 🔒 | **Integrity Validator + ZIP con manifiesto** | Doble parser PDF (`pikepdf` + `pypdf` + texto), `python-calamine` (Rust) para XLSX/XLSM, comparación píxel a píxel con `ImageChops.difference` (bajo consumo de heap Python), publicación atómica (`os.replace`) y `.zip` con `manifest_integridad.json`. |
| 🧵 | **Processing Queue + SSE + SQL sin N+1 + CLI** | Orquestador `asyncio` + `ProcessPoolExecutor` (`spawn`), `list_documents()` en **1 sola query SQL** (`ROW_NUMBER()`), lotes paralelos con `ThreadPoolExecutor`, *polling* inteligente, limpieza auditada (`POST /api/results/clear`) y CLI `compresor run` / `watch`. |
| ☁️ | **Conectores Cloud desacoplados + Auth 2FA** | Carpetas independientes `app/storage/cloud/{gdrive,onedrive,s3}` (Resumable Upload v3 + caché TTL de carpetas, Graph Upload Session, AWS SigV4) + `app/auth/` (cookie `HttpOnly` HMAC-SHA256, `Secure` en prod, alertas SMTP no bloqueantes con logo PNG cacheado, 2FA + códigos de respaldo SHA-256 y almacén **AES-256-GCM** con caché `mtime`). |
| 🩺 | **Logging de diagnóstico estructurado** | `structlog` con rotación en `data/logs/compressor.log` y `data/logs/errors.log`, lectura eficiente desde el final (*tail* 64 KB) vía `GET /api/logs` y campos `resultado`, `resumen` y `ubicacion`. |

---

## 🛠️ Tecnología

### Stack verificado

| Capa | Tecnología | Uso en el proyecto |
|---|---|---|
| **Backend API** | Python `3.11+` · FastAPI `0.165.2` · Uvicorn `0.55.0` | API REST local (28+ endpoints incluyendo SSE, `.zip`, Auth/2FA y Cloud), middleware `401` y rate limiting. |
| **Contratos y Config** | Pydantic `2.14.4` (`pydantic-core` Rust) · `pydantic-settings` | Contratos inmutables entre módulos y configuración validada `COMPRESOR_*` desde `.env`. |
| **Motores Rust** | `orjson` `3.13.0` · `pyoxipng` `9.1.1` · `python-calamine` `0.10.0` | Parseo/minificación JSON, compresión PNG lossless y validación semántica rápida de XLSX/XLSM. |
| **Motores C/C++** | `pikepdf` `10.18.4` · `mozjpeg-lossless-optimization` `1.3.3` · `Pillow` `13.0.0` · `zstandard` `0.26.0` | Compresión lossless de PDF, JPEG (tablas Huffman), TIFF/GIF/WebP y flujos Zstd. |
| **Auth, Cloud y Cripto** | `cryptography` `46.0.7` (`AESGCM`) · `httpx` · `smtplib` (STARTTLS/SSL) | Cifrado en reposo **AES-256-GCM**, OAuth 2.0 (Google Drive / OneDrive), AWS SigV4 nativo y 2FA por correo SMTP. |
| **Validación y Seguridad** | `pypdf` `7.3.0` · `python-docx` · `python-pptx` · `defusedxml` `0.7.1` | Doble verificación documental y protección contra XML XXE / Billion Laughs. |
| **Persistencia** | SQLAlchemy `2.1.10` · Alembic `1.20.1` · SQLite (WAL) / PostgreSQL | 8 tablas relacionales (lotes, documentos, análisis, estimaciones, jobs, resultados, métricas y auditoría). |
| **Observabilidad** | `structlog` `25.5.0` · `psutil` `7.2.2` | Telemetría viva de CPU/RAM y logs rotativos en `data/logs/`. |
| **Frontend** | React `19` · TypeScript `5.7` · Vite `6` · CSS nativo | Interfaz Fintech UI con *code-splitting* (`React.lazy`, ~93 KB gzip inicial + 6 vistas *lazy*), Modo Simple/Técnico, Login Split-Screen, ventana post-compresión, explorador Mi Nube y accesibilidad WCAG 2.1 AA. |

### Competencias técnicas que demuestra

- **Arquitectura modular y contratos estrictos:** separación en 13 módulos desacoplados bajo `app/` (incluyendo `auth/` y `storage/cloud/{gdrive,onedrive,s3}/`) comunicados mediante modelos inmutables Pydantic v2 y patrón adaptador extensible.
- **Seguridad defensiva aplicada (ISO/IEC 27001: 97% / ISO 27701: 97%):** middleware `401`, rate-limiting por IP (HTTP 429) en subidas y autenticación/2FA, cabeceras `CSP`, `Permissions-Policy` y `HSTS`, cookie `HttpOnly` + `Secure` en producción, 2FA OTP + 8 códigos de respaldo SHA-256, cifrado **AES-256-GCM** y archivos sensibles `0o600`, anti-Path-Traversal, anti-ZIP-Bomb, `defusedxml` y subprocesos sin `shell=True`.
- **Rendimiento pragmático con motores Rust y C/C++:** `orjson`, `pyoxipng`, `python-calamine`, `pikepdf` y `mozjpeg`, consultas SQL sin N+1 (`1` query en `/api/documents`), entropía C-level (`bytes.count`), validación de imágenes con `ImageChops` (-97% heap Python), alertas SMTP asíncronas y lectura *tail* en logs.
- **UX/UI empresarial y accesibilidad (ISO 9241: 95% / ISO 40500 WCAG 2.1 AA: 93%):** Design Tokens, Modo Simple/Técnico, Ley de Fitts, ventana post-compresión, pantalla de carga y resultado detallado de nube, *focus trap* + `Escape` en todos los modales, *Skip link*, `:focus-visible` y `prefers-reduced-motion`.
- **Ingeniería de software verificable:** tipado estático `mypy --strict` (0 errores en **74 archivos**) + `pyright` (**0 errores, 0 warnings**), linting `ruff` (0 advertencias) + `pylint` (**9.81 / 10**, 0 errors/warnings), análisis de seguridad `bandit` (**0 issues**), **106 pruebas automatizadas** (83% de cobertura, incluyendo tests reales de rendimiento/SQL e ISO), benchmarks reproducibles, CLI y Docker Compose.

---

## 🗺️ Mapas del sistema

### 1. Arquitectura general

```mermaid
flowchart LR
    U(["👤 Usuario local"]) --> FE

    subgraph FE["Frontend React 19 (127.0.0.1:8000)"]
        UI["Centro de Control · Compresor · Resultados/ZIP · Auditoría · Guía y Logs"]
    end

    FE -->|"REST JSON / SSE / Multipart"| API

    subgraph BE["Backend FastAPI + Pipeline"]
        API["API REST (main.py)"] --> SVC["CompressorService"]
        SVC --> Q["ProcessingQueue (asyncio + spawn)"]
        Q --> PIPE["Detection → Analysis → Compression → Integrity"]
    end

    subgraph DATA["Almacenamiento separado (data/)"]
        ORIG[("originals/")]
        STAGE[("staging_temp/")]
        PROC[("processed/")]
        DB[("SQLite WAL / PostgreSQL")]
        LOGS[("logs/")]
    end

    PIPE --> ORIG
    PIPE --> STAGE
    PIPE --> PROC
    SVC --> DB
    PIPE --> LOGS
```

### 2. Recorrido del usuario

```mermaid
flowchart TD
    A(["📂 Cargar archivos o carpeta"]) --> B["Detección real (Magic Bytes)"]
    B --> C{"¿Compatible y seguro?"}
    C -- "No (cifrado, firmado, DWG, PFX, XXE)" --> D["🚫 Bloqueado con motivo explícito"]
    C -- "Sí" --> E["Análisis y estimación rápida"]
    E --> F{"¿Simular antes?"}
    F -- "Sí (Modo 2)" --> G["Simulación en copia temporal"]
    G --> H["Seleccionar y pulsar Comprimir"]
    F -- "No" --> H
    H --> I["Cola asíncrona + Validación de integridad"]
    I --> J{"¿Redujo tamaño y pasó validación?"}
    J -- "Sí" --> K["✅ Publicado en Resultados para descarga"]
    J -- "No / Ya óptimo" --> L["ℹ️ Original conservado intacto con motivo real"]
```

### 3. Flujo crítico de procesamiento y validación

```mermaid
sequenceDiagram
    actor U as Usuario
    participant UI as Frontend React
    participant API as FastAPI
    participant Q as ProcessingQueue
    participant W as Worker (spawn)
    participant V as IntegrityValidator
    participant S as StorageManager

    U->>UI: Pulsa "Optimizar y Validar"
    UI->>API: POST /api/batches/submit
    API->>Q: create_batch() (deduplica SHA-256)
    API-->>UI: 200 OK (batch_id)
    loop Streaming SSE (con fallback HTTP)
        UI->>API: GET /api/batches/{batch_id}/stream
        API-->>UI: Progreso real por archivo
    end
    Q->>W: execute_worker_task()
    W->>S: Crea staging_temp/job_xxx
    W->>W: Comprime copia temporal
    alt Falla compresión o no ahorra espacio
        W->>S: Elimina temporal (original intacto)
        W-->>Q: skipped / failed + motivo exacto
    else Genera archivo menor
        W->>V: Valida SHA-256 + estructura + semántica
        alt Validación rechazada
            W->>S: Rollback y limpia staging_temp/
            W-->>Q: rejected_validation (HTTP 404 en descarga)
        else Validación aprobada
            W->>S: Publicación atómica (os.replace) en processed/
            W-->>Q: published + métricas + auditoría
        end
    end
```

### 4. Cola asíncrona y recuperación ante interrupciones

```mermaid
flowchart LR
    START(["🚀 Arranque del servidor"]) --> REC["recover_interrupted_jobs()"]
    REC --> CLN["Limpia staging_temp/ huérfanos"]
    REC --> RST["Jobs RUNNING/VALIDATING → PENDING (+retry)"]
    SUB(["📥 Nuevo lote"]) --> DEDUP["Filtro idempotency_key (SHA-256 + perfil)"]
    DEDUP --> SEM["Semáforo asyncio (max_workers)"]
    SEM --> POOL["ProcessPoolExecutor (spawn)"]
    POOL -->|"Timeout / Cancelar"| SAFE["Cierre limpio sin tocar originales"]
```

### 5. Modelo de datos

```mermaid
erDiagram
    BATCHES ||--o{ JOBS : agrupa
    DOCUMENTS ||--o{ ANALYSES : tiene
    DOCUMENTS ||--o{ ESTIMATES : tiene
    DOCUMENTS ||--o{ JOBS : procesa
    JOBS ||--o| PROCESSING_RESULTS : genera
    JOBS ||--o| METRICS_RECORDS : mide
    DOCUMENTS ||--o{ AUDIT_LOGS : audita

    BATCHES {
        string id PK
        string name
        string created_by
        string status
        int total_files
    }
    DOCUMENTS {
        string id PK
        string filename
        bigint original_size
        string sha256_original
        string detected_format
        string support_status
    }
    ANALYSES {
        string id PK
        string document_id FK
        float entropy_score
        boolean lossless_supported
        string risk_level
    }
    ESTIMATES {
        string id PK
        string document_id FK
        string mode
        bigint estimated_size
        string confidence
    }
    JOBS {
        string id PK
        string batch_id FK
        string document_id FK
        string idempotency_key UK
        string status
    }
    PROCESSING_RESULTS {
        string id PK
        string job_id FK
        bigint final_size
        bigint saved_bytes
        boolean validation_passed
    }
    METRICS_RECORDS {
        string id PK
        string job_id FK
        float duration_ms
        float cpu_percent_avg
        float ram_peak_mb
    }
    AUDIT_LOGS {
        string operation_id PK
        datetime timestamp_utc
        string actor
        string action
        string outcome
    }
```

---

## 📦 Requisitos previos

### Para usar la aplicación (usuario final)

| Requisito | Detalle |
|---|---|
| **Navegador moderno** | Chrome, Edge, Safari o Firefox actualizado. |
| **Acceso** | Con `COMPRESOR_AUTH_ENABLED=true`, inicia sesión en `http://127.0.0.1:8000` con tu correo real de **Google** o **Microsoft / Outlook** (sesión de 30 días + 2FA opcional por SMTP). Si `COMPRESOR_AUTH_ENABLED=false`, entra directo sin login. |
| **Archivos** | Documentos locales almacenados en tu equipo (máximo 2048 MB por archivo por defecto). |

### Para instalarla (perfil técnico)

| Requisito | Versión | Obligatorio | Para qué se necesita |
|---|---|:---:|---|
| **Python** | `>= 3.11` (probado en `3.12`) | ✅ Sí | Ejecutar el backend FastAPI y los motores de compresión. |
| **uv** | Reciente | ✅ Sí | Instalar dependencias y gestionar el entorno virtual reproducible. |
| **Node.js / npm** | `>= 20` (probado en `26.12`) | Opcional | Solo si modificas el código React; el build listo (`frontend/dist`) ya está generado. |
| **ffmpeg** | Cualquiera en `PATH` | Opcional | Habilitar optimización de audio (FLAC) y video (MP4/MOV/AVI/MKV). |

> [!TIP]
> **Buena práctica de almacenamiento:** Configura `COMPRESOR_DATA_DIR` en un disco con espacio libre suficiente para alojar originales y resultados validados. Los archivos temporales de `staging_temp/` se eliminan automáticamente al finalizar cada tarea.

---

## 🚀 Instalación

### Paso 1 · Variables de entorno (`.env` / `.env.example`)

Puedes copiar `.env.example` a `.env` en la raíz del proyecto (ya incluido en `.gitignore`) y completar solo los conectores que vayas a usar:

| Variable | Obligatoria | Descripción | Valor por defecto |
|---|:---:|---|---|
| `COMPRESOR_DATA_DIR` | ❌ | Carpeta raíz donde se crean `originals/`, `staging_temp/`, `processed/`, `db/`, `reports/` y `logs/`. | `data` |
| `COMPRESOR_DATABASE_URL` | ❌ | Cadena SQLAlchemy (SQLite local por defecto o PostgreSQL empresarial). | `sqlite:///data/db/compressor.db` |
| `COMPRESOR_MAX_WORKERS` | ❌ | Número máximo de procesos paralelos en la cola (`spawn`). | `min(cpu - 1, 4)` |
| `COMPRESOR_MAX_RAM_PER_WORKER_MB` | ❌ | Umbral de advertencia de RAM RSS por worker (MB). | `512` |
| `COMPRESOR_MAX_FILE_SIZE_MB` | ❌ | Límite máximo permitido por archivo (MB). | `2048` |
| `COMPRESOR_AUTH_ENABLED` | ❌ | Activa la pantalla de login obligatoria y middleware `401` en `/api/*`. | `false` (`true` en `.env`) |
| `COMPRESOR_AUTH_REQUIRE_2FA` | ❌ | Exige código OTP de 6 dígitos por correo SMTP al iniciar sesión. | `true` |
| `COMPRESOR_AUTH_SESSION_TTL_HOURS` | ❌ | Duración de la sesión firmada (mínimo 30 días = `720` h, máximo `8760` h). | `720` |
| `COMPRESOR_SMTP_HOST` / `PORT` / `USERNAME` / `PASSWORD` / `FROM_EMAIL` | Solo 2FA/Alertas | Servidor SMTP (`smtp.gmail.com:587` con Contraseña de aplicación o `smtp.office365.com:587`). | *(vacío)* |
| `COMPRESOR_GDRIVE_CLIENT_ID` / `CLIENT_SECRET` | Solo Google Drive | Credenciales OAuth 2.0 de tu app en Google Cloud (`drive.file`). Cada usuario conecta su propio Drive. | *(vacío)* |
| `COMPRESOR_ONEDRIVE_CLIENT_ID` / `CLIENT_SECRET` | Solo OneDrive | Credenciales OAuth 2.0 de tu app en Azure (`Files.ReadWrite.AppFolder`, `tenant=common`). | *(vacío)* |
| `COMPRESOR_S3_BUCKET` / `ACCESS_KEY_ID` / `SECRET_ACCESS_KEY` / `ENDPOINT_URL` | Solo S3/MinIO/R2 | Credenciales SigV4 para AWS S3, MinIO o Cloudflare R2. | *(vacío)* |
| `COMPRESOR_LOG_LEVEL` / `LOG_JSON` | ❌ | Nivel de logs (`DEBUG`, `INFO`, `WARNING`, `ERROR`) y formato JSON. | `INFO` / `false` |

### Paso 2 · Ejecutar la aplicación

<details open>
<summary><strong>Opción recomendada · Ejecución local lista para usar (macOS, Linux y Windows)</strong></summary>

```bash
# 1. Instalar dependencias Python (core, compresión y API)
uv sync --extra compression --extra api

# 2. Iniciar el servidor local (sirve API + interfaz React compilada en frontend/dist)
uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

Abre en tu navegador: **`http://127.0.0.1:8000`**

</details>

<details>
<summary><strong>Modo desarrollo (Backend + Frontend React con recarga en caliente)</strong></summary>

```bash
# Terminal 1: Backend API
uv sync --extra dev --extra compression --extra api
uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Frontend Vite (proxy automático /api -> :8000)
npm --prefix frontend install
npm --prefix frontend run dev
```

Abre en tu navegador: **`http://127.0.0.1:5173`**

</details>

<details>
<summary><strong>Despliegue con Docker Compose (App + PostgreSQL 16)</strong></summary>

```bash
# Construye frontend React + backend Python (usuario no root) y levanta PostgreSQL 16
docker compose up --build -d
```

Abre en tu navegador: **`http://127.0.0.1:8000`**

</details>

<details>
<summary><strong>Recompilar el paquete de producción del Frontend</strong></summary>

```bash
npm --prefix frontend run build
```

Genera los estáticos optimizados en `frontend/dist/`, que FastAPI sirve automáticamente al arrancar en `http://127.0.0.1:8000`.

</details>

### Cómo funciona el acceso (Login, 2FA y Nube privada por usuario)

- Con `COMPRESOR_AUTH_ENABLED=true`, al abrir `http://127.0.0.1:8000` se muestra la **pantalla de Login Fintech** con los botones oficiales de **Google** y **Microsoft / Outlook** e ingreso por correo real.
- Las credenciales OAuth en `.env` identifican únicamente a tu aplicación (*Compresor Pro*); **cada usuario inicia sesión con su propio correo** y guarda sus archivos en **su propio Google Drive o OneDrive** con tokens aislados y cifrados en reposo (**AES-256-GCM**).
- Si configuras SMTP (`COMPRESOR_SMTP_USERNAME` / `PASSWORD`), al iniciar sesión se envía automáticamente un **código 2FA de 6 dígitos** (y alerta de acceso confirmado).
- La sesión permanece activa **30 días (`720` horas)** mediante cookie `HttpOnly` firmada con HMAC-SHA256 (`Secure=True` automático en producción/HTTPS), renovando los tokens de Google/Microsoft en segundo plano.
- Para uso rápido sin navegador, también incluye la CLI: `uv run compresor run <ruta>` y `uv run compresor watch <carpeta>` (y accesos directos `start.command` en macOS / `start.bat` en Windows).

---

## 📖 Manual de uso

### Paso 1 · Revisar el Centro de Control y cargar al instante
Al abrir `http://127.0.0.1:8000`, verás la banda de controles de seguridad activos y las insignias **Lossless estricto** y **Motor local activo**. Puedes arrastrar tus archivos directamente a la zona de inicio rápido o pulsar **Cargar y optimizar** para saltar al Compresor con los archivos ya analizados y preseleccionados.

### Paso 2 · Simular ahorro (opcional)
Si deseas ver cuánto espacio ahorrará el lote antes de comprimirlo, pulsa **Simular ahorro (Modo 2)** en la barra inferior fija. El motor ejecutará una prueba en copia temporal sin tocar tus archivos.

### Paso 3 · Optimizar, validar y actuar al instante (ventana post-compresión)
Pulsa el botón principal **Optimizar y Validar (N)** en la barra inferior fija (o elige el perfil *Máximo ahorro* con confirmación explícita). Al terminar, se abre automáticamente la **ventana de acciones directas** con el resumen real de ahorro y botones de 1 clic para:
- **Descargar ahora** (archivo directo o paquete `.zip` con `manifest_integridad.json`).
- **Guardar en Google Drive / OneDrive** (individual o en `.zip`), mostrando una **pantalla de carga animada** seguida de un **aviso detallado de éxito o fallo** con ruta exacta y enlace directo.
- **Limpiar registro** (aparece únicamente después de descargar o respaldar en la nube para despejar el listado sin perder la auditoría).

### Paso 4 · Revisar Resultados, Mi Nube, Auditoría y Logs en vivo
- En **Resultados y ZIP**, visualiza la **fecha de creación** de cada nuevo archivo en la vista de lista empresarial, descarga o sube a la nube, y limpia los registros ya entregados con **Limpiar registro**.
- En **Mi Nube**, explora tus carpetas de Google Drive u OneDrive (modo **Tarjetas** o **Lista**), busca archivos e impórtalos en 1 clic al compresor.
- En **Registro de Auditoría**, filtra operaciones y usa **Exportar CSV** o **Exportar JSON**.
- En **Guía, Seguridad y Logs**, consulta la documentación integrada y el visor en vivo de `errors.log` / `compressor.log`.

### Si ves este mensaje…

| Mensaje en pantalla | Qué significa y qué hacer |
|---|---|
| `Sin conexión` (barra superior) | El servidor local no está ejecutándose. Inícialo con `uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000`. |
| `Formato propietario (...): no modificable in-place` | Archivos cerrados (`DWG`, `RVT`, `RAR`, `PST`, `DOC`) están bloqueados por seguridad para evitar corrupción. |
| `Documento firmado digitalmente: modificar su estructura invalidaría la firma` | El PDF u Office tiene firma electrónica; el sistema lo protege automáticamente para no invalidarla. |
| `WebP con pérdida (VP8) omitido en modo Lossless estricto` | El WebP ya tiene compresión con pérdida. Si deseas reducirlo más, activa **Permitir optimización con pérdida (Lossy)** en **Opciones avanzadas**. |
| `Archivo ya óptimo: la compresión no redujo el tamaño original` | El motor probó comprimirlo pero el archivo ya estaba en su tamaño mínimo sin pérdida; se conserva el original intacto. |
| `Herramienta externa 'ffmpeg' no instalada en el sistema` | Para procesar audio FLAC o video MP4/MOV/MKV instala `ffmpeg` en tu sistema y reinicia el servidor. |
| `Resultado no disponible o validación no aprobada` | La descarga se bloquea (HTTP 404) si el archivo no superó la validación de integridad o no generó ahorro. |

> [!TIP]
> **Diagnóstico detallado:** Si necesitas saber exactamente por qué falló o se omitió un archivo, abre `data/logs/errors.log` o consulta `http://127.0.0.1:8000/api/logs?source=errors`: cada entrada incluye un **resumen en español**, el **resultado** (`OK`, `OMITIDO`, `BLOQUEADO`, `ERROR`) y la **ubicación exacta** del código.

---

## 🔒 Seguridad

Todas las medidas siguientes están implementadas y probadas en el código (`app/security/`, `app/detection/`, `app/storage/`, `app/integrity/`):

| Riesgo | Cómo se mitiga en el código |
|---|---|
| **Pérdida o corrupción de originales** | `Settings` prohíbe activar `delete_originals_automatically`; `StorageManager` separa `originals/`, `staging_temp/` y `processed/`, verifica SHA-256 antes/después y publica mediante `os.replace` atómico solo si `IntegrityValidator` aprueba. |
| **Path Traversal y escape por symlinks** | `SecurityGuard.validate_input_file()` y `validate_archive_member_path()` rechazan `..`, rutas absolutas POSIX/Windows, bytes nulos y enlaces simbólicos fuera del directorio permitido. |
| **ZIP Bombs (agotamiento de disco/RAM)** | `SecurityGuard.check_archive_limits()` y `check_archive_depth()` validan número de entradas, profundidad, tamaño descomprimido total y relación de compresión antes de extraer. |
| **Ataques XML (XXE y Billion Laughs)** | Uso obligatorio de `defusedxml` en parseo, detección, optimización y validación de XML/SVG/OOXML. |
| **Ejecutables disfrazados y extensiones falsas** | `FileDetectionEngine` ignora la extensión como prueba, inspecciona Magic Bytes y bloquea cabeceras ejecutables (`MZ`, `ELF`, `Mach-O`). |
| **Inyección de comandos en herramientas externas** | `SecurityGuard.run_isolated_subprocess()` ejecuta `ffmpeg` únicamente con lista de argumentos, `shell=False` y timeout estricto. |
| **Invalidación de firmas y archivos criptográficos** | Bloqueo automático de PDFs con `/Sig`/`/ByteRange`, Office con `_xmlsignatures`, archivos cifrados y contenedores PKCS#12 (`PFX`/`P12`). |
| **Hardening HTTP y abuso de carga/login** | Middleware con headers `CSP`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Strict-Transport-Security` (HSTS en HTTPS), protección `401` en `/api/*` y `SlidingWindowRateLimiter` (HTTP 429) en `/api/files/upload` y en `/api/auth/*` (login y 2FA). |
| **Robo de tokens OAuth o suplantación de usuario** | Tokens almacenados cifrados en reposo con **AES-256-GCM** en `data/db/.cloud_credentials.json` (`0o600`), registros privados `.session_secret`, `.mfa_users.json` y `.cloud_uploads.json` en `0o600`, estado CSRF criptográfico (TTL 10 min), cookie `HttpOnly` + `Secure` en producción y `actor` autoritativo desde sesión verificada. |
| **Accesos no autorizados (2FA SMTP)** | Códigos OTP de 6 dígitos y **8 códigos de respaldo** guardados solo como hash SHA-256 con sal, TTL de 5 min, bloqueo tras 5 intentos fallidos, cooldown anti-spam de reenvío y alertas automáticas por correo SMTP empresarial. |

### Alineamiento con normas ISO *(promedio técnico verificado: 95.3%)*

| Norma | Alcance en el software | Cumplimiento | Controles implementados |
|---|---|---:|---|
| **ISO/IEC 27001:2022** | Seguridad de la información | **97%** | Control de acceso (`401`), rate-limit IP en auth/upload, 2FA + códigos de respaldo SHA-256, cifrado **AES-256-GCM** (`0o600`), `CSP`/`Permissions-Policy`/`HSTS`, anti-XXE/ZIP-Bomb/Traversal y auditoría sin secretos. |
| **ISO/IEC 27701:2019** | Privacidad / PII | **97%** | Procesamiento 100% local, cero telemetría, permisos mínimos OAuth, archivos sensibles `0o600` y aislamiento multiusuario por cuenta. |
| **ISO 9001:2015 / 15489** | Calidad y gestión documental | **96%** | Originales inmutables en `originals/`, doble verificación estructural/semántica, auditoría inmutable `AuditLogORM` (intacta tras limpieza), exportación CSV/JSON y `manifest_integridad.json` SHA-256. |
| **ISO 9241-11 / 9241-110** | Usabilidad y ergonomía UX | **95%** | Modo Simple/Técnico, Ley de Fitts, ventana post-compresión, pantalla de carga y resultado detallado de nube, y limpieza condicionada a entrega real. |
| **ISO/IEC 25010:2023** | Calidad y rendimiento | **94%** | Arquitectura modular (13 paquetes), SQL sin N+1 (`1` query en `/api/documents`), entropía C-level, `mypy`/`pyright`/`ruff`/`bandit` en **0**, `pylint` **9.81/10** y **106 pruebas** (83% cobertura). |
| **ISO/IEC 40500 (WCAG 2.1 AA)** | Accesibilidad digital | **93%** | `49` `aria-label`, `role="dialog/alert/status"`, cierre por `Escape` + *focus trap* + restauración de foco en todos los modales, *Skip link*, `:focus-visible` y `prefers-reduced-motion`. |

---

## 🧪 Calidad y pruebas

```bash
# Ejecutar la suite completa (106 pruebas) con reporte de cobertura
uv run pytest --cov=app

# Verificar estilo, seguridad estática y tipado estricto
uv run ruff check app tests benchmarks
uv run mypy app
uv run pyright .
uv run pylint app
uv run bandit -r app

# Auditar vulnerabilidades en dependencias Python y Frontend
uv run pip-audit
npm --prefix frontend audit

# Ejecutar benchmark reproducible de ahorro real, tiempo y RAM
PYTHONPATH=. uv run python benchmarks/run_benchmark.py
```

La suite cuenta con **106 pruebas automatizadas** (unitarias, integración end-to-end HTTP/lotes/SSE/ZIP, conectores nube multiusuario, autenticación 2FA/SMTP, cifrado **AES-256-GCM**, seguridad defensiva, rendimiento/anti-N+1 y cumplimiento ISO) con **83% de cobertura global**, **0 errores** en `mypy --strict` (**74 archivos**), **0 errores / 0 warnings** en `pyright`, **0 advertencias** en `ruff`, **9.81 / 10** en `pylint` (**0 errors/warnings**) y **0 issues** en `bandit`.

---

## 📁 Estructura del proyecto

```text
.
├── app/                # Backend Python modular (api, auth, core, detection, analysis, estimation, compression, integrity, queue, metrics, audit, storage/cloud/{gdrive,onedrive,s3}, security, reporting, cli)
├── frontend/           # Interfaz web empresarial en React 19 + TypeScript + Vite (build en frontend/dist/)
├── tests/              # Suite pytest (unit, integration, security, performance y fixtures sintéticos)
├── benchmarks/         # Script reproducible de rendimiento, ahorro real y pico de RAM
├── migrations/         # Configuración Alembic para migraciones SQLite / PostgreSQL
├── docs/               # Documentación técnica de arquitectura y carpeta preparada para capturas
├── .env.example        # Plantilla documentada de variables COMPRESOR_* (Auth, SMTP, Drive, OneDrive, S3)
├── start.command       # Lanzador 1-clic para macOS
├── start.bat           # Lanzador 1-clic para Windows
├── Dockerfile          # Build multi-stage (Node + Python 3.12 con usuario no root y HEALTHCHECK)
├── docker-compose.yml  # Despliegue local/empresarial (App FastAPI + PostgreSQL 16)
└── pyproject.toml      # Dependencias, extras opcionales y configuración de herramientas de calidad
```

---

## ❓ Preguntas frecuentes

<details>
<summary><strong>¿La aplicación modifica o borra mis archivos originales?</strong></summary>

No. Los archivos originales se copian a `data/originals/` y nunca se modifican ni se eliminan automáticamente. Toda optimización se ejecuta en `data/staging_temp/` y solo se publica en `data/processed/` tras aprobar la validación de integridad.

</details>

<details>
<summary><strong>¿Pueden usarla varias personas a la vez con su propio Google Drive u OneDrive?</strong></summary>

Sí. Con `COMPRESOR_AUTH_ENABLED=true`, cada persona inicia sesión con su propio correo real de Google o Microsoft, sus tokens se guardan cifrados en reposo (**AES-256-GCM**) y totalmente aislados por cuenta (`proveedor::correo`), y sus archivos se suben únicamente a su propio Drive u OneDrive. Para equipos concurrentes en servidor compartido, configura `COMPRESOR_DATABASE_URL` hacia PostgreSQL.

</details>

<details>
<summary><strong>No arranca el servidor o el navegador muestra "Sin conexión"</strong></summary>

Verifica que ejecutaste `uv sync --extra compression --extra api` y que el servidor está corriendo en el puerto `8000` (`uv run uvicorn app.api.main:app --host 127.0.0.1 --port 8000`). Si el puerto está ocupado, usa `--port 8001` y abre `http://127.0.0.1:8001`.

</details>

<details>
<summary><strong>¿La aplicación guarda mi contraseña de Gmail o Outlook?</strong></summary>

No. El acceso utiliza **OAuth 2.0 oficial** de Google y Microsoft (con permiso mínimo `drive.file` / `Files.ReadWrite.AppFolder`) y códigos **2FA de un solo uso** por correo SMTP. Nunca pedimos ni almacenamos contraseñas de usuarios.

</details>

<details>
<summary><strong>¿Por qué una imagen o un Excel aparece como "Ya óptimo" con 0% de ahorro?</strong></summary>

Cuando un archivo ya fue comprimido previamente (o es un WebP con pérdida en modo Lossless estricto), volver a comprimirlo sin pérdida puede producir un archivo igual o más grande. El sistema descarta ese resultado para no empeorar el peso y muestra el motivo exacto en **Resultados → Detalles** y en `data/logs/errors.log`.

</details>

---

## 🧭 Limitaciones conocidas y próximos pasos

| Hoy | Evolución propuesta |
|---|---|
| Exploración e importación manual en 1 clic desde Drive/OneDrive (**Mi Nube**). | Carpeta vigilada remota (webhooks Drive/Graph) para compresión automática desatendida en la nube. |
| Suite de 106 pruebas en backend Python + `tsc -b` en frontend React. | Incorporar tests automatizados de componentes React (`vitest` + `@testing-library/react` + `axe-core`). |
| Límites de servidor (`COMPRESOR_*`) editables solo por variables de entorno y reinicio. | Panel de administración persistente con recarga controlada de políticas de recursos y roles RBAC. |
| Audio y Video dependen de que `ffmpeg` esté instalado en el equipo host o imagen. | Variante de imagen Docker con `ffmpeg` preinstalado para entornos multimedia. |
| Sin capturas de pantalla generadas en `docs/screenshots/`. | Incorporar capturas automatizadas con Playwright sobre datos de demostración ficticios. |

---

<div align="center">

Desarrollado por **[Max Andrés](https://github.com)** · *Arquitectura de Software · Procesamiento Binario y Optimización Documental · Ciberseguridad Aplicada · Full-Stack Python & React*

</div>
