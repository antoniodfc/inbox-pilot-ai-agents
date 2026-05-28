"""
Orchestrator — connects all agents into a single event loop.

This is the main entry point. It:
1. Starts the Gmail watcher
2. Pipes new emails through the classifier
3. Drafts responses for emails that need one
4. Sends drafts to Telegram for validation
5. On approval → sends via Gmail + creates calendar reminder
6. On edit → re-drafts with Claude and re-sends to Telegram
7. On reject → logs and moves on

State is stored in Redis for crash recovery.
"""

import asyncio
import json
import logging
import signal
import sys
from typing import Optional

import redis.asyncio as redis
import uvicorn

from config import Config
from models import EmailDraft, EmailCategory, DraftStatus
from agents.gmail_watcher import GmailWatcher
from agents.classifier import EmailClassifier
from agents.drafter import ResponseDrafter
from agents.telegram_bot import TelegramBot
from agents.sender import GmailSender, CalendarReminder
from api import app as dashboard_app

# ---- Logging ----
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("orchestrator")


class Orchestrator:
    """Main orchestrator connecting all agents."""
    
    def __init__(self):
        # Agents
        self.watcher = GmailWatcher()
        self.classifier = EmailClassifier()
        self.drafter = ResponseDrafter()
        self.bot = TelegramBot()
        self.sender = GmailSender()
        self.calendar = CalendarReminder()
        
        # State
        self.redis: Optional[redis.Redis] = None
        self._running = False
    
    async def start(self):
        """Initialize all agents and start the main loop."""
        logger.info("=" * 50)
        logger.info("  DevOps Auto-Apply Agent Fleet")
        logger.info("  Starting up...")
        logger.info("=" * 50)
        
        # Connect Redis
        try:
            self.redis = redis.from_url(Config.REDIS_URL, decode_responses=True)
            await self.redis.ping()
            logger.info("Redis connected")
        except Exception as e:
            logger.warning(f"Redis unavailable ({e}) — running without state persistence")
            self.redis = None
        
        # Wire up Telegram bot callbacks
        self.bot.on_approve = self._on_draft_approved
        self.bot.on_reject = self._on_draft_rejected
        self.bot.on_edit = self._on_draft_edit
        
        # Start Telegram bot
        await self.bot.start()

        # Start web dashboard
        dashboard_app.state.orchestrator = self
        uvi_config = uvicorn.Config(dashboard_app, host="0.0.0.0", port=8080, log_level="warning")
        uvi_server = uvicorn.Server(uvi_config)
        asyncio.create_task(uvi_server.serve())
        logger.info("Dashboard démarré sur http://localhost:8080")

        # Start main watch loop
        self._running = True
        await self._watch_loop()
    
    async def stop(self):
        """Graceful shutdown."""
        logger.info("Shutting down...")
        self._running = False
        
        await self.bot.stop()
        self.watcher.disconnect()
        
        if self.redis:
            await self.redis.close()
        
        logger.info("Shutdown complete")
    
    async def _watch_loop(self):
        """Main loop: watch Gmail → classify → draft → send to Telegram."""
        try:
            async for email in self.watcher.watch():
                if not self._running:
                    break
                
                try:
                    await self._process_email(email)
                except Exception as e:
                    logger.error(f"Error processing email from {email.from_addr}: {e}")
                    # Notify on Telegram that something went wrong
                    await self.bot._send(
                        f"⚠️ *Erreur de traitement*\n\n"
                        f"Email de: {email.from_name}\n"
                        f"Objet: {email.subject}\n"
                        f"Erreur: `{str(e)[:200]}`"
                    )
        except asyncio.CancelledError:
            logger.info("Watch loop cancelled")
        except Exception as e:
            logger.error(f"Fatal watch loop error: {e}")
            raise
    
    async def _process_email(self, email):
        """Process a single incoming email through the pipeline."""
        logger.info(f"Processing: [{email.from_addr}] {email.subject}")
        
        # Step 1: Classify
        category, needs_response, reason = await self.classifier.classify(email)
        
        # Notify for all categorized emails (brief)
        if category in (EmailCategory.NEWSLETTER, EmailCategory.SPAM, EmailCategory.OTHER):
            logger.info(f"Skipping {category.value}: {email.subject}")
            return
        
        if not needs_response:
            # Still notify on Telegram for awareness
            await self.bot._send(
                f"📬 *Nouvel email* ({category.value})\n"
                f"De: {email.from_name}\n"
                f"Objet: {email.subject}\n"
                f"→ _{reason}_\n\n"
                f"_Pas de réponse nécessaire._"
            )
            return
        
        # Step 2: Draft response
        draft = await self.drafter.draft(email, category)
        
        # Step 3: Save to Redis
        await self._save_draft(draft)
        
        # Step 4: Send to Telegram for review
        await self.bot.send_draft_for_review(draft)
    
    # ---- Telegram callbacks ----
    
    async def _on_draft_approved(self, draft: EmailDraft):
        """Called when user approves a draft on Telegram."""
        logger.info(f"Draft [{draft.id}] approved — sending...")
        
        # Send email
        success = await self.sender.send(draft)
        
        if success:
            await self.bot._send(
                f"✅ *Email envoyé !*\n\n"
                f"→ {draft.to_addr}\n"
                f"Objet: {draft.subject}"
            )
            
            # Add calendar reminder (if configured)
            event_id = await self.calendar.add_followup(draft)
            if event_id:
                await self.bot._send(
                    f"📅 Rappel de relance ajouté dans {Config.FOLLOWUP_DAYS} jours"
                )
            
            # Update Redis
            draft.status = DraftStatus.SENT
            await self._save_draft(draft)
        else:
            await self.bot._send(
                f"❌ *Échec d'envoi*\n\n"
                f"Erreur lors de l'envoi à {draft.to_addr}.\n"
                f"Vérifie les credentials Gmail."
            )
    
    async def _on_draft_rejected(self, draft: EmailDraft):
        """Called when user rejects a draft on Telegram."""
        logger.info(f"Draft [{draft.id}] rejected")
        draft.status = DraftStatus.REJECTED
        await self._save_draft(draft)
    
    async def _on_draft_edit(self, draft: EmailDraft, instructions: str) -> EmailDraft:
        """Called when user wants to modify a draft."""
        logger.info(f"Draft [{draft.id}] edit requested: {instructions[:60]}")
        updated = await self.drafter.redraft(draft, instructions)
        await self._save_draft(updated)
        return updated
    
    # ---- Redis state ----
    
    async def _save_draft(self, draft: EmailDraft):
        """Persist draft to Redis."""
        if self.redis:
            try:
                await self.redis.set(
                    f"draft:{draft.id}",
                    draft.to_json(),
                    ex=60 * 60 * 24 * 30,  # 30 days TTL
                )
            except Exception as e:
                logger.error(f"Redis save error: {e}")


# ---- Entry point ----

async def main():
    orchestrator = Orchestrator()
    
    # Handle graceful shutdown
    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: asyncio.create_task(orchestrator.stop()))
    
    try:
        await orchestrator.start()
    except KeyboardInterrupt:
        await orchestrator.stop()


if __name__ == "__main__":
    asyncio.run(main())
