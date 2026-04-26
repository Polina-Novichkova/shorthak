import os
import csv
from io import StringIO
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import List, Optional
from sqlalchemy.orm import Session

from database import get_db, Candidate, VacancyQuestion

app = FastAPI(title="X5 Tech API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ========== МОДЕЛИ ==========
class CandidateCreate(BaseModel):
    name: str
    email: str
    phone: str
    citizen: str
    education: str


class QuestionCreate(BaseModel):
    vacancy_key: str
    question: str
    order: int


class QuestionUpdate(BaseModel):
    question: str


# ========== API КАНДИДАТОВ ==========
@app.post("/api/candidates")
def create_candidate(candidate: CandidateCreate, db: Session = Depends(get_db)):
    new_candidate = Candidate(
        name=candidate.name,
        email=candidate.email,
        phone=candidate.phone,
        citizen=candidate.citizen,
        education=candidate.education
    )
    db.add(new_candidate)
    db.commit()
    db.refresh(new_candidate)
    return {"id": new_candidate.id, "message": "Кандидат сохранён"}


@app.get("/api/candidates")
def get_candidates(db: Session = Depends(get_db)):
    return db.query(Candidate).order_by(Candidate.id.desc()).all()


# ========== API ВОПРОСОВ ==========
@app.get("/api/questions/{vacancy_key}")
def get_questions(vacancy_key: str, db: Session = Depends(get_db)):
    questions = db.query(VacancyQuestion).filter(
        VacancyQuestion.vacancy_key == vacancy_key
    ).order_by(VacancyQuestion.order).all()
    return questions


@app.post("/api/questions")
def create_question(q: QuestionCreate, db: Session = Depends(get_db)):
    new_question = VacancyQuestion(
        vacancy_key=q.vacancy_key,
        question=q.question,
        order=q.order
    )
    db.add(new_question)
    db.commit()
    return {"id": new_question.id}


@app.put("/api/questions/{question_id}")
def update_question(question_id: int, q: QuestionUpdate, db: Session = Depends(get_db)):
    question = db.query(VacancyQuestion).filter(VacancyQuestion.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Вопрос не найден")
    question.question = q.question
    db.commit()
    return {"message": "Вопрос обновлён"}


@app.delete("/api/questions/{question_id}")
def delete_question(question_id: int, db: Session = Depends(get_db)):
    db.query(VacancyQuestion).filter(VacancyQuestion.id == question_id).delete()
    db.commit()
    return {"message": "Вопрос удалён"}


@app.post("/api/questions/reset/{vacancy_key}")
def reset_questions(vacancy_key: str, db: Session = Depends(get_db)):
    defaults = {
        "backend": [
            "Расскажите о вашем опыте работы с базами данных (SQL/NoSQL).",
            "Какой язык программирования для бэкенда вы предпочитаете и почему?",
            "Что такое REST API? Объясните простыми словами.",
            "Был ли у вас опыт написания тестов? Расскажите.",
            "Как вы обеспечиваете безопасность API?"
        ],
        "frontend": [
            "Расскажите о вашем опыте работы с React или Vue.",
            "Что такое Virtual DOM и зачем он нужен?",
            "Как вы делаете адаптивную верстку?",
            "Как вы оптимизируете скорость загрузки страницы?",
            "Работали ли вы с TypeScript? Расскажите."
        ],
        "analyst": [
            "Расскажите о вашем опыте работы с SQL.",
            "Какие инструменты для визуализации данных вы используете?",
            "Опишите процесс анализа данных от начала до конца.",
            "Как вы проверяете гипотезы с помощью данных?",
            "Работали ли вы с Python (pandas, numpy)?"
        ]
    }

    if vacancy_key not in defaults:
        raise HTTPException(status_code=400, detail="Неизвестная вакансия")

    # Удаляем старые вопросы
    db.query(VacancyQuestion).filter(VacancyQuestion.vacancy_key == vacancy_key).delete()

    # Добавляем новые
    for idx, q in enumerate(defaults[vacancy_key]):
        new_q = VacancyQuestion(
            vacancy_key=vacancy_key,
            question=q,
            order=idx + 1
        )
        db.add(new_q)

    db.commit()
    return {"message": "Вопросы сброшены"}


@app.get("/api/export/csv")
def export_csv(db: Session = Depends(get_db)):
    candidates = db.query(Candidate).order_by(Candidate.id.desc()).all()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Имя", "Email", "Телефон", "Гражданство", "Образование", "Дата"])

    for c in candidates:
        writer.writerow([c.id, c.name, c.email, c.phone, c.citizen, c.education, c.timestamp])

    return StreamingResponse(
        iter([output.getvalue().encode('utf-8-sig')]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=candidates.csv"}
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)