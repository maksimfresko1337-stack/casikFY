"""Сохранение контекста панели при сбросе FSM-состояния."""

from aiogram.fsm.context import FSMContext

PANEL_KEYS = ("admin_chat_id", "moder_chat_id", "dm_screen")


async def clear_input_state(state: FSMContext) -> None:
    """Сбросить только state, сохранив привязку к чату панели."""
    data = await state.get_data()
    kept = {k: data[k] for k in PANEL_KEYS if k in data}
    await state.set_state(None)
    await state.set_data(kept)
