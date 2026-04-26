mport os
import logging
import re
import time
import json
import base64
import uuid
import asyncio
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery
import aiohttp
import ssl

load_dotenv()

# ========== ПРОВЕРКА ТОКЕНОВ ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")
GIGACHAT_CLIENT_ID = os.getenv("GIGACHAT_CLIENT_ID")
GIGACHAT_CLIENT_SECRET = os.getenv("GIGACHAT_CLIENT_SECRET")

storage = MemoryStorage()
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=storage)
logging.basicConfig(level=logging.INFO)

# Создаем SSL контекст для игнорирования сертификатов (для GigaChat)
ssl_context = ssl.create_default_context()
ssl_context.check_hostname = False
ssl_context.verify_mode = ssl.CERT_NONE


# ========== КЛАСС ДЛЯ РАБОТЫ С GIGACHAT (ИСПРАВЛЕННЫЙ) ==========
class GigaChatAPI:
    def __init__(self, client_id, client_secret):
        self.client_id = client_id
        self.client_secret = client_secret
        self.access_token = None
        self.token_expires_at = 0
        self.base_url_auth = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
        self.base_url_chat = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
        self.session = None

    async def get_session(self):
        """Ленивая инициализация сессии aiohttp"""
        if self.session is None or self.session.closed:
            connector = aiohttp.TCPConnector(ssl=ssl_context)
            self.session = aiohttp.ClientSession(connector=connector)
        return self.session

    async def get_token(self):
        """Получение токена доступа GigaChat"""
        if self.access_token and time.time() < self.token_expires_at:
            return self.access_token

        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4())
        }

        # Basic Auth
        auth = aiohttp.BasicAuth(self.client_id, self.client_secret)

        data = {
            "scope": "GIGACHAT_API_PERS"
        }

        session = await self.get_session()

        try:
            async with session.post(self.base_url_auth, headers=headers, auth=auth, data=data) as response:
                print(f"Код ответа токена: {response.status}")

                if response.status == 200:
                    token_data = await response.json()
                    self.access_token = token_data.get("access_token")
                    expires_in = token_data.get("expires_in", 1200)
                    self.token_expires_at = time.time() + expires_in - 60
                    print("✅ Токен GigaChat успешно получен!")
                    return self.access_token
                else:
                    text = await response.text()
                    print(f"❌ Ошибка получения токена: {response.status} - {text}")
                    return None
        except Exception as e:
            print(f"❌ Исключение при получении токена: {e}")
            return None

    async def ask_gpt(self, prompt: str, language: str = None) -> str:
        """Запрос к GigaChat для проверки кода"""
        token = await self.get_token()
        if not token:
            return "⚠️ Не удалось подключиться к GigaChat. Проверьте настройки API."

        system_prompt = f"Ты проверяешь код на языке {language}. Если код верен — напиши только слово ПРАВИЛЬНО. Если есть ошибка — объясни кратко."

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "GigaChat",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt}
            ],
            "temperature": 0.3,
            "max_tokens": 300
        }

        session = await self.get_session()

        try:
            async with session.post(self.base_url_chat, headers=headers, json=payload) as response:
                if response.status == 200:
                    result = await response.json()
                    return result["choices"][0]["message"]["content"].strip()
                else:
                    text = await response.text()
                    print(f"Ошибка GigaChat: {response.status} - {text}")
                    return f"❌ Ошибка при проверке кода. Попробуйте еще раз."
        except Exception as e:
            print(f"Ошибка в ask_gpt: {e}")
            return f"❌ Ошибка: {str(e)}"

    async def evaluate_answer(self, answer: str, max_points: int, context: str = "it") -> tuple:
        """Оценка ответа через GigaChat"""
        if not answer or len(answer.strip()) < 5:
            return 0, "❌ Ответ слишком короткий"

        unknown_phrases = ["не знаю", "затрудняюсь", "не могу сказать", "не уверен", "no idea", "dont know", "хз",
                           "без понятия"]
        if any(phrase in answer.lower() for phrase in unknown_phrases):
            return 0, "❌ Ответ не дан"

        word_count = len(answer.split())

        try:
            token = await self.get_token()
            if not token:
                return self._fallback_evaluate(word_count, max_points)

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json"
            }

            system_prompt = """Ты оцениваешь ответы кандидатов. Верни ТОЛЬКО ЧИСЛО от 0 до указанного максимума. Никакого другого текста!"""

            user_prompt = f"""Максимум баллов: {max_points}
Ответ кандидата: {answer}

Оцени ответ 0-{max_points}:
- 0: нет ответа
- 30%: очень коротко
- 50-70%: средне
- 80-100%: развернуто с примерами

Верни ТОЛЬКО ЧИСЛО:"""

            payload = {
                "model": "GigaChat",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.3,
                "max_tokens": 10
            }

            session = await self.get_session()

            async with session.post(self.base_url_chat, headers=headers, json=payload) as response:
                if response.status == 200:
                    result = await response.json()
                    result_text = result["choices"][0]["message"]["content"].strip()
                    numbers = re.findall(r'\d+', result_text)

                    if numbers:
                        earned_points = int(numbers[0])
                        earned_points = min(earned_points, max_points)
                        earned_points = max(earned_points, 0)

                        if earned_points >= max_points * 0.8:
                            reason = "✅ Отличный ответ!"
                        elif earned_points >= max_points * 0.5:
                            reason = "👍 Хороший ответ"
                        elif earned_points >= max_points * 0.3:
                            reason = "📝 Средний ответ"
                        else:
                            reason = "⚠️ Короткий ответ"
                        return earned_points, reason
                    else:
                        return self._fallback_evaluate(word_count, max_points)
                else:
                    return self._fallback_evaluate(word_count, max_points)
        except Exception as e:
            print(f"Ошибка при оценке: {e}")
            return self._fallback_evaluate(word_count, max_points)

    def _fallback_evaluate(self, word_count: int, max_points: int) -> tuple:
        """Оценка ответа на основе количества слов (запасной вариант)"""
        if word_count >= 50:
            return max_points, "✅ Отличный ответ!"
        elif word_count >= 30:
            return int(max_points * 0.8), "👍 Хороший ответ"
        elif word_count >= 15:
            return int(max_points * 0.5), "📝 Средний ответ"
        elif word_count >= 5:
            return int(max_points * 0.2), "⚠️ Короткий ответ"
        else:
            return 0, "❌ Ответ слишком короткий"

    async def close(self):
        """Закрытие сессии aiohttp"""
        if self.session and not self.session.closed:
            await self.session.close()


# Инициализация GigaChat
gigachat = GigaChatAPI(GIGACHAT_CLIENT_ID, GIGACHAT_CLIENT_SECRET)


# ========== FSM СОСТОЯНИЯ ==========
class GameState(StatesGroup):
    choosing_direction = State()
    choosing_game = State()
    game_active = State()
    guardian_idx = State()
    dragon_hackathons = State()
    dragon_internships = State()
    quiz_question_index = State()
    quiz_score = State()
    quiz_waiting_answer = State()
    shop_question_index = State()
    shop_score = State()
    shop_waiting_answer = State()
    final_evaluation = State()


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

QUIZ_QUESTIONS = [
    {
        "question": "❓ Вопрос 1 (100 баллов):\nПриходилось ли вам работать с 'легаси кодом' (старым, плохим кодом)? Расскажите подробно о вашем опыте.",
        "points": 100},
    {
        "question": "❓ Вопрос 2 (200 баллов):\nБыл ли у вас случай, когда вы не успевали к дедлайну? Как вы вышли из ситуации? Опишите подробно.",
        "points": 200},
    {
        "question": "❓ Вопрос 3 (300 баллов):\nРасскажите о самом сложном баге, который вам пришлось исправлять. Как вы нашли и починили?",
        "points": 300},
    {"question": "❓ Вопрос 4 (400 баллов):\nРасскажите о самом сложном проекте / задаче в вашей практике. Что делали?",
     "points": 400},
    {
        "question": "❓ Вопрос 5 (500 баллов):\nПриходилось ли вам переписывать чужой код, который был ужасен? Как вы убедили команду/начальника, что это нужно?",
        "points": 500},
    {"question": "❓ Вопрос 6 (600 баллов):\nРасскажите о конфликте с коллегой или руководителем. Чем всё кончилось?",
     "points": 600},
    {
        "question": "❓ Вопрос 7 (700 баллов):\nЕсли бы вы сейчас могли вернуться в свой самый провальный проект — что бы вы сделали иначе? Чему научились?",
        "points": 700}
]

SHOP_QUESTIONS = [
    {
        "question": "💬 Вопрос 1 (100 баллов):\nКлиент приходит и говорит: 'Этот товар дешевле в соседнем магазине!' Ваши действия?",
        "points": 100},
    {"question": "💬 Вопрос 2 (200 баллов):\nКлиент хочет вернуть товар без чека, но с упаковкой. Что скажете?",
     "points": 200},
    {"question": "💬 Вопрос 3 (300 баллов):\nОчередь большая, клиенты нервничают. Как успокоите ситуацию?",
     "points": 300},
    {"question": "💬 Вопрос 4 (400 баллов):\nКлиент нагрубил вам без причины. Ваша реакция?", "points": 400},
    {"question": "💬 Вопрос 5 (500 баллов):\nТовара нет на складе, но клиенту очень нужно. Что предложите?",
     "points": 500},
    {"question": "💬 Вопрос 6 (600 баллов):\nКлиент просит скидку, потому что 'я постоянный покупатель'. Ваши действия?",
     "points": 600},
    {"question": "💬 Вопрос 7 (700 баллов):\nКонфликтная ситуация: клиент считает, что его обсчитали. Что делать?",
     "points": 700}
]

MAX_TOTAL_SCORE = 2800
PASSING_SCORE = 1000
X5_CLUB_LINK = "https://t.me/x5club_official"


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
        [InlineKeyboardButton(text="📝 IT-Викторина", callback_data="game_quiz")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_shop_games_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Клиентский сервис", callback_data="game_shop_quiz")],
        [InlineKeyboardButton(text="📊 Управление складом (Скоро)", callback_data="game_shop_coming_soon")],
        [InlineKeyboardButton(text="💰 Кассовое обслуживание (Скоро)", callback_data="game_shop_coming_soon")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_coming_soon_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад к играм", callback_data="back_to_games")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_game_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Выйти в главное меню", callback_data="main_menu")],
        [InlineKeyboardButton(text="🔄 Перезапустить игру", callback_data="restart_game")]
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


def get_quiz_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Выйти в главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_quiz_result_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Пройти заново", callback_data="restart_quiz")],
        [InlineKeyboardButton(text="🎮 Другие игры", callback_data="back_to_games")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_shop_quiz_result_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Пройти заново", callback_data="restart_shop_quiz")],
        [InlineKeyboardButton(text="🎮 Другие игры", callback_data="back_to_games")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_restart_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Пройти заново", callback_data="restart_game")],
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


def get_final_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 В главное меню", callback_data="main_menu")]
    ])
    return keyboard


# ========== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ==========
async def ask_gpt(prompt: str, language: str) -> str:
    return await gigachat.ask_gpt(prompt, language)


async def evaluate_answer(answer: str, max_points: int, context: str = "it") -> tuple:
    return await gigachat.evaluate_answer(answer, max_points, context)


async def go_to_main_menu(state: FSMContext, message_or_callback):
    await state.set_state(GameState.choosing_direction)

    if isinstance(message_or_callback, CallbackQuery):
        await message_or_callback.message.edit_text(
            "🏠 **Главное меню**\n\n"
            "👋 Привет! Я помогу тебе пройти собеседование на стажировку!\n\n"
            "Выбери направление:",
            reply_markup=get_direction_keyboard()
        )
        await message_or_callback.answer()
    else:
        await message_or_callback.answer(
            "🏠 **Главное меню**\n\n"
            "👋 Привет! Я помогу тебе пройти собеседование на стажировку!\n\n"
            "Выбери направление:",
            reply_markup=get_direction_keyboard()
        )


async def check_and_show_final_evaluation(user_id: int, state: FSMContext, message: Message):
    data = await state.get_data()
    final_done = data.get("final_evaluation_done", False)
    if final_done:
        return

    guardians_completed = data.get("guardians_completed", False)
    dragon_completed = data.get("dragon_completed", False)
    quiz_completed = data.get("quiz_completed", False)
    shop_completed = data.get("shop_completed", False)

    hackathons = data.get("hackathons", 0)
    internships = data.get("internships", 0)
    quiz_score = data.get("quiz_score", 0)
    shop_score = data.get("shop_score", 0)

    known_languages = []
    guardians_passed = data.get("guardian_idx", 0)
    if guardians_passed >= 1:
        known_languages.append("🐍 Python")
    if guardians_passed >= 2:
        known_languages.append("📝 C++")
    if guardians_passed >= 3:
        known_languages.append("✨ JavaScript")

    total_games = 4
    completed_games = 0
    if guardians_completed:
        completed_games += 1
    if dragon_completed:
        completed_games += 1
    if quiz_completed:
        completed_games += 1
    if shop_completed:
        completed_games += 1

    completion_percentage = (completed_games / total_games) * 100

    await state.update_data(
        known_languages=known_languages,
        hackathons=hackathons,
        internships=internships,
        quiz_score=quiz_score,
        shop_score=shop_score,
        completed_games=completed_games,
        completion_percentage=completion_percentage
    )

    if completed_games == total_games:
        await show_final_evaluation(message, state)


async def show_final_evaluation(message: Message, state: FSMContext):
    data = await state.get_data()
    known_languages = data.get("known_languages", [])
    hackathons = data.get("hackathons", 0)
    internships = data.get("internships", 0)
    quiz_score = data.get("quiz_score", 0)
    shop_score = data.get("shop_score", 0)
    completion_percentage = data.get("completion_percentage", 0)

    if completion_percentage >= 90:
        level = "🏆 **Эксперт**"
        level_desc = "Выдающийся уровень! Вы показываете глубокие знания и богатый опыт."
    elif completion_percentage >= 75:
        level = "⭐ **Продвинутый специалист**"
        level_desc = "Отличный уровень! Вы уверенно владеете необходимыми навыками."
    elif completion_percentage >= 50:
        level = "📚 **Junior+**"
        level_desc = "Хороший уровень, но есть куда расти. Продолжайте развиваться!"
    else:
        level = "🌱 **Начинающий**"
        level_desc = "Базовый уровень. Рекомендуется больше практики и обучения."

    evaluation_text = (
        "🎓 **ИТОГОВАЯ ОЦЕНКА НАВЫКОВ** 🎓\n\n"
        f"📊 **Прохождение игр:** {completion_percentage:.1f}%\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "💻 **Языки программирования:**\n"
    )

    if known_languages:
        for lang in known_languages:
            evaluation_text += f"   {lang}\n"
    else:
        evaluation_text += "   ❌ Нет пройденных языков\n"

    evaluation_text += (
        f"\n🏆 **Опыт:**\n"
        f"   🎯 Хакатоны: {hackathons} шт.\n"
        f"   💼 Стажировки: {internships} шт.\n"
        f"   📈 Всего баллов: {quiz_score + shop_score}\n\n"
        f"🎯 **Уровень квалификации:**\n"
        f"   {level}\n"
        f"   {level_desc}\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
    )

    if completion_percentage >= 75:
        evaluation_text += (
            "✅ **ПОЗДРАВЛЯЮ!** ✅\n\n"
            "Вы успешно прошли все испытания!\n"
            "Ваши навыки соответствуют требованиям компании.\n\n"
            "📞 **С вами скоро свяжется HR-специалист!**\n\n"
            "Ожидайте сообщение в ближайшее время. 🚀\n\n"
            "⚠️ **Внимание!** Повторное прохождение невозможно.\n"
            "Ваш результат сохранен."
        )
    else:
        evaluation_text += (
            "😔 **К сожалению...** 😔\n\n"
            "В данный момент подходящих вакансий для вас нет.\n\n"
            "Но вы можете продолжать развиваться вместе с нами!\n\n"
            f"📢 **Присоединяйтесь к X5 Клубу:**\n"
            f"{X5_CLUB_LINK}\n\n"
            "Там вы найдете:\n"
            "• Полезные материалы по IT и продажам\n"
            "• Новости о стажировках и вакансиях\n"
            "• Сообщество профессионалов\n"
            "• Бесплатные вебинары и курсы\n\n"
            "Развивайтесь и возвращайтесь к нам снова! 💪\n\n"
            "⚠️ **Внимание!** Повторное прохождение невозможно.\n"
            "Ваш результат сохранен."
        )

    await state.update_data(final_evaluation_done=True)
    await message.answer(evaluation_text, reply_markup=get_final_keyboard(), disable_web_page_preview=False)
    await state.set_state(GameState.final_evaluation)


# ========== СТАРТ ==========
@dp.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext):
    data = await state.get_data()
    final_done = data.get("final_evaluation_done", False)

    if final_done:
        await message.answer(
            "🔒 **Доступ к играм закрыт** 🔒\n\n"
            "Вы уже прошли финальную оценку навыков.\n"
            "Повторное прохождение невозможно.\n\n"
            "Ваш результат был сохранен.\n\n"
            "Если у вас есть вопросы, свяжитесь с HR-специалистом.\n\n"
            "🏠 Главное меню:",
            reply_markup=get_direction_keyboard()
        )
        await state.set_state(GameState.choosing_direction)
    else:
        await go_to_main_menu(state, message)


# ========== ВЫБОР НАПРАВЛЕНИЯ ==========
@dp.callback_query(lambda c: c.data.startswith("direction_"))
async def process_direction(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if callback.data == "direction_it":
        await state.update_data(direction="it")
        await state.set_state(GameState.choosing_game)
        await callback.message.edit_text(
            "🔥 **IT-стажировка**\n\n"
            "📚 Доступные игры для подготовки:\n"
            "Выбери игру:",
            reply_markup=get_games_keyboard()
        )
    elif callback.data == "direction_shop":
        await state.update_data(direction="shop")
        await state.set_state(GameState.choosing_game)
        await callback.message.edit_text(
            "📦 **Магазин / Склад**\n\n"
            "📚 Доступные игры для подготовки:\n"
            "Выбери игру:",
            reply_markup=get_shop_games_keyboard()
        )


# ========== ВЫБОР ИГР ==========
@dp.callback_query(lambda c: c.data.startswith("game_") or c.data == "back_to_games")
async def process_game_choice(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    data = await state.get_data()
    direction = data.get("direction", "it")

    if data.get("final_evaluation_done", False):
        await callback.message.edit_text(
            "🔒 **Доступ к играм закрыт** 🔒\n\n"
            "Вы уже прошли финальную оценку.\n"
            "Повторное прохождение невозможно.",
            reply_markup=get_direction_keyboard()
        )
        await state.set_state(GameState.choosing_direction)
        return

    if callback.data == "game_guardians":
        await state.set_state(GameState.game_active)
        await state.update_data(guardian_idx=0)
        guardian = GUARDIANS[0]
        await callback.message.edit_text(
            f"🎮 **Испытание трёх стражников**\n\n"
            f"🔷 Первый стражник: {guardian['name']}\n"
            f"📌 Язык: {guardian['language']}\n"
            f"📝 Задание: {guardian['task']}\n"
            f"💡 {guardian['example']}\n\n"
            "✏️ Напиши код в ответ:",
            reply_markup=get_game_keyboard()
        )

    elif callback.data == "game_dragon":
        await state.set_state(GameState.dragon_hackathons)
        await callback.message.edit_text(
            "🐉 **БИТВА С ДРАКОНОМ** 🔥\n\n"
            "Перед тобой огромный огнедышащий дракон!\n"
            "🐲 **Здоровье дракона: 2 HP**\n\n"
            "⚔️ Формула урона: Хакатоны + Стажировки\n\n"
            "💬 Сколько хакатонов ты посетил? (напиши число)",
            reply_markup=get_dragon_game_keyboard()
        )

    elif callback.data == "game_quiz":
        await state.set_state(GameState.quiz_waiting_answer)
        await state.update_data(quiz_score=0, quiz_question_index=0)
        await callback.message.edit_text(
            "📝 **IT-ВИКТОРИНА** 🧠\n\n"
            "Я задам 7 вопросов о твоём опыте в IT.\n"
            "Каждый ответ оценит нейросеть.\n\n"
            f"💰 Всего баллов: {MAX_TOTAL_SCORE}\n"
            f"🎯 Проходной балл: {PASSING_SCORE}\n\n"
            f"🔹 **Первый вопрос:**\n{QUIZ_QUESTIONS[0]['question']}\n\n"
            "✏️ Напишите ваш ответ:",
            reply_markup=get_quiz_keyboard()
        )

    elif callback.data == "game_shop_quiz":
        await state.set_state(GameState.shop_waiting_answer)
        await state.update_data(shop_score=0, shop_question_index=0)
        await callback.message.edit_text(
            "🛒 **КЛИЕНТСКИЙ СЕРВИС** 🛍️\n\n"
            "Я задам 7 вопросов о работе с клиентами.\n"
            "Каждый ответ оценит нейросеть.\n\n"
            f"💰 Всего баллов: {MAX_TOTAL_SCORE}\n"
            f"🎯 Проходной балл: {PASSING_SCORE}\n\n"
            f"🔹 **Первый вопрос:**\n{SHOP_QUESTIONS[0]['question']}\n\n"
            "✏️ Напишите ваш ответ:",
            reply_markup=get_quiz_keyboard()
        )

    elif callback.data == "game_shop_coming_soon":
        await callback.message.edit_text(
            "🚧 **В РАЗРАБОТКЕ** 🚧\n\n"
            "Эта игра пока создаётся.\n"
            "Скоро она станет доступна!\n\n"
            "Пока можешь попробовать игру 'Клиентский сервис' 🛒",
            reply_markup=get_coming_soon_keyboard()
        )

    elif callback.data == "back_to_games":
        if direction == "it":
            await callback.message.edit_text("🎮 Выбери игру:", reply_markup=get_games_keyboard())
        else:
            await callback.message.edit_text("📦 Выбери игру:", reply_markup=get_shop_games_keyboard())


# ========== ИГРА СТРАЖНИКИ ==========
@dp.message(GameState.game_active)
async def play_game(message: Message, state: FSMContext):
    if message.text.startswith('/'):
        return

    user_code = message.text.strip()
    data = await state.get_data()
    guardian_idx = data.get("guardian_idx", 0)

    if guardian_idx >= len(GUARDIANS):
        await state.update_data(guardians_completed=True)
        await message.answer(
            "🎉 ПОЗДРАВЛЯЮ! Ты прошёл всех трёх стражников!\n\n✅ Python ✅ C++ ✅ JavaScript\n\n🚀 Ты принят на IT-стажировку!",
            reply_markup=get_restart_keyboard()
        )
        await state.set_state(GameState.choosing_game)
        await check_and_show_final_evaluation(message.from_user.id, state, message)
        return

    guardian = GUARDIANS[guardian_idx]
    checking_msg = await message.answer(f"🤖 Проверяю код на {guardian['language']}...")

    prompt = f"Язык: {guardian['language']}\nЗадание: {guardian['task']}\nКод: {user_code}\nЕсли правильно - напиши ПРАВИЛЬНО"
    gpt_reply = await ask_gpt(prompt, guardian['language'])

    await checking_msg.delete()

    if "ПРАВИЛЬНО" in gpt_reply.upper():
        next_idx = guardian_idx + 1
        await state.update_data(guardian_idx=next_idx)

        if next_idx < len(GUARDIANS):
            next_guardian = GUARDIANS[next_idx]
            emoji = {0: "🐍", 1: "📝", 2: "✨"}[guardian_idx]
            await message.answer(
                f"{emoji} ✅ Верно!\n\n🔷 Следующий: {next_guardian['name']}\n📝 {next_guardian['task']}\n💡 {next_guardian['example']}\n\n✏️ Напиши код:",
                reply_markup=get_game_keyboard()
            )
        else:
            await state.update_data(guardians_completed=True)
            await message.answer(
                "🎉 Ты прошёл всех стражников! 🚀",
                reply_markup=get_restart_keyboard()
            )
            await state.set_state(GameState.choosing_game)
            await check_and_show_final_evaluation(message.from_user.id, state, message)
    else:
        await message.answer(f"❌ Ошибка:\n{gpt_reply}\n\n💪 Попробуй ещё раз:", reply_markup=get_game_keyboard())


# ========== ИГРА С ДРАКОНОМ ==========
@dp.message(GameState.dragon_hackathons)
async def dragon_ask_hackathons(message: Message, state: FSMContext):
    try:
        hackathons = int(message.text.strip())
        if hackathons < 0:
            await message.answer("❌ Введи положительное число:")
            return
        await state.update_data(hackathons=hackathons)
        await state.set_state(GameState.dragon_internships)
        await message.answer(
            f"✅ {hackathons} хакатонов записано!\n\n💬 Сколько стажировок ты прошёл?",
            reply_markup=get_dragon_game_keyboard()
        )
    except ValueError:
        await message.answer("❌ Введи число!")


@dp.message(GameState.dragon_internships)
async def dragon_ask_internships(message: Message, state: FSMContext):
    try:
        internships = int(message.text.strip())
        if internships < 0:
            await message.answer("❌ Введи положительное число:")
            return

        data = await state.get_data()
        hackathons = data.get("hackathons", 0)
        arrows = (hackathons) + (internships)

        if arrows >= 2:
            result_text = f"✨ **ПОБЕДА!** ✨\n\n🏹 Урон: {arrows}\n🔥 Дракон повержен! Ты принят на IT-стажировку! 🎉"
            await state.update_data(dragon_completed=True)
        else:
            result_text = f"💔 **ПОРАЖЕНИЕ...** 💔\n\n🏹 Урон: {arrows}\n💔 У дракона осталось {2 - arrows} HP\n\n😢 Попробуй набраться опыта и сразиться снова!"
            await state.update_data(dragon_completed=False)

        await message.answer(result_text, reply_markup=get_dragon_result_keyboard())
        await state.set_state(GameState.choosing_game)
        await check_and_show_final_evaluation(message.from_user.id, state, message)

    except ValueError:
        await message.answer("❌ Введи число!")


# ========== IT-ВИКТОРИНА ==========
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
    max_points = question_data["points"]

    checking_msg = await message.answer(f"🤖 Оценка ответа... (Вопрос {current_index + 1}/{len(QUIZ_QUESTIONS)})")

    earned_points, reason = await evaluate_answer(answer, max_points, "it")

    await checking_msg.delete()

    total_score += earned_points
    await state.update_data(quiz_score=total_score, quiz_question_index=current_index + 1)

    await message.answer(
        f"📊 **Результат вопроса {current_index + 1}:**\n"
        f"💰 Максимум: {max_points} баллов\n"
        f"✨ Получено: {earned_points} баллов\n"
        f"📝 {reason}\n\n"
        f"📈 **Общий счет: {total_score}/{PASSING_SCORE}**\n"
    )

    if current_index + 1 < len(QUIZ_QUESTIONS):
        next_question = QUIZ_QUESTIONS[current_index + 1]
        await message.answer(
            f"🔹 **Следующий вопрос:**\n{next_question['question']}\n\n✏️ Ваш ответ:"
        )
    else:
        await finish_quiz(message, state, total_score)


async def finish_quiz(message: Message, state: FSMContext, total_score: int):
    quiz_completed = total_score >= PASSING_SCORE
    await state.update_data(quiz_completed=quiz_completed)

    if quiz_completed:
        result_text = (
            "🎉 **ПОЗДРАВЛЯЮ! ВЫ ПРОШЛИ ВИКТОРИНУ!** 🎉\n\n"
            f"📊 Результат: {total_score}/{PASSING_SCORE} баллов\n\n"
            "✨ Вы показали отличные знания!\n\n"
            "Что хотите сделать дальше?"
        )
    else:
        result_text = (
            "😔 **К СОЖАЛЕНИЮ, ВЫ НЕ ПРОШЛИ** 😔\n\n"
            f"📊 Результат: {total_score}/{PASSING_SCORE} баллов\n"
            f"❌ Не хватает: {PASSING_SCORE - total_score} баллов\n\n"
            "💪 Попробуйте снова! Будьте подробнее и приводите примеры.\n\n"
            "Что хотите сделать дальше?"
        )

    await message.answer(result_text, reply_markup=get_quiz_result_keyboard())
    await state.set_state(GameState.choosing_game)
    await check_and_show_final_evaluation(message.from_user.id, state, message)


# ========== МАГАЗИН/СКЛАД - ВИКТОРИНА ==========
@dp.message(GameState.shop_waiting_answer)
async def process_shop_quiz_answer(message: Message, state: FSMContext):
    answer = message.text.strip()
    if answer.startswith('/'):
        return

    data = await state.get_data()
    current_index = data.get("shop_question_index", 0)
    total_score = data.get("shop_score", 0)

    if current_index >= len(SHOP_QUESTIONS):
        await finish_shop_quiz(message, state, total_score)
        return

    question_data = SHOP_QUESTIONS[current_index]
    max_points = question_data["points"]

    checking_msg = await message.answer(f"🤖 Оценка ответа... (Вопрос {current_index + 1}/{len(SHOP_QUESTIONS)})")

    earned_points, reason = await evaluate_answer(answer, max_points, "shop")

    await checking_msg.delete()

    total_score += earned_points
    await state.update_data(shop_score=total_score, shop_question_index=current_index + 1)

    await message.answer(
        f"📊 **Результат вопроса {current_index + 1}:**\n"
        f"💰 Максимум: {max_points} баллов\n"
        f"✨ Получено: {earned_points} баллов\n"
        f"📝 {reason}\n\n"
        f"📈 **Общий счет: {total_score}/{PASSING_SCORE}**\n"
    )

    if current_index + 1 < len(SHOP_QUESTIONS):
        next_question = SHOP_QUESTIONS[current_index + 1]
        await message.answer(
            f"🔹 **Следующий вопрос:**\n{next_question['question']}\n\n✏️ Ваш ответ:"
        )
    else:
        await finish_shop_quiz(message, state, total_score)


async def finish_shop_quiz(message: Message, state: FSMContext, total_score: int):
    shop_completed = total_score >= PASSING_SCORE
    await state.update_data(shop_completed=shop_completed)

    if shop_completed:
        result_text = (
            "🎉 **ПОЗДРАВЛЯЮ! ВЫ ПРОШЛИ СОБЕСЕДОВАНИЕ!** 🎉\n\n"
            f"📊 Результат: {total_score}/{PASSING_SCORE} баллов\n\n"
            "✨ Вы показали отличные навыки работы с клиентами!\n\n"
            "Что хотите сделать дальше?"
        )
    else:
        result_text = (
            "😔 **К СОЖАЛЕНИЮ, ВЫ НЕ ПРОШЛИ** 😔\n\n"
            f"📊 Результат: {total_score}/{PASSING_SCORE} баллов\n"
            f"❌ Не хватает: {PASSING_SCORE - total_score} баллов\n\n"
            "💪 Попробуйте снова! Будьте вежливее и предлагайте конкретные решения.\n\n"
            "Что хотите сделать дальше?"
        )

    await message.answer(result_text, reply_markup=get_shop_quiz_result_keyboard())
    await state.set_state(GameState.choosing_game)
    await check_and_show_final_evaluation(message.from_user.id, state, message)


# ========== ОБРАБОТЧИКИ КНОПОК ==========
@dp.callback_query(lambda c: c.data in ["restart_game", "restart_dragon", "restart_quiz", "restart_shop_quiz"])
async def process_restart_buttons(callback: CallbackQuery, state: FSMContext):
    await callback.answer()

    if callback.data == "restart_game":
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
        await state.update_data(quiz_score=0, quiz_question_index=0, quiz_completed=False)
        await callback.message.edit_text(
            f"📝 Новая викторина!\n\n{QUIZ_QUESTIONS[0]['question']}\n\n✏️ Ваш ответ:",
            reply_markup=get_quiz_keyboard()
        )

    elif callback.data == "restart_shop_quiz":
        await state.set_state(GameState.shop_waiting_answer)
        await state.update_data(shop_score=0, shop_question_index=0, shop_completed=False)
        await callback.message.edit_text(
            f"🛒 Новая викторина!\n\n{SHOP_QUESTIONS[0]['question']}\n\n✏️ Ваш ответ:",
            reply_markup=get_quiz_keyboard()
        )


@dp.callback_query(lambda c: c.data == "main_menu")
async def process_main_menu(callback: CallbackQuery, state: FSMContext):
    await go_to_main_menu(state, callback)


# ========== ЗАПУСК ==========
async def main():
    print("✅ Бот запущен и готов к работе!")
    print("-" * 50)
    print("🎮 Доступные игры:")
    print("   💻 IT-направление:")
    print("      1. Испытание трёх стражников")
    print("      2. Битва с драконом")
    print("      3. IT-Викторина (7 вопросов)")
    print("   📦 Магазин/Склад:")
    print("      1. Клиентский сервис (7 вопросов) ✅")
    print("      2. Управление складом (Скоро) 🚧")
    print("      3. Кассовое обслуживание (Скоро) 🚧")
    print("-" * 50)
    print("📊 Финальная оценка навыков:")
    print("   - Языки программирования")
    print("   - Количество хакатонов и стажировок")
    print("   - Уровень квалификации")
    print("   - При проходе >75% -> HR свяжется")
    print("   - При проходе <75% -> ссылка на X5 Клуб")
    print("-" * 50)
    print("🔒 Повторное прохождение после финальной оценки НЕВОЗМОЖНО")

    try:
        bot_info = await bot.get_me()
        print(f"🤖 Бот: @{bot_info.username}")
    except Exception as e:
        print(f"⚠️ Не удалось получить информацию о боте: {e}")

    try:
        await dp.start_polling(bot)
    finally:
        # Закрываем сессию aiohttp при выключении бота
        await gigachat.close()


if __name__ == "__main__":
    asyncio.run(main())