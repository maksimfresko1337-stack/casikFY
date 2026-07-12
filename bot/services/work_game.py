"""Мини-игра «Работа / бизнес» — константы и логика."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

WORK_COOLDOWN_SEC = 24 * 3600


@dataclass(frozen=True)
class Job:
    level: int
    title: str
    earn_min: int
    earn_max: int
    hire_cost: int


@dataclass(frozen=True)
class Business:
    idx: int
    title: str
    price: int
    income_min: int
    income_max: int


JOBS: list[Job] = [
    Job(1, "Уборщик", 15_000, 30_000, 0),
    Job(2, "Шлюха", 45_000, 80_000, 80_000),
    Job(3, "Программист", 125_000, 245_555, 405_000),
    Job(4, "Геодезист", 300_000, 530_500, 1_900_000),
    Job(5, "Стример", 750_000, 1_000_000, 8_000_000),
    Job(6, "веб камщица(гуквикс)", 2_000_000, 8_000_000, 20_000_000),
    Job(7, ".", 20_000_000, 35_000_000, 100_000_000),
    Job(8, "Основатель чата", 75_000_000, 100_000_000, 500_000_000),
]

BUSINESS_SETS: list[list[Business]] = [
    [
        Business(0, "Завод Tesla", 200_000_000, 25_000_000, 45_000_000),
        Business(1, "Владелец GTA VI", 700_000_000, 100_000_000, 150_000_000),
        Business(2, "Компания NVIDIA", 2_000_000_000, 350_000_000, 600_000_000),
    ],
    [
        Business(0, "Завод CocaCola", 200_000_000, 25_000_000, 45_000_000),
        Business(1, "Владелец гуквикса", 700_000_000, 100_000_000, 150_000_000),
        Business(2, "Компания Евроопт", 2_000_000_000, 350_000_000, 600_000_000),
    ],
]


def fmt_money(amount: int) -> str:
    s = f"{amount:,}".replace(",", ".")
    return f"{s} ₽"


def fmt_usd(amount: float) -> str:
    if amount == int(amount):
        return f"{int(amount)} $"
    return f"{amount:.2f} $"


def job_by_level(level: int) -> Job:
    for j in JOBS:
        if j.level == level:
            return j
    return JOBS[0]


def job_label(job: Job) -> str:
    return f"{job.level} Lvl | {job.title}"


def business_tier_for_user(user_id: int) -> int:
    return user_id % len(BUSINESS_SETS)


def businesses_for_tier(tier: int) -> list[Business]:
    return BUSINESS_SETS[tier % len(BUSINESS_SETS)]


def owned_business(tier: int, business_idx: int | None) -> Business | None:
    if business_idx is None:
        return None
    for b in businesses_for_tier(tier):
        if b.idx == business_idx:
            return b
    return None


def roll_job_income(job: Job) -> int:
    return random.randint(job.earn_min, job.earn_max)


def roll_business_income(biz: Business) -> int:
    return random.randint(biz.income_min, biz.income_max)


def work_cooldown_left(last_work: float | None, cd_sec: int = WORK_COOLDOWN_SEC) -> int:
    if not last_work:
        return 0
    return max(0, int(cd_sec - (time.time() - last_work)))


def fmt_salary_range(job: Job) -> str:
    return f"{fmt_money(job.earn_min)}–{fmt_money(job.earn_max)}"


def fmt_hire_cost(job: Job) -> str:
    return "бесплатно" if job.hire_cost == 0 else fmt_money(job.hire_cost)


async def rate_history_chart_image(chat_id: int, history: list) -> bytes:
    import matplotlib
    matplotlib.use('Agg')
    fig, ax = matplotlib.pyplot.subplots(figsize=(10, 4))
    if history:
        times, rates = zip(*history)
        ax.plot(times, rates, marker='o', linewidth=2, markersize=3)
    ax.set_title('Курс $ (₽)')
    ax.set_xlabel('Время')
    ax.set_ylabel('₽/$')
    ax.grid(True, alpha=0.3)
    from io import BytesIO
    buf = BytesIO()
    fig.savefig(buf, format='png', dpi=100)
    buf.seek(0)
    return buf.read()


class RobberyPendingService:
    _pending_treasury: dict[tuple[int, int], dict] = {}
    _pending_pvp: dict[tuple[int, int], dict] = {}

    @classmethod
    def get_treasury(cls, key: tuple[int, int]) -> dict | None:
        return cls._pending_treasury.get(key)

    @classmethod
    def set_treasury(cls, key: tuple[int, int], value: dict) -> None:
        cls._pending_treasury[key] = value

    @classmethod
    def pop_treasury(cls, key: tuple[int, int]) -> dict | None:
        return cls._pending_treasury.pop(key, None)

    @classmethod
    def get_pvp(cls, key: tuple[int, int]) -> dict | None:
        return cls._pending_pvp.get(key)

    @classmethod
    def set_pvp(cls, key: tuple[int, int], value: dict) -> None:
        cls._pending_pvp[key] = value

    @classmethod
    def pop_pvp(cls, key: tuple[int, int]) -> dict | None:
        return cls._pending_pvp.pop(key, None)
