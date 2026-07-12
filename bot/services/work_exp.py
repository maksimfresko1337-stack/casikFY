"""Тихая система опыта для мини-игры «Р»."""


def exp_needed(level: int) -> int:
    """EXP, необходимый для перехода с текущего `level` на следующий.

    Для получения 2-го уровня нужно 20 EXP (``exp_needed(1) == 20``),
    далее требования растут линейно.
    """
    return 20 + (level - 1) * 20


def apply_level_up(exp: int, level: int) -> tuple[int, int]:
    while exp >= exp_needed(level):
        exp -= exp_needed(level)
        level += 1
    return exp, level


async def add_exp_silent(chat_id: int, user_id: int, amount: int = 1) -> None:
    from bot import database as db

    await db.work_add_exp(chat_id, user_id, amount)


async def add_exp_from_work(chat_id: int, user_id: int) -> None:
    await add_exp_silent(chat_id, user_id, 1)
