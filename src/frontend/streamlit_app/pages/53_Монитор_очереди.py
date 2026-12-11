"""Queue Monitor — мониторинг очередей (Kafka/RabbitMQ/Redis Streams).

Отображает lag, размер очередей, DLQ-счётчики. Данные запрашиваются у
admin-эндпоинтов backend'а (`/api/v1/admin/queues/summary`).
"""

from __future__ import annotations

from typing import Any

import streamlit as st

from src.frontend.streamlit_app.api_clients import get_api_client
from src.frontend.streamlit_app.shared.components import (
    dataframe_view,
    metric_row,
    related_pages_footer,
    setup_page,
)

setup_page(layout="wide", initial_sidebar_state="expanded")
st.header(":inbox_tray: Монитор очередей")

client = get_api_client()
auto_refresh = st.toggle("Авто-обновление (10s)", value=False)


@st.fragment(run_every="10s")
def _render_queue_monitor() -> None:
    """Auto-refresh queue monitor fragment (Streamlit 1.33+ run_every)."""
    if not auto_refresh:
        st.caption("⏸ Авто-обновление отключено")
        return

    st.caption("Страница обновится автоматически")

    # Сводка очередей на сервере не реализована (ADR-0425) — показываем
    # честное состояние вместо swallowed 404.
    st.info(
        "Сводка очередей закрыта по решению владельца (2026-11-10): общей "
        "capability «метрики брокера» (Kafka/RabbitMQ) в коде нет, а брокер-агент "
        "— новая подсистема без потребителя. Доступен только NATS-специфичный "
        "`GET /api/v1/admin/nats/consumers`."
    )
    summary: dict[str, dict[str, Any]] = {}

    if not summary:
        st.info("Нет данных от backend. Проверьте регистрацию queue-адаптеров.")
    else:
        for broker_name, stats in summary.items():
            st.subheader(broker_name)
            metric_row(
                [
                    ("Topics", stats.get("topics", 0)),
                    ("Всего сообщений", stats.get("messages", 0)),
                    ("DLQ", stats.get("dlq", 0)),
                    ("Lag consumer'а", stats.get("lag", 0)),
                ]
            )

            topics = stats.get("topics_detail") or []
            if topics:
                dataframe_view(topics)


_render_queue_monitor()

related_pages_footer("53_Монитор_очереди")
