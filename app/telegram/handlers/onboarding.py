from __future__ import annotations

import logging
import math

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.config import Settings
from app.core.crypto import DecryptionError, SecretBox
from app.core.errors import ProviderError
from app.db.repositories import CredentialRepository
from app.db.session import Database
from app.llm.catalog import filter_chat_models, list_models
from app.llm.providers import (
    BASE_URL_PRESETS,
    PROVIDER_BY_ID,
    CredentialError,
    Provider,
    normalize_base_url,
)
from app.telegram.keyboards import MODELS_PER_PAGE, base_url_keyboard, model_page_keyboard, providers_keyboard
from app.telegram.middlewares import Actor
from app.telegram.texts import t

logger = logging.getLogger(__name__)

router = Router(name="onboarding")


class Onboarding(StatesGroup):
    provider = State()
    base_url = State()
    api_key = State()
    model = State()
    custom_model = State()


async def begin_onboarding(message: Message, state: FSMContext, actor: Actor) -> None:
    """Start the credential setup wizard from scratch."""
    await state.set_state(Onboarding.provider)
    await message.answer(
        t(actor.language, "onb_intro"),
        reply_markup=providers_keyboard(actor.language),
    )


@router.message(Command("config"))
async def cmd_config(message: Message, actor: Actor, state: FSMContext) -> None:
    await state.clear()
    await begin_onboarding(message, state, actor)


@router.message(Command("modelo"))
async def cmd_modelo(
    message: Message,
    actor: Actor,
    state: FSMContext,
    db: Database,
    crypto: SecretBox,
) -> None:
    await state.clear()
    async with db.session() as session:
        credential = await CredentialRepository(session).get(actor.id)
    if credential is None:
        await message.answer(t(actor.language, "chat_needs_credentials"))
        return
    try:
        api_key = crypto.decrypt(credential.api_key_encrypted)
    except DecryptionError:
        await message.answer(t(actor.language, "credential_decrypt_error"))
        return
    try:
        models = filter_chat_models(
            await list_models(Provider(credential.provider), api_key, credential.base_url)
        )
    except (ProviderError, CredentialError, ValueError) as exc:
        await message.answer(t(actor.language, "onb_key_invalid", error=str(exc)))
        return
    if not models:
        await message.answer(t(actor.language, "empty_models"))
        return

    info = PROVIDER_BY_ID.get(credential.provider)
    pages = max(1, math.ceil(len(models) / MODELS_PER_PAGE))
    await state.set_state(Onboarding.model)
    await state.update_data(
        provider=credential.provider,
        provider_label=info.label if info else credential.provider,
        base_url=credential.base_url,
        api_key=api_key,
        api_key_hint=credential.api_key_hint,
        credential_update=True,
        models=models,
        page=0,
    )
    await message.answer(
        t(actor.language, "onb_choose_model_page", page=1, pages=pages),
        reply_markup=model_page_keyboard(actor.language, models, 0),
    )


@router.message(StateFilter(Onboarding.provider), F.text, ~F.text.startswith("/"))
async def prompt_provider(message: Message, actor: Actor) -> None:
    await message.answer(
        t(actor.language, "onb_intro"),
        reply_markup=providers_keyboard(actor.language),
    )


@router.callback_query(F.data.startswith("onb:provider:"), StateFilter(Onboarding.provider))
async def choose_provider(callback: CallbackQuery, actor: Actor, state: FSMContext) -> None:
    await callback.answer()
    provider = callback.data.split(":")[2] if callback.data else ""
    info = PROVIDER_BY_ID.get(provider)
    if info is None:
        return
    await state.update_data(provider=info.provider.value, provider_label=info.label)
    if info.needs_base_url:
        await state.set_state(Onboarding.base_url)
        await callback.message.edit_text(
            t(actor.language, "onb_base_url"),
            reply_markup=base_url_keyboard(actor.language),
        )
    else:
        await state.set_state(Onboarding.api_key)
        await callback.message.edit_text(
            t(actor.language, "onb_api_key", provider=info.label)
        )


async def _ask_for_base_url_text(
    message: Message, state: FSMContext, actor: Actor
) -> None:
    await state.set_state(Onboarding.base_url)
    await message.edit_text(t(actor.language, "onb_base_url_custom"))


@router.callback_query(F.data.startswith("onb:url:"), StateFilter(Onboarding.base_url))
async def choose_base_url(callback: CallbackQuery, actor: Actor, state: FSMContext) -> None:
    await callback.answer()
    value = (callback.data or "").split(":", 2)[2]
    if value == "custom":
        await _ask_for_base_url_text(callback.message, state, actor)
        return
    try:
        index = int(value)
        _label, url = BASE_URL_PRESETS[index]
    except (ValueError, IndexError):
        return
    data = await state.get_data()
    await state.update_data(base_url=url)
    await state.set_state(Onboarding.api_key)
    await callback.message.edit_text(
        t(
            actor.language,
            "onb_api_key",
            provider=str(data.get("provider_label", "el proveedor")),
        )
    )


@router.message(StateFilter(Onboarding.base_url), F.text, ~F.text.startswith("/"))
async def enter_base_url(message: Message, actor: Actor, state: FSMContext) -> None:
    try:
        url = normalize_base_url(message.text or "")
    except CredentialError as exc:
        await message.answer(t(actor.language, "onb_base_url_invalid", error=str(exc)))
        return
    data = await state.get_data()
    await state.update_data(base_url=url)
    await state.set_state(Onboarding.api_key)
    await message.answer(
        t(
            actor.language,
            "onb_api_key",
            provider=str(data.get("provider_label", "el proveedor")),
        )
    )


@router.message(StateFilter(Onboarding.api_key), F.text, ~F.text.startswith("/"))
async def enter_api_key(
    message: Message, actor: Actor, state: FSMContext
) -> None:
    api_key = (message.text or "").strip()
    if len(api_key) < 8 or any(char.isspace() for char in api_key):
        await message.answer(
            t(actor.language, "onb_key_invalid", error="formato de clave no válido")
        )
        return

    data = await state.get_data()
    provider_value = data.get("provider")
    try:
        provider = Provider(provider_value)
    except ValueError:
        await state.clear()
        await message.answer(t(actor.language, "onb_cancelled"))
        return

    status = await message.answer(t(actor.language, "onb_checking_key"))
    try:
        models = filter_chat_models(
            await list_models(provider, api_key, data.get("base_url"))
        )
    except (ProviderError, CredentialError) as exc:
        await status.edit_text(t(actor.language, "onb_key_invalid", error=str(exc)))
        return
    if not models:
        await status.edit_text(t(actor.language, "empty_models"))
        return

    pages = max(1, math.ceil(len(models) / MODELS_PER_PAGE))
    await state.update_data(api_key=api_key, models=models, page=0)
    await state.set_state(Onboarding.model)
    await status.edit_text(
        t(actor.language, "onb_choose_model_page", page=1, pages=pages),
        reply_markup=model_page_keyboard(actor.language, models, 0),
    )


@router.callback_query(F.data.startswith("onb:page:"), StateFilter(Onboarding.model))
async def change_model_page(callback: CallbackQuery, actor: Actor, state: FSMContext) -> None:
    await callback.answer()
    try:
        page = int((callback.data or "").split(":")[2])
    except (ValueError, IndexError):
        return
    data = await state.get_data()
    models: list[str] = list(data.get("models") or [])
    if not models:
        return
    pages = max(1, math.ceil(len(models) / MODELS_PER_PAGE))
    page = max(0, min(page, pages - 1))
    await state.update_data(page=page)
    await callback.message.edit_text(
        t(actor.language, "onb_choose_model_page", page=page + 1, pages=pages),
        reply_markup=model_page_keyboard(actor.language, models, page),
    )


@router.callback_query(F.data.startswith("onb:model:"), StateFilter(Onboarding.model))
async def choose_model(
    callback: CallbackQuery,
    actor: Actor,
    state: FSMContext,
    db: Database,
    crypto: SecretBox,
    settings: Settings,
) -> None:
    await callback.answer()
    value = (callback.data or "").split(":", 2)[2]
    if value == "custom":
        await state.set_state(Onboarding.custom_model)
        await callback.message.edit_text(t(actor.language, "onb_custom_model_prompt"))
        return
    data = await state.get_data()
    models: list[str] = list(data.get("models") or [])
    try:
        index = int(value)
    except ValueError:
        return
    if not (0 <= index < len(models)):
        return
    done_text = await _save_model_choice(
        actor=actor,
        state=state,
        db=db,
        crypto=crypto,
        settings=settings,
        model=models[index],
    )
    await callback.message.edit_text(done_text)


@router.message(StateFilter(Onboarding.custom_model), F.text, ~F.text.startswith("/"))
async def enter_custom_model(
    message: Message,
    actor: Actor,
    state: FSMContext,
    db: Database,
    crypto: SecretBox,
    settings: Settings,
) -> None:
    model = (message.text or "").strip()
    if not model or len(model) > 128 or any(char.isspace() for char in model):
        await message.answer(t(actor.language, "onb_custom_model_invalid"))
        return
    done_text = await _save_model_choice(
        actor=actor,
        state=state,
        db=db,
        crypto=crypto,
        settings=settings,
        model=model,
    )
    await message.answer(done_text)


async def _save_model_choice(
    *,
    actor: Actor,
    state: FSMContext,
    db: Database,
    crypto: SecretBox,
    settings: Settings,
    model: str,
) -> str:
    data = await state.get_data()
    provider = Provider(data["provider"])
    api_key = str(data["api_key"])
    hint = str(data.get("api_key_hint") or f"…{api_key[-4:]}")
    async with db.session() as session:
        repo = CredentialRepository(session)
        if data.get("credential_update"):
            await repo.update_model(actor.id, model)
        else:
            await repo.save(
                actor.id,
                provider=provider.value,
                base_url=data.get("base_url"),
                api_key_encrypted=crypto.encrypt(api_key),
                api_key_hint=hint,
                model=model,
                temperature=settings.default_temperature,
                max_tokens=settings.default_max_tokens,
            )
    await state.clear()
    return t(
        actor.language,
        "onb_done",
        provider=str(data.get("provider_label", provider.value)),
        model=model,
        hint=hint,
    )


@router.callback_query(
    F.data == "onb:cancel",
    StateFilter(
        Onboarding.provider,
        Onboarding.base_url,
        Onboarding.api_key,
        Onboarding.model,
        Onboarding.custom_model,
    ),
)
async def cancel_onboarding(
    callback: CallbackQuery, actor: Actor, state: FSMContext
) -> None:
    await callback.answer()
    await state.clear()
    await callback.message.edit_text(t(actor.language, "onb_cancelled"))
