Сообщения
я
(без темы)

Прикрепленный
файл:
bot.py
я
(без темы)
- https: // github.com / Polina - Novichkova / shorthak.git

13: 41
Занято
7 % от
15
ГБ
Условия
использования · Конфиденциальность · Правила
программы
Последние
действия
в
аккаунте: 4
минуты
назад
Открыто
в
другом
месте · Подробные
сведения
import os
import logging
import re
import openai
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery

load_dotenv()

# ========== ПРОВЕРКА ТОКЕНОВ ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

openai.api_key = OPENAI_API_KEY
storage = MemoryStorage()
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=storage)
logging.basicConfig(level=logging.INFO)


# ========== FSM СОСТОЯНИЯ ==========
class GameState(StatesGroup):
    choosing_direction = State()
    choosing_game = State()
    game_active = State()
    guardian_index = State()
    dragon_hackathons = State()
    dragon_internships = State()
    quiz_active = State()
    quiz_question_index = State()
    quiz_score = State()
    quiz_waiting_answer = State()


# ========== ИГРОВЫЕ ДАННЫЕ ==========
GUARDIANS = [
    {"name": "Стражник Python", "language": "Python",
     "task": "Напиши функцию, которая принимает список чисел и возвращает сумму всех четных чисел",
     "example": "Пример: [1,2,3,4] -> 6"},
    {"name": "Стражник C++", "language": "C++",
     "task": "Напиши программу на C++, которая выводит числа от 1 до 10, но вместо чисел, кратных 3, выводит 'Fizz'",
     "example": "Пример вывода: 1, 2, Fizz, 4, 5, Fizz, 7, 8, Fizz, 10"},
    {"name": "Стражник JavaScript", "language": "JavaScript",
     "task": "Напиши функцию на JavaScript, которая проверяет, является ли строка палиндромом",
     "example": "Пример: 'казак' -> true, 'привет' -> false"}
]

# ========== ВОПРОСЫ ДЛЯ ВИКТОРИНЫ (ТОЛЬКО 7 ВОПРОСОВ) ==========
QUIZ_QUESTIONS = [
    {
        "question": "❓ Вопрос 1 (100 баллов):\nПриходилось ли вам работать с \"легаси кодом\" (старым, плохим кодом)? Расскажите подробно о вашем опыте.",
        "points": 100
    },
    {
        "question": "❓ Вопрос 2 (200 баллов):\nБыл ли у вас случай, когда вы не успевали к дедлайну? Как вы вышли из ситуации? Опишите подробно.",
        "points": 200
    },
    {
        "question": "❓ Вопрос 3 (300 баллов):\nРасскажите о самом сложном баге, который вам пришлось исправлять. Как вы нашли и починили?",
        "points": 300
    },
    {
        "question": "❓ Вопрос 4 (400 баллов):\nРасскажите о самом сложном проекте / задаче в вашей практике. Что делали?",
        "points": 400
    },
    {
        "question": "❓ Вопрос 5 (500 баллов):\nПриходилось ли вам переписывать чужой код, который был ужасен? Как вы убедили команду/начальника, что это нужно?",
        "points": 500
    },
    {
        "question": "❓ Вопрос 6 (600 баллов):\nРасскажите о конфликте с коллегой или руководителем. Чем всё кончилось?",
        "points": 600
    },
    {
        "question": "❓ Вопрос 7 (700 баллов):\nЕсли бы вы сейчас могли вернуться в свой самый провальный проект (или момент с дедлайном) — что бы вы сделали иначе? Чему вы научились?",
        "points": 700
    }
]

MAX_TOTAL_SCORE = 2800  # 100+200+300+400+500+600+700
PASSING_SCORE = 1000  # Проходной балл


# ========== КЛАВИАТУРЫ ==========
def get_direction_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💻 IT-стажировка", callback_data="direction_it")],
        [InlineKeyboardButton(text="📦 Магазин/Склад", callback_data="direction_shop")]
    ])
    return keyboard


def get_games_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎮 Испытание трёх стражников", callback_data="game_guardians")],
        [InlineKeyboardButton(text="🐉 Битва с драконом", callback_data="game_dragon")],
        [InlineKeyboardButton(text="📝 IT-Викторина (ИИ-оценка)", callback_data="game_quiz")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_quiz_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Выйти в главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_quiz_result_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Пройти викторину заново", callback_data="restart_quiz")],
        [InlineKeyboardButton(text="🎮 Другие игры", callback_data="back_to_games")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_dragon_game_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Выйти в главное меню", callback_data="main_menu")],
        [InlineKeyboardButton(text="🔄 Начать заново", callback_data="restart_dragon")]
    ])
    return keyboard


def get_dragon_result_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🐉 Сразиться снова", callback_data="restart_dragon")],
        [InlineKeyboardButton(text="🎮 Другие игры", callback_data="back_to_games")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_game_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Выйти в главное меню", callback_data="main_menu")],
        [InlineKeyboardButton(text="🔄 Перезапустить игру", callback_data="restart_game")]
    ])
    return keyboard


def get_restart_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Пройти заново", callback_data="restart_game")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
async def ask_gpt(prompt: str, language: str) -> str:
    """Запрос к GPT для проверки кода"""
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system",
                 "content": f"Ты проверяешь код на языке {language}. Если код верен и соответствует заданию — напиши только слово ПРАВИЛЬНО. Если есть ошибка — объясни кратко, дружелюбно."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=300
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"Ошибка ИИ: {e}"


async def evaluate_answer(question: str, answer: str, max_points: int) -> tuple:
    """Оценка ответа через нейросеть"""
    try:
        prompt = f"""
Вопрос: {question}

Ответ кандидата: {answer}

Оцени ответ по критериям (каждый от 0 до 10):
1. Полнота и развернутость
2. Конкретные примеры
3. Честность и самоанализ
4. Профессионализм

Правила:
- Если ответ пустой или "не знаю" -> 0 баллов
- Если короткий ответ (<20 слов) -> максимум 30% баллов
- Хороший развернутый ответ с примерами -> до 100% баллов

Максимум баллов за вопрос: {max_points}

Формат ответа (строго):
БАЛЛЫ: X
ПОЧЕМУ: краткое объяснение

Где X - число от 0 до {max_points}
"""
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=200
        )

        result = response.choices[0].message.content.strip()

        # Парсим ответ
        score_match = re.search(r'БАЛЛЫ:\s*(\d+)', result)
        earned_points = int(score_match.group(1)) if score_match else 0

        reason_match = re.search(r'ПОЧЕМУ:\s*(.+?)(?:\n|$)', result, re.DOTALL)
        reason = reason_match.group(1).strip() if reason_match else "Оценка получена"

        # Ограничиваем баллы
        earned_points = min(earned_points, max_points)

        return earned_points, reason

    except Exception as e:
        print(f"Ошибка оценки: {e}")
        return max_points // 2, "Техническая ошибка, начислено 50% баллов"


async def go_to_main_menu(state: FSMContext, message_or_callback):
    """Возврат в главное меню"""
    await state.set_state(GameState.choosing_direction)
    await state.clear()

    if isinstance(message_or_callback, CallbackQuery):
        await message_or_callback.message.edit_text(
            "🏠 Главное меню\n\n👋 Привет! Я помогу тебе пройти собеседование на стажировку!\n\nВыбери направление:",
            reply_markup=get_direction_keyboard()
        )
        await message_or_callback.answer()
    else:
        await message_or_callback.answer(
            "🏠 Главное меню\n\n👋 Привет! Я помогу тебе пройти собеседование на стажировку!\n\nВыбери направление:",
            reply_markup=get_direction_keyboard()
        )


# ========== СТАРТ ==========
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    await state.set_state(GameState.choosing_direction)
    await message.answer(
        "👋 Привет! Я помогу тебе пройти собеседование на стажировку!\n\nВыбери направление:",
        reply_markup=get_direction_keyboard()
    )


# ========== ВЫБОР НАПРАВЛЕНИЯ ==========
@dp.callback_query(lambda c: c.data.startswith("direction_"))
async def process_direction(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if callback.data == "direction_it":
        await state.update_data(direction="it")
        await state.set_state(GameState.choosing_game)
        await callback.message.edit_text(
            "🔥 Ты выбрал IT-стажировку!\n\n📚 Доступные игры для подготовки:\nВыбери игру:",
            reply_markup=get_games_keyboard()
        )
    elif callback.data == "direction_shop":
        await callback.message.edit_text(
            "📦 Вакансия магазин/склад\n\nК сожалению, эта программа подготовки пока в разработке.\nПопробуй IT-стажировку! 🚀",
            reply_markup=get_direction_keyboard()
        )


# ========== ВЫБОР ИГР ==========
@dp.callback_query(lambda c: c.data.startswith("game_") or c.data == "back_to_games")
async def process_game_choice(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if callback.data == "game_guardians":
        await state.set_state(GameState.game_active)
        await state.update_data(guardian_idx=0)
        guardian = GUARDIANS[0]
        await callback.message.edit_text(
            f"🎮 Начинаем испытание трёх стражников!\n\n🔷 Первый стражник: {guardian['name']}\n📌 Язык: {guardian['language']}\n📝 Задание: {guardian['task']}\n💡 {guardian['example']}\n\n✏️ Напиши код в ответ:",
            reply_markup=get_game_keyboard()
        )

    elif callback.data == "game_dragon":
        await state.set_state(GameState.dragon_hackathons)
        await callback.message.edit_text(
            "🐉 **БИТВА С ДРАКОНОМ** 🔥\n\nПеред тобой огромный огнедышащий дракон!\n🐲 **Здоровье дракона: 100 HP**\n\n⚔️ Формула урона: Хакатоны × 2 + Стажировки × 3\n\n💬 Сколько хакатонов ты посетил? (напиши число)",
            reply_markup=get_dragon_game_keyboard()
        )

    elif callback.data == "game_quiz":
        await state.set_state(GameState.quiz_waiting_answer)
        await state.update_data(quiz_score=0, quiz_question_index=0)
        await callback.message.edit_text(
            "📝 **IT-ВИКТОРИНА** 🧠\n\n"
            "Я задам 7 вопросов о твоём опыте в IT.\n"
            "Каждый ответ оценит нейросеть и начислит баллы.\n\n"
            f"💰 Всего баллов: {MAX_TOTAL_SCORE}\n"
            f"🎯 Проходной балл: {PASSING_SCORE}\n"
            f"📊 Вопросов: {len(QUIZ_QUESTIONS)}\n\n"
            f"🔹 **Первый вопрос:**\n{QUIZ_QUESTIONS[0]['question']}\n\n"
            "✏️ Напишите ваш ответ:",
            reply_markup=get_quiz_keyboard()
        )

    elif callback.data == "back_to_games":
        await state.set_state(GameState.choosing_game)
        await callback.message.edit_text("🎮 Выбери игру:", reply_markup=get_games_keyboard())


# ========== ИГРА С ДРАКОНОМ ==========
@dp.message(GameState.dragon_hackathons)
async def dragon_ask_hackathons(message: Message, state: FSMContext):
    try:
        hackathons = int(message.text.strip())
        if hackathons < 0:
            await message.answer("❌ Количество не может быть отрицательным! Введи положительное число:")
            return
        await state.update_data(hackathons=hackathons)
        await state.set_state(GameState.dragon_internships)
        await message.answer(
            f"✅ {hackathons} хакатонов записано!\n\n💬 Сколько стажировок ты прошёл? (напиши число)",
            reply_markup=get_dragon_game_keyboard()
        )
    except ValueError:
        await message.answer("❌ Пожалуйста, введи число! Сколько хакатонов ты посетил?")


@dp.message(GameState.dragon_internships)
async def dragon_ask_internships(message: Message, state: FSMContext):
    try:
        internships = int(message.text.strip())
        if internships < 0:
            await message.answer("❌ Количество не может быть отрицательным! Введи положительное число:")
            return

        data = await state.get_data()
        hackathons = data.get("hackathons", 0)

        arrows = (hackathons * 2) + (internships * 3)
        dragon_hp = 100

        if arrows >= 100:
            result_text = (
                f"✨ **ПОБЕДА!** ✨\n\n"
                f"📊 Твои показатели:\n"
                f"• Хакатоны: {hackathons} → {hackathons * 2} урона\n"
                f"• Стажировки: {internships} → {internships * 3} урона\n"
                f"🏹 Общий урон: {arrows}\n"
                f"🐲 Здоровье дракона: 100 HP\n\n"
                f"🔥 Дракон повержен! Ты принят на IT-стажировку! 🎉"
            )
        else:
            result_text = (
                f"💔 **ПОРАЖЕНИЕ...** 💔\n\n"
                f"📊 Твои показатели:\n"
                f"• Хакатоны: {hackathons} → {hackathons * 2} урона\n"
                f"• Стажировки: {internships} → {internships * 3} урона\n"
                f"🏹 Общий урон: {arrows}\n"
                f"🐲 Здоровье дракона: 100 HP\n"
                f"💔 Осталось здоровья: {100 - arrows} HP\n\n"
                f"😢 Дракон сжёг твой код... Попробуй набраться опыта и сразиться снова!"
            )

        await message.answer(result_text, reply_markup=get_dragon_result_keyboard())
        await state.set_state(GameState.choosing_game)
    except ValueError:
        await message.answer("❌ Пожалуйста, введи число! Сколько стажировок ты прошёл?")


# ========== ВИКТОРИНА - ОБРАБОТКА ОТВЕТОВ ==========
@dp.message(GameState.quiz_waiting_answer)
async def process_quiz_answer(message: Message, state: FSMContext):
    answer = message.text.strip()

    if answer.startswith('/'):
        return

    data = await state.get_data()
    current_index = data.get("quiz_question_index", 0)
    total_score = data.get("quiz_score", 0)

    if current_index >= len(QUIZ_QUESTIONS):
        await finish_quiz(message, state, total_score)
        return

    question_data = QUIZ_QUESTIONS[current_index]
    question_text = question_data["question"]
    max_points = question_data["points"]

    # Отправляем уведомление о проверке
    checking_msg = await message.answer(
        f"🤖 Нейросеть оценивает ваш ответ... (Вопрос {current_index + 1}/{len(QUIZ_QUESTIONS)})")

    # Получаем оценку от нейросети
    earned_points, feedback = await evaluate_answer(question_text, answer, max_points)

    await checking_msg.delete()

    # Обновляем счет
    total_score += earned_points
    await state.update_data(quiz_score=total_score, quiz_question_index=current_index + 1)

    # Отправляем результат
    await message.answer(
        f"📊 **Результат вопроса {current_index + 1}:**\n"
        f"💰 Максимум: {max_points} баллов\n"
        f"✨ Получено: {earned_points} баллов\n"
        f"📝 Вердикт: {feedback}\n\n"
        f"📈 **Общий счет: {total_score}/{PASSING_SCORE} (нужно для прохода)**\n"
    )

    # Задаем следующий вопрос или завершаем
    if current_index + 1 < len(QUIZ_QUESTIONS):
        next_question = QUIZ_QUESTIONS[current_index + 1]
        await message.answer(
            f"🔹 **Следующий вопрос:**\n{next_question['question']}\n\n✏️ Напишите ваш ответ:"
        )
    else:
        await finish_quiz(message, state, total_score)


async def finish_quiz(message: Message, state: FSMContext, total_score: int):
    """Завершение викторины"""
    if total_score >= PASSING_SCORE:
        result_text = (
            "🎉 **ПОЗДРАВЛЯЮ! ВЫ ПРОШЛИ ВИКТОРИНУ!** 🎉\n\n"
            f"📊 Ваш результат: {total_score} из {PASSING_SCORE} (нужно для прохода)\n"
            f"🏆 Всего набрано: {total_score} из {MAX_TOTAL_SCORE} возможных\n\n"
            "✨ Вы показали отличные знания и опыт!\n"
            "🚀 Вы приняты на IT-стажировку!\n\n"
            "Что хотите сделать дальше?"
        )
    else:
        result_text = (
            "😔 **К СОЖАЛЕНИЮ, ВЫ НЕ ПРОШЛИ ВИКТОРИНУ** 😔\n\n"
            f"📊 Ваш результат: {total_score} из {PASSING_SCORE} (нужно для прохода)\n"
            f"📈 Набрано: {total_score} из {MAX_TOTAL_SCORE} возможных\n"
            f"❌ Не хватает: {PASSING_SCORE - total_score} баллов\n\n"
            "💪 Не расстраивайтесь! Набирайтесь опыта и попробуйте снова.\n"
            "🎯 Совет: будьте честнее, подробнее и приводите конкретные примеры.\n\n"
            "Что хотите сделать дальше?"
        )

    await message.answer(result_text, reply_markup=get_quiz_result_keyboard())
    await state.set_state(GameState.choosing_game)


# ========== ИГРА СТРАЖНИКИ ==========
@dp.message(GameState.game_active)
async def play_game(message: Message, state: FSMContext):
    if message.text.startswith('/'):
        return

    user_code = message.text.strip()
    data = await state.get_data()
    guardian_idx = data.get("guardian_idx", 0)

    if guardian_idx >= len(GUARDIANS):
        await message.answer(
            "🎉 ПОЗДРАВЛЯЮ! Ты прошёл всех трёх стражников!\n\n✅ Python ✅ C++ ✅ JavaScript\n\n🚀 Ты принят на IT-стажировку!",
            reply_markup=get_restart_keyboard()
        )
        await state.clear()
        return

    guardian = GUARDIANS[guardian_idx]
    checking_msg = await message.answer(f"🤖 ИИ-помощник проверяет твой код на {guardian['language']}...")

    prompt = f"""
Язык программирования: {guardian['language']}
Задание стражника: {guardian['task']}

Код пользователя:
{user_code}

Проверь код на языке {guardian['language']}. 
Если код правильно решает задачу и синтаксически верен — напиши только слово ПРАВИЛЬНО.
Если есть ошибка — объясни кратко, понятно, без лишних деталей.
"""
    gpt_reply = await ask_gpt(prompt, guardian['language'])

    await checking_msg.delete()

    if "ПРАВИЛЬНО" in gpt_reply.upper():
        next_idx = guardian_idx + 1
        if next_idx < len(GUARDIANS):
            await state.update_data(guardian_idx=next_idx)
            next_guardian = GUARDIANS[next_idx]
            emoji = {0: "🐍", 1: "📝", 2: "✨"}[guardian_idx]
            await message.answer(
                f"{emoji} ✅ Верно! Стражник {guardian['name']} пропускает тебя!\n\n"
                f"🔷 Следующий: {next_guardian['name']}\n"
                f"📌 Язык: {next_guardian['language']}\n"
                f"📝 Задание: {next_guardian['task']}\n"
                f"💡 {next_guardian['example']}\n\n"
                "✏️ Напиши код:",
                reply_markup=get_game_keyboard()
            )
        else:
            await message.answer(
                "🎉 Ты прошёл всех стражников! 🚀",
                reply_markup=get_restart_keyboard()
            )
            await state.clear()
    else:
        await message.answer(
            f"❌ Ошибка:\n{gpt_reply}\n\n💪 Попробуй ещё раз:",
            reply_markup=get_game_keyboard()
        )


# ========== ОБРАБОТЧИКИ КНОПОК ==========
@dp.callback_query(lambda c: c.data in ["restart_game", "main_menu", "restart_dragon", "restart_quiz"])
async def process_buttons(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if callback.data == "main_menu":
        await go_to_main_menu(state, callback)
    elif callback.data == "restart_game":
        await state.set_state(GameState.game_active)
        await state.update_data(guardian_idx=0)
        await callback.message.edit_text(
            f"🔄 Перезапуск!\n\n🐍 {GUARDIANS[0]['task']}\n\n✏️ Напиши код:",
            reply_markup=get_game_keyboard()
        )
    elif callback.data == "restart_dragon":
        await state.set_state(GameState.dragon_hackathons)
        await callback.message.edit_text(
            "🐉 Новая битва!\n\nСколько хакатонов ты посетил?",
            reply_markup=get_dragon_game_keyboard()
        )
    elif callback.data == "restart_quiz":
        await state.set_state(GameState.quiz_waiting_answer)
        await state.update_data(quiz_score=0, quiz_question_index=0)
        await callback.message.edit_text(
            f"📝 Новая викторина!\n\n{QUIZ_QUESTIONS[0]['question']}\n\n✏️ Напишите ответ:",
            reply_markup=get_quiz_keyboard()
        )


# ========== ЗАПУСК ==========
async def main():
    print("✅ Бот запущен и готов к работе!")
    print("🎮 Доступные игры:")
    print("   1. Испытание трёх стражников (Python, C++, JavaScript)")
    print("   2. Битва с драконом (Хакатоны + Стажировки)")
    print("   3. IT-Викторина (7 вопросов, проходной балл 1000)")
    print(f"🤖 Бот: @{(await bot.get_me()).username}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())