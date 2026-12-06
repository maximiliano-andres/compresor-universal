"""Clase base abstracta para los adaptadores de compresión por formato."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.core.models import CompressionRequest, CompressionResult


class BaseCompressorAdapter(ABC):
    """Interfaz común para motores de compresión independientes por categoría."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Nombre único y descriptivo del adaptador."""

    @property
    @abstractmethod
    def supported_formats(self) -> frozenset[str]:
        """Conjunto de identificadores de formato soportados."""

    @abstractmethod
    def compress(self, request: CompressionRequest) -> CompressionResult:
        """Ejecuta la compresión leyendo ``input_path`` y escribiendo en ``output_path``.

        Nunca debe modificar ``request.input_path``.
        """
