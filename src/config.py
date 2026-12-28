import re
import uuid
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

MAILBOX_DEFAULT = "usr_automationttu_integration@emeal.nttdata.com"
RECIPIENT_DEFAULT = "knoreddi@emeal.nttdata.com"
EMAIL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?$")
KEY_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class ConfigurationError(ValueError):
    pass


def validate_email(value: str, label: str) -> str:
    value = value.strip()
    if not EMAIL_RE.fullmatch(value) or len(value) > 254 or ".." in value:
        raise ConfigurationError(f"Enter a valid {label} email address.")
    return value


@dataclass(frozen=True)
class Settings:
    tenant_id: str
    client_id: str
    client_secret: str
    shared_mailbox: str
    folder_path: str
    sender_mailbox: str
    recipient: str
    project_key: str
    subject_filter: str
    max_rows: int = 4

    def validate(self) -> "Settings":
        if not all((self.tenant_id.strip(), self.client_id.strip(), self.client_secret.strip())):
            raise ConfigurationError("Tenant ID, Client ID and Client Secret are required.")
        try:
            uuid.UUID(self.tenant_id.strip())
            uuid.UUID(self.client_id.strip())
        except ValueError:
            raise ConfigurationError("Tenant ID and Client ID must be valid UUIDs.") from None
        validate_email(self.shared_mailbox, "shared mailbox")
        validate_email(self.sender_mailbox, "sender mailbox")
        validate_email(self.recipient, "test recipient")
        if self.recipient.casefold() != RECIPIENT_DEFAULT.casefold():
            raise ConfigurationError(f"Phase 1 permits only {RECIPIENT_DEFAULT} as recipient.")
        if not self.folder_path.strip() or any(not p.strip() for p in self.folder_path.split("/")):
            raise ConfigurationError("Enter a valid slash-separated mailbox folder path.")
        if not KEY_RE.fullmatch(self.project_key.strip()):
            raise ConfigurationError("Enter a valid Jira Project Key (letters, digits and underscore).")
        if not self.subject_filter.strip():
            raise ConfigurationError("Enter a subscription subject filter.")
        if self.max_rows != 4:
            raise ConfigurationError("Phase 1 extracts at most four issue rows.")
        return self
