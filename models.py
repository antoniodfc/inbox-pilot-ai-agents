"""Shared data models for the agent fleet."""

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Optional
import json


class EmailCategory(str, Enum):
    JOB_OFFER = "job_offer"          # Offre d'emploi / mission freelance
    CLIENT_REQUEST = "client_request" # Demande client existant
    FOLLOW_UP = "follow_up"          # Relance à faire
    IMPORTANT = "important"          # Nécessite réponse manuelle
    NEWSLETTER = "newsletter"        # Newsletter / marketing
    SPAM = "spam"                    # Spam / indésirable
    OTHER = "other"


class DraftStatus(str, Enum):
    PENDING = "pending"       # En attente de validation Telegram
    APPROVED = "approved"     # Validé, prêt à envoyer
    EDITING = "editing"       # En cours de modification
    SENT = "sent"             # Envoyé
    REJECTED = "rejected"     # Rejeté par l'utilisateur
    FAILED = "failed"         # Erreur d'envoi


@dataclass
class IncomingEmail:
    uid: str
    from_addr: str
    from_name: str
    to_addr: str
    subject: str
    body_text: str
    body_html: str = ""
    date: str = ""
    message_id: str = ""
    in_reply_to: str = ""
    
    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)
    
    @classmethod
    def from_json(cls, data: str) -> "IncomingEmail":
        return cls(**json.loads(data))
    
    @property
    def summary(self) -> str:
        """Short summary for Telegram preview."""
        body_preview = self.body_text[:300].replace("\n", " ").strip()
        return f"De: {self.from_name} <{self.from_addr}>\nObjet: {self.subject}\n\n{body_preview}..."


@dataclass
class EmailDraft:
    id: str
    original_email: IncomingEmail
    category: EmailCategory
    subject: str
    body: str
    to_addr: str
    status: DraftStatus = DraftStatus.PENDING
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    sent_at: Optional[str] = None
    telegram_message_id: Optional[int] = None
    followup_date: Optional[str] = None
    
    def to_json(self) -> str:
        d = asdict(self)
        d["category"] = self.category.value
        d["status"] = self.status.value
        return json.dumps(d, ensure_ascii=False)
    
    @classmethod
    def from_json(cls, data: str) -> "EmailDraft":
        d = json.loads(data)
        d["category"] = EmailCategory(d["category"])
        d["status"] = DraftStatus(d["status"])
        d["original_email"] = IncomingEmail(**d["original_email"])
        return cls(**d)
    
    @property
    def telegram_preview(self) -> str:
        """Formatted message for Telegram."""
        cat_emoji = {
            EmailCategory.JOB_OFFER: "💼",
            EmailCategory.CLIENT_REQUEST: "🤝",
            EmailCategory.FOLLOW_UP: "🔄",
            EmailCategory.IMPORTANT: "🔴",
        }.get(self.category, "📧")

        def _esc(s: str) -> str:
            """Escape Telegram Markdown v1 special characters in untrusted content."""
            for ch in ("_", "*", "`", "["):
                s = s.replace(ch, f"\\{ch}")
            return s

        return (
            f"{cat_emoji} *{self.category.value.upper()}*\n"
            f"━━━━━━━━━━━━━━━\n"
            f"📨 *De:* {_esc(self.original_email.from_name)}\n"
            f"📝 *Objet original:* {_esc(self.original_email.subject)}\n"
            f"━━━━━━━━━━━━━━━\n"
            f"✉️ *Réponse proposée:*\n"
            f"*Objet:* {_esc(self.subject)}\n\n"
            f"{_esc(self.body)}\n"
            f"━━━━━━━━━━━━━━━\n"
            f"📬 *Destinataire:* {_esc(self.to_addr)}"
        )
