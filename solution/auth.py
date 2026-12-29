from dataclasses import dataclass
from hashlib import sha256
import re
import secrets
import time

from domain import Problem


@dataclass(frozen=True)
class User:
    id: int
    phone: str
    fullName: str
    role: str
    createdAt: str


@dataclass(frozen=True)
class Session:
    token: str
    expiresAt: int

    def isValid(self):
        return self.expiresAt > time.time()

    @property
    def digest(self):
        return sha256(self.token.encode()).hexdigest()


class SessionService:
    def __init__(self, db):
        self.db = db

    def _verify(self, phone, code):
        digits = re.sub(r"[\s()+-]", "", phone)
        if not re.fullmatch(r"[0-9]{10,15}", digits):
            raise Problem("Введите от 10 до 15 цифр номера телефона.")
        if code != "123456":
            raise Problem("Проверьте код подтверждения.")
        return digits

    def register(self, phone, code, fullName):
        phone = self._verify(phone, code)
        if not 1 <= len(fullName.strip()) <= 100:
            raise Problem("Введите имя длиной до 100 символов.")
        if self.db.execute("SELECT 1 FROM users WHERE phone=?", (phone,)).fetchone():
            raise Problem("Номер уже зарегистрирован. Войдите в кабинет.")
        row = self.db.execute("""
            INSERT INTO users(phone,full_name,role) VALUES (?,?,'applicant') RETURNING *
        """, (phone, fullName.strip())).fetchone()
        return User(*row)

    def login(self, phone, code):
        phone = self._verify(phone, code)
        user = self.db.execute("SELECT id FROM users WHERE phone=?", (phone,)).fetchone()
        if not user:
            raise Problem("Сначала зарегистрируйте номер.")
        session = Session(secrets.token_hex(32), int(time.time()) + 86400)
        self.db.execute("INSERT INTO sessions VALUES (?,?,?)", (session.digest, user["id"], session.expiresAt))
        return session

    def getCurrentUser(self, sessionToken):
        if not sessionToken:
            return None
        row = self.db.execute("""
            SELECT u.*,s.expires_at FROM sessions s JOIN users u ON u.id=s.user_id WHERE token_hash=?
        """, (sha256(sessionToken.encode()).hexdigest(),)).fetchone()
        if row and Session(sessionToken, row["expires_at"]).isValid():
            return User(*row[:-1])
        return None

    def logout(self, token):
        self.db.execute("DELETE FROM sessions WHERE token_hash=?", (sha256(token.encode()).hexdigest(),))
