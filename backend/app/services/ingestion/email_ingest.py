"""Email-in ingestion (spec section 4 / M4).

Parses an RFC-822 email and yields its document attachments so each can be run
through the same pipeline as an upload. Uses only the stdlib ``email`` package.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import message_from_bytes
from email.message import Message

# MIME types we treat as ingestible documents.
INGESTIBLE = {"application/pdf", "image/png", "image/jpeg", "image/tiff", "text/plain"}


@dataclass
class EmailAttachment:
    filename: str
    mime: str
    content: bytes


def parse_email(raw: bytes) -> tuple[str, list[EmailAttachment]]:
    """Return (sender, attachments). Attachments filtered to ingestible types."""
    msg: Message = message_from_bytes(raw)
    sender = msg.get("From", "")
    attachments: list[EmailAttachment] = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        disp = (part.get("Content-Disposition") or "").lower()
        filename = part.get_filename()
        mime = part.get_content_type()
        if "attachment" in disp or filename:
            if mime in INGESTIBLE:
                decoded: object = part.get_payload(decode=True)
                payload: bytes = decoded if isinstance(decoded, bytes) else b""
                attachments.append(
                    EmailAttachment(filename=filename or "attachment", mime=mime, content=payload)
                )
    return sender, attachments
