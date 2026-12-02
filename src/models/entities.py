from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Item:
    item_id: str
    name: str
    category: str
    quantity_total: int
    quantity_available: int
    manufacturer: str = ""
    model: str = ""
    serial_no: Optional[str] = None
    location: str = ""
    condition: str = "Good"
    image_path: Optional[str] = None
    thumbnail_path: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class Loan:
    loan_id: str
    item_id: str
    borrower_id: str
    borrower_name: str
    quantity: int
    borrowed_at: str
    due_at: str
    reasons_borrowed: str
    role: str = "student"
    state: str = "borrow"
    returned_at: Optional[str] = None
    status: str = "active"

@dataclass
class WaitlistEntry:
    entry_id: str
    item_id: str
    requester_id: str
    requester_name: str
    reasons_borrowed: str
    quantity: int
    priority: int = 1
    role: str = "student"
    requested_at: str = field(default_factory=lambda: datetime.now().isoformat())
    status: str = "waiting"


@dataclass
class UserAccount:
    user_id: str
    username: str
    password_hash: str
    salt: str
    role: str = "student"
    is_active: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

@dataclass
class Notification:
    notif_id: str
    recipient_id: str
    title: str
    message: str
    date: str = field(default_factory=lambda: datetime.now().isoformat())
    is_read: bool = False