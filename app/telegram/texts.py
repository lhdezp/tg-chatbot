from __future__ import annotations

_TEXTS: dict[str, dict[str, str]] = {
    "es": {
        # Common
        "welcome": (
            "Hola, {name}. Soy un asistente con IA que usa TU propia API key del proveedor "
            "que elijas (OpenAI, OpenRouter, Anthropic, Google, etc.).\n\n"
            "Tus conversaciones, documentos y clave quedan en este bot; la clave se guarda cifrada."
        ),
        "help": (
            "Comandos disponibles:\n"
            "/start — inicio y configuración\n"
            "/config — volver a configurar proveedor, URL y API key\n"
            "/modelo — cambiar el modelo\n"
            "/ajustes — cambiar temperatura y máximo de tokens\n"
            "/nuevo — iniciar una conversación nueva\n"
            "/conversaciones — cambiar de conversación\n"
            "/documentos — gestionar tus documentos\n"
            "/soporte — escribir al soporte\n"
            "/cancelar — cancelar la operación actual\n\n"
            "Puedes enviarme texto o notas de voz. Si subes un PDF, DOCX, TXT o MD, "
            "podré responder preguntas sobre su contenido."
        ),
        "help_admin": (
            "\n\nComandos de admin:\n"
            "/admin — panel\n"
            "/stats — estadísticas\n"
            "/broadcast — enviar mensaje a todos\n"
            "/tickets — tickets de soporte\n"
            "/usuarios — últimos usuarios\n"
            "/rol <id> admin|user — cambiar rol\n"
            "/bloquear <id> · /desbloquear <id>"
        ),
        "cancelled": "Operación cancelada.",
        "cancel_button": "Cancelar",
        "unknown_command": "Comando no reconocido. Usa /help para ver lo disponible.",
        # Onboarding
        "onb_intro": (
            "Vamos a configurar tu asistente. Elige el tipo de proveedor / SDK:"
        ),
        "onb_provider_button": "{label}",
        "onb_base_url": (
            "Ahora envía la URL base compatible con OpenAI (por ejemplo "
            "https://api.openai.com/v1) o elige una opción:"
        ),
        "onb_base_url_custom": "Escríbeme la URL base (debe empezar con http:// o https://):",
        "onb_base_url_invalid": "URL no válida: {error}",
        "onb_api_key": (
            "Ahora envíame tu API key de {provider}.\n"
            "Se guardará cifrada. Cuando termines, puedes borrar el mensaje que contiene la key."
        ),
        "onb_checking_key": "Validando la clave y consultando los modelos disponibles…",
        "onb_key_invalid": "No pude usar esa clave: {error}",
        "onb_choose_model": "Elige el modelo que quieres usar:",
        "onb_choose_model_page": "Elige el modelo (página {page}/{pages}):",
        "onb_other_model": "Otro modelo (escribir)",
        "onb_custom_model_prompt": "Escríbeme el identificador exacto del modelo:",
        "onb_custom_model_invalid": (
            "Identificador no válido. Debe ser un solo token, por ejemplo openai/gpt-4o-mini."
        ),
        "onb_done": (
            "Listo. Configuración guardada:\n"
            "• Proveedor: {provider}\n"
            "• Modelo: {model}\n"
            "• API key: {hint}\n\n"
            "Ya puedes escribirme lo que quieras. Usa /help para ver los comandos."
        ),
        "onb_cancelled": "Configuración cancelada. Usa /config cuando quieras retomarla.",
        "onb_prev": "◀ Anterior",
        "onb_next": "Siguiente ▶",
        "onb_base_url_custom_button": "Otra URL…",
        "credential_decrypt_error": (
            "No se pudo descifrar tu API key. Usa /config para guardarla de nuevo."
        ),
        "empty_models": "El proveedor no devolvió modelos disponibles.",
        # Generation settings
        "settings_title": (
            "Ajustes de generación:\n"
            "• Temperatura: {temperature}\n"
            "• Máx. tokens: {max_tokens}\n\n"
            "¿Qué quieres cambiar?"
        ),
        "settings_temperature_button": "Temperatura",
        "settings_max_tokens_button": "Máx. tokens",
        "settings_ask_temperature": (
            "Envía la temperatura entre {min} y {max} (por ejemplo 0.7). "
            "/cancelar para salir."
        ),
        "settings_ask_max_tokens": (
            "Envía el máximo de tokens entre {min} y {max} (por ejemplo 2048). "
            "/cancelar para salir."
        ),
        "settings_invalid_temperature": (
            "Valor no válido. Debe ser un número entre {min} y {max}."
        ),
        "settings_invalid_max_tokens": (
            "Valor no válido. Debe ser un entero entre {min} y {max}."
        ),
        "settings_saved_temperature": "Temperatura actualizada a {value}.",
        "settings_saved_max_tokens": "Máximo de tokens actualizado a {value}.",
        # Chat
        "chat_quota_exceeded": (
            "Alcanzaste el límite diario de {limit} mensajes. Se renueva a medianoche UTC."
        ),
        "chat_thinking": "…",
        "chat_empty_reply": "El modelo no devolvió texto. Inténtalo de nuevo.",
        "chat_new_conversation": "Nueva conversación iniciada. Escribe tu mensaje.",
        "chat_conversations_empty": "Todavía no tienes conversaciones.",
        "chat_conversations_title": "Tus conversaciones recientes. Toca una para activarla:",
        "chat_conversation_active": "Conversación activa: {title}",
        "chat_rename_button": "Renombrar",
        "chat_delete_button": "Eliminar",
        "chat_ask_rename": (
            "Título actual: {title}\n\n"
            "Envía el nuevo título (máx. {max} caracteres) o /cancelar."
        ),
        "chat_rename_invalid": (
            "Título no válido. Debe tener entre 1 y {max} caracteres."
        ),
        "chat_renamed": "Conversación renombrada a: {title}",
        "chat_confirm_delete": (
            "¿Eliminar la conversación «{title}»? Se borrará también su memoria."
        ),
        "chat_delete_confirm_button": "Sí, eliminar",
        "chat_deleted": "Conversación eliminada.",
        "chat_busy": "Aún estoy respondiendo tu mensaje anterior. Espera a que termine.",
        "chat_cooldown": "Espera {seconds} s antes de enviar otro mensaje.",
        "chat_transcription_unsupported": (
            "No puedo transcribir notas de voz con tu proveedor actual. "
            "Escríbeme el mensaje o usa un proveedor compatible con OpenAI (Whisper)."
        ),
        "chat_transcribing": "Transcribiendo nota de voz…",
        "chat_transcription_failed": "No se pudo transcribir la nota de voz. Inténtalo de nuevo.",
        "chat_voice_too_long": "La nota de voz es demasiado larga. El máximo es de 5 minutos.",
        "chat_needs_credentials": "Primero configura tu proveedor con /config.",
        "default_conversation_title": "Nueva conversación",
        "list_closed": "Lista cerrada.",
        "unknown_input": "No esperaba ese mensaje. Usa /cancelar para salir y /help para ver los comandos.",
        "unsupported_input": "Solo entiendo texto, notas de voz y documentos PDF, DOCX, TXT o MD.",
        "callback_expired": "Esta opción ya no está disponible.",
        # Documents
        "docs_empty": "No tienes documentos. Envía un PDF, DOCX, TXT o MD y lo indexaré.",
        "docs_header": "Tus documentos:",
        "docs_line": "{id}. {filename} — {status} ({chunks} fragmentos)",
        "docs_status_pending": "pendiente",
        "docs_status_indexing": "indexando",
        "docs_status_ready": "listo",
        "docs_status_failed": "error: {error}",
        "docs_too_many": (
            "Alcanzaste el máximo de {max} documentos. Elimina alguno con /documentos."
        ),
        "docs_too_large": "El archivo supera el límite de {mb} MB.",
        "docs_unsupported": "Formato no soportado. Envía PDF, DOCX, TXT o MD.",
        "docs_received": "Recibido {filename}. Indexando…",
        "docs_indexed": "Documento {filename} listo: {chunks} fragmentos indexados.",
        "docs_failed": "No se pudo indexar {filename}: {error}",
        "docs_deleted": "Documento eliminado.",
        "docs_delete_button": "Eliminar ✕",
        "docs_retry_button": "Reintentar #{id}",
        "docs_reindex_button": "Reindexar #{id}",
        "docs_retry_busy": "El documento ya se está indexando.",
        "docs_retry_no_content": (
            "No guardé el archivo original. Bórralo y vuelve a subirlo para reindexar."
        ),
        "docs_retry_started": "Reindexando {filename}…",
        "docs_download_failed": "No se pudo descargar el archivo de Telegram.",
        "docs_list_closed": "Lista cerrada.",
        # Support
        "support_intro": (
            "Cuéntame tu consulta y la paso al equipo de soporte. "
            "Escribe /salir cuando termines."
        ),
        "support_sent": "Mensaje enviado a soporte. Puedes seguir escribiendo o /salir.",
        "support_exit": "Conversación de soporte en pausa. Escribe /soporte para retomarla.",
        "support_user_header": "📨 Soporte #{ticket_id} — {user_label}:\n\n{text}",
        "support_reply_button": "Responder",
        "support_ask_reply": "Escribe la respuesta para el ticket #{ticket_id} (/cancelar para salir).",
        "support_reply_sent": "Respuesta enviada al usuario {user_id}.",
        "support_reply_delivery_failed": (
            "No se pudo entregar la respuesta al usuario (puede haber bloqueado al bot)."
        ),
        "support_user_reply_header": "💬 Respuesta de soporte:\n\n{text}",
        "support_no_tickets": "No hay tickets abiertos.",
        "support_tickets_header": "Tickets de soporte:",
        "support_ticket_line": "#{id} — usuario {user_id} — {status} — {when}",
        "support_ticket_reply_button": "#{id}",
        "support_view_button": "Ver #{id}",
        "support_close_button": "Cerrar",
        "support_ticket_closed": "Ticket #{id} cerrado.",
        "support_ticket_not_found": "Ticket no encontrado.",
        "support_status_open": "abierto",
        "support_status_answered": "respondido",
        "support_status_closed": "cerrado",
        "support_history_header": (
            "🎫 Ticket #{id} — {user_label} (usuario {user_id}) — {status}:"
        ),
        "support_history_empty": "Todavía no hay mensajes en este ticket.",
        "support_history_line": "{author} · {when}:\n{text}",
        "support_author_user": "Usuario",
        "support_author_admin": "Soporte",
        "support_history_truncated": "… ({count} mensajes anteriores omitidos)",
        # Admin
        "admin_menu": (
            "Panel de administración:\n"
            "/stats — estadísticas\n"
            "/broadcast — mensaje a todos los usuarios\n"
            "/tickets — tickets de soporte\n"
            "/usuarios — últimos usuarios\n"
            "/rol <id> admin|user — cambiar rol\n"
            "/bloquear <id> — bloquear usuario\n"
            "/desbloquear <id> — desbloquear usuario"
        ),
        "admin_stats": (
            "Estadísticas:\n"
            "• Usuarios: {users} (activos 24h: {active})\n"
            "• Conversaciones: {conversations}\n"
            "• Documentos listos: {documents}\n"
            "• Mensajes hoy: {messages_today}\n"
            "• Tickets abiertos: {tickets}"
        ),
        "admin_broadcast_prompt": "Envía el texto del mensaje masivo. /cancelar para salir.",
        "admin_broadcast_too_long": (
            "El texto supera el máximo de {max} caracteres de Telegram."
        ),
        "admin_broadcast_preview": (
            "Vista previa:\n\n{text}\n\nSe enviará a {total} usuarios. ¿Qué haces?"
        ),
        "admin_broadcast_confirm": "Enviar ahora",
        "admin_broadcast_schedule_button": "Programar",
        "admin_broadcast_cancel": "Cancelar",
        "admin_broadcast_ask_schedule": (
            "Envía la fecha y hora en UTC con formato AAAA-MM-DD HH:MM "
            "(por ejemplo 2026-12-25 18:30). /cancelar para salir."
        ),
        "admin_broadcast_schedule_invalid": (
            "Fecha no válida. Usa AAAA-MM-DD HH:MM en UTC y una fecha futura."
        ),
        "admin_broadcast_scheduled": "Envío programado para {when} UTC.",
        "admin_broadcast_cancel_button": "Cancelar envío",
        "admin_broadcast_empty": "No hay usuarios para enviar.",
        "admin_broadcast_started": "Enviando a {total} usuarios…",
        "admin_broadcast_progress": "Enviando… {sent}/{total} entregados, {failed} fallidos",
        "admin_broadcast_done": (
            "Envío terminado: {sent} entregados, {failed} fallidos de {total}."
        ),
        "admin_broadcast_failed": "El envío falló: {error}",
        "admin_broadcast_cancelled": "Envío cancelado.",
        "admin_broadcast_stopped": (
            "Envío cancelado: {sent} entregados, {failed} fallidos de {total}."
        ),
        "admin_broadcast_stop_requested": (
            "Cancelación solicitada; el envío se detendrá en breve."
        ),
        "admin_broadcast_not_active": "El envío ya no está activo.",
        "admin_users_header": "Últimos usuarios:",
        "admin_user_line": "{id} · @{username} · {name} · {role} · {status}",
        "admin_user_blocked": "bloqueado",
        "admin_user_active": "activo",
        "admin_blocked_ok": "Usuario {id} bloqueado.",
        "admin_unblocked_ok": "Usuario {id} desbloqueado.",
        "admin_user_not_found": "Usuario no encontrado.",
        "admin_role_usage": "Uso: /rol <id> <admin|user>",
        "admin_role_updated": "Rol de {id} actualizado a {role}.",
        "role_admin": "admin",
        "role_user": "usuario",
        "admin_usage": "Uso: {command} <id>",
        "admin_only": "Comando solo para administradores.",
    },
    "en": {
        # Common
        "welcome": (
            "Hi, {name}. I'm an AI assistant that runs on YOUR own provider API key "
            "(OpenAI, OpenRouter, Anthropic, Google, etc.).\n\n"
            "Your chats, documents and key live in this bot; the key is stored encrypted."
        ),
        "help": (
            "Commands:\n"
            "/start — home and setup\n"
            "/config — configure provider, URL and API key again\n"
            "/modelo — change the model\n"
            "/ajustes — change temperature and max tokens\n"
            "/nuevo — start a new conversation\n"
            "/conversaciones — switch conversations\n"
            "/documentos — manage your documents\n"
            "/soporte — contact support\n"
            "/cancelar — cancel the current action\n\n"
            "You can send text or voice notes. Upload a PDF, DOCX, TXT or MD and "
            "I'll answer questions from its content."
        ),
        "help_admin": (
            "\n\nAdmin commands:\n"
            "/admin — panel\n"
            "/stats — statistics\n"
            "/broadcast — message every user\n"
            "/tickets — support tickets\n"
            "/usuarios — recent users\n"
            "/rol <id> admin|user — change role\n"
            "/bloquear <id> · /desbloquear <id>"
        ),
        "cancelled": "Action cancelled.",
        "cancel_button": "Cancel",
        "unknown_command": "Unknown command. Use /help to see what's available.",
        # Onboarding
        "onb_intro": "Let's set up your assistant. Pick the provider / SDK type:",
        "onb_provider_button": "{label}",
        "onb_base_url": (
            "Now send the OpenAI-compatible base URL (for example "
            "https://api.openai.com/v1) or pick one of the presets:"
        ),
        "onb_base_url_custom": "Send me the base URL (it must start with http:// or https://):",
        "onb_base_url_invalid": "Invalid URL: {error}",
        "onb_api_key": (
            "Now send your {provider} API key.\n"
            "It will be stored encrypted. You can delete the message with the key afterwards."
        ),
        "onb_checking_key": "Validating the key and fetching available models…",
        "onb_key_invalid": "I couldn't use that key: {error}",
        "onb_choose_model": "Pick the model you want to use:",
        "onb_choose_model_page": "Pick the model (page {page}/{pages}):",
        "onb_other_model": "Other model (type it)",
        "onb_custom_model_prompt": "Send me the exact model identifier:",
        "onb_custom_model_invalid": (
            "Invalid identifier. It must be a single token, for example openai/gpt-4o-mini."
        ),
        "onb_done": (
            "Done. Saved configuration:\n"
            "• Provider: {provider}\n"
            "• Model: {model}\n"
            "• API key: {hint}\n\n"
            "You can start chatting now. Use /help to see the commands."
        ),
        "onb_cancelled": "Setup cancelled. Use /config whenever you want to resume it.",
        "onb_prev": "◀ Previous",
        "onb_next": "Next ▶",
        "onb_base_url_custom_button": "Other URL…",
        "credential_decrypt_error": (
            "Could not decrypt your API key. Use /config to store it again."
        ),
        "empty_models": "The provider returned no available models.",
        # Generation settings
        "settings_title": (
            "Generation settings:\n"
            "• Temperature: {temperature}\n"
            "• Max tokens: {max_tokens}\n\n"
            "What do you want to change?"
        ),
        "settings_temperature_button": "Temperature",
        "settings_max_tokens_button": "Max tokens",
        "settings_ask_temperature": (
            "Send the temperature between {min} and {max} (for example 0.7). "
            "/cancelar to exit."
        ),
        "settings_ask_max_tokens": (
            "Send the max tokens between {min} and {max} (for example 2048). "
            "/cancelar to exit."
        ),
        "settings_invalid_temperature": (
            "Invalid value. It must be a number between {min} and {max}."
        ),
        "settings_invalid_max_tokens": (
            "Invalid value. It must be an integer between {min} and {max}."
        ),
        "settings_saved_temperature": "Temperature updated to {value}.",
        "settings_saved_max_tokens": "Max tokens updated to {value}.",
        # Chat
        "chat_quota_exceeded": (
            "You reached the daily limit of {limit} messages. It resets at midnight UTC."
        ),
        "chat_thinking": "…",
        "chat_empty_reply": "The model returned no text. Try again.",
        "chat_new_conversation": "New conversation started. Send your message.",
        "chat_conversations_empty": "You don't have any conversations yet.",
        "chat_conversations_title": "Your recent conversations. Tap one to activate it:",
        "chat_conversation_active": "Active conversation: {title}",
        "chat_rename_button": "Rename",
        "chat_delete_button": "Delete",
        "chat_ask_rename": (
            "Current title: {title}\n\n"
            "Send the new title (max {max} characters) or /cancelar."
        ),
        "chat_rename_invalid": (
            "Invalid title. It must be between 1 and {max} characters."
        ),
        "chat_renamed": "Conversation renamed to: {title}",
        "chat_confirm_delete": (
            'Delete the conversation "{title}"? Its memory will be erased too.'
        ),
        "chat_delete_confirm_button": "Yes, delete",
        "chat_deleted": "Conversation deleted.",
        "chat_busy": "I'm still answering your previous message. Wait until it finishes.",
        "chat_cooldown": "Wait {seconds}s before sending another message.",
        "chat_transcription_unsupported": (
            "I can't transcribe voice notes with your current provider. "
            "Type your message or use an OpenAI-compatible provider (Whisper)."
        ),
        "chat_transcribing": "Transcribing voice note…",
        "chat_transcription_failed": "Could not transcribe the voice note. Try again.",
        "chat_voice_too_long": "The voice note is too long. The maximum is 5 minutes.",
        "chat_needs_credentials": "First configure your provider with /config.",
        "default_conversation_title": "New conversation",
        "list_closed": "List closed.",
        "unknown_input": "I didn't expect that message. Use /cancelar to exit and /help for commands.",
        "unsupported_input": "I only understand text, voice notes and PDF, DOCX, TXT or MD documents.",
        "callback_expired": "This option is no longer available.",
        # Documents
        "docs_empty": "You have no documents. Send a PDF, DOCX, TXT or MD and I'll index it.",
        "docs_header": "Your documents:",
        "docs_line": "{id}. {filename} — {status} ({chunks} chunks)",
        "docs_status_pending": "pending",
        "docs_status_indexing": "indexing",
        "docs_status_ready": "ready",
        "docs_status_failed": "error: {error}",
        "docs_too_many": "You reached the limit of {max} documents. Delete one with /documentos.",
        "docs_too_large": "The file exceeds the {mb} MB limit.",
        "docs_unsupported": "Unsupported format. Send PDF, DOCX, TXT or MD.",
        "docs_received": "Got {filename}. Indexing…",
        "docs_indexed": "Document {filename} is ready: {chunks} chunks indexed.",
        "docs_failed": "Could not index {filename}: {error}",
        "docs_deleted": "Document deleted.",
        "docs_delete_button": "Delete ✕",
        "docs_retry_button": "Retry #{id}",
        "docs_reindex_button": "Reindex #{id}",
        "docs_retry_busy": "The document is already being indexed.",
        "docs_retry_no_content": (
            "The original file is not stored. Delete it and upload it again to reindex."
        ),
        "docs_retry_started": "Reindexing {filename}…",
        "docs_download_failed": "Could not download the file from Telegram.",
        "docs_list_closed": "List closed.",
        # Support
        "support_intro": (
            "Tell me what you need and I'll pass it to the support team. "
            "Type /salir when you're done."
        ),
        "support_sent": "Message sent to support. Keep typing or /salir when done.",
        "support_exit": "Support chat paused. Use /soporte to continue.",
        "support_user_header": "📨 Support #{ticket_id} — {user_label}:\n\n{text}",
        "support_reply_button": "Reply",
        "support_ask_reply": "Write the reply for ticket #{ticket_id} (/cancelar to exit).",
        "support_reply_sent": "Reply sent to user {user_id}.",
        "support_reply_delivery_failed": (
            "Could not deliver the reply to the user (they may have blocked the bot)."
        ),
        "support_user_reply_header": "💬 Support reply:\n\n{text}",
        "support_no_tickets": "There are no open tickets.",
        "support_tickets_header": "Support tickets:",
        "support_ticket_line": "#{id} — user {user_id} — {status} — {when}",
        "support_ticket_reply_button": "#{id}",
        "support_view_button": "View #{id}",
        "support_close_button": "Close",
        "support_ticket_closed": "Ticket #{id} closed.",
        "support_ticket_not_found": "Ticket not found.",
        "support_status_open": "open",
        "support_status_answered": "answered",
        "support_status_closed": "closed",
        "support_history_header": (
            "🎫 Ticket #{id} — {user_label} (user {user_id}) — {status}:"
        ),
        "support_history_empty": "There are no messages in this ticket yet.",
        "support_history_line": "{author} · {when}:\n{text}",
        "support_author_user": "User",
        "support_author_admin": "Support",
        "support_history_truncated": "… ({count} older messages omitted)",
        # Admin
        "admin_menu": (
            "Admin panel:\n"
            "/stats — statistics\n"
            "/broadcast — message all users\n"
            "/tickets — support tickets\n"
            "/usuarios — recent users\n"
            "/rol <id> admin|user — change role\n"
            "/bloquear <id> — block a user\n"
            "/desbloquear <id> — unblock a user"
        ),
        "admin_stats": (
            "Statistics:\n"
            "• Users: {users} (active 24h: {active})\n"
            "• Conversations: {conversations}\n"
            "• Ready documents: {documents}\n"
            "• Messages today: {messages_today}\n"
            "• Open tickets: {tickets}"
        ),
        "admin_broadcast_prompt": "Send the broadcast text. /cancelar to exit.",
        "admin_broadcast_too_long": (
            "The text exceeds Telegram's maximum of {max} characters."
        ),
        "admin_broadcast_preview": (
            "Preview:\n\n{text}\n\nIt will be sent to {total} users. What do you want to do?"
        ),
        "admin_broadcast_confirm": "Send now",
        "admin_broadcast_schedule_button": "Schedule",
        "admin_broadcast_cancel": "Cancel",
        "admin_broadcast_ask_schedule": (
            "Send the date and time in UTC using YYYY-MM-DD HH:MM "
            "(for example 2026-12-25 18:30). /cancelar to exit."
        ),
        "admin_broadcast_schedule_invalid": (
            "Invalid date. Use YYYY-MM-DD HH:MM in UTC and a future date."
        ),
        "admin_broadcast_scheduled": "Broadcast scheduled for {when} UTC.",
        "admin_broadcast_cancel_button": "Cancel broadcast",
        "admin_broadcast_empty": "There are no users to send to.",
        "admin_broadcast_started": "Sending to {total} users…",
        "admin_broadcast_progress": "Sending… {sent}/{total} delivered, {failed} failed",
        "admin_broadcast_done": (
            "Broadcast finished: {sent} delivered, {failed} failed out of {total}."
        ),
        "admin_broadcast_failed": "Broadcast failed: {error}",
        "admin_broadcast_cancelled": "Broadcast cancelled.",
        "admin_broadcast_stopped": (
            "Broadcast cancelled: {sent} delivered, {failed} failed out of {total}."
        ),
        "admin_broadcast_stop_requested": (
            "Cancellation requested; the broadcast will stop shortly."
        ),
        "admin_broadcast_not_active": "The broadcast is no longer active.",
        "admin_users_header": "Recent users:",
        "admin_user_line": "{id} · @{username} · {name} · {role} · {status}",
        "admin_user_blocked": "blocked",
        "admin_user_active": "active",
        "admin_blocked_ok": "User {id} blocked.",
        "admin_unblocked_ok": "User {id} unblocked.",
        "admin_user_not_found": "User not found.",
        "admin_role_usage": "Usage: /rol <id> <admin|user>",
        "admin_role_updated": "Role of {id} updated to {role}.",
        "role_admin": "admin",
        "role_user": "user",
        "admin_usage": "Usage: {command} <id>",
        "admin_only": "This command is for administrators only.",
    },
}


def normalize_language(language_code: str | None) -> str:
    code = (language_code or "").lower()
    if code.startswith("en"):
        return "en"
    return "es"


def t(language: str, key: str, **kwargs: object) -> str:
    """Translate a key, falling back to Spanish if an English one is missing."""
    lang = normalize_language(language)
    table = _TEXTS.get(lang) or _TEXTS["es"]
    template = table.get(key) or _TEXTS["es"][key]
    return template.format(**kwargs) if kwargs else template
