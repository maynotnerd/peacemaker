CREATE TABLE users (
 id INTEGER PRIMARY KEY, phone TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('applicant','specialist')), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users, expires_at INTEGER NOT NULL);
CREATE TABLE applications (
 id INTEGER PRIMARY KEY, applicant_id INTEGER NOT NULL REFERENCES users, citizenship TEXT NOT NULL,
 entry_date TEXT NOT NULL, is_highly_qualified INTEGER NOT NULL, is_specialist_family_member INTEGER NOT NULL,
 is_resettlement_participant INTEGER NOT NULL, status TEXT NOT NULL, submitted_at TEXT NOT NULL
);
CREATE TABLE documents (
 id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications,
 document_type TEXT NOT NULL, file_name TEXT NOT NULL, file_content BLOB NOT NULL, uploaded_at TEXT NOT NULL
);
CREATE TABLE supplement_requests (
 id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications,
 specialist_id INTEGER NOT NULL REFERENCES users, comment TEXT NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE UNIQUE INDEX one_open ON supplement_requests(application_id) WHERE resolved_at IS NULL;
CREATE TABLE status_history (
 id INTEGER PRIMARY KEY, application_id INTEGER NOT NULL REFERENCES applications,
 changed_by INTEGER NOT NULL REFERENCES users, status TEXT NOT NULL, changed_at TEXT NOT NULL, comment TEXT NOT NULL
);
CREATE TABLE routes (
 id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, name TEXT NOT NULL, conditions TEXT NOT NULL,
 next_action TEXT NOT NULL, deadline TEXT NOT NULL, priority INTEGER UNIQUE NOT NULL
);
CREATE TABLE results (
 id INTEGER PRIMARY KEY, application_id INTEGER UNIQUE NOT NULL REFERENCES applications,
 specialist_id INTEGER NOT NULL REFERENCES users, route_id INTEGER REFERENCES routes,
 explanation TEXT NOT NULL, issued_at TEXT NOT NULL, next_action TEXT, deadline TEXT
);
