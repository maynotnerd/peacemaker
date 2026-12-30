from contextlib import asynccontextmanager, closing
from datetime import datetime
import os
from pathlib import Path
import secrets
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.datastructures import FormData, UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from auth import SessionService
from domain import Application, Document, LOCAL, Problem
from review import ReviewController, ReviewForm, ReviewService
from storage import ApplicationRepository, connect, migrate

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.getenv("DATA_DIR", ROOT / "data")) / "employment.sqlite3"
QUESTIONS = {
    "is_highly_qualified": "Есть статус высококвалифицированного специалиста?",
    "is_specialist_family_member": "Вы член семьи высококвалифицированного специалиста?",
    "is_resettlement_participant": "Вы участвуете в программе переселения?",
}


@asynccontextmanager
async def lifespan(app):
    migrate(DATABASE)
    yield


app = FastAPI(lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=secrets.token_hex(32), session_cookie="route_form")
app.mount("/static", StaticFiles(directory=ROOT / "static"))
templates = Jinja2Templates(directory=ROOT / "templates")


def localtime(value):
    return datetime.fromisoformat(value).astimezone(LOCAL).strftime("%d.%m.%Y %H:%M")


templates.env.filters["localtime"] = localtime


async def submitted_form(request: Request):
    async with request.form(max_files=10, max_fields=20) as form:
        if not request.session.get("csrf") or request.session["csrf"] != form.get("csrf"):
            raise HTTPException(400, "Обновите страницу и повторите отправку.")
        yield form


class Context:
    def __init__(self, request, db):
        self.request = request
        self.db = db
        self.repo = ApplicationRepository(db)
        self.auth = SessionService(db)
        self.token = request.cookies.get("route_token", "")
        self.user = self.auth.getCurrentUser(self.token)
        self.countries = dict(db.execute("SELECT code,name FROM countries"))
        self.questions = QUESTIONS
        self.today = datetime.now(LOCAL).date().isoformat()

    def require(self, role):
        if not self.user or self.user.role != role:
            raise HTTPException(403)

    def application(self, application_id):
        if not self.user:
            raise HTTPException(403)
        item = self.repo.findById(application_id)
        if self.user.role != "specialist" and self.user.id != item.applicantId:
            raise HTTPException(403)
        return item

    def page(self, name, *, error=None, **values):
        session = self.request.session
        session.setdefault("csrf", secrets.token_hex(24))
        messages = [("error", str(error))] if error else session.pop("messages", [])
        return templates.TemplateResponse(
            request=self.request, name=name,
            context=dict(g=self, session=session, messages=messages, **values),
            headers={"Cache-Control": "private, no-store"},
        )


def context(request: Request):
    with closing(connect(DATABASE)) as db, db:
        if request.method == "POST":
            db.execute("BEGIN IMMEDIATE")
        yield Context(request, db)


Page = Annotated[Context, Depends(context, scope="function")]
Form = Annotated[FormData, Depends(submitted_form)]


@app.exception_handler(StarletteHTTPException)
@app.exception_handler(RequestValidationError)
async def page_error(request: Request, error):
    status = 404 if isinstance(error, RequestValidationError) else error.status_code
    messages = {
        400: "Не удалось отправить форму. Откройте её заново и проверьте данные.",
        403: "Нет доступа. Проверьте, под какой учётной записью вы вошли.",
        404: "Страница или документ не найдены.",
        405: "Это действие недоступно.",
    }
    message = messages.get(status, "Не удалось выполнить действие.")
    if status == 400 and isinstance(error, HTTPException):
        message = error.detail
    elif status == 400 and request.headers.get("content-type", "").startswith("multipart/"):
        message = "Проверьте форму и вложения. Допустимо до трёх файлов по 2 МБ."
    return templates.TemplateResponse(
        request=request, name="error.html", status_code=status,
        context={"message": message, "g": None, "messages": []},
        headers=getattr(error, "headers", None),
    )


@app.exception_handler(Problem)
async def invalid(request: Request, error: Problem):
    request.session["messages"] = [("error", str(error))]
    path = request.url.path
    if request.method != "POST" or path.startswith("/access/"):
        path = "/"
    return RedirectResponse(path, 303)


def inputs(form, countries):
    citizenship = form.get("citizenship")
    data = {"citizenship": citizenship if citizenship in countries else None,
            "entry_date": form.get("entry_date", "")}
    for key in QUESTIONS:
        data[key] = {"yes": True, "no": False}.get(form.get(key))
    return data


def attachments(form):
    uploads = [file for file in form.getlist("documents") if isinstance(file, UploadFile) and file.filename]
    if len(uploads) > 3:
        raise Problem("Выберите не более трёх файлов и прикрепите их заново.")
    documents = []
    for upload in uploads:
        content = upload.file.read(2 * 1024**2 + 1)
        documents.append(Document(Path(upload.filename).name,
                                  upload.content_type or "application/octet-stream", content))
    return documents


@app.post("/access/{action}")
def access(action: str, form: Form, ctx: Page):
    if action not in ("register", "login", "logout"):
        raise HTTPException(404)
    response = RedirectResponse("/", 303)
    if action == "logout":
        ctx.auth.logout(ctx.token)
        response.delete_cookie("route_token")
    else:
        phone, code = form.get("phone", ""), form.get("code", "")
        name = form.get("name", "")
        try:
            if action == "register":
                ctx.auth.register(phone, code, name)
            active = ctx.auth.login(phone, code)
        except Problem as error:
            return ctx.page("access.html", error=error, action=action, phone=phone, full_name=name)
        response.set_cookie("route_token", active.token, httponly=True, max_age=86400)
    ctx.request.session.clear()
    return response


@app.get("/")
def index(ctx: Page, view: str = ""):
    if not ctx.user:
        return ctx.page("access.html")
    rows = (ctx.repo.findForReview() if ctx.user.role == "specialist"
            else ctx.repo.findByApplicant(ctx.user.id))
    archive = view == "history"
    if archive:
        rows = [row for row in rows if row["status"] == "Завершена"]
    return ctx.page("list.html", rows=rows, archive=archive)


@app.get("/new")
def new(ctx: Page):
    ctx.require("applicant")
    return ctx.page("new.html", q={})


@app.post("/new")
def submit(form: Form, ctx: Page):
    ctx.require("applicant")
    data = inputs(form, ctx.countries)
    item = Application(ctx.user.id, data["citizenship"], data["entry_date"],
                       data["is_highly_qualified"], data["is_specialist_family_member"],
                       data["is_resettlement_participant"])
    try:
        item.documents = attachments(form)
        item.submit()
    except Problem as error:
        return ctx.page("new.html", q=data, error=error)
    ctx.repo.save(item)
    return RedirectResponse(f"/applications/{item.id}", 303)


@app.get("/applications/{application_id}")
def details(application_id: int, ctx: Page):
    item = ctx.application(application_id)
    return application_page(ctx, item, item.questionnaire)


def application_page(ctx, item, questionnaire, **values):
    applicant = ctx.db.execute("SELECT full_name FROM users WHERE id=?", (item.applicantId,)).fetchone()[0]
    return ctx.page("details.html", item=item, applicant=applicant, q=questionnaire, **values)


@app.post("/applications/{application_id}")
def update(application_id: int, form: Form, ctx: Page):
    action = form.get("action")
    if action == "complete":
        controller = ReviewController(ctx.user, ReviewService(ctx.repo))
        ctx.request.session["messages"] = [ReviewForm(controller).complete(application_id)]
    else:
        item = ctx.application(application_id)
        if action == "supplement":
            ctx.require("applicant")
            if not item.pending or str(item.pending.id) != form.get("request_id"):
                raise Problem("Обновите заявку. Запрос уже изменился.")
            data = inputs(form, ctx.countries)
            try:
                item.sendSupplement(data, attachments(form))
            except Problem as error:
                return application_page(ctx, item, data, error=error)
        elif action == "start":
            ctx.require("specialist")
            item.startReview(ctx.user.id)
        elif action == "request":
            ctx.require("specialist")
            comment = form.get("comment", "")
            try:
                item.requestSupplement(ctx.user.id, comment)
            except Problem as error:
                return application_page(ctx, item, item.questionnaire, error=error, comment=comment)
        else:
            raise HTTPException(400)
        ctx.repo.save(item)
    return RedirectResponse(f"/applications/{application_id}", 303)


@app.get("/documents/{document_id}")
def download(document_id: int, ctx: Page):
    row = ctx.db.execute("SELECT application_id FROM documents WHERE id=?", (document_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    ctx.application(row[0])
    file = ctx.db.execute("SELECT file_name,file_content FROM documents WHERE id=?", (document_id,)).fetchone()
    name = quote(file["file_name"], safe="")
    return Response(file["file_content"], media_type="application/octet-stream",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}",
                             "Cache-Control": "private, no-store"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "3000")))
