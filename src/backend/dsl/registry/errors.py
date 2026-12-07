"""Исключения для ProcessorRegistry.

См. ``processor.py``.
"""

from __future__ import annotations


class ProcessorRegistryError(Exception):
    """Базовое исключение реестра процессоров."""


class ProcessorConflictError(ProcessorRegistryError):
    """Регистрируемое имя занято и не предоставлен ``replaces=``-явный override.

    Возникает, если плагин пытается зарегистрировать процессор под уже
    использованным namespace:name без явного указания, что замещается
    существующая регистрация.
    """


class CapabilityDeniedError(ProcessorRegistryError):
    """Плагин обращается к ресурсу/возможности, не указанной в ``plugin.toml``.

    Используется capability-gate:
    * ``processor.override.<name>`` — для замещения встроенного процессора.
    * ``function.call.<module>`` — для разрешения вызова модуля через
      ``call_function('module:fn')``.
    * ``settings.read.<scope>`` — для чтения настроек через ``get_setting()``.
    """


class ProcessorNotFoundError(ProcessorRegistryError, KeyError):
    """Запрошен процессор, не зарегистрированный в реестре."""
