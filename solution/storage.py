from pathlib import Path
import sqlite3

from domain import Application, Document, Problem, Result, Route, StatusHistory, SupplementRequest


def connect(path):
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def migrate(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        for script in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            number = int(script.name.split("_")[0])
            if number > version:
                sql = script.read_text(encoding="utf-8-sig")
                db.executescript(f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version={number};\nCOMMIT;")
    finally:
        db.close()


class ApplicationRepository:
    def __init__(self, db):
        self.db = db

    def routes(self):
        rows = self.db.execute("""
            SELECT id, code, name, conditions, next_action, deadline FROM routes ORDER BY priority
        """)
        return [Route(*row) for row in rows]

    def _list(self, condition, params):
        return self.db.execute("""
            SELECT a.id, a.status, a.submitted_at, u.full_name
            FROM applications a JOIN users u ON a.applicant_id=u.id
        """ + condition + " ORDER BY a.id DESC", params).fetchall()

    def findByApplicant(self, applicantId):
        return self._list(" WHERE a.applicant_id=?", (applicantId,))

    def findForReview(self):
        return self._list("", ())

    def findById(self, applicationId):
        args = (applicationId,)
        row = self.db.execute("SELECT * FROM applications WHERE id=?", args).fetchone()
        if not row:
            raise Problem("Заявка недоступна.")
        app = Application(row["applicant_id"], row["citizenship"], row["entry_date"],
                          bool(row["is_highly_qualified"]), bool(row["is_specialist_family_member"]),
                          bool(row["is_resettlement_participant"]), row["id"], row["status"], row["submitted_at"])
        app.requests = [SupplementRequest(*r) for r in self.db.execute("""
            SELECT specialist_id,comment,created_at,resolved_at,id FROM supplement_requests
            WHERE application_id=? ORDER BY id DESC
        """, args)]
        app.documents = [Document(*r) for r in self.db.execute("""
            SELECT file_name,document_type,NULL,uploaded_at,id FROM documents
            WHERE application_id=? ORDER BY id
        """, args)]
        app.history = [StatusHistory(*r) for r in self.db.execute("""
            SELECT status,changed_by,comment,changed_at,id FROM status_history
            WHERE application_id=? ORDER BY id
        """, args)]
        result = self.db.execute("""
            SELECT specialist_id,route_id,explanation,next_action,deadline,issued_at,id
            FROM results WHERE application_id=?
        """, args).fetchone()
        if result:
            app.result = Result(*result)
        return app

    def save(self, application):
        db = self.db
        fields = (*application.questionnaire.values(), application.status)
        if application.id is None:
            application.id = db.execute("""
                INSERT INTO applications(citizenship,entry_date,is_highly_qualified,
                  is_specialist_family_member,is_resettlement_participant,status,applicant_id,submitted_at)
                VALUES (?,?,?,?,?,?,?,?)
            """, (*fields, application.applicantId, application.submittedAt)).lastrowid
        else:
            db.execute("""
                UPDATE applications SET citizenship=?,entry_date=?,is_highly_qualified=?,
                  is_specialist_family_member=?,is_resettlement_participant=?,status=? WHERE id=?
            """, (*fields, application.id))
        for doc in application.documents:
            if doc.id is None:
                doc.id = db.execute("""
                    INSERT INTO documents(application_id,document_type,file_name,file_content,uploaded_at)
                    VALUES (?,?,?,?,?)
                """, (application.id, doc.documentType, doc.fileName, doc.fileContent, doc.uploadedAt)).lastrowid
        for req in application.requests:
            if req.id is None:
                req.id = db.execute("""
                    INSERT INTO supplement_requests(application_id,specialist_id,comment,created_at)
                    VALUES (?,?,?,?)
                """, (application.id, req.specialistId, req.comment, req.createdAt)).lastrowid
            elif req.resolvedAt:
                db.execute("UPDATE supplement_requests SET resolved_at=? WHERE id=? AND resolved_at IS NULL",
                           (req.resolvedAt, req.id))
        for event in application.history:
            if event.id is None:
                event.id = db.execute("""
                    INSERT INTO status_history(application_id,changed_by,status,changed_at,comment)
                    VALUES (?,?,?,?,?)
                """, (application.id, event.changedBy, event.status, event.changedAt, event.comment)).lastrowid

    def saveCompletion(self, application):
        self.save(application)
        result = application.result
        result.id = self.db.execute("""
            INSERT INTO results(application_id,specialist_id,route_id,explanation,issued_at,next_action,deadline)
            VALUES (?,?,?,?,?,?,?)
        """, (application.id, result.specialistId, result.routeId, result.explanation,
              result.issuedAt, result.nextAction, result.deadline)).lastrowid
