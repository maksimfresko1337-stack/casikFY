import datetime
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image, ImageDraw, ImageFont

from bot import database as db


def _font(size: int):
    candidates = [
        "arial.ttf",
        "Arial.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _draw_centered(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, font, fill: str) -> None:
    x, y = xy
    if hasattr(draw, "textbbox"):
        bbox = draw.textbbox((0, 0), text, font=font)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((x - w // 2, y - h // 2), text, fill=fill, font=font)
    else:
        draw.text((x, y), text, fill=fill, font=font, anchor="mm")


async def daily_count_image(chat_id: int) -> bytes:
    rows = await db.get_daily_counts(chat_id, 2)
    today_key = datetime.date.today().strftime("%Y-%m-%d")
    today_n = 0
    yest_n = 0
    if rows:
        today_n = rows[-1][1]
        if len(rows) >= 2:
            yest_n = rows[-2][1]
        today_key = rows[-1][0]

    img = Image.new("RGB", (800, 420), "#f8f9fa")
    draw = ImageDraw.Draw(img)
    big = _font(80)
    mid = _font(32)
    small = _font(22)
    title = _font(26)

    _draw_centered(draw, (400, 175), str(today_n), big, "#1a1a2e")
    _draw_centered(draw, (400, 255), "сообщений за сегодня", mid, "#333")
    _draw_centered(draw, (400, 50), f"Статистика чата · {today_key}", title, "#555")
    draw.text((48, 330), f"Вчера: {yest_n}", fill="#666", font=small)
    if yest_n and today_n:
        diff = today_n - yest_n
        sign = "+" if diff > 0 else ""
        draw.text((48, 360), f"Изменение: {sign}{diff}", fill="#666", font=small)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def week_chart_image(chat_id: int) -> bytes:
    data = await db.get_daily_counts(chat_id, 7)
    if not data:
        data = [(datetime.date.today().strftime("%Y-%m-%d"), 0)]
    days = [d[5:] for d, _ in data]
    vals = [c for _, c in data]

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar(days, vals, color="#4a90d9")
    ax.set_title("Активность за неделю")
    ax.set_ylabel("Сообщения")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


async def join_leave_chart(chat_id: int) -> bytes:
    today = datetime.date.today().strftime("%Y-%m-%d")
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    tj, tl = await db.get_join_leave(chat_id, today)
    yj, yl = await db.get_join_leave(chat_id, yesterday)

    fig, ax = plt.subplots(figsize=(8, 4))
    x = ["Вчера", "Сегодня"]
    joined = [yj, tj]
    left = [yl, tl]
    ax.bar([i - 0.2 for i in range(2)], joined, width=0.35, label="Вошли", color="green")
    ax.bar([i + 0.2 for i in range(2)], left, width=0.35, label="Вышли", color="red")
    ax.set_xticks(range(2))
    ax.set_xticklabels(x)
    ax.legend()
    ax.set_title("Вход / выход из чата")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


async def user_stats_chart(chat_id: int, user_id: int) -> bytes:
    data = await db.get_daily_counts(chat_id, 7)
    days = [d[5:] for d, _ in data] if data else ["—"]
    vals = [c for _, c in data] if data else [0]
    fig, ax = plt.subplots(figsize=(6, 3))
    ax.plot(days, vals, marker="o")
    ax.set_title("Актив чата (7 дней)")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


async def user_activity_chart(chat_id: int, user_id: int) -> bytes:
    data = await db.get_user_daily_counts(chat_id, user_id, 7)
    days = [d[5:] for d, _ in data] if data else ["—"]
    vals = [c for _, c in data] if data else [0]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar(days, vals, color="#2ecc71")
    ax.set_title("Ваш актив — сообщения за 7 дней")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.read()
