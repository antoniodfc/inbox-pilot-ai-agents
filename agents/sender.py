"""Agent 5: Sender — envoie les emails via SMTP + rappels Google Calendar."""

import logging
import smtplib
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional

from config import Config
from models import EmailDraft, DraftStatus

logger = logging.getLogger(__name__)


class GmailSender:
    """Sends approved email drafts via Gmail SMTP."""
    
    async def send(self, draft: EmailDraft) -> bool:
        """
        Send an email draft via SMTP.
        
        Returns True if sent successfully.
        """
        try:
            msg = MIMEMultipart("alternative")
            msg["From"] = f"{Config.PROFILE['name']} <{Config.GMAIL_ADDRESS}>"
            msg["To"] = draft.to_addr
            msg["Subject"] = draft.subject
            
            # Add In-Reply-To header for threading
            if draft.original_email.message_id:
                msg["In-Reply-To"] = draft.original_email.message_id
                msg["References"] = draft.original_email.message_id
            
            # Plain text body
            msg.attach(MIMEText(draft.body, "plain", "utf-8"))
            
            # HTML version — escape du contenu pour éviter l'injection HTML
            import html as html_lib
            html_body = html_lib.escape(draft.body).replace("\n", "<br>")
            msg.attach(MIMEText(f"<html><body>{html_body}</body></html>", "html", "utf-8"))
            
            # Send via SMTP
            with smtplib.SMTP_SSL(Config.GMAIL_SMTP_SERVER, 465, timeout=30) as server:
                server.login(Config.GMAIL_ADDRESS, Config.GMAIL_APP_PASSWORD)
                server.send_message(msg)
            
            draft.status = DraftStatus.SENT
            draft.sent_at = datetime.utcnow().isoformat()
            
            logger.info(f"Email sent [{draft.id}] → {draft.to_addr}: {draft.subject}")
            return True
            
        except Exception as e:
            logger.error(f"Send failed [{draft.id}]: {e}")
            draft.status = DraftStatus.FAILED
            return False


class CalendarReminder:
    """
    Adds follow-up reminders to Google Calendar.
    
    Requires a Google Service Account with Calendar API access.
    Setup: https://developers.google.com/calendar/api/quickstart/python
    """
    
    def __init__(self):
        self.service = None
        self._init_service()
    
    def _init_service(self):
        """Initialize Google Calendar API service."""
        try:
            from google.oauth2 import service_account
            from googleapiclient.discovery import build
            
            credentials = service_account.Credentials.from_service_account_file(
                Config.GOOGLE_CREDENTIALS_PATH,
                scopes=["https://www.googleapis.com/auth/calendar"],
            )
            self.service = build("calendar", "v3", credentials=credentials)
            logger.info("Google Calendar service initialized")
        except FileNotFoundError:
            logger.warning(
                "Google credentials not found — Calendar reminders disabled. "
                f"Expected: {Config.GOOGLE_CREDENTIALS_PATH}"
            )
        except Exception as e:
            logger.warning(f"Calendar init failed (reminders disabled): {e}")
    
    async def add_followup(self, draft: EmailDraft) -> Optional[str]:
        """
        Add a follow-up reminder X days after sending.
        
        Returns the event ID if created, None otherwise.
        """
        if not self.service:
            logger.debug("Calendar not configured — skipping reminder")
            return None
        
        followup_date = datetime.utcnow() + timedelta(days=Config.FOLLOWUP_DAYS)
        draft.followup_date = followup_date.isoformat()
        
        event = {
            "summary": f"Relance: {draft.original_email.from_name} — {draft.original_email.subject}",
            "description": (
                f"Relancer la réponse envoyée à {draft.to_addr}\n"
                f"Objet original: {draft.original_email.subject}\n"
                f"Catégorie: {draft.category.value}\n\n"
                f"Réponse envoyée:\n{draft.body[:500]}"
            ),
            "start": {
                "dateTime": followup_date.replace(hour=9, minute=0).isoformat() + "Z",
                "timeZone": "Europe/Paris",
            },
            "end": {
                "dateTime": followup_date.replace(hour=9, minute=30).isoformat() + "Z",
                "timeZone": "Europe/Paris",
            },
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": 60 * 24},  # 1 day before
                    {"method": "popup", "minutes": 30},        # 30 min before
                ],
            },
        }
        
        try:
            result = self.service.events().insert(
                calendarId=Config.GOOGLE_CALENDAR_ID,
                body=event,
            ).execute()
            
            event_id = result.get("id", "")
            logger.info(f"Calendar reminder created [{event_id}] for {followup_date.date()}")
            return event_id
            
        except Exception as e:
            logger.error(f"Calendar reminder failed: {e}")
            return None
