"""Generador de documentos sintéticos empresariales para pruebas (sin datos confidenciales)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import docx
import openpyxl
import pikepdf
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches


def create_unoptimized_png(path: Path, width: int = 320, height: int = 240) -> Path:
    """Genera un plano/logotipo sintético PNG con gradiente sin compresión (compress_level=0)."""
    img = Image.new("RGB", (width, height))
    pixels = img.load()
    assert pixels is not None
    for y in range(height):
        for x in range(width):
            pixels[x, y] = ((x * 2) % 256, (y * 2) % 256, ((x + y) // 2) % 256)
    draw = ImageDraw.Draw(img)
    margin = max(4, min(width, height) // 6)
    draw.rectangle(
        [margin, margin, width - margin, height - margin],
        outline=(30, 80, 160),
        width=3,
    )
    img.save(path, format="PNG", compress_level=0)
    return path


def create_architecture_tiff(path: Path) -> Path:
    """Genera un TIFF multipágina sin compresión (Arquitectura)."""
    img1 = Image.new("RGB", (200, 200), color=(240, 240, 245))
    img2 = Image.new("RGB", (200, 200), color=(220, 230, 240))
    img1.save(path, format="TIFF", save_all=True, append_images=[img2], compression="raw")
    return path


def create_finance_pdf(path: Path) -> Path:
    """Genera un PDF sintético de Finanzas con streams sin comprimir."""
    pdf = pikepdf.new()
    for page_num in range(1, 4):
        page = pikepdf.Page(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Page,
                MediaBox=[0, 0, 595, 842],
                Resources=pikepdf.Dictionary(),
            )
        )
        # Stream repetitivo sin compresión para simular reporte contable no optimizado
        lines = [
            f"BT /F1 12 Tf 50 {780 - i * 10} Td (Linea contable {page_num}-{i}) Tj ET"
            for i in range(60)
        ]
        content_bytes = ("\n".join(lines) + "\n").encode("ascii")
        page.obj["/Contents"] = pdf.make_stream(content_bytes)
        pdf.pages.append(page)

    pdf.save(
        path,
        compress_streams=False,
        object_stream_mode=pikepdf.ObjectStreamMode.disable,
    )
    pdf.close()
    return path


def create_finance_xlsx(path: Path) -> Path:
    """Genera un libro Excel sintético de Finanzas con varias hojas contables."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Balance_General"
    ws.append(["Cuenta", "Descripcion", "Debe", "Haber", "Saldo"])
    for idx in range(1, 201):
        ws.append(
            [f"100-{idx:04d}", f"Partida contable sintetica {idx}", idx * 10.5, 0.0, idx * 10.5]
        )

    ws2 = wb.create_sheet("Resumen")
    ws2.append(["Periodo", "Estado", "Total"])
    ws2.append(["2026-Q4", "Verificado", 211050.0])
    wb.save(path)
    return path


def create_hr_docx(path: Path, tmp_dir: Path) -> Path:
    """Genera un contrato sintético de RRHH (DOCX) con logotipo PNG sin optimizar."""
    logo = create_unoptimized_png(tmp_dir / "_logo_rrhh.png", width=240, height=120)
    doc = docx.Document()
    doc.add_heading("Contrato Laboral Sintetico - RRHH", level=1)
    for clause in range(1, 16):
        doc.add_paragraph(
            f"Clausula {clause}: Este es un texto sintetico de prueba para validacion documental "
            "del departamento de Recursos Humanos sin informacion confidencial."
        )
    doc.add_picture(str(logo), width=Inches(2.5))
    doc.save(str(path))
    return path


def create_admin_pptx(path: Path, tmp_dir: Path) -> Path:
    """Genera una presentación sintética de Administración (PPTX) con imagen PNG sin optimizar."""
    banner = create_unoptimized_png(tmp_dir / "_banner_admin.png", width=300, height=180)
    prs = Presentation()
    layout = prs.slide_layouts[5]
    for i in range(1, 4):
        slide = prs.slides.add_slide(layout)
        if slide.shapes.title is not None:
            slide.shapes.title.text = f"Informe Administrativo Trimestral - Slide {i}"
        slide.shapes.add_picture(str(banner), Inches(1), Inches(2), width=Inches(4))
    prs.save(str(path))
    return path


def create_admin_zip_stored(path: Path) -> Path:
    """Genera un paquete ZIP de Administración con entradas STORED sin comprimir."""
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(
            "reporte_admin.csv",
            ("departamento,presupuesto,ejecutado\nAdministracion,50000,42000\n" * 400).encode(
                "utf-8"
            ),
        )
        zf.writestr(
            "notas.txt",
            ("Documento sintetico administrativo de prueba.\n" * 300).encode("utf-8"),
        )
    return path


def create_admin_json(path: Path) -> Path:
    """Genera un JSON indentado de Administración."""
    data = {
        "departamento": "Administracion",
        "registros": [{"id": i, "codigo": f"ADM-{i:04d}", "activo": True} for i in range(80)],
    }
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")
    return path
