-- ============================================================================
-- OfficeLibrary — Корпоративная библиотека
-- SQL-скрипт создания базы данных (НФБК / BCNF), индексов, триггеров и отчётов
-- СУБД: SQLite 3
-- ============================================================================

PRAGMA foreign_keys = ON;

-- 1. Справочник отделов
CREATE TABLE IF NOT EXISTS departments (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

-- 2. Сотрудники компании
CREATE TABLE IF NOT EXISTS employees (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    department_id INTEGER NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT
);

-- 3. Справочник категорий литературы
CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

-- 4. Каталог книг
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

-- 5. Физические экземпляры книг
CREATE TABLE IF NOT EXISTS book_copies (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id          INTEGER NOT NULL,
    inventory_number TEXT NOT NULL UNIQUE,
    shelf_location   TEXT NOT NULL DEFAULT 'Офис 1, стеллаж A1',
    is_available     INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

-- 6. Журнал выдач и возвратов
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

-- ==================== ИНДЕКСЫ ====================

-- Уникальный частичный индекс: один экземпляр одновременно может быть выдан только одному сотруднику
CREATE UNIQUE INDEX IF NOT EXISTS uq_active_loan_per_copy
    ON loans(copy_id)
    WHERE returned_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_books_title       ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author      ON books(author);
CREATE INDEX IF NOT EXISTS idx_books_category_id ON books(category_id);
CREATE INDEX IF NOT EXISTS idx_copies_book_id    ON book_copies(book_id);
CREATE INDEX IF NOT EXISTS idx_loans_employee_id ON loans(employee_id);
CREATE INDEX IF NOT EXISTS idx_loans_due_date    ON loans(due_date);

-- ==================== ТРИГГЕРЫ ====================

-- Триггер 1: Проверка доступности экземпляра перед оформлением активной выдачи
CREATE TRIGGER IF NOT EXISTS trg_loan_before_insert
BEFORE INSERT ON loans
WHEN NEW.returned_at IS NULL
BEGIN
    SELECT CASE
        WHEN (SELECT is_available FROM book_copies WHERE id = NEW.copy_id) = 0
        THEN RAISE(ABORT, 'Ошибка целостности: данный экземпляр уже выдан другому сотруднику')
    END;
END;

-- Триггер 2: Автоматическая блокировка экземпляра при оформлении выдачи
CREATE TRIGGER IF NOT EXISTS trg_loan_after_insert
AFTER INSERT ON loans
WHEN NEW.returned_at IS NULL
BEGIN
    UPDATE book_copies
    SET is_available = 0
    WHERE id = NEW.copy_id;
END;

-- Триггер 3: Автоматическое освобождение экземпляра при возврате книги
CREATE TRIGGER IF NOT EXISTS trg_loan_after_return
AFTER UPDATE OF returned_at ON loans
WHEN OLD.returned_at IS NULL AND NEW.returned_at IS NOT NULL
BEGIN
    UPDATE book_copies
    SET is_available = 1
    WHERE id = NEW.copy_id;
END;

-- Триггер 4: Запрет удаления экземпляра, находящегося на руках у сотрудника
CREATE TRIGGER IF NOT EXISTS trg_copy_before_delete
BEFORE DELETE ON book_copies
WHEN OLD.is_available = 0
BEGIN
    SELECT RAISE(ABORT, 'Ошибка целостности: нельзя удалить экземпляр, который сейчас находится на руках');
END;

-- ==================== ОСНОВНЫЕ ЗАПРОСЫ ОТЧЁТОВ ====================

-- Отчёт 1. Каталог книг с учётом наличия экземпляров (группировка, поиск, сортировка)
SELECT b.id AS "ID",
       b.title AS "Название",
       b.author AS "Автор",
       cat.name AS "Категория",
       COUNT(c.id) AS "Всего экз.",
       COALESCE(SUM(c.is_available), 0) AS "Доступно"
FROM books b
JOIN categories cat ON cat.id = b.category_id
LEFT JOIN book_copies c ON c.book_id = b.id
GROUP BY b.id
ORDER BY b.title ASC;

-- Отчёт 2. Ведомость текущих выдач (выбор, соединения, вычисления)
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

-- Отчёт 3. Просроченные возвраты (динамическая дата, вычисление просрочки)
SELECT l.id AS "№ выдачи",
       e.full_name AS "Сотрудник",
       e.email AS "Email",
       b.title AS "Книга",
       c.inventory_number AS "Инв. номер",
       substr(l.due_date, 1, 10) AS "Срок возврата",
       CAST(julianday(date('now','localtime')) - julianday(substr(l.due_date, 1, 10)) AS INTEGER) AS "Просрочка (дн.)"
FROM loans l
JOIN book_copies c ON c.id = l.copy_id
JOIN books b ON b.id = c.book_id
JOIN employees e ON e.id = l.employee_id
WHERE l.returned_at IS NULL
  AND date(substr(l.due_date, 1, 10)) < date('now','localtime')
ORDER BY "Просрочка (дн.)" DESC;

-- Отчёт 4. Статистика чтения по категориям (группировка, агрегатные функции)
SELECT cat.name AS "Категория",
       COUNT(DISTINCT b.id) AS "Книг в фонде",
       COUNT(l.id) AS "Всего выдач",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Прочитано",
       ROUND(AVG(CASE WHEN l.returned_at IS NOT NULL
                      THEN julianday(l.returned_at) - julianday(l.borrowed_at) END), 1) AS "Ср. срок чтения (дн.)"
FROM categories cat
LEFT JOIN books b ON b.category_id = cat.id
LEFT JOIN book_copies c ON c.book_id = b.id
LEFT JOIN loans l ON l.copy_id = c.id
GROUP BY cat.id
ORDER BY "Всего выдач" DESC, cat.name ASC;

-- Отчёт 5. Рейтинг популярных книг (группировка, сортировка)
SELECT b.title AS "Название книги",
       b.author AS "Автор",
       cat.name AS "Категория",
       COUNT(l.id) AS "Количество выдач",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Завершено чтений"
FROM books b
JOIN categories cat ON cat.id = b.category_id
JOIN book_copies c ON c.book_id = b.id
JOIN loans l ON l.copy_id = c.id
GROUP BY b.id
ORDER BY "Количество выдач" DESC, b.title ASC;

-- Отчёт 6. Рейтинг активности читателей (группировка, агрегаты)
SELECT e.full_name AS "Сотрудник",
       d.name AS "Отдел",
       SUM(CASE WHEN l.returned_at IS NOT NULL THEN 1 ELSE 0 END) AS "Прочитано книг",
       SUM(CASE WHEN l.returned_at IS NULL THEN 1 ELSE 0 END) AS "На руках",
       ROUND(AVG(CASE WHEN l.returned_at IS NOT NULL
                      THEN julianday(l.returned_at) - julianday(l.borrowed_at) END), 1) AS "Ср. дней на книгу"
FROM employees e
JOIN departments d ON d.id = e.department_id
LEFT JOIN loans l ON l.employee_id = e.id
GROUP BY e.id
ORDER BY "Прочитано книг" DESC, e.full_name ASC;
