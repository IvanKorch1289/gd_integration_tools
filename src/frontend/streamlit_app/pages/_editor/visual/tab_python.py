"""Рендерит вкладку Python с кодом Pipeline, сгенерированным из YAML.

:func:`render_python_tab` парсит ``st.session_state.yaml`` (``try_load``)
и выводит результат ``Pipeline.to_python()``; при ошибке парсинга вместо
кода показывает сообщение и подсказку исправить YAML.
"""

from __future__ import annotations

import streamlit as st

from src.frontend.streamlit_app.pages._editor.yaml_sync import try_load


def render_python_tab() -> None:
    """Render Python tab: YAML → Python source code."""
    pipeline, err = try_load(st.session_state.yaml)
    if err:
        st.error(f"Невалидный YAML: {err}")
        st.caption("Исправьте YAML — Python-код сгенерируется автоматически.")
    else:
        st.code(pipeline.to_python(), language="python")  # type: ignore[union-attr]
        st.caption(
            "Round-trip: этот код, выполненный в Python, создаёт идентичный "
            "Pipeline через RouteBuilder."
        )
