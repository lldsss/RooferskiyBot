from bot.messages import cooldown as format_cooldown_message
from bot.messages import profile
import html
from aiogram import Router, F
from aiogram.filters import Command, CommandStart, CommandObject
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from contextlib import suppress
from aiogram.types import Message, CallbackQuery
import bot.keyboards as kb
import database.requests as rq
from bot.services import roof
from bot.common import setup_user_and_chat, ensure_user, check_prerequisites, process_roof_result, check_callback_prerequisites
from bot.limits import promo_limiter


router = Router()

@router.message(CommandStart())
async def command_start(message: Message, command: CommandObject) -> None:
    await setup_user_and_chat(message)
    if message.chat.type == 'private' and command.args == 'promo':
        await message.answer('🎟 Отправь сюда: /promo КОД')
        return
    if not await check_prerequisites(message): return
    await message.reply('🏙 Руферский бот\n\n/roof — отправиться на объект\n/me — моя статистика\n/top — рейтинг игроков\n/level — условия повышения\n/buy — магазин усилений на 24 часа\n/promo КОД — активировать промокод (в личке с ботом)\n/paysupport — помощь с оплатой\n/rules — правила безопасности')


@router.message(Command('rules'))
async def command_rules(message: Message) -> None:
    await message.reply("""🛡 Руферский бот · Правила безопасности

Мы не поддерживаем зацепинг, опасные подъёмы на крыши и проникновение на закрытые объекты. Мы против любых попыток вовлечь в такие действия других людей, особенно детей и подростков.

Как устроена игра
Бот случайно выбирает карточки и рассчитывает очки. «Парад» — командный раунд в чате. Карточка не даёт разрешения на вход на объект. Для игры не нужно никуда ехать, встречаться или присылать фото с места. За действия вне чата очки не начисляются.

Береги себя и других
• Езди только в местах для пассажиров. Поездка снаружи вагона смертельно опасна.
• Не выходи на закрытые крыши и не заходи в заброшенные здания. Соблюдай ограничения доступа в тоннели и технические помещения.
• Не предлагай другим повторять опасные действия и не публикуй инструкции по обходу охраны или проникновению на объекты.

Если видишь опасный призыв в чате, сообщи администратору группы. При непосредственной угрозе жизни обратись в экстренные службы.""")


@router.message(Command('roof'))
async def command_roof(message: Message) -> None:
    await setup_user_and_chat(message)
    if not await check_prerequisites(message): return

    user_id = message.from_user.id

    remaining, obj = await roof(user_id)
    if remaining > 0:
        await message.reply(format_cooldown_message(remaining), parse_mode='HTML')
    elif obj is None:
        await message.reply('🏙 Пока нет доступных объектов. Попробуй позже.')
    else:
        await process_roof_result(message, obj)


@router.message(Command('me'))
async def command_me(message: Message) -> None:
    await setup_user_and_chat(message)
    if not await check_prerequisites(message): return
    user_info = await rq.get_user_info(message.from_user.id)
    await message.reply(
        profile(message.from_user.first_name, user_info),
        parse_mode='HTML')


@router.message(Command('top'))
async def command_top(message: Message) -> None:
    """Показывает топ-10 игроков с медальками"""
    await setup_user_and_chat(message)
    if not await check_prerequisites(message):
        return

    top_users = await rq.top()
    if not top_users:
        await message.reply('Топ пуст 🫥')
        return

    # Медальки для первых 3 мест
    medals = ['🥇', '🥈', '🥉']
    message_text = '<b>🏆 Топ-10 руферов:</b>\n\n'

    for i, user in enumerate(top_users):
        medal = medals[i] if i < len(medals) else f'{i + 1}.'  # Медальки для топ-3, цифры для остальных
        message_text += f'{medal} {html.escape(user["name"])} — {user["level"]} ур. | {user["xp"]} очков\n'

    await message.reply(message_text, parse_mode='HTML')


@router.message(Command('level'))
async def command_level(message: Message) -> None:
    await setup_user_and_chat(message)
    if not await check_prerequisites(message): return
    user_info = await rq.get_user_info(message.from_user.id)
    current_level = user_info['level']
    if current_level >= 10:
        await message.reply('<b>Твой уровень: 10\nЭто максимально возможный уровень</b>', parse_mode='HTML')
        return
    if await rq.able_to_update(message.from_user.id):
        await message.reply(
            f'<b>Твой уровень: {current_level}\n🆙 Ты можешь его повысить!</b>\n\n<i>При повышении уровня обнуляются очки и объекты, но шанс приняться и КД становятся меньше, и ещё будут объекты получше</i>',
            parse_mode='HTML', reply_markup=kb.level_up)
    else:
        level_info = await rq.about_level_updating(message.from_user.id)
        states = ['❌', '✅']
        await message.reply(
            f'<b>Твой уровень: {current_level}\n🚫 Ты пока не можешь его повысить</b>\n\n{states[level_info["object_status"]]} Руфанул {html.escape(level_info["object_req"])}\n{states[level_info["xp_status"]]} Есть {level_info["xp_req"]} очков',
            parse_mode='HTML')


@router.callback_query(F.data == 'level')
async def level_up(callback: CallbackQuery) -> None:
    await callback.answer()
    if not await check_callback_prerequisites(callback):
        return
    if not await rq.update_level(callback.from_user.id):
        await callback.message.reply("🔒 Условия повышения ещё не выполнены. Проверь /level.")
        return
    user_info = await rq.get_user_info(callback.from_user.id)
    await callback.message.reply(
        f"<b>Твой уровень повышен!</b>\nТеперь твой уровень: {user_info['level']}",
        parse_mode="HTML",
    )



@router.callback_query(F.data == 'stats')
async def cb_stats(callback: CallbackQuery) -> None:
    await callback.answer()
    if not await check_callback_prerequisites(callback):
        return
    await ensure_user(callback.from_user)
    user_info = await rq.get_user_info(callback.from_user.id)
    await callback.message.reply(
        profile(callback.from_user.first_name, user_info),
        parse_mode='HTML')


# Промокоды
@router.message(Command('promo'))
async def promo_use(message: Message, command: CommandObject) -> None:
    await setup_user_and_chat(message)
    if message.chat.type != 'private':
        # Код в общем чате видят все, и его активирует тот, кто успеет первым.
        with suppress(TelegramAPIError):
            await message.delete()
        username = (await message.bot.me()).username
        await message.answer(
            f'🔒 {html.escape(message.from_user.first_name)}, промокоды активируются только в личке с ботом, '
            'чтобы код не забрали другие.',
            parse_mode='HTML', reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
                text='🎟 Ввести промокод', url=f'https://t.me/{username}?start=promo')]]))
        return
    if not await check_prerequisites(message, allow_private=True): return
    wait = promo_limiter.hit(message.from_user.id)
    if wait:
        await message.reply(f'⏳ Слишком много попыток. Попробуй через {int(wait // 60) + 1} мин.')
        return
    promo_code = command.args.split()[0].upper() if command.args else 'empty'
    result = await rq.use_promo(message.from_user.id, promo_code)
    await message.reply(result, parse_mode='HTML')
