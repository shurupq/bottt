import asyncio
import math
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import database as db
from schedule import MATCHES_2026_2027

TOKEN = os.getenv("BOT_TOKEN")
TZ = ZoneInfo("Asia/Novosibirsk")

bot = Bot(token=TOKEN)
dp = Dispatcher()
scheduler = AsyncIOScheduler(timezone=TZ)


# --- Состояния для ввода отжиманий ---
class PushupState(StatesGroup):
    waiting_for_count = State()


# --- Клавиатуры ---
main_kb = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="💪 Аджухманя"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="📈 Прогрессия"), KeyboardButton(text="🏀 Ближайшие 3 игры")]
    ],
    resize_keyboard=True
)

cancel_kb = ReplyKeyboardMarkup(
    keyboard=[[KeyboardButton(text="❌ Отмена")]],
    resize_keyboard=True
)


# --- Напоминание об отжиманиях в 19:00 НСК ---
async def send_pushup_reminder():
    users = db.get_all_users()
    text = (
        "⏰ <b>19:00 по Новосибирску — время анжуманя!</b>\n\n"
        "Делай подход и жми кнопку <b>«💪 Аджухманя»</b>, чтобы записать результат в общую копилку."
    )
    for user_id in users:
        try:
            await bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
        except Exception as e:
            print(f"Ошибка отправки напоминания {user_id}: {e}")


# --- Вечерняя проверка в 23:59 НСК ---
async def send_late_night_shame():
    users = db.get_all_users()
    for user_id in users:
        try:
            today_total = db.get_user_today_total(user_id)
            if today_total <= 10:
                await bot.send_message(
                    chat_id=user_id,
                    text="Боже девочка, упал отжался (санек ето для тебя ток)"
                )
        except Exception as e:
            print(f"Ошибка вечерней проверки {user_id}: {e}")


# --- Напоминание о матче за 15 минут ---
async def send_match_reminder(teams: str, location: str, match_time_str: str):
    users = db.get_all_users()
    text = (
        f"🏀 <b>Скоро баскетбол! Через 15 минут начало матча:</b>\n\n"
        f"🔥 <b>{teams}</b>\n"
        f"📍 Место: {location}\n"
        f"⏰ Начало в {match_time_str} (НСК)"
    )
    for user_id in users:
        try:
            await bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
        except Exception as e:
            print(f"Ошибка отправки матча {user_id}: {e}")


# --- Настройка всех таймеров ---
def setup_scheduler():
    # 1. Ежедневное напоминание об отжиманиях в 19:00 НСК
    scheduler.add_job(
        send_pushup_reminder,
        trigger="cron",
        hour=19,
        minute=0
    )

    # 2. Ежедневная проверка в 23:59 НСК (если <= 10 отжиманий)
    scheduler.add_job(
        send_late_night_shame,
        trigger="cron",
        hour=23,
        minute=59
    )

    # 3. Напоминания о матчах БК Новосибирск за 15 минут
    now = datetime.now(TZ)
    scheduled_count = 0
    for date_str, teams, location, is_tbd in MATCHES_2026_2027:
        match_dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        notify_dt = match_dt - timedelta(minutes=15)

        if notify_dt > now:
            scheduler.add_job(
                send_match_reminder,
                trigger="date",
                run_date=notify_dt,
                args=[teams, location, match_dt.strftime("%H:%M")],
            )
            scheduled_count += 1

    print(f"Запланировано матчей: {scheduled_count} | Будильники 19:00 и 23:59 НСК активны.")


# --- Команда /start ---
@dp.message(CommandStart())
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    db.register_user(message.from_user.id, message.from_user.first_name)
    await message.answer(
        f"Привет, {message.from_user.first_name}! Ты в системе.\n"
        f"Каждый день в 19:00 я буду напоминать про анжуманя, а перед играми БК «Новосибирск» пришлю уведомление за 15 минут.",
        reply_markup=main_kb
    )


# --- Нажатие кнопки "Аджухманя" ---
@dp.message(F.text == "💪 Аджухманя")
async def start_pushups(message: types.Message, state: FSMContext):
    db.register_user(message.from_user.id, message.from_user.first_name)
    await state.set_state(PushupState.waiting_for_count)
    await message.answer(
        "Сколько отжиманий сделал? Введи просто число:",
        reply_markup=cancel_kb
    )


# --- Отмена ввода ---
@dp.message(PushupState.waiting_for_count, F.text == "❌ Отмена")
async def cancel_pushups(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer("Запись отменена.", reply_markup=main_kb)


# --- Получение числа отжиманий ---
@dp.message(PushupState.waiting_for_count)
async def process_pushups_count(message: types.Message, state: FSMContext):
    text = message.text.strip()
    if not text.isdigit() or int(text) <= 0 or int(text) > 2000:
        await message.answer("Пожалуйста, введи нормальное положительное число (например: 35):")
        return

    count = int(text)
    db.add_pushups(message.from_user.id, count)
    await state.clear()
    await message.answer(
        f"✅ Записал <b>{count}</b> отжиманий в твою статистику! Красава!",
        parse_mode="HTML",
        reply_markup=main_kb
    )


# --- Нажатие кнопки "Прогрессия" ---
@dp.message(F.text == "📈 Прогрессия")
async def show_progression(message: types.Message):
    db.register_user(message.from_user.id, message.from_user.first_name)
    data = db.get_user_progression_data(message.from_user.id)
    past_days = data["past_days"]
    today_done = data["today_done"]

    # Если истории еще нет — задаем безопасную стартовую базу
    if not past_days:
        target = 30
        phase = "Стартовая адаптация (нет истории за прошлые дни)"
        avg_daily = 0
    else:
        # Считаем средний объем за активные дни (Acute Workload)
        totals = [int(row[1]) for row in past_days]
        avg_daily = sum(totals) / len(totals)

        # Проверяем, сколько дней подряд пользователь тренировался без перерыва
        today_date = datetime.now(TZ).date()
        streak = 0
        for idx, (day_val, _) in enumerate(past_days):
            expected_day = today_date - timedelta(days=idx + 1)
            if day_val == expected_day:
                streak += 1
            else:
                break

        # Если 6+ дней подряд без отдыха — назначаем разгрузочный день (Делоад 65% для суперкомпенсации)
        if streak >= 6:
            target = max(15, math.ceil(avg_daily * 0.65))
            phase = f"Разгрузочный день (Делоад) — {streak} дн. подряд без отдыха"
        else:
            # Правило прогрессивной перегрузки (+8% к среднему дневному объему за последние 2 недели)
            target = max(15, math.ceil(avg_daily * 1.08))
            phase = "Прогрессивная перегрузка (+8% к среднему объему)"

    # Разбиваем цель на 3–4 рабочих подхода для удобства выполнения
    sets_count = 3 if target <= 45 else 4
    per_set = math.ceil(target / sets_count)
    remaining = max(0, target - today_done)

    status_line = (
        f"🔥 <b>Дневная норма выполнена!</b> (Сделано: {today_done} из {target})"
        if remaining == 0
        else f"⏳ Осталось добить сегодня: <b>{remaining}</b> (сделано: {today_done})"
    )

    msg = (
        f"📈 <b>План прогрессии на сегодня ({message.from_user.first_name}):</b>\n\n"
        f"🎯 Цель на день: <b>{target} отжиманий</b>\n"
        f"🔄 Рекомендуемая разбивка: <b>{sets_count} подхода по ~{per_set} повт.</b> (отдых 1.5–2 мин)\n"
        f"⚙️ Фаза цикла: <i>{phase}</i>\n"
        f"📊 Твой средний объем за 14 дн.: <b>{round(avg_daily, 1)}</b> в день\n\n"
        f"{status_line}"
    )
    await message.answer(msg, parse_mode="HTML")


# --- Нажатие кнопки "Статистика" ---
@dp.message(F.text == "📊 Статистика")
async def show_stats(message: types.Message):
    db.register_user(message.from_user.id, message.from_user.first_name)
    stats = db.get_stats()

    def format_block(title: str, rows: list) -> str:
        lines = [f"<b>{title}:</b>"]
        if not rows:
            lines.append("  Пока нет данных")
        else:
            for name, total in rows:
                lines.append(f"  • {name}: <b>{total}</b>")
        return "\n".join(lines)

    msg = (
        "📊 <b>Общая статистика анжуманя:</b>\n\n"
        f"{format_block('Сегодня', stats['today'])}\n\n"
        f"{format_block('За последние 7 дней', stats['week'])}\n\n"
        f"{format_block('За последние 30 дней', stats['month'])}\n\n"
        f"{format_block('За всё время', stats['all'])}"
    )
    await message.answer(msg, parse_mode="HTML")


# --- Нажатие кнопки "Ближайшие 3 игры" ---
@dp.message(F.text == "🏀 Ближайшие 3 игры")
async def show_next_matches(message: types.Message):
    db.register_user(message.from_user.id, message.from_user.first_name)
    now = datetime.now(TZ)
    upcoming = []

    for date_str, teams, location, is_tbd in MATCHES_2026_2027:
        match_dt = datetime.strptime(date_str, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
        if match_dt > now:
            upcoming.append((match_dt, teams, location, is_tbd))

    if not upcoming:
        await message.answer("В регулярном чемпионате запланированных игр больше нет!")
        return

    response_lines = ["🏀 <b>Ближайшие матчи БК «Новосибирск»:</b>\n"]
    for match_dt, teams, location, is_tbd in upcoming[:3]:
        formatted_date = match_dt.strftime("%d.%m.%Y в %H:%M")
        tbd_note = " <i>(время уточняется)</i>" if is_tbd else ""
        response_lines.append(
            f"📅 <b>{formatted_date}</b> (НСК){tbd_note}\n"
            f"🆚 {teams}\n"
            f"📍 {location}\n"
        )

    await message.answer("\n".join(response_lines), parse_mode="HTML")


async def main():
    db.init_db()
    setup_scheduler()
    scheduler.start()
    print("Бот полностью готов к работе!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
