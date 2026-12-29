from fastapi import HTTPException

from domain import OperationResult, RoutePolicy


class ReviewService:
    def __init__(self, repository):
        self.repository = repository

    def complete(self, applicationId, specialistId):
        application = self.repository.findById(applicationId)
        if not application.canComplete():
            if application.pending:
                return OperationResult(errorMessage="Дождитесь ответа заявителя на запрос дополнений.")
            return OperationResult(errorMessage="Завершение возможно только в статусе «На рассмотрении».")
        policy = RoutePolicy(self.repository.routes())
        decision = policy.determine(application.questionnaire)
        result = application.complete(specialistId, decision)
        self.repository.saveCompletion(application)
        return OperationResult(result=result)


class ReviewController:
    def __init__(self, user, service):
        self.user = user
        self.service = service

    def complete(self, applicationId):
        user = self.user
        if not user or user.role != "specialist":
            raise HTTPException(403)
        return self.service.complete(applicationId, user.id)


class ReviewForm:
    def __init__(self, controller):
        self.controller = controller

    def complete(self, applicationId):
        outcome = self.controller.complete(applicationId)
        if outcome.errorMessage:
            return self.showError(outcome.errorMessage)
        return self.showResult(outcome.result)

    def showError(self, message):
        return "error", message

    def showResult(self, result):
        return "success", "Результат выдан. " + result.explanation
