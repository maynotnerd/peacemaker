from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import json


LOCAL = timezone(timedelta(hours=5))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Problem(ValueError):
    """Сообщение для пользователя при недопустимой операции."""


@dataclass
class Document:
    fileName: str
    documentType: str
    fileContent: bytes | None
    uploadedAt: str = field(default_factory=now)
    id: int | None = None


@dataclass
class SupplementRequest:
    specialistId: int
    comment: str
    createdAt: str = field(default_factory=now)
    resolvedAt: str | None = None
    id: int | None = None

    def isOpen(self):
        return self.resolvedAt is None

    def resolve(self):
        self.resolvedAt = now()


@dataclass
class StatusHistory:
    status: str
    changedBy: int
    comment: str = ""
    changedAt: str = field(default_factory=now)
    id: int | None = None


@dataclass(frozen=True)
class Route:
    id: int
    code: str
    name: str
    conditions: str
    nextAction: str
    deadline: str

    def matches(self, questionnaire):
        return any(
            all(questionnaire[key] in allowed for key, allowed in variant.items())
            for variant in json.loads(self.conditions)
        )


@dataclass(frozen=True)
class RouteDecision:
    route: Route | None
    explanation: str
    nextAction: str | None = None
    deadline: str | None = None


class RoutePolicy:
    def __init__(self, routes):
        self.routes = routes

    def determine(self, questionnaire):
        for route in self.routes:
            if route.matches(questionnaire):
                return RouteDecision(route, f"{route.code} · {route.name}", route.nextAction, route.deadline)
        return RouteDecision(None, "По указанным сведениям ни один маршрут раздела 4 не подходит.")


@dataclass
class Result:
    specialistId: int
    routeId: int | None
    explanation: str
    nextAction: str | None
    deadline: str | None
    issuedAt: str = field(default_factory=now)
    id: int | None = None


@dataclass
class OperationResult:
    result: Result | None = None
    errorMessage: str | None = None


@dataclass
class Application:
    applicantId: int
    citizenship: str
    entryDate: str
    isHighlyQualified: bool
    isSpecialistFamilyMember: bool
    isResettlementParticipant: bool
    id: int | None = None
    status: str = ""
    submittedAt: str = field(default_factory=now)
    requests: list[SupplementRequest] = field(default_factory=list)
    documents: list[Document] = field(default_factory=list)
    history: list[StatusHistory] = field(default_factory=list)
    result: Result | None = None

    @property
    def questionnaire(self):
        return dict(citizenship=self.citizenship, entry_date=self.entryDate,
                    is_highly_qualified=self.isHighlyQualified,
                    is_specialist_family_member=self.isSpecialistFamilyMember,
                    is_resettlement_participant=self.isResettlementParticipant)

    @property
    def pending(self):
        return next((r for r in self.requests if r.isOpen()), None)

    def _transition(self, status, actor, comment=""):
        self.status = status
        self.history.append(StatusHistory(status, actor, comment))

    @staticmethod
    def validate(questionnaire, documents):
        try:
            entry = date.fromisoformat(questionnaire["entry_date"])
        except (ValueError, KeyError, TypeError):
            raise Problem("Укажите дату въезда.") from None
        if entry > datetime.now(LOCAL).date() or not questionnaire.get("citizenship"):
            raise Problem("Проверьте гражданство и дату въезда.")
        for key in ("is_highly_qualified", "is_specialist_family_member", "is_resettlement_participant"):
            if not isinstance(questionnaire.get(key), bool):
                raise Problem("Ответьте на все вопросы анкеты.")
        if len(documents) > 3 or any(not doc.fileContent or len(doc.fileContent) > 2 * 1024**2 for doc in documents):
            raise Problem("Допустимо до трёх непустых файлов, каждый до 2 МБ.")

    def submit(self):
        if self.status:
            raise Problem("Заявка уже отправлена.")
        self.validate(self.questionnaire, self.documents)
        self._transition("Подана", self.applicantId)

    def startReview(self, specialistId):
        if self.status != "Подана":
            raise Problem("Рассмотрение уже начато.")
        self._transition("На рассмотрении", specialistId)

    def requestSupplement(self, specialistId, comment):
        if not self.canComplete():
            raise Problem("Запрос возможен только при рассмотрении заявки.")
        if not 1 <= len(comment.strip()) <= 1000:
            raise Problem("Опишите дополнения в пределах 1000 символов.")
        request = SupplementRequest(specialistId, comment.strip())
        self.requests.append(request)
        self._transition("Требует дополнения", specialistId, request.comment)
        return request

    def sendSupplement(self, questionnaire, documents):
        if self.status != "Требует дополнения" or not self.pending:
            raise Problem("Нет открытого запроса дополнений.")
        self.validate(questionnaire, documents)
        if questionnaire == self.questionnaire and not documents:
            raise Problem("Исправьте сведения или приложите документ.")
        self.citizenship = questionnaire["citizenship"]
        self.entryDate = questionnaire["entry_date"]
        self.isHighlyQualified = questionnaire["is_highly_qualified"]
        self.isSpecialistFamilyMember = questionnaire["is_specialist_family_member"]
        self.isResettlementParticipant = questionnaire["is_resettlement_participant"]
        self.documents.extend(documents)
        self.pending.resolve()
        self._transition("На рассмотрении", self.applicantId, "Дополнения получены")

    def canComplete(self):
        return self.status == "На рассмотрении" and not self.pending and not self.result

    def complete(self, specialistId, routeDecision):
        if not self.canComplete():
            raise Problem("Завершение недоступно.")
        route = routeDecision.route
        self.result = Result(specialistId, route.id if route else None, routeDecision.explanation,
                             routeDecision.nextAction, routeDecision.deadline)
        self._transition("Завершена", specialistId)
        return self.result
