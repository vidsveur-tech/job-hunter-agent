# 🎯 Job Hunter Agent (QA / Automation)

Автоматизированный инструмент для поиска, фильтрации, скоринга и интерактивного трекинга вакансий в сфере **QA / Quality Assurance** с защитой пользовательских данных, генерацией сопроводительных писем и интеграцией с AI-ассистентом.

---

## ⚡ Быстрый старт

Проект готов к работе в локальном окружении `.venv`:

```bash
# 1. Запуск полного цикла: сбор со всех активных API, скоринг, сохранение в БД, бекап и обновление отчетов
.venv/bin/python main.py run

# 2. Просмотр текущей статистики и воронки откликов
.venv/bin/python main.py stats

# 3. Генерация персонализированного сопроводительного письма (Cover Letter) по ID вакансии
.venv/bin/python main.py cover-letter <ID_ВАКАНСИИ>

# 4. Вывод готового промпта для генерации Cover Letter через IDE / ИИ-ассистента
.venv/bin/python main.py cover-letter <ID_ВАКАНСИИ> --ai-prompt

# 5. Быстрое обновление статуса/заметки по вакансии с синхронизацией отчетов
.venv/bin/python main.py update <ID_ИЛИ_НАЗВАНИЕ> -s applied -n "Отправила резюме"

# 6. Синхронизация ручных правок (статусы, заметки) из job_tracker.md в БД и перегенерация HTML-дайджеста
.venv/bin/python main.py digest
```

---

## 🔍 Как работает поиск и фильтрация вакансий

### 1. Источники данных и коннекторы (Fetchers)
Система параллельно и асинхронно опрашивает открытые API и агрегаторы:

| Источник | API Эндпоинт | Регионы | Тип доступа |
| :--- | :--- | :--- | :--- |
| **Lever ATS** | `https://api.lever.co/v0/postings/{company_slug}?mode=json` | Настраиваемый список целевых компаний | Публичный REST API (бесплатно, прямая ссылка) |
| **Greenhouse ATS** | `https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true` | Настраиваемый список целевых компаний | Публичный REST API (бесплатно, прямая ссылка) |
| **Ashby ATS** | `https://api.ashbyhq.com/posting-api/job-board/{company_slug}` | Настраиваемый список целевых компаний | Публичный Job Board API (бесплатно, прямая ссылка) |
| **Teamtailor ATS** | `https://{host}/jobs.rss` | Настраиваемый список целевых компаний | Публичный RSS-фид (бесплатно, прямая ссылка) |
| **Workable ATS** | `https://apply.workable.com/api/v3/accounts/{slug}/jobs` | Настраиваемый список целевых компаний | Публичный Job Board API (бесплатно, прямая ссылка) |
| **JetBrains** | `https://resources.jetbrains.com/storage/greenhouse/greenhouse-data.json` | Европа, Remote | Открытый JSON Data Feed (бесплатно) |
| **EPAM Systems** | `https://careers.epam.com/api/jobs/v2/search/careers-i18n` | Казахстан, СНГ, Европа, Global Remote | Официальный Careers REST API (бесплатно) |
| **Miro** | `https://boards-api.greenhouse.io/v1/boards/realtimeboardglobal/jobs?content=true` | Европа, APAC, Global Remote | Публичный Greenhouse API (бесплатно) |
| **HeadHunter** | `https://api.hh.ru/vacancies` | Казахстан (`area=40`), СНГ, Remote | REST API (`HH_ACCESS_TOKEN` в `.env`) |
| **Jobicy** | `https://jobicy.com/api/v2/remote-jobs` | Global Remote | Публичный REST API (бесплатно) |
| **Himalayas** | `https://himalayas.app/jobs/api` | Global Remote | Публичный REST API (бесплатно) |
| **RemoteOK** | `https://remoteok.com/api` | Global Remote | Публичный JSON API (бесплатно) |
| **Arbeitnow** | `https://www.arbeitnow.com/api/job-board-api` | Европа, Remote | Публичный REST API (бесплатно) |

> 💡 **Приоритет прямых откликов:** Основной фокус — прямой сбор из ATS работодателей (Lever, Greenhouse, Ashby, Teamtailor, Workable) и карьерных порталов (EPAM, JetBrains, Miro), дополненный бесплатными remote-бордами (Jobicy, Himalayas, RemoteOK, Arbeitnow).

---

### 2. Скоринг и многоуровневая фильтрация
Каждая найденная вакансия проходит конвейер валидации:
1. **Mandatory Match (Обязательные слова):** Заголовок должен содержать хотя бы одно слово из `keywords.mandatory_any` (например, `QA`, `Quality Assurance`, `Тестировщик`, `Test Engineer`, `AQA`). Иначе вакансия отбрасывается.
2. **Work Format:** Автоматический отсев вакансий без удаленного формата (`remote_only: true`).
3. **Черный список и стоп-слова:** Мгновенный отсев компаний из `blacklist.companies` и стоп-слов в названии (`1C`, `Intern`, `Без оплаты`, `Gambling` и др.).
4. **Расчет Match Score (0–100):**
   * **Primary Skills (до 45 баллов):** Доля совпадений по ключевому стеку из `skills.primary`.
   * **Secondary Skills (до 20 баллов):** Совпадения по доп. технологиям из `skills.secondary`.
   * **Бонусы:** `role_score`, `automation_bonus`, `ai_bonus`, `timezone_bonus`, `crypto_igaming_bonus` (итог ограничивается диапазоном 0–100).
   * Карточка вакансии автоматически формирует списки `matched_skills` (совпавшие) и `missing_skills` (требования вакансии, которых нет в первичном стеке).

---

## 🛡️ Хранение данных, дедупликация и Zero Data Loss

### Дедупликация (Canonical Hash)
Чтобы одна и та же вакансия с разных площадок не дублировалась, вычисляется детерминированный 16-значный SHA256-хэш по нормализованной паре `(company, title)` (`external_id` подмешивается только если название или компания пустые):
```python
ID = SHA256(f"{normalized(company)}::{normalized(title)}")[:16]
```

### Локальная база данных (`data/jobs.db`)
Все вакансии индексируются в локальной SQLite базе данных. В ней хранятся:
* Исходные метаданные, прямые кликабельные URL на вакансии (`direct_url`), зарплатные вилки.
* Выжимка обязанностей (`description_summary`) и полный текст описания.
* Временные метки (`first_seen_at`, `published_at`, `updated_at`).
* Статус вакансии и пользовательские заметки.

### Политика защиты пользовательских данных (Zero Data Loss)
1. **Сохранение заметок:** Вы можете вручную редактировать `job_tracker.md` в IDE: менять статусы, вписывать даты интервью, ссылки на звонки и комментарии. Перед каждым запуском сервис парсит существующий файл и гарантированно мерджит ваши правки в базу данных.
2. **Автоматические бекапы:** Перед каждой перезаписью файла создается резервная копия в `data/backup/` с авто-ротацией (последние 10 копий).

---

## 📊 Выходные форматы и отчеты

### 1. `job_tracker.md` (Главный активный трекер в IDE)
Интерактивная база актуальных вакансий с таблицей и детальными карточками. Поддерживает статусы:
* `[ ]` — Новая
* `[⭐]` — В закладках (в фокусе)
* `[⏳]` — Отложенные (на потом)
* `[📨]` — Отклик отправлен
* `[📅]` — Собеседование (дата, ссылка)
* `[🎉]` — Оффер
* `[❌]` — Отказ (автоматически перемещается в `data/job_tracker_archive.md`)
* `[🚫]` — Пропуск / Скрыть (автоматически перемещается в `data/job_tracker_archive.md`)

### 2. `digest.html` (Вечно актуальный веб-дайджест)
Современный автономный веб-интерфейс для просмотра в браузере:
* **Интерактивная сортировка на лету:** по Match Score (%) и по дате обнаружения (сначала свежие).
* **Фильтры и табы:** поиск, фильтрация по регионам (**Казахстан / СНГ**, **Европа**, **Азия**, **Австралия**, **Worldwide**), статусам и совпадению 70%+.
* Бейджи стека технологий, уровня соответствия (Match Score) и даты добавления.
* Встроенный генератор Cover Letter под стек кандидата.

> 💡 **Как обновить HTML после правок в трекере:** выполните команду `.venv/bin/python main.py digest`. Она за 3 секунды считает статусы и заметки из `job_tracker.md`, обновит базу, разгрузит архив и перегенерирует `digest.html`.

---

## ⚙️ Настройка и конфигурация

### 1. Профиль поиска (`config/search_profile.yaml`)
**Единственный источник правды (SSOT)** для всех поисковых критериев:
* `keywords` — обязательные ключевые слова и модификаторы ролей.
* `work_format` — удаленный формат и языки (`ru`, `en`).
* `target_regions` — список стран и регионов.
* `skills` — первичное и вторичное ядро стека.
* `blacklist` — стоп-слова в названиях и компании в черном списке.
* `salary` — зарплатные ожидания и валюта.

### 2. Резюме кандидата (`config/user_resume.md`)
Текстовый профиль вашего опыта и навыков. Используется модулем `CoverLetterService` для персонализации сопроводительных писем под требования вакансий.

### 3. Локальные контакты рекрутеров (`config/company_contacts.local.yaml`)
Приватный YAML-файл (в `.gitignore`, пример — `config/company_contacts.example.yaml`) с контактами HR/рекрутеров по `slug` или названию компании. Автоматически подмешивается в `custom_notes` при загрузке профиля.

### 4. Настройка окружения (`.env`)
При необходимости создайте файл `.env` на основе `.env.example`:

```ini
# HeadHunter API Token (опционально)
HH_ACCESS_TOKEN=your_hh_token
```

---

## 📂 Структура проекта

```
job_search/
├── config/
│   ├── search_profile.yaml     # SSOT: ключевые слова, стек, регионы, ATS компании, блэклист
│   ├── company_contacts.local.yaml # Локальные контакты HR/рекрутеров (в .gitignore)
│   ├── user_resume.example.md  # Пример резюме кандидата
│   └── user_resume.md          # Резюме кандидата для персонализации Cover Letter
├── data/
│   ├── jobs.db                 # Локальная SQLite база данных
│   ├── job_tracker_archive.md  # Архив скрытых и отклонённых вакансий
│   └── backup/                 # Автоматические резервные копии job_tracker.md
├── src/
│   ├── cli.py                  # Главная точка входа Typer CLI + Rich интерфейс
│   ├── config.py               # Загрузка и валидация YAML/ENV настроек
│   ├── fetchers/               # Модульные коннекторы к API вакансий
│   │   ├── base.py             # Базовый абстрактный класс BaseJobFetcher
│   │   ├── lever.py            # Lever Postings API (прямой опрос по company slug)
│   │   ├── greenhouse.py       # Greenhouse Job Board API (опрос по board token)
│   │   ├── ashby.py            # Ashby Public Job Board API (опрос по company slug)
│   │   ├── teamtailor.py       # Teamtailor ATS RSS-фид (/jobs.rss)
│   │   ├── workable.py         # Workable Public Job Board API
│   │   ├── epam.py             # EPAM Systems Careers REST API
│   │   ├── jetbrains.py        # JetBrains Careers Data Feed
│   │   ├── miro.py             # Miro (Greenhouse API: realtimeboardglobal)
│   │   ├── jobicy.py           # Jobicy remote jobs API
│   │   ├── himalayas.py        # Himalayas remote jobs API
│   │   ├── remoteok.py         # RemoteOK JSON API
│   │   ├── arbeitnow.py        # Arbeitnow job board API
│   │   └── hh.py               # HeadHunter API (area=40 KZ, СНГ)
│   ├── models/                 # Pydantic-модели данных
│   │   ├── job.py              # JobPosting, SalaryInfo, JobStatus, canonical_hash
│   │   └── config_models.py    # SearchProfileConfig, SkillsConfig, BlacklistConfig
│   ├── services/               # Бизнес-логика приложения
│   │   ├── scorer.py           # Расчет Match Score, фильтрация стоп-слов и блэклистов
│   │   ├── tracker.py          # Синхронизация трекера, бекапы, сохранение заметок
│   │   ├── reporter.py         # Рендеринг digest.html / digest.md и job_tracker.md
│   │   └── cover_letter.py     # Генератор сопроводительных писем
│   ├── storage/
│   │   └── db.py               # SQLite репозиторий (CRUD, дедупликация, статистика)
│   └── templates/              # Jinja2 шаблоны
│       ├── digest.html.j2      # Автономный HTML-дайджест
│       ├── digest.md.j2        # Markdown-дайджест
│       └── tracker.md.j2       # Шаблон Markdown-трекера
├── tests/                      # Модульные и интеграционные тесты (pytest)
├── main.py                     # Точка входа для запуска CLI
├── job_tracker.md              # Интерактивный трекер вакансий в IDE
├── digest.html                 # Автономный HTML-дайджест
├── digest.md                   # Markdown-дайджест
├── AGENT.md                    # Инструкции, роль и сценарии для AI-ассистента
└── requirements.txt            # Зависимости проекта
```

---

## 🧪 Запуск автоматических тестов

```bash
# Запуск всех тестов (коннекторы, скоринг, дедупликация, сохранение заметок)
.venv/bin/pytest -v
```
