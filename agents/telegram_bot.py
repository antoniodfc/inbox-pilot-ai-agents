"""Agent 4: Telegram Bot — validation humaine des brouillons."""

import asyncio
import logging
from typing import Callable, Awaitable, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import Config
from models import EmailDraft, DraftStatus

logger = logging.getLogger(__name__)


class TelegramBot:
    """
    Telegram bot for email draft validation.
    
    Workflow:
    1. Receives draft from orchestrator → sends preview with action buttons
    2. User taps ✅ Envoyer → triggers on_approve callback
    3. User taps ✏️ Modifier → enters edit mode, waits for text instruction
    4. User taps ❌ Ignorer → triggers on_reject callback
    """
    
    def __init__(self):
        self.app: Optional[Application] = None
        self._pending_drafts: dict[str, EmailDraft] = {}  # draft_id → draft
        self._editing_draft_id: Optional[str] = None  # Currently editing
        
        # Callbacks set by orchestrator
        self.on_approve: Optional[Callable[[EmailDraft], Awaitable[None]]] = None
        self.on_reject: Optional[Callable[[EmailDraft], Awaitable[None]]] = None
        self.on_edit: Optional[Callable[[EmailDraft, str], Awaitable[EmailDraft]]] = None
    
    async def start(self) -> None:
        """Initialize and start the Telegram bot."""
        self.app = (
            Application.builder()
            .token(Config.TELEGRAM_BOT_TOKEN)
            .build()
        )
        
        # Command handlers
        self.app.add_handler(CommandHandler("start", self._cmd_start))
        self.app.add_handler(CommandHandler("status", self._cmd_status))
        self.app.add_handler(CommandHandler("pending", self._cmd_pending))
        self.app.add_handler(CommandHandler("cancel", self._cmd_cancel))
        
        # Button callback handler
        self.app.add_handler(CallbackQueryHandler(self._handle_callback))
        
        # Text message handler (for edit instructions)
        self.app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_text)
        )
        
        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling()
        
        logger.info("Telegram bot started")
        
        # Send startup notification
        await self._send(
            "🤖 *Agent fleet en ligne*\n\n"
            "Je surveille ta boîte mail.\n"
            "Commandes: /status /pending /cancel"
        )
    
    async def stop(self) -> None:
        """Stop the bot."""
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
    
    async def send_draft_for_review(self, draft: EmailDraft) -> None:
        """Send a draft to Telegram with action buttons."""
        self._pending_drafts[draft.id] = draft
        
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Envoyer", callback_data=f"approve:{draft.id}"),
                InlineKeyboardButton("✏️ Modifier", callback_data=f"edit:{draft.id}"),
            ],
            [
                InlineKeyboardButton("❌ Ignorer", callback_data=f"reject:{draft.id}"),
            ],
        ])
        
        msg = await self._send(draft.telegram_preview, reply_markup=keyboard)
        
        if msg:
            draft.telegram_message_id = msg.message_id
    
    async def send_updated_draft(self, draft: EmailDraft) -> None:
        """Send updated draft after modification."""
        self._pending_drafts[draft.id] = draft
        self._editing_draft_id = None
        
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Envoyer", callback_data=f"approve:{draft.id}"),
                InlineKeyboardButton("✏️ Re-modifier", callback_data=f"edit:{draft.id}"),
            ],
            [
                InlineKeyboardButton("❌ Ignorer", callback_data=f"reject:{draft.id}"),
            ],
        ])
        
        await self._send(
            f"✏️ *Brouillon modifié:*\n\n{draft.telegram_preview}",
            reply_markup=keyboard,
        )
    
    # ---- Command handlers ----
    
    async def _cmd_start(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update):
            return
        await update.message.reply_text(
            "👋 *DevOps Auto-Apply Bot*\n\n"
            "Je rédige automatiquement les réponses à tes emails.\n"
            "Tu valides avant envoi.\n\n"
            "Commandes:\n"
            "/status — État du système\n"
            "/pending — Brouillons en attente\n"
            "/cancel — Annuler la modification en cours",
            parse_mode="Markdown",
        )
    
    async def _cmd_status(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update):
            return
        pending = len([d for d in self._pending_drafts.values() if d.status == DraftStatus.PENDING])
        editing = "Oui" if self._editing_draft_id else "Non"
        await update.message.reply_text(
            f"📊 *Statut*\n\n"
            f"Brouillons en attente: {pending}\n"
            f"En cours d'édition: {editing}\n"
            f"Total en mémoire: {len(self._pending_drafts)}",
            parse_mode="Markdown",
        )
    
    async def _cmd_pending(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update):
            return
        pending = [d for d in self._pending_drafts.values() if d.status == DraftStatus.PENDING]
        if not pending:
            await update.message.reply_text("✅ Aucun brouillon en attente !")
            return
        
        text = "📋 *Brouillons en attente:*\n\n"
        for d in pending:
            text += f"• `{d.id}` — {d.original_email.from_name}: {d.original_email.subject}\n"
        await update.message.reply_text(text, parse_mode="Markdown")
    
    async def _cmd_cancel(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update):
            return
        if self._editing_draft_id:
            self._editing_draft_id = None
            await update.message.reply_text("🚫 Mode édition annulé.")
        else:
            await update.message.reply_text("Rien à annuler.")
    
    # ---- Callback handler (buttons) ----
    
    async def _handle_callback(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        if not query or not self._is_authorized_callback(query):
            return
        
        await query.answer()

        parts = query.data.split(":", 1)
        if len(parts) != 2:
            await query.edit_message_text("⚠️ Requête invalide.")
            return
        action, draft_id = parts

        if action not in ("approve", "edit", "reject"):
            await query.edit_message_text("⚠️ Action inconnue.")
            return

        draft = self._pending_drafts.get(draft_id)

        if not draft:
            await query.edit_message_text("⚠️ Brouillon expiré ou introuvable.")
            return

        if action == "approve":
            draft.status = DraftStatus.APPROVED
            await query.edit_message_text(f"✅ *Envoi en cours...*\n\n→ {draft.to_addr}", parse_mode="Markdown")
            if self.on_approve:
                await self.on_approve(draft)
            del self._pending_drafts[draft_id]
        
        elif action == "edit":
            self._editing_draft_id = draft_id
            await self._send(
                f"✏️ *Mode édition pour:* `{draft_id}`\n\n"
                f"Envoie-moi tes instructions de modification.\n"
                f"Exemples:\n"
                f"• _plus formel_\n"
                f"• _ajoute que je suis dispo la semaine prochaine_\n"
                f"• _traduis en anglais_\n"
                f"• _raccourcis_\n\n"
                f"Tape /cancel pour annuler."
            )
        
        elif action == "reject":
            draft.status = DraftStatus.REJECTED
            await query.edit_message_text("❌ Brouillon ignoré.")
            if self.on_reject:
                await self.on_reject(draft)
            del self._pending_drafts[draft_id]
    
    # ---- Text handler (edit instructions) ----
    
    async def _handle_text(self, update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update):
            return
        
        if not self._editing_draft_id:
            # No draft being edited — ignore or show help
            await update.message.reply_text(
                "💡 Pas de brouillon en édition.\n"
                "Attends qu'un email arrive ou tape /pending."
            )
            return
        
        draft = self._pending_drafts.get(self._editing_draft_id)
        if not draft:
            self._editing_draft_id = None
            await update.message.reply_text("⚠️ Brouillon introuvable.")
            return
        
        instructions = update.message.text.strip()
        await update.message.reply_text(f"⏳ Modification en cours: _{instructions}_...", parse_mode="Markdown")
        
        if self.on_edit:
            updated_draft = await self.on_edit(draft, instructions)
            await self.send_updated_draft(updated_draft)
    
    # ---- Helpers ----
    
    def _is_authorized(self, update: Update) -> bool:
        """Only respond to the configured chat ID."""
        return update.effective_chat and update.effective_chat.id == Config.TELEGRAM_CHAT_ID
    
    def _is_authorized_callback(self, query) -> bool:
        return query.message and query.message.chat_id == Config.TELEGRAM_CHAT_ID
    
    async def _send(self, text: str, reply_markup=None):
        """Send a message to the configured chat."""
        if not self.app:
            return None
        try:
            return await self.app.bot.send_message(
                chat_id=Config.TELEGRAM_CHAT_ID,
                text=text,
                parse_mode="Markdown",
                reply_markup=reply_markup,
            )
        except Exception as e:
            logger.error(f"Telegram send error: {e}")
            return None
