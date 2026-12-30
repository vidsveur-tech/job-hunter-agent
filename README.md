# 🎯 Job Hunter Agent (QA / Automation)

Автоматизированный инструмент для поиска, фильтрации, скоринга и интерактивного трекинга вакансий в сфере **QA / Quality Assurance** с защитой пользовательских данных, генерацией сопроводительных писем и интеграцией с AI-ассистентом.

---

## ⚡ Быстрый старт

Проект готов к работе в локальном окружении `.venv`:

```bash
# 1. Запуск полного цикла: сбор с 19 источников, скоринг (включая свежесть <=14 дн.), авто-архивация закрытых ссылок, поиск прямых офф. ссылок и генерация отчетов
.venv/bin/python main.py run

# 1a. Быстрый запуск без проверки закрытых ссылок (поиск офф. ссылок остается обязательным)
.venv/bin/python main.py run --skip-link-check

# 1b. Отдельная проверка ссылок активных вакансий (new/bookmarked/postponed)
.venv/bin/python main.py check-links --dry-run
.venv/bin/python main.py check-links

# 1c. Отдельный поиск прямых ссылок на офф. сайты / ATS работодателей
.venv/bin/python main.py find-official-links --dry-run
.venv/bin/python main.py find-official-links --force --no-web-search --concurrency 5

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

### 1. Источники данных и коннекторы (Fetchers) — что режется на уровне API

В память (`raw_jobs`) собираются все вакансии, прошедшие API-параметры и базовый фильтр внутри самого фетчера. В SQLite (`data/jobs.db`) попадают **только** вакансии, прошедшие `JobScorer` (`match_score > 0`).

| Источник | Эндпоинт | Что режется на уровне **API-запроса** | Что режется в **парсере фетчера** | Доступ / квота |
| :--- | :--- | :--- | :--- | :--- |
| **Lever ATS** | `api.lever.co/v0/postings/{slug}?mode=json` | Ничего (весь борд компании из `ats.lever`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **Greenhouse ATS** | `boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` | Ничего (весь борд компании из `ats.greenhouse`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **Ashby ATS** | `api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true` | Ничего (весь борд компании из `ats.ashby`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **Teamtailor ATS** | `https://{host}/jobs.rss` | Ничего (весь RSS-фид из `ats.teamtailor`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **Workable ATS** | `apply.workable.com/api/v3/accounts/{slug}/jobs` (+ `/v2/...` детали) | Ничего (весь борд из `ats.workable`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **Recruitee ATS** | `https://{slug}.recruitee.com/api/offers/` | Ничего (весь борд из `ats.recruitee`) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **JetBrains** | `resources.jetbrains.com/storage/greenhouse/greenhouse-data.json` | Ничего (весь JSON-фид компании) | `mandatory_any`, `remote_only` (`remote`/`home`/`anywhere`) | Бесплатно |
| **EPAM Systems** | `careers.epam.com/api/jobs/v2/search/careers-i18n` | `facets=vacancy_type=remote`, поиск `QA`, `Test Automation`, `Quality Assurance`, `SDET`, `size=50` | — (далее `scorer.py`) | Бесплатно |
| **Miro** | `boards-api.greenhouse.io/v1/boards/realtimeboardglobal/jobs?content=true` | Ничего (весь борд Miro) | `mandatory_any`, `remote_only`, `excluded_regions` | Бесплатно |
| **HeadHunter** | `api.hh.ru/vacancies` / web-поиск `hh.ru/search/vacancy` | В API/web: короткий список `HH_SEARCH_KEYWORDS` (6 слов), `schedule=remote` (если `remote_only`), `per_page=50` | — (далее `scorer.py`) | Бесплатно (web) / `HH_ACCESS_TOKEN` |
| **Jobicy** | `jobicy.com/api/v2/remote-jobs` | Только remote-борд; `count=50`, теги `qa`, `testing`, `dev`, `engineering`, `automation` | `mandatory_any`, `excluded_regions` | Бесплатно |
| **Himalayas** | `himalayas.app/jobs/api/search` | Только remote-борд; `q=...`, пагинация `page` | `mandatory_any`, фильтр допустимых локаций (`_is_location_allowed`) | Бесплатно |
| **RemoteOK** | `remoteok.com/api` | Только remote-борд (весь JSON без параметров) | `mandatory_any`, `excluded_regions` | Бесплатно |
| **Arbeitnow** | `www.arbeitnow.com/api/job-board-api` | `page=1..5` (без фильтров remote/QA на API) | `mandatory_any`, `remote_only` (`item["remote"]`) | Бесплатно |
| **Adzuna** | `api.adzuna.com/v1/api/jobs/{country}/search/{page}` | Ротация стран по дням (`sg`, `au`, `nz`, `de`, `nl`, `at`, `es`, `it`, `fr`, `pl`), `what`: `QA Engineer` / `QA Automation`, `results_per_page=50`, `page=1..2` | Определение `is_remote` по тексту (далее `scorer.py`) | `ADZUNA_APP_ID` + `ADZUNA_APP_KEY` |
| **JSearch (RapidAPI)** | `jsearch.p.rapidapi.com/search-v2` | Ротация по 2 страны/день (`de, at`, `nl, cz`, `pl, hu`, `es, it`, `pt, ro`, `gb, sg`, `au, nz`), `query="QA Engineer"`, `country={cc}` (**не `us`**), `num_pages=1`, `date_posted=week`, `work_from_home=true`, `employment_types=FULLTIME,CONTRACTOR` | — (далее `scorer.py`) | `RAPIDAPI_KEY` (2 req/день = **60/мес**) |
| **Active Jobs DB (RapidAPI)** | `active-jobs-db.p.rapidapi.com/active-ats` | `time_frame=24h`, `limit=10`, `description_format=text`, `ai_work_arrangement=Remote OK,Remote Solely`, `organization_agency=exclude`, `title=QA OR "Quality Assurance" OR SDET OR "Test Automation" OR AQA`, `location_advanced=!'United States'` | — (далее `scorer.py`) | `RAPIDAPI_KEY` (1 req/день; Basic: `25 req / 250 jobs` в мес) |
| **LinkedIn Jobs (RapidAPI)** | `linkedin-job-search-api.p.rapidapi.com/active-jb` | То же, что Active Jobs DB + **`exclude_ats_duplicate=true`** (убирает дубли с `/active-ats`) | — (далее `scorer.py`) | `RAPIDAPI_KEY` (1 req/день; Basic: `25 req / 250 jobs` в мес) |
| **Jooble** | `jooble.org/api/{api_key}` | `keywords`: `QA`, `QA Engineer`, `SDET`, `Software Tester`; `location`: `Europe`, `United Kingdom`, `Germany`, `Spain`, `Poland`, `Singapore`, `Australia` (**без США**); `page=1` | Определение `is_remote` по тексту (далее `scorer.py`) | `JOOBLE_API_KEY` (лимит **100 req/день**) |

> 💡 **Экономия квот:** `Active Jobs DB` и `LinkedIn Jobs` настроены на **1 запрос/день, `limit=10`** (на тарифе Basic: `25 req / 250 jobs` в мес), `JSearch` — на **2 запроса/день (60/мес)** (ротация по 2 страны); все 3 исключают США уже на стороне API.

---

### 2. Все этапы отбора и скоринга (`src/services/scorer.py`)

Каждая вакансия из `raw_jobs` сначала проходит **14 жёстких проверок** в `JobScorer.is_blacklisted()`. Если срабатывает любая — вакансия получает `match_score = 0` и **не попадает** в БД:

1. **Чёрный список компаний** (`blacklist.companies`).
2. **Обязательные ключевые слова в заголовке** (`keywords.mandatory_any`, 16 терминов: `QA`, `Quality Assurance`, `Quality Engineer`, `SQA`, `Software Engineer in Test`, `Тестировщик`, `Автотестировщик`, `Инженер по тестированию`, `Автоматизатор тестирования`, `Test Engineer`, `Testing Engineer`, `Test Automation`, `Test Development`, `AQA`, `SDET`, `tester`).
3. **Стоп-слова в заголовке** (`blacklist.stop_words_in_title` — поддерживает `*`; включает `Teamlead`, `Тимлид`, `Principal`, `Staff`, `Стажёр`; `Mobile` вынесен в штраф `−10` баллов).
4. **Исключённые регионы** (`excluded_regions`, включая РФ, США и Индию): проверяется в локации, заголовке и контексте описания (`only/based/located/reside/authorized/living/legal/citizens/residents/remote in|within <region>`). Для РФ действует исключение (`RUSSIA_ABROAD_ALLOWED_PATTERNS`): если в описании есть `из любой точки мира`, `из-за границы`, `worldwide` с remote/hiring-контекстом и т.п. (и нет запрета `только рф` / `на территории рф`) — вакансия пропускается.
5. **Стоп-фразы в описании** (`blacklist.stop_words_in_description` — поддерживает `*`).
6. **Таймзоны и ограничения Америки (`UTC-`)** (`AMERICA_TIMEZONE_PATTERNS`, если `timezones.strict_filter=true`; ослаблены 2026-12-28: убраны `|team` и голый `latin america`).
7. **Формат работы (`work_format.remote_only=true`)**:
   * `is_remote=False` от источника;
   * `hybrid / гибрид / on-site` в заголовке;
   * офисный адрес или гибрид в локации (`OFFICE_LOCATION_PATTERNS`, если нет маркеров удалёнки/работы из-за границы из общего `remote_confirm_patterns`);
   * ограничения формата/резидентства в описании (`WORK_FORMAT_RESTRICTION_PATTERNS`: учтены `hybrid position`, защита `option to / welcome to / optional` перед `work from office`, целевые страны в `remote within`);
   * пустое описание без явного подтверждения удалёнки (`remote`, `remotely`, `удален*`, `удалён*`, `wfh`, `anywhere`, `RUSSIA_ABROAD_ALLOWED_PATTERNS`).
8. **Исключённые URL** (`EXCLUDED_URL_PATTERNS` — ссылки на агрегаторы/регионы США, Costa Rica, LATAM).
9. **Непрофильный переходный стек** (`DISALLOWED_MIGRATION_PATTERNS`, например Java-миграции, Gonkey).
10. **Грейд (`_check_grade_level`)**: отсев `Junior` / `Intern` / `Internship` / `Стажер` / `Стажёр` / `Стажировка` / `Trainee` / `Traineeship`.
11. **Языки разработки (`_check_disallowed_languages`)**: отсев вакансий на `Java`, `JavaScript`, `C#`, `Go`, `Kotlin` без `Python`.
11.1. **Язык описания (`detect_non_en_ru_language`)**: отсев вакансий с описанием (`description_full` ≥ 80 символов и ≥ 15 слов) не из `work_format.languages` (`ru`, `en`), включая иврит (`he`, от 20 символов); заголовок не проверяется (`code="language_text"`).
12. **Порог зарплаты (`_check_salary_threshold`)**: отсев ниже минимального порога (`150 000 ₽`, курсы `USD: 82`, `EUR: 88`); без указания ЗП — оставляются.
13. **Свежесть по `published_at` (`_check_freshness`)**: отсев вакансий старше `max_age_days` (по умолчанию `14` дней; записи без даты не отсеиваются).

**Авто-архивация закрытых на источнике:**
* В конце `main.py run` (и отдельно через `main.py check-links`) проверяются ссылки **только активных** вакансий (`new`, `bookmarked`, `postponed`): `HTTP 404/410` или RU/EN маркеры закрытия → статус `archived` с заметкой `Закрыта на источнике (...)`. Ошибки `403/429/5xx` и сети пропускаются.

**Поиск прямых ссылок на офф. сайты (`src/services/official_link_finder.py` + `aggregator_apply_parser.py`):**
* **Обязательный шаг** в `main.py run` (и отдельно через `main.py find-official-links`) для активных вакансий (`new`, `bookmarked`, `postponed`).
* Каскад: **whitelist прямых ATS/карьерных доменов** (0 запросов → `is_direct`) → **парсер страницы агрегатора** (`jobicy`, `himalayas`, `remoteok`, `arbeitnow`, generic + разворачивание редиректов и фильтр `SPAM_HOST_DOMAINS`) → **подбор ATS по slug компании** (Greenhouse, Lever, Ashby, Workable с кэшем; СНГ юр. формы вроде `ТОО`/`ООО` срезаются, не-латинские slug пропускаются) → **fallback DuckDuckGo HTML** (мягкий выход при `202`/CAPTCHA без обхода) → **верификация** через `check_job_link` (`verified`).
* Вакансии со статусом `not_found` (или `is_closed_candidate` при проверке кандидата) **не удаляются и не архивируются** — остаются с откликом через `source_url`.

**Расчет Match Score (0–100) для прошедших:**
Итог ограничивается диапазоном `0–100`; формируются списки `matched_skills` (включая бонус-теги) и `missing_skills`.

| Категория | Навык / условие | Баллы |
| :--- | :--- | :---: |
| **Primary** | `Python` | `+10` |
| **Primary** | `Playwright` | `+10` |
| **Primary** | `API` | `+5` |
| **Primary** *(тег)* | `Backend` | `+5` |
| **Primary** *(тег)* | `Web` | `+5` |

| Secondary (фиксированные, без усреднения) | Тип | Баллы |
| :--- | :--- | :---: |
| `Pytest` | одиночный | `+3` |
| `Allure` | одиночный | `+3` |
| `Agile` | одиночный | `+2` |
| `Docker` | одиночный | `+2` |
| `RabbitMQ` | одиночный | `+1` |
| `Postman` / `FastAPI` / `Swagger` / `OpenAPI` | группа (1 раз) | `+3` |
| `REST` / `GraphQL` | группа (1 раз) | `+3` |
| `SQL` / `PostgreSQL` / `MySQL` / `MongoDB` | группа (1 раз) | `+3` |
| `GitHub Actions` / `GitLab` / `CI/CD` | группа (1 раз) | `+3` |

| Бонусы (не попадают в `missing_skills`) | Баллы |
| :--- | :---: |
| `role_modifiers` в заголовке (`+5` за совпадение) | до `+15` |
| `Automation` | `+10` |
| `AI / ИИ` | `+10` |
| `Worldwide / из любой точки мира` *(в описании — с remote/hiring-контекстом)* | `+10` |
| Целевой регион / таймзона (`cis_kz` / `asia` / `australia`) | `+5` |
| `Crypto / iGaming` | `+5` |
| `whitelist.companies` (включая `EPAM`) | `+5` |
| `RU` (текст существенно на русском) | `+5` |

| Штрафы | Баллы |
| :--- | :---: |
| Обязательный `ISTQB` *(добавляется в `missing_skills`)* | `−15` |
| `Mobile` в заголовке | `−10` |
| Другие языки (`TS` / `JS` / `Java` / `C#` / `.NET`) | `−5` |
| `Selenium` | `−5` |
| Высокий английский (`fluent` / `native` / `C1` / `C2`) | `−5` |

**Сохранение и авто-бэкапы:**
* Дедупликация по каноническому хэшу `(company, title)` с сохранением ручных статусов и заметок (глубокая очистка fuzzy-дублей и не-IT ролей — отдельный ручной скилл `.agents/skills/job-dedup-and-cleaning/`).
* Перед запуском `main.py run` создаётся бэкап `data/jobs.db` (`backup_database(keep=5)`, не чаще 1 раза в день, последние 5 копий в `data/backup/`).

**Смысловая пост-проверка (`config/fit_checklist.md` + скилл `.agents/skills/job-fit-check/`):**
* После `main.py run` проверяет только `status='new'` по скрытым блокерам (`geo` только при явном ограничении, замаскированный офис/гибрид, таймзона, стек, `C1/C2` и 3-й язык, качество объявления; размытые формулировки вроде *«Advanced proficiency in English»* не исключаются) и выводит одно компактное сообщение без таблицы. Ничего не архивирует до подтверждения пользователя.

*(Пока не реализовано — в [ROADMAP.md](ROADMAP.md): авто-архив пропавших из выдачи N прогонов подряд и зацикливание пайплайна.)*

---

## 🛡️ Хранение данных, дедупликация и Zero Data Loss

### Дедупликация (Canonical Hash)
Чтобы одна и та же вакансия с разных площадок не дублировалась, вычисляется детерминированный 16-значный SHA256-хэш по нормализованной паре `(company, title)` (`external_id` подмешивается только если название или компания пустые):
```python
ID = SHA256(f"{normalized(company)}::{normalized(title)}")[:16]
```

### Локальная база данных (`data/jobs.db`)
Все вакансии индексируются в локальной SQLite базе данных. В ней хранятся:
* Исходные метаданные, ссылка источника (`source_url`), прямая ссылка на офф. сайт/ATS (`official_url`), статус проверки ссылки (`official_url_status`: `is_direct` / `verified` / `not_found` / `unchecked`), обратная совместимость с `direct_url`, зарплатные вилки.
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
Автономный веб-интерфейс с **табличным отображением** всех активных вакансий:
* Колонки: статус, Match Score (%), вакансия/компания и стек, локация/формат, зарплата, источник и бейдж статуса ссылки (`is_direct` / `verified` / `not_found` / `unchecked`), действия.
* Кнопка **«Откликнуться напрямую ↗»** (если найдена `official_url`) и вторичная ссылка **«Источник ↗»** (`source_url`).
* **Интерактивная сортировка на лету:** по Match Score (%) и по дате обнаружения (сначала свежие).
* **Фильтры и табы:** при открытии по умолчанию активен фильтр **«Новые»**; карточки и вкладки отказов/архива скрыты; счётчики показаны на табах, включая **«Топ 70%+»** и **«ATS компании»**; поиск, фильтрация по регионам (**Казахстан / СНГ**, **Европа**, **Азия**, **Австралия**, **Worldwide**), статусам и совпадению 70%+.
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

### 2. Резюме кандидата и правила Cover Letter
* `config/user_resume.md` и 3 варианта HTML/PDF в `cv/current/{en,ru}/` (`Mobile QA`, `AQA`, `Web/Backend`) — выбираются автоматически по требованиям вакансии.
* `config/cover_letter_guidelines.md` — SSOT-правила генерации писем (структура, лимит 1200 символов тела, сферы, стоп-клише, AI-пункты `manual`/`auto`). Используется скиллом `.agents/skills/cover-letter/SKILL.md` и CLI `main.py cover-letter <ID> --ai-prompt` (без обрезки текста, с `official_url`).

### 3. Локальные контакты рекрутеров (`config/company_contacts.local.yaml`)
Приватный YAML-файл (в `.gitignore`, пример — `config/company_contacts.example.yaml`) с контактами HR/рекрутеров по `slug` или названию компании. Автоматически подмешивается в `custom_notes` при загрузке профиля.

### 4. Настройка окружения (`.env`)
При необходимости создайте файл `.env` на основе `.env.example`:

```ini
# HeadHunter API Token (опционально; без него работает web-поиск hh.ru)
HH_ACCESS_TOKEN=your_hh_token

# RapidAPI (один ключ на JSearch, Active Jobs DB и LinkedIn Job Search API)
RAPIDAPI_KEY=your_rapidapi_key

# Adzuna API
ADZUNA_APP_ID=your_adzuna_app_id
ADZUNA_APP_KEY=your_adzuna_app_key

# Jooble API
JOOBLE_API_KEY=your_jooble_api_key
```

---

## 📂 Структура проекта

```
job_search/
├── config/
│   ├── search_profile.yaml     # SSOT: ключевые слова, стек, регионы, ATS компании, блэклист
│   ├── cover_letter_guidelines.md # SSOT: правила и шаблоны генерации Cover Letter
│   ├── fit_checklist.md        # SSOT: чек-лист скрытых блокеров для пост-проверки вакансий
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
│   │   ├── base.py             # Базовый BaseJobFetcher + retry/backoff + общие хелперы
│   │   ├── ats_base.py         # Общая база BaseATSFetcher (Semaphore(5), нормализация бордов)
│   │   ├── fantastic_jobs_base.py # Общая база для RapidAPI Fantastic.Jobs (Active Jobs DB / LinkedIn)
│   │   ├── lever.py            # Lever Postings API (прямой опрос по company slug)
│   │   ├── greenhouse.py       # Greenhouse Job Board API (опрос по board token)
│   │   ├── ashby.py            # Ashby Public Job Board API (опрос по company slug)
│   │   ├── teamtailor.py       # Teamtailor ATS RSS-фид (/jobs.rss)
│   │   ├── workable.py         # Workable Public Job Board API
│   │   ├── recruitee.py        # Recruitee ATS API
│   │   ├── epam.py             # EPAM Systems Careers REST API
│   │   ├── jetbrains.py        # JetBrains Careers Data Feed
│   │   ├── miro.py             # Miro (Greenhouse API: realtimeboardglobal)
│   │   ├── jobicy.py           # Jobicy remote jobs API
│   │   ├── himalayas.py        # Himalayas remote jobs API
│   │   ├── remoteok.py         # RemoteOK JSON API
│   │   ├── arbeitnow.py        # Arbeitnow job board API
│   │   ├── hh.py               # HeadHunter API / web-поиск (area=40 KZ, СНГ)
│   │   ├── adzuna.py           # Adzuna API (ротация стран по дням недели)
│   │   ├── jsearch.py          # JSearch RapidAPI (ротация по 2 страны/день, 2 req/день)
│   │   ├── active_jobs_db.py   # Active Jobs DB RapidAPI (24h, Remote, без US/агентств)
│   │   ├── linkedin_rapidapi.py # LinkedIn Jobs RapidAPI (24h, exclude_ats_duplicate)
│   │   └── jooble.py           # Jooble API (Europe/DE/PL/SG, без US)
│   ├── models/                 # Pydantic-модели данных
│   │   ├── job.py              # JobPosting, SalaryInfo, JobStatus, canonical_hash
│   │   ├── config_models.py    # SearchProfileConfig, SkillsConfig, BlacklistConfig
│   │   └── geo.py              # Классификация регионов (classify_region)
│   ├── services/               # Бизнес-логика приложения
│   │   ├── scorer.py           # FilterResult, фильтрация и расчет Match Score
│   │   ├── scorer_rules.py     # Предкомпилированные правила/регулярки скорера
│   │   ├── link_checker.py     # Проверка живых/закрытых ссылок активных вакансий
│   │   ├── url_classifier.py   # Классификация доменов, ATS и разворачивание редиректов
│   │   ├── apply_html_parser.py # HTML-парсер ссылок и страниц агрегаторов
│   │   ├── aggregator_apply_parser.py # Скоринг ссылок и извлечение Apply URL
│   │   ├── ats_board_prober.py # Подбор ATS-бордов по slug компании
│   │   ├── ddg_search.py       # DuckDuckGo HTML fallback (мягкий выход при CAPTCHA)
│   │   ├── official_link_finder.py # Каскад поиска прямых офф. ссылок / ATS работодателя
│   │   ├── tracker.py          # Синхронизация трекера, бекапы, сохранение заметок
│   │   ├── reporter.py         # Атомарный рендеринг digest.html / digest.md и job_tracker.md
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
├── pyproject.toml              # Конфигурация линтера (ruff)
└── requirements.txt            # Зависимости проекта
```

---

## 🧪 Запуск автоматических тестов и проверок

```bash
# Запуск офлайн-тестов (live-тесты источников автоматически пропускаются)
.venv/bin/pytest -v

# Live-проверка здоровья 13 бесплатных источников (без расхода платных квот).
# Не запускайте ежедневно перед основным сбором (риск HTTP 429 / блокировки по IP);
# предпочтительно вручную или раз в неделю (например, вс 12:00).
# WorkableFetcher исключён 2026-12-29 из-за HTTP 429 с Retry-After ~9 часов (32130с).
.venv/bin/pytest -m live -v --tb=short

# Статические проверки качества кода и типов
.venv/bin/ruff check src tests
npx --yes pyright --pythonpath .venv/bin/python -p pyrightconfig.json src tests
```
