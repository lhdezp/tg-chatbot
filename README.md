# tg-chatbot

Asistente de IA privado para Telegram. Cada usuario conecta **su propia API key** de un proveedor de modelos (OpenAI, OpenRouter, Anthropic, Google, Groq, DeepSeek, Ollama, etc.) y chatea con herramientas, documentos propios y memoria persistente.

## Características

- **Multi-proveedor con la key del usuario**: OpenAI-compatible, Anthropic y Google nativos. La API key se guarda cifrada con Fernet.
- **Chat con agente LangGraph**: memoria por conversación (checkpoint en PostgreSQL), historial, herramientas y streaming editado en Telegram.
- **Herramientas**: búsqueda web (`web_search`), lectura de URLs (`fetch_url`), calculadora, fecha/hora y búsqueda en los documentos del usuario (`search_documents`).
- **RAG por usuario**: sube PDF, DOCX, TXT o MD y se indexa localmente con `fastembed` sobre pgvector. La búsqueda combina similitud vectorial con trigramas (`pg_trgm`) y siempre se filtra por usuario.
- **Notas de voz**: transcripción con Whisper usando la API compatible con OpenAI del usuario.
- **Soporte**: el usuario escribe por `/soporte` y los admins reciben el mensaje con botones para responder o ver el historial; el diálogo queda en un ticket.
- **Admin**: difusión masiva inmediata o programada en UTC con cancelación, reintentos y estado de fallo; estadísticas, listado de usuarios, roles, bloqueo/desbloqueo y gestión de tickets.
- **Límites y registro de uso**: cuota diaria de mensajes por usuario, cooldown y bloqueo de mensajes simultáneos, tokens y latencia por respuesta en `usage_log`.
- **Bilingüe** español/inglés según el idioma de Telegram.

## Stack

| Capa | Tecnología |
|---|---|
| Bot | aiogram 3 |
| Agente | LangChain 1 + LangGraph 1 (`AsyncPostgresSaver`) |
| Persistencia | PostgreSQL + SQLAlchemy 2 async + Alembic (driver psycopg 3) |
| RAG | fastembed (`intfloat/multilingual-e5-small`, 384 dims) + pgvector |
| Cifrado | cryptography (Fernet) |

## Requisitos

- Python 3.13 y [uv](https://docs.astral.sh/uv/)
- PostgreSQL con la extensión `pgvector` (la imagen `pgvector/pgvector:pg18` la incluye)

## Configuración

Copia `.env.example` a `.env` y completa:

| Variable | Descripción |
|---|---|
| `BOT_TOKEN` | Token del bot de @BotFather |
| `TELEGRAM_ADMIN_IDS` | IDs numéricos de administradores separados por coma |
| `DATABASE_URL` | `postgresql://usuario:password@host:5432/db` |
| `MASTER_KEY` | Clave Fernet para cifrar las API keys de usuarios |
| `POSTGRES_USER/PASSWORD/DB` | Credenciales del contenedor `db` de docker compose |

Genera `MASTER_KEY` con:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

El resto de variables son opcionales y están documentadas en `.env.example` (límites, modelo de embeddings, pools, concurrencia de difusión).

## Ejecución con Docker

```bash
docker compose up -d --build
```

El contenedor del bot aplica las migraciones (`alembic upgrade head`) y arranca el polling. El volumen `fastembed` conserva el modelo de embeddings descargado.

## Desarrollo local

```bash
uv sync
uv run alembic upgrade head
uv run python -m app.main
```

## Comandos del bot

### Usuarios

| Comando | Acción |
|---|---|
| `/start` | Inicio y configuración inicial |
| `/config` | Configurar proveedor, URL base, API key y modelo |
| `/modelo` | Cambiar de modelo |
| `/ajustes` | Cambiar temperatura y máximo de tokens |
| `/nuevo` | Nueva conversación |
| `/conversaciones` | Cambiar, renombrar o eliminar conversaciones |
| `/documentos` | Listar, reintentar/reindexar y eliminar documentos |
| `/soporte` | Hablar con soporte (`/salir` para terminar) |
| `/cancelar` | Cancelar la operación actual |
| `/help` | Ayuda |

### Administradores

| Comando | Acción |
|---|---|
| `/admin` | Panel de administración |
| `/stats` | Estadísticas generales |
| `/broadcast` | Enviar ahora o programar (UTC) un mensaje a todos los usuarios activos; el envío se puede cancelar |
| `/usuarios` | Últimos usuarios con su rol |
| `/rol <id> admin\|user` | Asignar o quitar el rol de administrador |
| `/bloquear <id>` / `/desbloquear <id>` | Bloquear o desbloquear usuarios |
| `/tickets` | Tickets de soporte abiertos (ver historial, responder, cerrar) |

## Estructura

```
app/
  main.py                 bootstrap: DB, checkpointer, bot, dispatcher
  config.py               settings tipados (pydantic-settings)
  core/                   cifrado Fernet y traducción de errores de proveedores
  db/                     modelos, sesión async, repositorios
  llm/                    registro de proveedores, factory de modelos, catálogo
  rag/                    extracción, chunking, embeddings y búsqueda híbrida
  agents/                 grafo LangGraph, prompt de sistema y herramientas
  services/               chat, documentos, transcripción, difusión
  telegram/               textos i18n, teclados, middlewares y handlers
alembic/                  migraciones (crea extensiones vector y pg_trgm)
```

## Notas

- **Aislamiento**: todas las consultas de RAG y conversaciones van filtradas por `user_id`; los hilos del checkpointer usan `user:<id>:conv:<id>`.
- **Roles**: los IDs de `TELEGRAM_ADMIN_IDS` se sincronizan como `admin` en `users.role`; `/rol` permite asignar o quitar ese rol sin reiniciar y los admins de base de datos reciben los avisos de soporte.
- **Una réplica**: el worker y el scheduler de difusión, las tareas de indexación y el antispam en memoria corren en el proceso del bot. No escales a varias réplicas del bot sin mover esas tareas a un worker aparte.
- **Retención de documentos**: el archivo original se guarda en `documents.content` para permitir reintentar o reindexar sin volver a subirlo. Se borra junto con el documento.
- **Dimensión de embeddings**: la columna `document_chunks.embedding` es `Vector(384)` y coincide con `intfloat/multilingual-e5-small`. Si cambiás `EMBEDDING_MODEL`, necesitás una migración para cambiar la dimensión y reindexar documentos.
- **Costo**: cada usuario paga el uso de su propio proveedor; el servidor solo aporta cómputo de embeddings locales.
