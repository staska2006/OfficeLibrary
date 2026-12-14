#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OfficeLibrary — Настольное приложение корпоративной библиотеки (Python + Tkinter + SQLite).
Разработано для курсового проекта по курсу «Базы данных».
Работает полностью автономно (только стандартная библиотека Python, без внешних зависимостей).
Поддерживает сборку в единый исполняемый файл OfficeLibrary.exe через PyInstaller.
"""

from collections import Counter
import csv
from datetime import datetime, timedelta
import html
import os
import sqlite3
import sys
import webbrowser

import tkinter as tk
from tkinter import filedialog, messagebox, ttk


# ==================== ОПРЕДЕЛЕНИЕ ПАПКИ ПРИЛОЖЕНИЯ ====================

if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

DB_PATH = os.path.join(APP_DIR, "office_library.db")


# ==================== РАБОТА С БАЗОЙ ДАННЫХ (SQLITE) ====================

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS departments (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS employees (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS books (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT NOT NULL,
    author       TEXT NOT NULL,
    category_id  INTEGER NOT NULL,
    isbn         TEXT UNIQUE,
    publish_year INTEGER CHECK (publish_year IS NULL OR (publish_year >= 1900 AND publish_year <= 2100)),
    description  TEXT,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS book_copies (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id          INTEGER NOT NULL,
    inventory_number TEXT NOT NULL UNIQUE,
    shelf_location   TEXT NOT NULL DEFAULT 'Офис 1, стеллаж A1',
    is_available     INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS loans (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    copy_id     INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    borrowed_at TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    returned_at TEXT,
    CHECK (due_date >= borrowed_at),
    FOREIGN KEY (copy_id) REFERENCES book_copies(id) ON DELETE RESTRICT,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE RESTRICT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_active_loan_per_copy
    ON loans(copy_id)
    WHERE returned_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_books_title       ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author      ON books(author);
CREATE INDEX IF NOT EXISTS idx_books_category_id ON books(category_id);
CREATE INDEX IF NOT EXISTS idx_copies_book_id    ON book_copies(book_id);
CREATE INDEX IF NOT EXISTS idx_loans_employee_id ON loans(employee_id);
CREATE INDEX IF NOT EXISTS idx_loans_due_date    ON loans(due_date);

CREATE TRIGGER IF NOT EXISTS trg_loan_before_insert
BEFORE INSERT ON loans
WHEN NEW.returned_at IS NULL
BEGIN
    SELECT CASE
        WHEN (SELECT is_available FROM book_copies WHERE id = NEW.copy_id) = 0
        THEN RAISE(ABORT, 'Экземпляр уже выдан другому сотруднику')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_loan_after_insert
AFTER INSERT ON loans
WHEN NEW.returned_at IS NULL
BEGIN
    UPDATE book_copies
    SET is_available = 0
    WHERE id = NEW.copy_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_loan_after_return
AFTER UPDATE OF returned_at ON loans
WHEN OLD.returned_at IS NULL AND NEW.returned_at IS NOT NULL
BEGIN
    UPDATE book_copies
    SET is_available = 1
    WHERE id = NEW.copy_id;
END;

CREATE TRIGGER IF NOT EXISTS trg_copy_before_delete
BEFORE DELETE ON book_copies
WHEN OLD.is_available = 0
BEGIN
    SELECT RAISE(ABORT, 'Нельзя удалить экземпляр, который сейчас находится на руках');
END;
"""


class LibraryDB:
    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.init_db()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.create_function("PYLOWER", 1, lambda s: s.lower() if isinstance(s, str) else s)
        return conn

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            count = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
            if count == 0:
                self._seed_demo_data(conn)
            conn.commit()

    def _seed_demo_data(self, conn: sqlite3.Connection) -> None:
        dept_names = [
            "Backend-разработка",
            "Аналитика данных",
            "Тестирование (QA)",
            "Управление проектами",
            "Дизайн и UX",
        ]
        dept_ids = {}
        for name in dept_names:
            cur = conn.execute("INSERT INTO departments (name) VALUES (?)", (name,))
            dept_ids[name] = cur.lastrowid

        employees = [
            ("Анна Смирнова", "a.smirnova@company.ru", "Backend-разработка"),
            ("Иван Петров", "i.petrov@company.ru", "Аналитика данных"),
            ("Елена Соколова", "e.sokolova@company.ru", "Тестирование (QA)"),
            ("Дмитрий Волков", "d.volkov@company.ru", "Управление проектами"),
            ("Мария Кузнецова", "m.kuznetsova@company.ru", "Дизайн и UX"),
        ]
        emp_ids = []
        for fio, email, dept in employees:
            cur = conn.execute(
                "INSERT INTO employees (full_name, email, department_id) VALUES (?, ?, ?)",
                (fio, email, dept_ids[dept]),
            )
            emp_ids.append(cur.lastrowid)

        cat_names = ["Архитектура", "Python", "Алгоритмы", "Менеджмент", "Коммуникации", "Базы данных"]
        cat_ids = {}
        for name in cat_names:
            cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
            cat_ids[name] = cur.lastrowid

        books_data = [
            (
                "Чистая архитектура", "Роберт Мартин", "Архитектура",
                "978-5-4461-0772-8", 2018,
                "Принципы проектирования гибких и масштабируемых программных систем.",
                [("INV-001", "Стеллаж A1, полка 1"), ("INV-002", "Стеллаж A1, полка 1")],
            ),
            (
                "Чистый код", "Роберт Мартин", "Архитектура",
                "978-5-4461-0960-9", 2019,
                "Практическое руководство по написанию понятного и поддерживаемого кода.",
                [("INV-003", "Стеллаж A1, полка 2"), ("INV-004", "Стеллаж A1, полка 2")],
            ),
            (
                "Высоконагруженные приложения", "Мартин Клеппман", "Базы данных",
                "978-5-4461-0491-8", 2021,
                "Программирование, масштабирование и поддержка распределённых систем и хранилищ.",
                [("INV-005", "Стеллаж A2, полка 1"), ("INV-006", "Стеллаж A2, полка 1")],
            ),
            (
                "Python. К вершинам мастерства", "Лусиану Рамалью", "Python",
                "978-5-97060-989-7", 2022,
                "Идиоматический Python, модель данных, структуры, асинхронность.",
                [("INV-007", "Стеллаж B1, полка 1"), ("INV-008", "Стеллаж B1, полка 1")],
            ),
            (
                "Грокаем алгоритмы", "Адитья Бхаргава", "Алгоритмы",
                "978-5-4461-0923-4", 2020,
                "Иллюстрированное и понятное пособие по базовым структурам данных и алгоритмам.",
                [("INV-009", "Стеллаж B2, полка 1")],
            ),
            (
                "SQL. Сборник рецептов", "Энтони Молинаро", "Базы данных",
                "978-5-93286-215-5", 2021,
                "Практические решения сложных задач на языке SQL для аналитиков и разработчиков.",
                [("INV-010", "Стеллаж A2, полка 2"), ("INV-011", "Стеллаж A2, полка 2")],
            ),
            (
                "Deadline. Роман об управлении проектами", "Том ДеМарко", "Менеджмент",
                "978-5-00100-467-7", 2017,
                "Увлекательная бизнес-история об управлении командами разработки.",
                [("INV-012", "Стеллаж C1, полка 1"), ("INV-013", "Стеллаж C1, полка 1")],
            ),
            (
                "Пиши, сокращай", "Максим Ильяхов", "Коммуникации",
                "978-5-9614-5967-8", 2020,
                "Как создавать сильный и понятный текст для документации, писем и презентаций.",
                [("INV-014", "Стеллаж C2, полка 2")],
            ),
            (
                "Психология влияния", "Роберт Чалдини", "Менеджмент",
                "978-5-4461-1122-0", 2019,
                "Классическое исследование принципов убеждения и делового общения.",
                [("INV-015", "Стеллаж C1, полка 2")],
            ),
        ]

        copies_map = {}
        for title, author, cat, isbn, year, desc, copies in books_data:
            cur = conn.execute(
                """
                INSERT INTO books (title, author, category_id, isbn, publish_year, description)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title, author, cat_ids[cat], isbn, year, desc),
            )
            book_id = cur.lastrowid
            for inv, shelf in copies:
                c_cur = conn.execute(
                    """
                    INSERT INTO book_copies (book_id, inventory_number, shelf_location, is_available)
                    VALUES (?, ?, ?, 1)
                    """,
                    (book_id, inv, shelf),
                )
                copies_map[inv] = c_cur.lastrowid

        now = datetime.now()
        fmt = lambda dt: dt.strftime("%Y-%m-%d %H:%M:%S")

        # Завершённые выдачи (история чтения)
        past_loans = [
            (copies_map["INV-001"], emp_ids[0], now - timedelta(days=40), now - timedelta(days=26), now - timedelta(days=29)),
            (copies_map["INV-009"], emp_ids[0], now - timedelta(days=24), now - timedelta(days=10), now - timedelta(days=15)),
            (copies_map["INV-010"], emp_ids[0], now - timedelta(days=13), now + timedelta(days=1), now - timedelta(days=4)),
            (copies_map["INV-005"], emp_ids[1], now - timedelta(days=32), now - timedelta(days=18), now - timedelta(days=20)),
            (copies_map["INV-007"], emp_ids[1], now - timedelta(days=16), now - timedelta(days=2), now - timedelta(days=5)),
            (copies_map["INV-014"], emp_ids[2], now - timedelta(days=25), now - timedelta(days=11), now - timedelta(days=14)),
            (copies_map["INV-012"], emp_ids[3], now - timedelta(days=30), now - timedelta(days=16), now - timedelta(days=19)),
            (copies_map["INV-015"], emp_ids[4], now - timedelta(days=20), now - timedelta(days=6), now - timedelta(days=10)),
        ]
        for copy_id, emp_id, b_at, d_at, r_at in past_loans:
            conn.execute(
                """
                INSERT INTO loans (copy_id, employee_id, borrowed_at, due_date, returned_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (copy_id, emp_id, fmt(b_at), fmt(d_at), fmt(r_at)),
            )

        # Активные выдачи (триггер trg_loan_after_insert сам установит is_available = 0)
        active_loans = [
            (copies_map["INV-007"], emp_ids[0], now - timedelta(days=3), now + timedelta(days=11)),
            (copies_map["INV-003"], emp_ids[1], now - timedelta(days=19), now - timedelta(days=5)),  # просрочена
            (copies_map["INV-013"], emp_ids[2], now - timedelta(days=2), now + timedelta(days=12)),
            (copies_map["INV-006"], emp_ids[3], now - timedelta(days=17), now - timedelta(days=3)),  # просрочена
        ]
        for copy_id, emp_id, b_at, d_at in active_loans:
            conn.execute(
                """
                INSERT INTO loans (copy_id, employee_id, borrowed_at, due_date, returned_at)
                VALUES (?, ?, ?, ?, NULL)
                """,
                (copy_id, emp_id, fmt(b_at), fmt(d_at)),
            )

    # ---------- Справочники ----------

    def get_departments(self):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT id, name FROM departments ORDER BY name").fetchall()]

    def get_or_create_department(self, name: str) -> int:
        name = name.strip()
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM departments WHERE PYLOWER(name) = ?", (name.lower(),)).fetchone()
            if row:
                return row["id"]
            cur = conn.execute("INSERT INTO departments (name) VALUES (?)", (name,))
            conn.commit()
            return cur.lastrowid

    def get_categories(self):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT id, name FROM categories ORDER BY name").fetchall()]

    def get_or_create_category(self, name: str) -> int:
        name = name.strip()
        with self.connect() as conn:
            row = conn.execute("SELECT id FROM categories WHERE PYLOWER(name) = ?", (name.lower(),)).fetchone()
            if row:
                return row["id"]
            cur = conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))
            conn.commit()
            return cur.lastrowid

    # ---------- Сотрудники ----------

    def list_employees(self):
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT e.id, e.full_name, e.email, d.name AS department
                FROM employees e
                JOIN departments d ON d.id = e.department_id
                ORDER BY e.full_name
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def create_employee(self, full_name: str, email: str, department_name: str) -> int:
        full_name = full_name.strip()
        email = email.strip()
        department_name = department_name.strip()
        if len(full_name) < 2:
            raise ValueError("Введите ФИО сотрудника (минимум 2 символа).")
        if "@" not in email or "." not in email:
            raise ValueError("Введите корректный корпоративный Email.")
        if len(department_name) < 2:
            raise ValueError("Укажите название отдела.")

        dept_id = self.get_or_create_department(department_name)
        with self.connect() as conn:
            try:
                cur = conn.execute(
                    "INSERT INTO employees (full_name, email, department_id) VALUES (?, ?, ?)",
                    (full_name, email, dept_id),
                )
                conn.commit()
                return cur.lastrowid
            except sqlite3.IntegrityError:
                raise ValueError("Сотрудник с таким email уже зарегистрирован.")

    def delete_employee(self, employee_id: int) -> None:
        with self.connect() as conn:
            active = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE employee_id = ? AND returned_at IS NULL",
                (employee_id,),
            ).fetchone()[0]
            if active > 0:
                raise ValueError("Нельзя удалить сотрудника, пока у него на руках есть книги.")
            total = conn.execute(
                "SELECT COUNT(*) FROM loans WHERE employee_id = ?",
                (employee_id,),
            ).fetchone()[0]
            if total > 0:
                raise ValueError("У сотрудника есть история выдач в архиве — удаление запрещено для сохранности статистики.")
            conn.execute("DELETE FROM employees WHERE id = ?", (employee_id,))
            conn.commit()

    # ---------- Книги и экземпляры ----------

    def search_books(self, query: str = "", category: str = "", only_available: bool = False, sort_by: str = "title"):
        sort_map = {
            "title": "b.title ASC",
            "author": "b.author ASC, b.title ASC",
            "category": "cat.name ASC, b.title ASC",
            "available": "available_copies DESC, b.title ASC",
        }
        order_clause = sort_map.get(sort_by, "b.title ASC")

        sql = """
            SELECT b.id, b.title, b.author, cat.name AS category,
                   b.isbn, b.publish_year, b.description,
                   COUNT(c.id) AS total_copies,
                   COALESCE(SUM(c.is_available), 0) AS available_copies
            FROM books b
            JOIN categories cat ON cat.id = b.category_id
            LEFT JOIN book_copies c ON c.book_id = b.id
            WHERE 1=1
        """
        params = []
        if query.strip():
            like = f"%{query.strip().lower()}%"
            sql += " AND (PYLOWER(b.title) LIKE ? OR PYLOWER(b.author) LIKE ? OR PYLOWER(cat.name) LIKE ?)"
            params.extend([like, like, like])
        if category and category != "Все категории":
            sql += " AND cat.name = ?"
            params.append(category)

        sql += " GROUP BY b.id"
        if only_available:
            sql += " HAVING available_copies > 0"
        sql += f" ORDER BY {order_clause}"

        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def get_book_detail(self, book_id: int):
        with self.connect() as conn:
            book = conn.execute(
                """
                SELECT b.id, b.title, b.author, cat.name AS category,
                       b.isbn, b.publish_year, b.description
                FROM books b
                JOIN categories cat ON cat.id = b.category_id
                WHERE b.id = ?
                """,
                (book_id,),
            ).fetchone()
            if not book:
                return None

            copies = conn.execute(
                """
                SELECT c.id, c.inventory_number, c.shelf_location, c.is_available,
                       l.id AS active_loan_id, l.due_date AS current_due_date,
                       e.full_name AS borrower_name
                FROM book_copies c
                LEFT JOIN loans l ON l.copy_id = c.id AND l.returned_at IS NULL
                LEFT JOIN employees e ON e.id = l.employee_id
                WHERE c.book_id = ?
                ORDER BY c.id
                """,
                (book_id,),
            ).fetchall()

            result = dict(book)
            result["copies"] = [dict(c) for c in copies]
            return result

    def create_book(
        self,
        title: str,
        author: str,
        category_name: str,
        isbn: str = "",
        publish_year: str = "",
        description: str = "",
        copies_count: int = 1,
        shelf_location: str = "Стеллаж A1, полка 1",
    ) -> int:
        title = title.strip()
        author = author.strip()
        category_name = category_name.strip()
        isbn_val = isbn.strip() or None
        desc_val = description.strip() or None
        year_val = None
        if str(publish_year).strip():
            try:
                year_val = int(str(publish_year).strip())
            except ValueError:
                raise ValueError("Год издания должен быть числом (например, 2022).")
            if not (1900 <= year_val <= 2100):
                raise ValueError("Год издания должен быть в диапазоне 1900–2100.")

        if not title or not author or not category_name:
            raise ValueError("Заполните обязательные поля: Название, Автор и Категория.")
        if copies_count < 0 or copies_count > 50:
            raise ValueError("Количество экземпляров должно быть от 0 до 50.")

        cat_id = self.get_or_create_category(category_name)
        with self.connect() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO books (title, author, category_id, isbn, publish_year, description)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (title, author, cat_id, isbn_val, year_val, desc_val),
                )
                book_id = cur.lastrowid
                max_copy = conn.execute("SELECT COALESCE(MAX(id), 0) FROM book_copies").fetchone()[0]
                for i in range(1, copies_count + 1):
                    inv = f"INV-{max_copy + i:03d}"
                    conn.execute(
                        """
                        INSERT INTO book_copies (book_id, inventory_number, shelf_location, is_available)
                        VALUES (?, ?, ?, 1)
                        """,
                        (book_id, inv, shelf_location.strip() or "Стеллаж A1, полка 1"),
                    )
                conn.commit()
                return book_id
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Ошибка сохранения книги (возможно, дубликат ISBN): {exc}")

    def update_book(
        self, book_id: int, title: str, author: str, category_name: str, isbn: str, publish_year: str, description: str
    ) -> None:
        title = title.strip()
        author = author.strip()
        category_name = category_name.strip()
        if not title or not author or not category_name:
            raise ValueError("Название, автор и категория обязательны.")
        year_val = int(publish_year.strip()) if str(publish_year).strip() else None
        cat_id = self.get_or_create_category(category_name)
        with self.connect() as conn:
            try:
                conn.execute(
                    """
                    UPDATE books
                    SET title = ?, author = ?, category_id = ?, isbn = ?, publish_year = ?, description = ?
                    WHERE id = ?
                    """,
                    (title, author, cat_id, isbn.strip() or None, year_val, description.strip() or None, book_id),
                )
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Ошибка обновления книги: {exc}")

    def delete_book(self, book_id: int) -> None:
        with self.connect() as conn:
            active = conn.execute(
                """
                SELECT COUNT(*) FROM loans l
                JOIN book_copies c ON c.id = l.copy_id
                WHERE c.book_id = ? AND l.returned_at IS NULL
                """,
                (book_id,),
            ).fetchone()[0]
            if active > 0:
                raise ValueError("Нельзя удалить книгу, пока её экземпляры находятся на руках у сотрудников.")
            conn.execute(
                "DELETE FROM loans WHERE copy_id IN (SELECT id FROM book_copies WHERE book_id = ?)",
                (book_id,),
            )
            conn.execute("DELETE FROM books WHERE id = ?", (book_id,))
            conn.commit()

    def add_book_copy(self, book_id: int, inventory_number: str = "", shelf_location: str = "Стеллаж A1, полка 1") -> int:
        with self.connect() as conn:
            inv = inventory_number.strip()
            if not inv:
                max_copy = conn.execute("SELECT COALESCE(MAX(id), 0) FROM book_copies").fetchone()[0]
                inv = f"INV-{max_copy + 1:03d}"
            try:
                cur = conn.execute(
                    """
                    INSERT INTO book_copies (book_id, inventory_number, shelf_location, is_available)
                    VALUES (?, ?, ?, 1)
                    """,
                    (book_id, inv, shelf_location.strip() or "Стеллаж A1, полка 1"),
                )
                conn.commit()
                return cur.lastrowid
            except sqlite3.IntegrityError:
                raise ValueError(f"Экземпляр с инвентарным номером «{inv}» уже существует.")

    def delete_book_copy(self, copy_id: int) -> None:
        with self.connect() as conn:
            try:
                # История завершённых выдач этого экземпляра очищается только если он свободен
                row = conn.execute("SELECT is_available FROM book_copies WHERE id = ?", (copy_id,)).fetchone()
                if not row:
                    return
                if row["is_available"] == 0:
                    # Позволяем сработать триггеру или сразу возвращаем понятное сообщение
                    conn.execute("DELETE FROM book_copies WHERE id = ?", (copy_id,))
                else:
                    conn.execute("DELETE FROM loans WHERE copy_id = ? AND returned_at IS NOT NULL", (copy_id,))
                    conn.execute("DELETE FROM book_copies WHERE id = ?", (copy_id,))
                conn.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError(str(exc))

    # ---------- Выдачи и возвраты ----------

    def borrow_copy(self, employee_id: int, copy_id: int, loan_days: int = 14) -> dict:
        if not (1 <= loan_days <= 90):
            raise ValueError("Срок выдачи должен составлять от 1 до 90 дней.")
        now = datetime.now()
        borrowed_at = now.strftime("%Y-%m-%d %H:%M:%S")
        due_date = (now + timedelta(days=loan_days)).strftime("%Y-%m-%d %H:%M:%S")

        with self.connect() as conn:
            try:
                # Триггеры trg_loan_before_insert и trg_loan_after_insert автоматически
                # проверяют доступность и переводят экземпляр в статус is_available = 0
                cur = conn.execute(
                    """
                    INSERT INTO loans (copy_id, employee_id, borrowed_at, due_date, returned_at)
                    VALUES (?, ?, ?, ?, NULL)
                    """,
                    (copy_id, employee_id, borrowed_at, due_date),
                )
                conn.commit()
                return {"id": cur.lastrowid, "borrowed_at": borrowed_at, "due_date": due_date}
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Невозможно оформить выдачу: {exc}")

    def return_loan(self, loan_id: int) -> None:
        returned_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.connect() as conn:
            row = conn.execute("SELECT returned_at FROM loans WHERE id = ?", (loan_id,)).fetchone()
            if not row:
                raise ValueError("Запись о выдаче не найдена.")
            if row["returned_at"] is not None:
                raise ValueError("Книга по этой выдаче уже возвращена.")
            # Триггер trg_loan_after_return автоматически вернёт book_copies.is_available = 1
            conn.execute("UPDATE loans SET returned_at = ? WHERE id = ?", (returned_at, loan_id))
            conn.commit()

    def get_employee_loans(self, employee_id: int):
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT l.id, l.copy_id, c.inventory_number, c.shelf_location,
                       b.id AS book_id, b.title, b.author, cat.name AS category,
                       l.borrowed_at, l.due_date, l.returned_at
                FROM loans l
                JOIN book_copies c ON c.id = l.copy_id
                JOIN books b ON b.id = c.book_id
                JOIN categories cat ON cat.id = b.category_id
                WHERE l.employee_id = ?
                ORDER BY l.borrowed_at DESC
                """,
                (employee_id,),
            ).fetchall()

        now = datetime.now()
        active, past = [], []
        for r in rows:
            item = dict(r)
            due_dt = datetime.strptime(r["due_date"], "%Y-%m-%d %H:%M:%S")
            b_dt = datetime.strptime(r["borrowed_at"], "%Y-%m-%d %H:%M:%S")
            if r["returned_at"] is None:
                item["is_overdue"] = due_dt < now
                item["days_left"] = (due_dt.date() - now.date()).days
                active.append(item)
            else:
                ret_dt = datetime.strptime(r["returned_at"], "%Y-%m-%d %H:%M:%S")
                item["reading_days"] = max(1, round((ret_dt - b_dt).total_seconds() / 86400))
                past.append(item)
        return active, past

    # ---------- Рекомендации и статистика ----------

    def get_recommendations(self, employee_id: int, limit: int = 8):
        with self.connect() as conn:
            user_books = conn.execute(
                """
                SELECT DISTINCT b.id, b.author, cat.name AS category
                FROM loans l
                JOIN book_copies c ON c.id = l.copy_id
                JOIN books b ON b.id = c.book_id
                JOIN categories cat ON cat.id = b.category_id
                WHERE l.employee_id = ?
                """,
                (employee_id,),
            ).fetchall()

            seen_ids = {r["id"] for r in user_books}
            cat_prefs = Counter(r["category"] for r in user_books)
            author_prefs = Counter(r["author"] for r in user_books)

            pop_rows = conn.execute(
                """
                SELECT c.book_id, COUNT(l.id) AS cnt
                FROM loans l
                JOIN book_copies c ON c.id = l.copy_id
                GROUP BY c.book_id
                """
            ).fetchall()
            pop_map = {r["book_id"]: r["cnt"] for r in pop_rows}

        all_books = self.search_books()
        scored = []
        for b in all_books:
            if b["id"] in seen_ids:
                continue
            a_hits = author_prefs.get(b["author"], 0)
            c_hits = cat_prefs.get(b["category"], 0)
            pop = pop_map.get(b["id"], 0)
            avail_bonus = 0.5 if b["available_copies"] > 0 else 0.0
            score = round(a_hits * 3.0 + c_hits * 2.0 + pop * 0.5 + avail_bonus, 2)

            reasons = []
            if a_hits > 0:
                reasons.append(f"вы уже читали автора «{b['author']}»")
            if c_hits > 0:
                reasons.append(f"любимая категория «{b['category']}»")
            if not reasons:
                reasons.append("популярна у коллег" if pop > 0 else "новинка библиотеки")

            scored.append({
                "book_id": b["id"],
                "title": b["title"],
                "author": b["author"],
                "category": b["category"],
                "available_copies": b["available_copies"],
                "total_copies": b["total_copies"],
                "reason": "; ".join(reasons).capitalize(),
                "score": score,
            })

        scored.sort(key=lambda x: (-x["score"], -x["available_copies"], x["title"]))
        return scored[:limit]

    def get_dashboard_stats(self, employee_id: int):
        with self.connect() as conn:
            now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            lib = {
                "total_books": conn.execute("SELECT COUNT(*) FROM books").fetchone()[0],
                "total_copies": conn.execute("SELECT COUNT(*) FROM book_copies").fetchone()[0],
                "available_copies": conn.execute("SELECT COUNT(*) FROM book_copies WHERE is_available = 1").fetchone()[0],
                "active_loans": conn.execute("SELECT COUNT(*) FROM loans WHERE returned_at IS NULL").fetchone()[0],
                "overdue_loans": conn.execute(
                    "SELECT COUNT(*) FROM loans WHERE returned_at IS NULL AND due_date < ?",
                    (now_s,),
                ).fetchone()[0],
                "total_returned": conn.execute("SELECT COUNT(*) FROM loans WHERE returned_at IS NOT NULL").fetchone()[0],
            }

            by_cat = conn.execute(
                """
                SELECT cat.name AS label, COUNT(l.id) AS value
                FROM categories cat
                LEFT JOIN books b ON b.category_id = cat.id
                LEFT JOIN book_copies c ON c.book_id = b.id
                LEFT JOIN loans l ON l.copy_id = c.id
                GROUP BY cat.id
                ORDER BY value DESC, cat.name ASC
                """
            ).fetchall()

            top_readers = conn.execute(
                """
                SELECT e.full_name AS label, COUNT(l.id) AS value
                FROM employees e
                LEFT JOIN loans l ON l.employee_id = e.id AND l.returned_at IS NOT NULL
                GROUP BY e.id
                ORDER BY value DESC, e.full_name ASC
                LIMIT 6
                """
            ).fetchall()

            emp_row = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN returned_at IS NOT NULL THEN 1 ELSE 0 END) AS returned_cnt,
                    SUM(CASE WHEN returned_at IS NULL THEN 1 ELSE 0 END) AS active_cnt,
                    SUM(CASE WHEN returned_at IS NULL AND due_date < ? THEN 1 ELSE 0 END) AS overdue_cnt,
                    ROUND(AVG(CASE WHEN returned_at IS NOT NULL
                                   THEN julianday(returned_at) - julianday(borrowed_at) END), 1) AS avg_days
                FROM loans
                WHERE employee_id = ?
                """,
                (now_s, employee_id),
            ).fetchone()

            emp_stats = {
                "returned": emp_row["returned_cnt"] or 0,
                "active": emp_row["active_cnt"] or 0,
                "overdue": emp_row["overdue_cnt"] or 0,
                "avg_days": emp_row["avg_days"],
            }

        return {
            "library": lib,
            "employee": emp_stats,
            "chart_categories": [dict(r) for r in by_cat],
            "chart_readers": [dict(r) for r in top_readers],
            "chart_fund": [
                {"label": "Свободно на полках", "value": lib["available_copies"]},
                {"label": "На руках (в срок)", "value": max(0, lib["active_loans"] - lib["overdue_loans"])},
                {"label": "Просрочено", "value": lib["overdue_loans"]},
            ],
        }

    # ---------- 8 ВЫХОДНЫХ ДОКУМЕНТОВ / SQL-ОТЧЁТОВ (ДЛЯ КУРСОВОЙ ПО БД) ----------

    def run_report(self, report_code: str, param_text: str = "", employee_id: int | None = None):
        with self.connect() as conn:
            if report_code == "catalog":
                q = param_text.strip()
                sql = """
SELECT b.id AS "ID",
       b.title AS "Название книги",
       b.author AS "Автор",
       cat.name AS "Категория",
       COALESCE(b.publish_year, '') AS "Год",
       COUNT(c.id) AS "Всего экз.",
       COALESCE(SUM(c.is_available), 0) AS "Доступно"
FROM books b
JOIN categories cat ON cat.id = b.category_id
LEFT JOIN book_copies c ON c.book_id = b.id
WHERE (? = '' OR PYLOWER(b.title) LIKE ? OR PYLOWER(b.author) LIKE ? OR PYLOWER(cat.name) LIKE ?)
GROUP BY b.id
ORDER BY b.title ASC;
                """.strip()
                like = f"%{q.lower()}%"
                cur = conn.execute(sql, (q, like, like, like))
                title = f"Отчёт 1. Каталог книг и наличие экземпляров (фильтр: «{q or 'все'}»)"

            elif report_code == "active_loans":
                sql = """
SELECT l.id AS "№ выдачи",
       b.title AS "Книга",
       c.inventory_number AS "Инв. номер",
       e.full_name AS "Сотрудник",
       d.name AS "Отдел",
       substr(l.borrowed_at, 1, 10) AS "Дата выдачи",
       substr(l.due_date, 1, 10) AS "Срок возврата",
       CAST(julianday(substr(l.due_date, 1, 10)) - julianday(date('now','localtime')) AS INTEGER) AS "Осталось дн."
FROM loans l
JOIN book_copies c ON c.id = l.copy_id
JOIN books b ON b.id = c.book_id
JOIN employees e ON e.id = l.employee_id
JOIN departments d ON d.id = e.department_id
WHERE l.returned_at IS NULL
ORDER BY l.due_date ASC;
                """.strip()
                cur = conn.execute(sql)
                title = "Отчёт 2. Ведомость текущих выдач (книги на руках)"

            elif report_code == "overdue":
                ref_date = param_text.strip() or datetime.now().strftime("%Y-%m-%d")
                sql = """
SELECT l.id AS "№ выдачи",
       e.full_name AS "Сотрудник",
       e.email AS "Email",
       d.name AS "Отдел",
       b.title AS "Книга",
       c.inventory_number AS "Инв. номер",
       substr(l.due_date, 1, 10) AS "Срок возврата",
       CAST(julianday(?) - julianday(substr(l.due_date, 1, 10)) AS INTEGER) AS "Просрочка (дн.)"
FROM loans l
JOIN book_copies c ON c.id = l.copy_id
JOIN books b ON b.id = c.book_id
JOIN employees e ON e.id = l.employee_id
JOIN departments d ON d.id = e.department_id
WHERE l.returned_at IS NULL
  AND date(substr(l.due_date, 1, 10)) < date(?)
ORDER BY "Просрочка (дн.)" DESC;
                """.strip()
                cur = conn.execute(sql, (ref_date, ref_date))
                title = f"Отчёт 3. Список просроченных возвратов на дату {ref_date}"

            elif report_code == "employee_history":
                emp_id = employee_id or 1
                sql = """
SELECT l.id AS "№ выдачи",
       b.title AS "Книга",
       b.author AS "Автор",
       cat.name AS "Категория",
       c.inventory_number AS "Инв. номер",
       substr(l.borrowed_at, 1, 10) AS "Дата выдачи",
       substr(l.due_date, 1, 10) AS "Срок возврата",
       COALESCE(substr(l.returned_at, 1, 10), 'На руках') AS "Дата возврата",
       CASE WHEN l.returned_at IS NOT NULL
            THEN MAX(1, CAST(ROUND(julianday(l.returned_at) - julianday(l.borrowed_at)) AS INTEGER))
            ELSE NULL END AS "Дней чтения"
FROM loans l
JOIN book_copies c ON c.id = l.copy_id
JOIN books b ON b.id = c.book_id
JOIN categories cat ON cat.id = b.category_id
WHERE l.employee_id = ?
ORDER BY l.borrowed_at DESC;
                """.strip()
                cur = conn.execute(sql, (emp_id,))
                emp_name = conn.execute("SELECT full_name FROM employees WHERE id = ?", (emp_id,)).fetchone()
                fio = emp_name["full_name"] if emp_name else f"ID {emp_id}"
                title = f"Отчёт 4. Карточка выдач сотрудника: {fio}"

            elif report_code == "category_stats":
                sql = """
SELECT cat.name AS "Категория",
       COUNT(DISTINCT b.id) AS "Наименований",
       COUNT(DISTINCT c.id) AS "Экземпляров",
       COUNT(l.id) AS "Всего выдач",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Прочитано",
       COALESCE(ROUND(AVG(CASE WHEN l.returned_at IS NOT NULL
                      THEN julianday(l.returned_at) - julianday(l.borrowed_at) END), 1), 0) AS "Ср. срок (дн.)"
FROM categories cat
LEFT JOIN books b ON b.category_id = cat.id
LEFT JOIN book_copies c ON c.book_id = b.id
LEFT JOIN loans l ON l.copy_id = c.id
GROUP BY cat.id
ORDER BY "Всего выдач" DESC, cat.name ASC;
                """.strip()
                cur = conn.execute(sql)
                title = "Отчёт 5. Сводная статистика библиотеки по категориям"

            elif report_code == "top_books":
                sql = """
SELECT b.title AS "Название книги",
       b.author AS "Автор",
       cat.name AS "Категория",
       COUNT(l.id) AS "Всего выдач",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Завершено чтений",
       SUM(CASE WHEN l.returned_at IS NULL THEN 1 ELSE 0 END) AS "Сейчас на руках"
FROM books b
JOIN categories cat ON cat.id = b.category_id
JOIN book_copies c ON c.book_id = b.id
JOIN loans l ON l.copy_id = c.id
GROUP BY b.id
ORDER BY "Всего выдач" DESC, b.title ASC;
                """.strip()
                cur = conn.execute(sql)
                title = "Отчёт 6. Рейтинг популярности книг корпоративной библиотеки"

            elif report_code == "top_readers":
                sql = """
SELECT e.full_name AS "Сотрудник",
       d.name AS "Отдел",
       COUNT(l.id) AS "Всего взято",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Прочитано",
       SUM(CASE WHEN l.returned_at IS NULL THEN 1 ELSE 0 END) AS "На руках",
       COALESCE(ROUND(AVG(CASE WHEN l.returned_at IS NOT NULL
                      THEN julianday(l.returned_at) - julianday(l.borrowed_at) END), 1), 0) AS "Ср. дней на книгу"
FROM employees e
JOIN departments d ON d.id = e.department_id
LEFT JOIN loans l ON l.employee_id = e.id
GROUP BY e.id
ORDER BY "Прочитано" DESC, "Всего взято" DESC, e.full_name ASC;
                """.strip()
                cur = conn.execute(sql)
                title = "Отчёт 7. Рейтинг активности читателей и отделов"

            elif report_code == "recommendations":
                emp_id = employee_id or 1
                sql = """
WITH user_history AS (
    SELECT DISTINCT b.id AS book_id, b.author, b.category_id
    FROM loans l
    JOIN book_copies c ON c.id = l.copy_id
    JOIN books b ON b.id = c.book_id
    WHERE l.employee_id = ?
),
book_popularity AS (
    SELECT c.book_id, COUNT(l.id) AS pop_count
    FROM loans l
    JOIN book_copies c ON c.id = l.copy_id
    GROUP BY c.book_id
)
SELECT b.title AS "Рекомендуемая книга",
       b.author AS "Автор",
       cat.name AS "Категория",
       COALESCE(SUM(c.is_available), 0) AS "Доступно экз.",
       ROUND(
           (CASE WHEN EXISTS (SELECT 1 FROM user_history uh WHERE uh.author = b.author) THEN 3.0 ELSE 0.0 END) +
           (CASE WHEN EXISTS (SELECT 1 FROM user_history uh WHERE uh.category_id = b.category_id) THEN 2.0 ELSE 0.0 END) +
           COALESCE(bp.pop_count, 0) * 0.5 +
           (CASE WHEN COALESCE(SUM(c.is_available), 0) > 0 THEN 0.5 ELSE 0.0 END),
       2) AS "Рейтинг подбора"
FROM books b
JOIN categories cat ON cat.id = b.category_id
LEFT JOIN book_copies c ON c.book_id = b.id
LEFT JOIN book_popularity bp ON bp.book_id = b.id
WHERE b.id NOT IN (SELECT book_id FROM user_history)
GROUP BY b.id
ORDER BY "Рейтинг подбора" DESC, "Доступно экз." DESC, b.title ASC;
                """.strip()
                cur = conn.execute(sql, (emp_id,))
                emp_name = conn.execute("SELECT full_name FROM employees WHERE id = ?", (emp_id,)).fetchone()
                fio = emp_name["full_name"] if emp_name else f"ID {emp_id}"
                title = f"Отчёт 8. Персональные рекомендации по прочитанному: {fio}"
            else:
                raise ValueError("Неизвестный код отчёта")

            columns = [desc[0] for desc in cur.description]
            rows = [tuple(r) for r in cur.fetchall()]
            return {"title": title, "columns": columns, "rows": rows, "sql": sql}


# ==================== ЭКСПОРТ ОТЧЁТОВ (HTML ДЛЯ ПЕЧАТИ И CSV/EXCEL) ====================

def export_report_to_html(filepath: str, report: dict) -> None:
    headers_html = "".join(f"<th>{html.escape(str(c))}</th>" for c in report["columns"])
    rows_html = []
    for row in report["rows"]:
        cells = "".join(f"<td>{html.escape('—' if v is None else str(v))}</td>" for v in row)
        rows_html.append(f"<tr>{cells}</tr>")
    body_rows = "\n".join(rows_html) if rows_html else f"<tr><td colspan='{len(report['columns'])}' style='text-align:center'>Нет записей</td></tr>"

    doc = f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<title>{html.escape(report['title'])}</title>
<style>
  body {{ font-family: "Segoe UI", Arial, sans-serif; margin: 32px; color: #111827; }}
  h1 {{ font-size: 20px; margin-bottom: 6px; }}
  .meta {{ color: #6b7280; font-size: 13px; margin-bottom: 20px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; margin-bottom: 24px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; }}
  th {{ background: #eff6ff; font-weight: 700; }}
  tr:nth-child(even) {{ background: #f8fafc; }}
  .sql-box {{ background: #f1f5f9; padding: 12px; border-radius: 6px; font-family: Consolas, monospace; font-size: 12px; white-space: pre-wrap; }}
  @media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <h1>OfficeLibrary — {html.escape(report['title'])}</h1>
  <div class="meta">Сформировано: {datetime.now().strftime('%d.%m.%Y %H:%M')} | Всего строк: {len(report['rows'])}</div>
  <table>
    <thead><tr>{headers_html}</tr></thead>
    <tbody>{body_rows}</tbody>
  </table>
  <details class="no-print">
    <summary style="cursor:pointer; font-weight:600; margin-bottom:8px;">Показать SQL-запрос отчёта</summary>
    <div class="sql-box">{html.escape(report['sql'])}</div>
  </details>
</body>
</html>"""
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(doc)


def export_report_to_csv(filepath: str, report: dict) -> None:
    with open(filepath, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(report["columns"])
        for row in report["rows"]:
            writer.writerow(["" if v is None else v for v in row])


# ==================== ГРАФИЧЕСКИЙ ИНТЕРФЕЙС (TKINTER) ====================

def fmt_date(dt_str: str | None) -> str:
    if not dt_str:
        return "—"
    try:
        return datetime.strptime(dt_str[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
    except Exception:
        return dt_str


class OfficeLibraryApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.db = LibraryDB()
        self.employees_cache = []
        self.current_employee_id = None
        self.last_report = None

        self.title("OfficeLibrary — Корпоративная библиотека")
        self.geometry("1160x740")
        self.minsize(980, 620)
        self.configure(bg="#f1f5f9")

        self._setup_styles()
        self._build_menu()
        self._build_header()
        self._build_tabs()
        self._build_statusbar()

        self.refresh_employees_combo()
        self.refresh_all()

    def _setup_styles(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        base_font = ("Segoe UI", 10)
        bold_font = ("Segoe UI", 10, "bold")
        head_font = ("Segoe UI", 10, "bold")

        style.configure(".", font=base_font, background="#f1f5f9", foreground="#0f172a")
        style.configure("TFrame", background="#f1f5f9")
        style.configure("Card.TFrame", background="#ffffff", relief="flat")
        style.configure("TLabel", background="#f1f5f9", foreground="#0f172a")
        style.configure("Card.TLabel", background="#ffffff", foreground="#0f172a")
        style.configure("Muted.TLabel", background="#ffffff", foreground="#64748b", font=("Segoe UI", 9))

        style.configure("TNotebook", background="#f1f5f9", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 8), font=bold_font, background="#e2e8f0", foreground="#334155")
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#2563eb")],
            foreground=[("selected", "#ffffff")],
        )

        style.configure("Primary.TButton", font=bold_font, background="#2563eb", foreground="#ffffff", padding=(12, 6))
        style.map("Primary.TButton", background=[("active", "#1d4ed8")])

        style.configure("Success.TButton", font=bold_font, background="#16a34a", foreground="#ffffff", padding=(12, 6))
        style.map("Success.TButton", background=[("active", "#15803d")])

        style.configure("Danger.TButton", font=bold_font, background="#dc2626", foreground="#ffffff", padding=(10, 6))
        style.map("Danger.TButton", background=[("active", "#b91c1c")])

        style.configure("TButton", padding=(10, 6))

        style.configure(
            "Treeview",
            background="#ffffff",
            fieldbackground="#ffffff",
            foreground="#0f172a",
            rowheight=28,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Treeview.Heading",
            background="#e2e8f0",
            foreground="#0f172a",
            font=head_font,
            padding=(6, 6),
        )
        style.map("Treeview", background=[("selected", "#dbeafe")], foreground=[("selected", "#1e3a8a")])

    def _build_menu(self):
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Добавить новую книгу...", command=self.open_add_book_dialog)
        file_menu.add_command(label="Добавить сотрудника...", command=self.open_add_employee_dialog)
        file_menu.add_separator()
        file_menu.add_command(label="Обновить данные (F5)", command=self.refresh_all)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.destroy)
        menubar.add_cascade(label="Файл", menu=file_menu)

        reports_menu = tk.Menu(menubar, tearoff=0)
        reports_menu.add_command(label="Открыть конструктор SQL-отчётов", command=lambda: self.notebook.select(self.tab_reports))
        reports_menu.add_command(label="Просмотр структуры БД (SQL)", command=self.show_schema_sql_window)
        menubar.add_cascade(label="База данных и отчёты", menu=reports_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="О программе", command=self.show_about)
        menubar.add_cascade(label="Справка", menu=help_menu)

        self.config(menu=menubar)
        self.bind("<F5>", lambda _e: self.refresh_all())

    def _build_header(self):
        header = tk.Frame(self, bg="#1e3a8a", height=64, padx=18, pady=10)
        header.pack(fill="x")

        left = tk.Frame(header, bg="#1e3a8a")
        left.pack(side="left")
        tk.Label(
            left, text="OfficeLibrary", font=("Segoe UI", 16, "bold"),
            bg="#1e3a8a", fg="#ffffff"
        ).pack(anchor="w")
        tk.Label(
            left, text="Корпоративная библиотека • Учёт экземпляров, выдач, рекомендаций и статистики",
            font=("Segoe UI", 9), bg="#1e3a8a", fg="#bfdbfe"
        ).pack(anchor="w")

        right = tk.Frame(header, bg="#1e3a8a")
        right.pack(side="right")
        tk.Label(
            right, text="Текущий сотрудник:", font=("Segoe UI", 10, "bold"),
            bg="#1e3a8a", fg="#ffffff"
        ).pack(side="left", padx=(0, 8))
        self.emp_var = tk.StringVar()
        self.emp_combo = ttk.Combobox(right, textvariable=self.emp_var, state="readonly", width=34)
        self.emp_combo.pack(side="left")
        self.emp_combo.bind("<<ComboboxSelected>>", self._on_employee_changed)

    def _build_tabs(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(10, 6))

        self.tab_catalog = ttk.Frame(self.notebook)
        self.tab_loans = ttk.Frame(self.notebook)
        self.tab_recs = ttk.Frame(self.notebook)
        self.tab_stats = ttk.Frame(self.notebook)
        self.tab_reports = ttk.Frame(self.notebook)
        self.tab_employees = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_catalog, text="  Каталог книг  ")
        self.notebook.add(self.tab_loans, text="  Мои выдачи  ")
        self.notebook.add(self.tab_recs, text="  Рекомендации  ")
        self.notebook.add(self.tab_stats, text="  Статистика и диаграммы  ")
        self.notebook.add(self.tab_reports, text="  Отчёты (SQL)  ")
        self.notebook.add(self.tab_employees, text="  Сотрудники  ")

        self._build_catalog_tab()
        self._build_loans_tab()
        self._build_recs_tab()
        self._build_stats_tab()
        self._build_reports_tab()
        self._build_employees_tab()

        self.notebook.bind("<<NotebookTabChanged>>", lambda _e: self._on_tab_changed())

    def _build_statusbar(self):
        bar = tk.Frame(self, bg="#e2e8f0", height=26, padx=12)
        bar.pack(fill="x", side="bottom")
        self.status_var = tk.StringVar(value=f"База данных: {DB_PATH}")
        tk.Label(bar, textvariable=self.status_var, bg="#e2e8f0", fg="#334155", font=("Segoe UI", 9)).pack(side="left")

    def set_status(self, text: str):
        self.status_var.set(text)

    # ==================== ВКЛАДКА 1: КАТАЛОГ КНИГ ====================

    def _build_catalog_tab(self):
        top = ttk.Frame(self.tab_catalog, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Поиск:").pack(side="left", padx=(0, 6))
        self.search_var = tk.StringVar()
        search_entry = ttk.Entry(top, textvariable=self.search_var, width=30)
        search_entry.pack(side="left", padx=(0, 10))
        search_entry.bind("<KeyRelease>", lambda _e: self.load_catalog())

        ttk.Label(top, text="Категория:").pack(side="left", padx=(0, 6))
        self.cat_filter_var = tk.StringVar(value="Все категории")
        self.cat_filter_combo = ttk.Combobox(top, textvariable=self.cat_filter_var, state="readonly", width=18)
        self.cat_filter_combo.pack(side="left", padx=(0, 10))
        self.cat_filter_combo.bind("<<ComboboxSelected>>", lambda _e: self.load_catalog())

        self.only_avail_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Только в наличии", variable=self.only_avail_var, command=self.load_catalog).pack(
            side="left", padx=(0, 10)
        )

        ttk.Label(top, text="Сортировка:").pack(side="left", padx=(0, 6))
        self.sort_var = tk.StringVar(value="По названию")
        sort_cb = ttk.Combobox(
            top, textvariable=self.sort_var, state="readonly", width=16,
            values=["По названию", "По автору", "По категории", "По наличию"]
        )
        sort_cb.pack(side="left", padx=(0, 10))
        sort_cb.bind("<<ComboboxSelected>>", lambda _e: self.load_catalog())

        ttk.Button(top, text="+ Добавить книгу", style="Primary.TButton", command=self.open_add_book_dialog).pack(side="right")

        # Таблица каталога
        table_wrap = ttk.Frame(self.tab_catalog, padding=(10, 0, 10, 6))
        table_wrap.pack(fill="both", expand=True)

        cols = ("id", "title", "author", "category", "year", "total", "available", "status")
        self.catalog_tree = ttk.Treeview(table_wrap, columns=cols, show="headings", selectmode="browse")
        headers = {
            "id": ("ID", 45, "center"),
            "title": ("Название книги", 290, "w"),
            "author": ("Автор", 190, "w"),
            "category": ("Категория", 130, "w"),
            "year": ("Год", 60, "center"),
            "total": ("Всего экз.", 80, "center"),
            "available": ("Доступно", 80, "center"),
            "status": ("Наличие", 130, "center"),
        }
        for col, (lbl, w, anc) in headers.items():
            self.catalog_tree.heading(col, text=lbl)
            self.catalog_tree.column(col, width=w, anchor=anc)

        self.catalog_tree.tag_configure("avail", foreground="#166534")
        self.catalog_tree.tag_configure("none", foreground="#991b1b")

        vsb = ttk.Scrollbar(table_wrap, orient="vertical", command=self.catalog_tree.yview)
        self.catalog_tree.configure(yscrollcommand=vsb.set)
        self.catalog_tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.catalog_tree.bind("<Double-1>", lambda _e: self.open_selected_book_card())

        # Нижняя панель действий
        actions = ttk.Frame(self.tab_catalog, padding=(10, 4, 10, 10))
        actions.pack(fill="x")
        ttk.Button(
            actions, text="Открыть карточку книги и взять экземпляр",
            style="Success.TButton", command=self.open_selected_book_card
        ).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Редактировать книгу", command=self.open_edit_book_dialog).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Удалить книгу", style="Danger.TButton", command=self.delete_selected_book).pack(side="left")
        ttk.Label(
            actions, text="Подсказка: дважды кликните по книге, чтобы посмотреть экземпляры и оформить выдачу.",
            foreground="#64748b"
        ).pack(side="right")

    def load_categories_filter(self):
        cats = ["Все категории"] + [c["name"] for c in self.db.get_categories()]
        self.cat_filter_combo["values"] = cats
        if self.cat_filter_var.get() not in cats:
            self.cat_filter_var.set("Все категории")

    def load_catalog(self):
        sort_lookup = {
            "По названию": "title",
            "По автору": "author",
            "По категории": "category",
            "По наличию": "available",
        }
        books = self.db.search_books(
            query=self.search_var.get(),
            category=self.cat_filter_var.get(),
            only_available=self.only_avail_var.get(),
            sort_by=sort_lookup.get(self.sort_var.get(), "title"),
        )
        self.catalog_tree.delete(*self.catalog_tree.get_children())
        for b in books:
            avail = b["available_copies"]
            status_txt = "Есть в наличии" if avail > 0 else "Все на руках"
            tag = "avail" if avail > 0 else "none"
            self.catalog_tree.insert(
                "", "end", iid=str(b["id"]), tags=(tag,),
                values=(
                    b["id"], b["title"], b["author"], b["category"],
                    b["publish_year"] or "—", b["total_copies"], avail, status_txt
                )
            )
        self.set_status(f"Найдено книг в каталоге: {len(books)}")

    def _get_selected_book_id(self) -> int | None:
        sel = self.catalog_tree.selection()
        if not sel:
            messagebox.showinfo("Выбор книги", "Сначала выберите книгу в таблице.")
            return None
        return int(sel[0])

    def open_selected_book_card(self):
        book_id = self._get_selected_book_id()
        if book_id is not None:
            self.open_book_card_dialog(book_id)

    def open_book_card_dialog(self, book_id: int):
        book = self.db.get_book_detail(book_id)
        if not book:
            messagebox.showerror("Ошибка", "Книга не найдена.")
            return

        win = tk.Toplevel(self)
        win.title(f"Карточка книги — {book['title']}")
        win.geometry("780x540")
        win.configure(bg="#ffffff")
        win.transient(self)
        win.grab_set()

        info = tk.Frame(win, bg="#ffffff", padx=18, pady=14)
        info.pack(fill="x")
        tk.Label(info, text=book["title"], font=("Segoe UI", 15, "bold"), bg="#ffffff", fg="#0f172a").pack(anchor="w")
        meta = f"Автор: {book['author']}  •  Категория: {book['category']}"
        if book["publish_year"]:
            meta += f"  •  Год: {book['publish_year']}"
        if book["isbn"]:
            meta += f"  •  ISBN: {book['isbn']}"
        tk.Label(info, text=meta, font=("Segoe UI", 10), bg="#ffffff", fg="#475569").pack(anchor="w", pady=(3, 6))
        tk.Label(
            info, text=book["description"] or "Описание отсутствует.",
            font=("Segoe UI", 9), bg="#f8fafc", fg="#334155", wraplength=730, justify="left", padx=10, pady=8
        ).pack(fill="x")

        # Панель выбора срока выдачи
        borrow_bar = tk.Frame(win, bg="#ffffff", padx=18, pady=6)
        borrow_bar.pack(fill="x")
        tk.Label(borrow_bar, text="Физические экземпляры книги:", font=("Segoe UI", 11, "bold"), bg="#ffffff").pack(side="left")

        days_var = tk.IntVar(value=14)
        ttk.Combobox(borrow_bar, textvariable=days_var, values=[7, 14, 21, 30], width=6, state="readonly").pack(side="right")
        tk.Label(borrow_bar, text="Срок выдачи (дней):", bg="#ffffff", fg="#475569").pack(side="right", padx=(0, 6))

        # Таблица экземпляров
        c_wrap = tk.Frame(win, bg="#ffffff", padx=18)
        c_wrap.pack(fill="both", expand=True)

        cols = ("inv", "shelf", "status", "holder", "due")
        copies_tree = ttk.Treeview(c_wrap, columns=cols, show="headings", selectmode="browse", height=8)
        copies_tree.heading("inv", text="Инв. номер")
        copies_tree.heading("shelf", text="Расположение")
        copies_tree.heading("status", text="Статус")
        copies_tree.heading("holder", text="У кого на руках")
        copies_tree.heading("due", text="Вернуть до")
        copies_tree.column("inv", width=105, anchor="center")
        copies_tree.column("shelf", width=190, anchor="w")
        copies_tree.column("status", width=110, anchor="center")
        copies_tree.column("holder", width=180, anchor="w")
        copies_tree.column("due", width=110, anchor="center")
        copies_tree.tag_configure("free", foreground="#166534")
        copies_tree.tag_configure("busy", foreground="#991b1b")
        copies_tree.pack(fill="both", expand=True)

        def reload_copies():
            fresh = self.db.get_book_detail(book_id)
            copies_tree.delete(*copies_tree.get_children())
            for c in fresh["copies"]:
                is_free = bool(c["is_available"])
                copies_tree.insert(
                    "", "end", iid=str(c["id"]),
                    tags=("free" if is_free else "busy",),
                    values=(
                        c["inventory_number"],
                        c["shelf_location"],
                        "Доступен" if is_free else "Выдан",
                        "—" if is_free else (c["borrower_name"] or "Сотрудник"),
                        "—" if is_free else fmt_date(c["current_due_date"]),
                    ),
                )

        reload_copies()

        def do_borrow():
            sel = copies_tree.selection()
            if not sel:
                messagebox.showinfo("Выбор экземпляра", "Выберите доступный экземпляр в таблице.", parent=win)
                return
            copy_id = int(sel[0])
            if not self.current_employee_id:
                messagebox.showerror("Ошибка", "Не выбран сотрудник.", parent=win)
                return
            try:
                res = self.db.borrow_copy(self.current_employee_id, copy_id, int(days_var.get()))
                messagebox.showinfo(
                    "Выдача оформлена",
                    f"Экземпляр выдан!\nСрок возврата: {fmt_date(res['due_date'])}",
                    parent=win,
                )
                reload_copies()
                self.refresh_all()
            except ValueError as exc:
                messagebox.showerror("Невозможно выдать", str(exc), parent=win)

        def do_delete_copy():
            sel = copies_tree.selection()
            if not sel:
                messagebox.showinfo("Выбор экземпляра", "Выберите экземпляр для удаления.", parent=win)
                return
            if not messagebox.askyesno("Подтверждение", "Удалить выбранный физический экземпляр?", parent=win):
                return
            try:
                self.db.delete_book_copy(int(sel[0]))
                reload_copies()
                self.refresh_all()
            except ValueError as exc:
                messagebox.showerror("Ошибка удаления", str(exc), parent=win)

        # Добавление нового экземпляра
        add_box = tk.Frame(win, bg="#f8fafc", padx=18, pady=10)
        add_box.pack(fill="x", pady=(10, 0))
        tk.Label(add_box, text="Добавить новый экземпляр:", bg="#f8fafc", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        inv_entry = ttk.Entry(add_box, width=14)
        inv_entry.pack(side="left", padx=(0, 6))
        inv_entry.insert(0, "")
        tk.Label(add_box, text="Полка:", bg="#f8fafc").pack(side="left", padx=(4, 4))
        shelf_entry = ttk.Entry(add_box, width=22)
        shelf_entry.pack(side="left", padx=(0, 8))
        shelf_entry.insert(0, "Стеллаж A1, полка 1")

        def do_add_copy():
            try:
                self.db.add_book_copy(book_id, inv_entry.get(), shelf_entry.get())
                inv_entry.delete(0, "end")
                reload_copies()
                self.refresh_all()
            except ValueError as exc:
                messagebox.showerror("Ошибка", str(exc), parent=win)

        ttk.Button(add_box, text="+ Добавить экз.", command=do_add_copy).pack(side="left")

        # Кнопки внизу окна
        footer = tk.Frame(win, bg="#ffffff", padx=18, pady=12)
        footer.pack(fill="x")
        ttk.Button(footer, text="Оформить выдачу выбранного экземпляра", style="Success.TButton", command=do_borrow).pack(side="left", padx=(0, 8))
        ttk.Button(footer, text="Удалить экземпляр", style="Danger.TButton", command=do_delete_copy).pack(side="left")
        ttk.Button(footer, text="Закрыть", command=win.destroy).pack(side="right")

    def open_add_book_dialog(self):
        self._open_book_form_dialog(book_data=None)

    def open_edit_book_dialog(self):
        book_id = self._get_selected_book_id()
        if book_id is None:
            return
        book = self.db.get_book_detail(book_id)
        if book:
            self._open_book_form_dialog(book_data=book)

    def _open_book_form_dialog(self, book_data=None):
        is_edit = book_data is not None
        win = tk.Toplevel(self)
        win.title("Редактирование книги" if is_edit else "Карточка поступления новой книги")
        win.geometry("500x460")
        win.configure(bg="#ffffff")
        win.transient(self)
        win.grab_set()

        frm = tk.Frame(win, bg="#ffffff", padx=20, pady=16)
        frm.pack(fill="both", expand=True)

        def add_row(label_text, default=""):
            tk.Label(frm, text=label_text, bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6, 2))
            e = ttk.Entry(frm)
            e.pack(fill="x")
            if default is not None:
                e.insert(0, str(default))
            return e

        e_title = add_row("Название книги *", book_data["title"] if is_edit else "")
        e_author = add_row("Автор *", book_data["author"] if is_edit else "")

        tk.Label(frm, text="Категория *", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(6, 2))
        cat_vals = [c["name"] for c in self.db.get_categories()]
        e_cat = ttk.Combobox(frm, values=cat_vals)
        e_cat.pack(fill="x")
        e_cat.set(book_data["category"] if is_edit else (cat_vals[0] if cat_vals else "Архитектура"))

        row_two = tk.Frame(frm, bg="#ffffff")
        row_two.pack(fill="x", pady=(6, 0))
        left_c = tk.Frame(row_two, bg="#ffffff")
        left_c.pack(side="left", fill="x", expand=True, padx=(0, 8))
        right_c = tk.Frame(row_two, bg="#ffffff")
        right_c.pack(side="left", fill="x", expand=True)

        tk.Label(left_c, text="ISBN (необязательно)", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        e_isbn = ttk.Entry(left_c)
        e_isbn.pack(fill="x")
        if is_edit and book_data["isbn"]:
            e_isbn.insert(0, book_data["isbn"])

        tk.Label(right_c, text="Год издания", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        e_year = ttk.Entry(right_c)
        e_year.pack(fill="x")
        if is_edit and book_data["publish_year"]:
            e_year.insert(0, str(book_data["publish_year"]))

        e_copies = None
        e_shelf = None
        if not is_edit:
            row_three = tk.Frame(frm, bg="#ffffff")
            row_three.pack(fill="x", pady=(6, 0))
            lc = tk.Frame(row_three, bg="#ffffff")
            lc.pack(side="left", fill="x", expand=True, padx=(0, 8))
            rc = tk.Frame(row_three, bg="#ffffff")
            rc.pack(side="left", fill="x", expand=True)

            tk.Label(lc, text="Количество экземпляров", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
            e_copies = ttk.Entry(lc)
            e_copies.insert(0, "2")
            e_copies.pack(fill="x")

            tk.Label(rc, text="Расположение (полка)", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
            e_shelf = ttk.Entry(rc)
            e_shelf.insert(0, "Стеллаж A1, полка 1")
            e_shelf.pack(fill="x")

        tk.Label(frm, text="Краткое описание", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(8, 2))
        t_desc = tk.Text(frm, height=4, font=("Segoe UI", 9), relief="solid", borderwidth=1)
        t_desc.pack(fill="x")
        if is_edit and book_data["description"]:
            t_desc.insert("1.0", book_data["description"])

        def save():
            try:
                desc = t_desc.get("1.0", "end").strip()
                if is_edit:
                    self.db.update_book(
                        book_data["id"], e_title.get(), e_author.get(), e_cat.get(),
                        e_isbn.get(), e_year.get(), desc
                    )
                else:
                    cnt = int(e_copies.get().strip() or "1")
                    self.db.create_book(
                        e_title.get(), e_author.get(), e_cat.get(),
                        e_isbn.get(), e_year.get(), desc, cnt, e_shelf.get()
                    )
                win.destroy()
                self.refresh_all()
                self.set_status("Книга успешно сохранена в базе данных.")
            except Exception as exc:
                messagebox.showerror("Ошибка сохранения", str(exc), parent=win)

        btns = tk.Frame(frm, bg="#ffffff", pady=12)
        btns.pack(fill="x")
        ttk.Button(btns, text="Сохранить", style="Primary.TButton", command=save).pack(side="right")
        ttk.Button(btns, text="Отмена", command=win.destroy).pack(side="right", padx=(0, 8))

    def delete_selected_book(self):
        book_id = self._get_selected_book_id()
        if book_id is None:
            return
        if not messagebox.askyesno("Удаление книги", "Удалить выбранную книгу и её свободные экземпляры?"):
            return
        try:
            self.db.delete_book(book_id)
            self.refresh_all()
            self.set_status("Книга удалена.")
        except ValueError as exc:
            messagebox.showerror("Удаление запрещено", str(exc))

    # ==================== ВКЛАДКА 2: МОИ ВЫДАЧИ ====================

    def _build_loans_tab(self):
        top_box = ttk.LabelFrame(self.tab_loans, text="  Текущие книги на руках  ", padding=10)
        top_box.pack(fill="both", expand=True, padx=10, pady=(10, 6))

        cols_a = ("id", "title", "author", "inv", "borrowed", "due", "status")
        self.active_loans_tree = ttk.Treeview(top_box, columns=cols_a, show="headings", selectmode="browse", height=7)
        for col, lbl, w, anc in [
            ("id", "№", 45, "center"),
            ("title", "Книга", 280, "w"),
            ("author", "Автор", 175, "w"),
            ("inv", "Инв. номер", 100, "center"),
            ("borrowed", "Дата выдачи", 105, "center"),
            ("due", "Срок возврата", 110, "center"),
            ("status", "Статус срока", 160, "center"),
        ]:
            self.active_loans_tree.heading(col, text=lbl)
            self.active_loans_tree.column(col, width=w, anchor=anc)
        self.active_loans_tree.tag_configure("overdue", foreground="#b91c1c", background="#fef2f2")
        self.active_loans_tree.tag_configure("ok", foreground="#166534")
        self.active_loans_tree.pack(fill="both", expand=True)

        bar = ttk.Frame(top_box, padding=(0, 8, 0, 0))
        bar.pack(fill="x")
        ttk.Button(bar, text="Вернуть выбранную книгу", style="Success.TButton", command=self.return_selected_loan).pack(side="left")

        bot_box = ttk.LabelFrame(self.tab_loans, text="  История прошлых выдач (прочитано)  ", padding=10)
        bot_box.pack(fill="both", expand=True, padx=10, pady=(4, 10))

        cols_p = ("id", "title", "author", "category", "borrowed", "returned", "days")
        self.past_loans_tree = ttk.Treeview(bot_box, columns=cols_p, show="headings", selectmode="browse", height=7)
        for col, lbl, w, anc in [
            ("id", "№", 45, "center"),
            ("title", "Книга", 280, "w"),
            ("author", "Автор", 175, "w"),
            ("category", "Категория", 130, "w"),
            ("borrowed", "Взята", 105, "center"),
            ("returned", "Возвращена", 105, "center"),
            ("days", "Срок чтения", 100, "center"),
        ]:
            self.past_loans_tree.heading(col, text=lbl)
            self.past_loans_tree.column(col, width=w, anchor=anc)
        self.past_loans_tree.pack(fill="both", expand=True)

    def load_my_loans(self):
        if not self.current_employee_id:
            return
        active, past = self.db.get_employee_loans(self.current_employee_id)

        self.active_loans_tree.delete(*self.active_loans_tree.get_children())
        for l in active:
            if l["is_overdue"]:
                status_txt = f"ПРОСРОЧЕНО ({abs(l['days_left'])} дн.)"
                tag = "overdue"
            else:
                status_txt = f"В срок (ост. {max(0, l['days_left'])} дн.)"
                tag = "ok"
            self.active_loans_tree.insert(
                "", "end", iid=str(l["id"]), tags=(tag,),
                values=(
                    l["id"], l["title"], l["author"], l["inventory_number"],
                    fmt_date(l["borrowed_at"]), fmt_date(l["due_date"]), status_txt
                )
            )

        self.past_loans_tree.delete(*self.past_loans_tree.get_children())
        for l in past:
            self.past_loans_tree.insert(
                "", "end", iid=str(l["id"]),
                values=(
                    l["id"], l["title"], l["author"], l["category"],
                    fmt_date(l["borrowed_at"]), fmt_date(l["returned_at"]), f"{l['reading_days']} дн."
                )
            )

    def return_selected_loan(self):
        sel = self.active_loans_tree.selection()
        if not sel:
            messagebox.showinfo("Возврат книги", "Выберите книгу из списка «Текущие книги на руках».")
            return
        loan_id = int(sel[0])
        try:
            self.db.return_loan(loan_id)
            messagebox.showinfo("Книга возвращена", "Выдача закрыта. Экземпляр снова доступен в библиотеке!")
            self.refresh_all()
        except ValueError as exc:
            messagebox.showerror("Ошибка", str(exc))

    # ==================== ВКЛАДКА 3: РЕКОМЕНДАЦИИ ====================

    def _build_recs_tab(self):
        hdr = ttk.Frame(self.tab_recs, padding=12)
        hdr.pack(fill="x")
        ttk.Label(
            hdr,
            text="Персональные рекомендации по прочитанному",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            hdr,
            text="Система анализирует прочитанных вами авторов, любимые категории и популярность книг среди коллег.",
            foreground="#475569",
        ).pack(anchor="w", pady=(2, 0))

        wrap = ttk.Frame(self.tab_recs, padding=(12, 0, 12, 10))
        wrap.pack(fill="both", expand=True)

        cols = ("title", "author", "category", "avail", "score", "reason")
        self.recs_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for col, lbl, w, anc in [
            ("title", "Рекомендуемая книга", 250, "w"),
            ("author", "Автор", 160, "w"),
            ("category", "Категория", 120, "w"),
            ("avail", "Доступно экз.", 100, "center"),
            ("score", "Балл", 65, "center"),
            ("reason", "Почему рекомендуем", 340, "w"),
        ]:
            self.recs_tree.heading(col, text=lbl)
            self.recs_tree.column(col, width=w, anchor=anc)
        self.recs_tree.pack(fill="both", expand=True)
        self.recs_tree.bind("<Double-1>", lambda _e: self._open_recommended_book())

        bar = ttk.Frame(self.tab_recs, padding=(12, 4, 12, 12))
        bar.pack(fill="x")
        ttk.Button(
            bar, text="Открыть карточку выбранной книги",
            style="Primary.TButton", command=self._open_recommended_book
        ).pack(side="left")

    def load_recommendations(self):
        if not self.current_employee_id:
            return
        recs = self.db.get_recommendations(self.current_employee_id, limit=10)
        self.recs_tree.delete(*self.recs_tree.get_children())
        for r in recs:
            self.recs_tree.insert(
                "", "end", iid=str(r["book_id"]),
                values=(
                    r["title"], r["author"], r["category"],
                    f"{r['available_copies']} из {r['total_copies']}",
                    r["score"], r["reason"]
                )
            )

    def _open_recommended_book(self):
        sel = self.recs_tree.selection()
        if not sel:
            messagebox.showinfo("Выбор книги", "Выберите рекомендованную книгу в таблице.")
            return
        self.open_book_card_dialog(int(sel[0]))

    # ==================== ВКЛАДКА 4: СТАТИСТИКА И ДИАГРАММЫ ====================

    def _build_stats_tab(self):
        cards_wrap = ttk.Frame(self.tab_stats, padding=10)
        cards_wrap.pack(fill="x")

        self.stat_labels = {}
        card_defs = [
            ("emp_read", "Прочитано вами", "#16a34a"),
            ("emp_active", "У вас на руках", "#2563eb"),
            ("emp_avg", "Ваш ср. срок (дн.)", "#7c3aed"),
            ("lib_books", "Книг в фонде", "#0f172a"),
            ("lib_avail", "Свободно экз.", "#059669"),
            ("lib_overdue", "Просрочено в базе", "#dc2626"),
        ]
        for key, title, color in card_defs:
            box = tk.Frame(cards_wrap, bg="#ffffff", highlightbackground="#cbd5e1", highlightthickness=1, padx=14, pady=10)
            box.pack(side="left", fill="both", expand=True, padx=4)
            val_lbl = tk.Label(box, text="0", font=("Segoe UI", 20, "bold"), bg="#ffffff", fg=color)
            val_lbl.pack(anchor="w")
            tk.Label(box, text=title, font=("Segoe UI", 9), bg="#ffffff", fg="#64748b").pack(anchor="w")
            self.stat_labels[key] = val_lbl

        ctrl = ttk.Frame(self.tab_stats, padding=(12, 4, 12, 6))
        ctrl.pack(fill="x")
        ttk.Label(ctrl, text="Выберите диаграмму:", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))
        self.chart_mode_var = tk.StringVar(value="Популярность категорий (выдачи)")
        chart_cb = ttk.Combobox(
            ctrl, textvariable=self.chart_mode_var, state="readonly", width=36,
            values=[
                "Популярность категорий (выдачи)",
                "ТОП активных читателей (прочитано книг)",
                "Состояние библиотечного фонда (экземпляры)",
            ]
        )
        chart_cb.pack(side="left")
        chart_cb.bind("<<ComboboxSelected>>", lambda _e: self.load_stats())

        canvas_wrap = tk.Frame(self.tab_stats, bg="#ffffff", highlightbackground="#cbd5e1", highlightthickness=1)
        canvas_wrap.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self.chart_canvas = tk.Canvas(canvas_wrap, bg="#ffffff", highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True, padx=10, pady=10)
        self.chart_canvas.bind("<Configure>", lambda _e: self._draw_chart())
        self._last_chart_data = []

    def load_stats(self):
        if not self.current_employee_id:
            return
        data = self.db.get_dashboard_stats(self.current_employee_id)
        emp = data["employee"]
        lib = data["library"]

        self.stat_labels["emp_read"].config(text=str(emp["returned"]))
        self.stat_labels["emp_active"].config(text=str(emp["active"]))
        self.stat_labels["emp_avg"].config(text=str(emp["avg_days"]) if emp["avg_days"] is not None else "—")
        self.stat_labels["lib_books"].config(text=f"{lib['total_books']} ({lib['total_copies']} экз.)")
        self.stat_labels["lib_avail"].config(text=str(lib["available_copies"]))
        self.stat_labels["lib_overdue"].config(text=str(lib["overdue_loans"]))

        mode = self.chart_mode_var.get()
        if "категорий" in mode:
            self._last_chart_data = data["chart_categories"]
        elif "читателей" in mode:
            self._last_chart_data = data["chart_readers"]
        else:
            self._last_chart_data = data["chart_fund"]
        self._draw_chart()

    def _draw_chart(self):
        c = self.chart_canvas
        c.delete("all")
        w = max(c.winfo_width(), 500)
        h = max(c.winfo_height(), 300)

        items = self._last_chart_data
        if not items:
            c.create_text(w // 2, h // 2, text="Нет данных для построения диаграммы", fill="#64748b", font=("Segoe UI", 12))
            return

        c.create_text(w // 2, 22, text=self.chart_mode_var.get(), fill="#0f172a", font=("Segoe UI", 12, "bold"))

        pad_l, pad_r, pad_t, pad_b = 58, 30, 52, 72
        plot_w = max(100, w - pad_l - pad_r)
        plot_h = max(100, h - pad_t - pad_b)
        max_val = max((i["value"] for i in items), default=1)
        if max_val == 0:
            max_val = 1

        # Оси и горизонтальная сетка
        steps = min(5, max_val)
        for s in range(steps + 1):
            y = pad_t + plot_h - (plot_h * s / steps)
            val_tick = round(max_val * s / steps, 1)
            tick_str = str(int(val_tick)) if val_tick == int(val_tick) else str(val_tick)
            c.create_line(pad_l, y, w - pad_r, y, fill="#e2e8f0", dash=(3, 3))
            c.create_text(pad_l - 10, y, text=tick_str, anchor="e", fill="#64748b", font=("Segoe UI", 9))

        c.create_line(pad_l, pad_t, pad_l, pad_t + plot_h, fill="#94a3b8", width=2)
        c.create_line(pad_l, pad_t + plot_h, w - pad_r, pad_t + plot_h, fill="#94a3b8", width=2)

        palette = ["#2563eb", "#16a34a", "#f59e0b", "#7c3aed", "#0891b2", "#dc2626", "#4f46e5"]
        n = len(items)
        slot_w = plot_w / n
        bar_w = min(76, slot_w * 0.58)

        for idx, item in enumerate(items):
            val = item["value"]
            bar_h = (val / max_val) * (plot_h - 10)
            cx = pad_l + slot_w * idx + slot_w / 2
            x0, x1 = cx - bar_w / 2, cx + bar_w / 2
            y1 = pad_t + plot_h
            y0 = y1 - bar_h
            color = palette[idx % len(palette)]

            c.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
            c.create_text(cx, y0 - 12, text=str(val), fill="#0f172a", font=("Segoe UI", 10, "bold"))

            lbl = str(item["label"])
            if len(lbl) > 18:
                lbl = lbl[:16] + "…"
            c.create_text(cx, y1 + 18, text=lbl, fill="#334155", font=("Segoe UI", 9), width=slot_w - 6, justify="center")

    # ==================== ВКЛАДКА 5: ОТЧЁТЫ (8 ВЫХОДНЫХ ДОКУМЕНТОВ SQL) ====================

    REPORT_LIST = [
        ("catalog", "1. Каталог книг и наличие экземпляров (динамический поиск + GROUP BY)"),
        ("active_loans", "2. Ведомость текущих выдач — книги на руках (JOIN + расчёт дней)"),
        ("overdue", "3. Отчёт по просроченным возвратам на дату (динамический + вычисления)"),
        ("employee_history", "4. Карточка выдач текущего сотрудника (динамический)"),
        ("category_stats", "5. Сводная статистика по категориям (GROUP BY + COUNT/AVG)"),
        ("top_books", "6. Рейтинг популярности книг (GROUP BY + сортировка)"),
        ("top_readers", "7. Рейтинг активности читателей и отделов (GROUP BY + агрегаты)"),
        ("recommendations", "8. Персональные рекомендации по прочитанному (CTE + подзапросы)"),
    ]

    def _build_reports_tab(self):
        top = ttk.Frame(self.tab_reports, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Выходной документ:", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 6))
        self.rep_var = tk.StringVar(value=self.REPORT_LIST[0][1])
        self.rep_combo = ttk.Combobox(
            top, textvariable=self.rep_var, state="readonly", width=56,
            values=[r[1] for r in self.REPORT_LIST]
        )
        self.rep_combo.pack(side="left", padx=(0, 10))
        self.rep_combo.bind("<<ComboboxSelected>>", lambda _e: self.run_selected_report())

        ttk.Label(top, text="Параметр:").pack(side="left", padx=(0, 4))
        self.rep_param_var = tk.StringVar()
        self.rep_param_entry = ttk.Entry(top, textvariable=self.rep_param_var, width=18)
        self.rep_param_entry.pack(side="left", padx=(0, 8))

        ttk.Button(top, text="Сформировать", style="Primary.TButton", command=self.run_selected_report).pack(side="left")

        hint = ttk.Label(
            self.tab_reports,
            text="Параметр используется в отчёте 1 (поисковое слово) и отчёте 3 (контрольная дата ГГГГ-ММ-ДД, по умолчанию сегодня). Отчёты 4 и 8 используют сотрудника, выбранного в шапке.",
            foreground="#64748b", padding=(12, 0, 12, 4)
        )
        hint.pack(anchor="w")

        # Таблица отчёта
        wrap = ttk.Frame(self.tab_reports, padding=(10, 4, 10, 6))
        wrap.pack(fill="both", expand=True)

        self.report_tree = ttk.Treeview(wrap, show="headings", selectmode="browse")
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=self.report_tree.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=self.report_tree.xview)
        self.report_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.report_tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

        # Нижняя панель отчётов
        bar = ttk.Frame(self.tab_reports, padding=(10, 4, 10, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text="Сохранить отчёт для печати (HTML)", style="Success.TButton", command=self.save_report_html).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Экспорт в Excel (CSV)", command=self.save_report_csv).pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Показать SQL-запрос отчёта", command=self.show_current_report_sql).pack(side="left")

    def run_selected_report(self):
        selected_label = self.rep_var.get()
        code = next((c for c, lbl in self.REPORT_LIST if lbl == selected_label), "catalog")
        try:
            rep = self.db.run_report(code, self.rep_param_var.get(), self.current_employee_id)
        except Exception as exc:
            messagebox.showerror("Ошибка формирования отчёта", str(exc))
            return

        self.last_report = rep
        self.report_tree.delete(*self.report_tree.get_children())
        self.report_tree["columns"] = rep["columns"]
        for col in rep["columns"]:
            self.report_tree.heading(col, text=col)
            self.report_tree.column(col, width=140, anchor="w")
        for row in rep["rows"]:
            clean = ["—" if v is None else v for v in row]
            self.report_tree.insert("", "end", values=clean)
        self.set_status(f"{rep['title']} — записей: {len(rep['rows'])}")

    def save_report_html(self):
        if not self.last_report:
            self.run_selected_report()
        path = filedialog.asksaveasfilename(
            defaultextension=".html",
            filetypes=[("HTML-отчёт для печати", "*.html")],
            initialfile="OfficeLibrary_Report.html",
        )
        if not path:
            return
        export_report_to_html(path, self.last_report)
        if messagebox.askyesno("Отчёт сохранён", "Отчёт сохранён в HTML!\nОткрыть его сейчас для просмотра/печати?"):
            webbrowser.open(f"file://{os.path.abspath(path)}")

    def save_report_csv(self):
        if not self.last_report:
            self.run_selected_report()
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV (открывается в Excel)", "*.csv")],
            initialfile="OfficeLibrary_Report.csv",
        )
        if not path:
            return
        export_report_to_csv(path, self.last_report)
        messagebox.showinfo("Экспорт завершён", f"Таблица сохранена в файл:\n{path}")

    def show_current_report_sql(self):
        if not self.last_report:
            self.run_selected_report()
        self._show_sql_modal(self.last_report["title"], self.last_report["sql"])

    def show_schema_sql_window(self):
        self._show_sql_modal("Структура БД OfficeLibrary (НФБК, индексы и триггеры)", SCHEMA_SQL.strip())

    def _show_sql_modal(self, title: str, sql_text: str):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("760x480")
        txt = tk.Text(win, font=("Consolas", 10), bg="#0f172a", fg="#e2e8f0", padx=12, pady=12)
        txt.pack(fill="both", expand=True)
        txt.insert("1.0", sql_text)
        txt.config(state="disabled")
        bar = ttk.Frame(win, padding=8)
        bar.pack(fill="x")

        def copy_sql():
            self.clipboard_clear()
            self.clipboard_append(sql_text)
            messagebox.showinfo("Скопировано", "SQL-код скопирован в буфер обмена.", parent=win)

        ttk.Button(bar, text="Копировать SQL", style="Primary.TButton", command=copy_sql).pack(side="left")
        ttk.Button(bar, text="Закрыть", command=win.destroy).pack(side="right")

    # ==================== ВКЛАДКА 6: СОТРУДНИКИ ====================

    def _build_employees_tab(self):
        top = ttk.Frame(self.tab_employees, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="Справочник сотрудников компании", font=("Segoe UI", 12, "bold")).pack(side="left")
        ttk.Button(top, text="+ Добавить сотрудника", style="Primary.TButton", command=self.open_add_employee_dialog).pack(side="right")

        wrap = ttk.Frame(self.tab_employees, padding=(10, 0, 10, 6))
        wrap.pack(fill="both", expand=True)

        cols = ("id", "full_name", "email", "department")
        self.emp_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for col, lbl, w, anc in [
            ("id", "ID", 55, "center"),
            ("full_name", "ФИО сотрудника", 280, "w"),
            ("email", "Корпоративный Email", 260, "w"),
            ("department", "Отдел", 240, "w"),
        ]:
            self.emp_tree.heading(col, text=lbl)
            self.emp_tree.column(col, width=w, anchor=anc)
        self.emp_tree.pack(fill="both", expand=True)

        bar = ttk.Frame(self.tab_employees, padding=(10, 4, 10, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text="Удалить сотрудника", style="Danger.TButton", command=self.delete_selected_employee).pack(side="left")

    def load_employees_table(self):
        self.emp_tree.delete(*self.emp_tree.get_children())
        for e in self.employees_cache:
            self.emp_tree.insert("", "end", iid=str(e["id"]), values=(e["id"], e["full_name"], e["email"], e["department"]))

    def open_add_employee_dialog(self):
        win = tk.Toplevel(self)
        win.title("Регистрация нового сотрудника")
        win.geometry("420x270")
        win.configure(bg="#ffffff")
        win.transient(self)
        win.grab_set()

        frm = tk.Frame(win, bg="#ffffff", padx=20, pady=16)
        frm.pack(fill="both", expand=True)

        tk.Label(frm, text="ФИО сотрудника *", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        e_name = ttk.Entry(frm)
        e_name.pack(fill="x", pady=(2, 8))

        tk.Label(frm, text="Корпоративный Email *", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        e_email = ttk.Entry(frm)
        e_email.pack(fill="x", pady=(2, 8))

        tk.Label(frm, text="Отдел *", bg="#ffffff", font=("Segoe UI", 9, "bold")).pack(anchor="w")
        depts = [d["name"] for d in self.db.get_departments()]
        e_dept = ttk.Combobox(frm, values=depts)
        e_dept.pack(fill="x", pady=(2, 12))
        if depts:
            e_dept.set(depts[0])

        def save():
            try:
                self.db.create_employee(e_name.get(), e_email.get(), e_dept.get())
                win.destroy()
                self.refresh_employees_combo()
                self.refresh_all()
            except ValueError as exc:
                messagebox.showerror("Ошибка", str(exc), parent=win)

        btns = tk.Frame(frm, bg="#ffffff")
        btns.pack(fill="x")
        ttk.Button(btns, text="Сохранить", style="Primary.TButton", command=save).pack(side="right")
        ttk.Button(btns, text="Отмена", command=win.destroy).pack(side="right", padx=(0, 8))

    def delete_selected_employee(self):
        sel = self.emp_tree.selection()
        if not sel:
            messagebox.showinfo("Выбор сотрудника", "Выберите сотрудника в таблице.")
            return
        emp_id = int(sel[0])
        if not messagebox.askyesno("Удаление", "Удалить выбранного сотрудника?"):
            return
        try:
            self.db.delete_employee(emp_id)
            self.refresh_employees_combo()
            self.refresh_all()
        except ValueError as exc:
            messagebox.showerror("Удаление невозможно", str(exc))

    # ==================== ОБЩАЯ СИНХРОНИЗАЦИЯ ====================

    def refresh_employees_combo(self):
        self.employees_cache = self.db.list_employees()
        labels = [f"{e['full_name']} ({e['department']})" for e in self.employees_cache]
        self.emp_combo["values"] = labels
        if self.employees_cache:
            ids = [e["id"] for e in self.employees_cache]
            if self.current_employee_id in ids:
                idx = ids.index(self.current_employee_id)
            else:
                idx = 0
                self.current_employee_id = self.employees_cache[0]["id"]
            self.emp_combo.current(idx)

    def _on_employee_changed(self, _event=None):
        idx = self.emp_combo.current()
        if 0 <= idx < len(self.employees_cache):
            self.current_employee_id = self.employees_cache[idx]["id"]
            self.refresh_all()

    def _on_tab_changed(self):
        tab_id = self.notebook.select()
        if tab_id == str(self.tab_stats):
            self.load_stats()
        elif tab_id == str(self.tab_reports):
            self.run_selected_report()

    def refresh_all(self):
        self.load_categories_filter()
        self.load_catalog()
        self.load_my_loans()
        self.load_recommendations()
        self.load_employees_table()
        self.load_stats()
        self.run_selected_report()

    def show_about(self):
        messagebox.showinfo(
            "О программе OfficeLibrary",
            "OfficeLibrary v2.0 — Настольное приложение корпоративной библиотеки.\n\n"
            "Стек: Python 3 + Tkinter + SQLite 3.\n"
            "База данных нормализована в НФБК (6 таблиц, 4 триггера, индексы целостности).\n"
            "Реализовано 8 SQL-отчётов с экспортом в HTML/CSV и динамические диаграммы.",
        )


def main():
    app = OfficeLibraryApp()
    app.mainloop()


if __name__ == "__main__":
    main()
