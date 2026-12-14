PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
	manufacturer TEXT NOT NULL DEFAULT '',
	model TEXT NOT NULL DEFAULT '',
	serial_no TEXT,
    quantity_total INTEGER NOT NULL CHECK (quantity_total >= 0),
    quantity_available INTEGER NOT NULL CHECK (quantity_available >= 0),
    location TEXT NOT NULL DEFAULT '',
    condition TEXT NOT NULL DEFAULT 'Good',
    image_path TEXT,
    thumbnail_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
	
	CHECK (quantity_available <= quantity_total)
);

CREATE TABLE IF NOT EXISTS loans (
    loan_id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    borrower_id TEXT NOT NULL,
    borrower_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('faculty', 'student')),
    state TEXT NOT NULL DEFAULT 'borrow' CHECK (state IN ('borrow', 'return')),
    reasons_borrowed TEXT NOT NULL CHECK(length(trim(reasons_borrowed)) > 0 AND length(reasons_borrowed) <= 250),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    borrowed_at TEXT NOT NULL,
    due_at TEXT NOT NULL,
    returned_at TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    FOREIGN KEY (item_id) REFERENCES items (item_id)
);

CREATE TABLE IF NOT EXISTS waitlist (
    entry_id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL,
    requester_id TEXT NOT NULL,
    requester_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('faculty', 'student')),
    reasons_borrowed TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 1,
    requested_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'waiting',
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    FOREIGN KEY (item_id) REFERENCES items (item_id)
);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    salt TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('faculty', 'student', 'admin')),
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    notif_id TEXT PRIMARY KEY,
    recipient_id TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    date TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    FOREIGN KEY (recipient_id) REFERENCES users (user_id)
);

CREATE INDEX IF NOT EXISTS idx_notifications_recipient_read
    ON notifications (recipient_id, is_read);
CREATE INDEX IF NOT EXISTS idx_items_name ON items (name);
CREATE INDEX IF NOT EXISTS idx_loans_status_due ON loans (status, due_at);
CREATE INDEX IF NOT EXISTS idx_waitlist_item_status ON waitlist (item_id, status);
CREATE INDEX IF NOT EXISTS idx_items_category ON items (category);

-- One row per admin-verified return (what was really handed back).
-- Rows are never deleted: an undone return is flagged undone = 1.
CREATE TABLE IF NOT EXISTS returns (
    return_id TEXT PRIMARY KEY,
    loan_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    borrower_id TEXT NOT NULL,
    borrower_name TEXT NOT NULL,
    quantity_borrowed INTEGER NOT NULL CHECK (quantity_borrowed > 0),
    quantity_received INTEGER NOT NULL CHECK (quantity_received >= 0),
    quantity_missing INTEGER NOT NULL CHECK (quantity_missing >= 0),
    condition TEXT NOT NULL CHECK (condition IN ('Good', 'Damaged', 'Lost')),
    notes TEXT NOT NULL DEFAULT '',
    received_by TEXT NOT NULL,
    returned_at TEXT NOT NULL,
    days_late INTEGER NOT NULL DEFAULT 0,
    promoted_entries TEXT NOT NULL DEFAULT '',
    undone INTEGER NOT NULL DEFAULT 0 CHECK (undone IN (0, 1)),
    FOREIGN KEY (loan_id) REFERENCES loans (loan_id),
    FOREIGN KEY (item_id) REFERENCES items (item_id)
);

CREATE INDEX IF NOT EXISTS idx_returns_loan ON returns (loan_id);
CREATE INDEX IF NOT EXISTS idx_returns_time ON returns (returned_at);
