"""Agent 1: Gmail Watcher — écoute les nouveaux emails via IMAP IDLE."""

import asyncio
import email
import email.header
import imaplib
import logging
from typing import AsyncGenerator, Optional

from config import Config
from models import IncomingEmail

logger = logging.getLogger(__name__)


def decode_header_value(raw: str) -> str:
    """Decode RFC 2047 encoded email headers."""
    parts = email.header.decode_header(raw)
    decoded = []
    for part, charset in parts:
        if isinstance(part, bytes):
            decoded.append(part.decode(charset or "utf-8", errors="replace"))
        else:
            decoded.append(part)
    return " ".join(decoded)


def extract_body(msg: email.message.Message) -> tuple[str, str]:
    """Extract plain text and HTML body from email message."""
    text_body = ""
    html_body = ""
    
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition", ""))
            
            if "attachment" in content_disposition:
                continue
            
            try:
                payload = part.get_payload(decode=True)
                if payload is None:
                    continue
                charset = part.get_content_charset() or "utf-8"
                decoded = payload.decode(charset, errors="replace")
            except Exception:
                continue
            
            if content_type == "text/plain":
                text_body = decoded
            elif content_type == "text/html":
                html_body = decoded
    else:
        try:
            payload = msg.get_payload(decode=True)
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="replace")
            if msg.get_content_type() == "text/html":
                html_body = decoded
            else:
                text_body = decoded
        except Exception:
            pass
    
    return text_body, html_body


def parse_email(uid: str, raw_data: bytes) -> Optional[IncomingEmail]:
    """Parse raw email bytes into IncomingEmail model."""
    try:
        msg = email.message_from_bytes(raw_data)
        
        from_raw = msg.get("From", "")
        from_decoded = decode_header_value(from_raw)
        
        # Extract name and address
        if "<" in from_decoded:
            from_name = from_decoded.split("<")[0].strip().strip('"')
            from_addr = from_decoded.split("<")[1].rstrip(">").strip()
        else:
            from_name = from_decoded
            from_addr = from_decoded
        
        subject = decode_header_value(msg.get("Subject", "(sans objet)"))
        to_addr = msg.get("To", "")
        date = msg.get("Date", "")
        message_id = msg.get("Message-ID", "")
        in_reply_to = msg.get("In-Reply-To", "")
        
        text_body, html_body = extract_body(msg)
        
        return IncomingEmail(
            uid=uid,
            from_addr=from_addr,
            from_name=from_name,
            to_addr=to_addr,
            subject=subject,
            body_text=text_body,
            body_html=html_body,
            date=date,
            message_id=message_id,
            in_reply_to=in_reply_to,
        )
    except Exception as e:
        logger.error(f"Failed to parse email UID {uid}: {e}")
        return None


class GmailWatcher:
    """Watches Gmail inbox for new emails using IMAP IDLE."""
    
    def __init__(self):
        self.conn: Optional[imaplib.IMAP4_SSL] = None
        self._last_seen_uid: Optional[str] = None
    
    def connect(self) -> None:
        """Establish IMAP connection."""
        import socket
        socket.setdefaulttimeout(30)
        logger.info(f"Connecting to {Config.GMAIL_IMAP_SERVER}...")
        self.conn = imaplib.IMAP4_SSL(Config.GMAIL_IMAP_SERVER)
        self.conn.login(Config.GMAIL_ADDRESS, Config.GMAIL_APP_PASSWORD)
        self.conn.select('"[Gmail]/Tous les messages"')
        logger.info("Connected to Gmail (Tous les messages)")
    
    def _get_unseen_uids(self) -> list[str]:
        """Fetch UIDs of all unseen emails."""
        if not self.conn:
            return []
        status, data = self.conn.search(None, "UNSEEN")
        if status != "OK":
            return []
        uids = data[0].decode().split()
        return uids
    
    def fetch_email(self, uid: str) -> Optional[IncomingEmail]:
        """Fetch and parse a single email by UID."""
        if not self.conn:
            return None
        status, data = self.conn.fetch(uid, "(RFC822)")
        if status != "OK" or not data or not data[0]:
            return None
        raw = data[0][1]
        return parse_email(uid, raw)
    
    async def watch(self) -> AsyncGenerator[IncomingEmail, None]:
        """
        Main watch loop. Yields IncomingEmail objects as they arrive.
        
        Uses polling with configurable interval.
        For true IDLE support, consider using aioimaplib.
        """
        self.connect()
        
        # Mark existing emails as "seen" on startup
        initial_uids = self._get_unseen_uids()
        if initial_uids:
            logger.info(f"Found {len(initial_uids)} existing unseen emails (skipping)")
            self._last_seen_uid = initial_uids[-1] if initial_uids else None
        
        logger.info(f"Watching inbox (poll every {Config.POLL_INTERVAL}s)...")
        
        while True:
            try:
                # Re-select to force Gmail to return fresh data
                self.conn.select('"[Gmail]/Tous les messages"')

                uids = self._get_unseen_uids()
                logger.info(f"Poll: {len(uids)} unseen UIDs, last_seen={self._last_seen_uid}")

                for uid in uids:
                    if self._last_seen_uid and int(uid) <= int(self._last_seen_uid):
                        continue
                    
                    logger.info(f"New email detected: UID {uid}")
                    parsed = self.fetch_email(uid)
                    
                    if parsed:
                        self._last_seen_uid = uid
                        yield parsed
                
            except imaplib.IMAP4.abort:
                logger.warning("IMAP connection lost, reconnecting...")
                await asyncio.sleep(5)
                self.connect()
            except Exception as e:
                logger.error(f"Watch error: {e}")
                await asyncio.sleep(10)
            
            await asyncio.sleep(Config.POLL_INTERVAL)
    
    def disconnect(self) -> None:
        """Close IMAP connection."""
        if self.conn:
            try:
                self.conn.close()
                self.conn.logout()
            except Exception:
                pass
