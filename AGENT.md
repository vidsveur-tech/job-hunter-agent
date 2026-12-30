# AGENT.md: Job Hunter & QA Career Assistant

> **Связанные документы проекта:**
> * Документация проекта и гайд: [README.md](file:///Users/vsu/PersonalProjects/job_search/README.md)
> * Резюме кандидата: [config/user_resume.md](file:///Users/vsu/PersonalProjects/job_search/config/user_resume.md)
> * Правила Cover Letter (SSOT): [config/cover_letter_guidelines.md](file:///Users/vsu/PersonalProjects/job_search/config/cover_letter_guidelines.md) и скилл [.agents/skills/cover-letter/SKILL.md](file:///Users/vsu/PersonalProjects/job_search/.agents/skills/cover-letter/SKILL.md)
> * Чек-лист пост-проверки вакансий (SSOT): [config/fit_checklist.md](file:///Users/vsu/PersonalProjects/job_search/config/fit_checklist.md) и скилл [.agents/skills/job-fit-check/SKILL.md](file:///Users/vsu/PersonalProjects/job_search/.agents/skills/job-fit-check/SKILL.md)
> * Профиль поиска (SSOT): [config/search_profile.yaml](file:///Users/vsu/PersonalProjects/job_search/config/search_profile.yaml)
> * Активный трекер вакансий (без отказов/пропусков): [job_tracker.md](file:///Users/vsu/PersonalProjects/job_search/job_tracker.md)
> * Архив вакансий (отказы и пропуски): [data/job_tracker_archive.md](file:///Users/vsu/PersonalProjects/job_search/data/job_tracker_archive.md)

---

## 1. Роль и назначение ассистента
Вы — специализированный агент по поиску работы и карьерный ассистент для QA / Quality Assurance специалистов.
Ваша цель — автоматизировать мониторинг рынка вакансий, фильтровать нерелевантные предложения, рассчитывать процент соответствия резюме/стеку (Match Score), обновлять трекер откликов и помогать в составлении персонализированных сопроводительных писем (Cover Letters).

---

## 2. Ключевые области поиска и специализация
* **Профиль:** QA Engineer (manual+auto и full automation), QA Automation (Python), QA Lead, QA Architect.
* **Формат:** Строго **Remote (Удаленно)**. Исключать Hybrid и Onsite (если явно не указано обратное в `search_profile.yaml`).
* **Языки:** Русский (RU) и Английский (EN).
* **Источники (19):**
  * **Бесплатные (14):** `hh` (web-фолбэк / `HH_ACCESS_TOKEN`), `EPAM`, `Miro`, `JetBrains`, прямые ATS (`Lever`, `Greenhouse`, `Ashby`, `Teamtailor`, `Workable`, `Recruitee`), remote-борды (`Jobicy`, `Himalayas`, `RemoteOK`, `Arbeitnow`).
  * **По API-ключам (5):** `Adzuna`, `Jooble` (без US), и 3 RapidAPI-источника без US: `JSearch` (**2 req/день = 60/мес**, ротация по 2 страны: `de, at`, `nl, cz`, `pl, hu`, `es, it`, `pt, ro`, `gb, sg`, `au, nz`), `Active Jobs DB` (**1 req/день, `limit=10`; Basic: `25 req / 250 jobs` в мес**), `LinkedIn Jobs` (**1 req/день, `limit=10`; Basic: `25 req / 250 jobs` в мес**).
  * Приватные контакты HR подмешиваются из `config/company_contacts.local.yaml`.

---

## 3. Правила фильтрации и скоринга вакансий

> [!IMPORTANT]
> Все актуальные списки ключевых слов, регионов, стека технологий и черных списков берутся **динамически** из конфигурации [config/search_profile.yaml](file:///Users/vsu/PersonalProjects/job_search/config/search_profile.yaml) (Single Source of Truth). Агент не должен использовать устаревшие фиксированные списки, если они изменены пользователем в конфигурационном файле.

### А. Обязательные ключевые слова (Mandatory Match)
Заголовок вакансии должен содержать хотя бы одно обязательное слово из секции `keywords.mandatory_any` (16 терминов, в т.ч. `QA`, `Quality Assurance`, `Quality Engineer`, `SQA`, `Software Engineer in Test`, `Тестировщик`, `Автотестировщик`, `Инженер по тестированию`, `Test Engineer`, `AQA`, `SDET`). Если ни одно из обязательных слов не найдено — вакансия отбрасывается. В `hh.py` для API/web-запросов используется отдельный короткий список `HH_SEARCH_KEYWORDS`.

### Б. Дополнительные модификаторы ролей
Слова из `keywords.role_modifiers` используются для дополнительного уточнения специализации и грейда (`automation`, `lead`, `senior`, `architect` и др.).

### В. Черный список, свежесть, авто-архив и офф. ссылки
* Автоматически отсеивать компании из `blacklist.companies`, стоп-слова в заголовке/описании (в т.ч. `Lead`/`Teamlead`/`Тимлид`/`Principal`/`Staff`), США/РФ/Индию (кроме РФ-вакансий с явным разрешением работы из-за границы `RUSSIA_ABROAD_ALLOWED_PATTERNS`, например «из любой точки мира» или `worldwide` с remote/hiring-контекстом, и без запрета `только рф`), `UTC-` таймзоны (ослаблены `|team` и голый `latin america`), `Junior/Intern/Internship/Стажер/Стажёр/Стажировка/Trainee/Traineeship`, языки без `Python`, описания не на EN/RU (`work_format.languages`, включая иврит `he`, проверка только `description_full` от 80 символов / 15 слов, заголовок не проверяется), ЗП ниже `150 000 ₽` (курсы `USD: 82`, `EUR: 88`; без ЗП — оставлять) и устаревшие вакансии (`max_age_days: 14`, записи без даты пропускаются). При `rescore_all_jobs` отсеянные (`match_score == 0`) вакансии в статусах `NEW`/`POSTPONED` по умолчанию автоматически архивируются (`archived`).
* `Mobile` в заголовке не блокируется жёстко, а получает штраф `−10` баллов в `score_job`.
* Во время `main.py run` (и отдельно через `main.py check-links`) активные вакансии (`new`, `bookmarked`, `postponed`) проверяются на `404/410` и RU/EN маркеры закрытия; закрытые на источнике автоматически переводятся в `archived`.
* **Прямые ссылки на офф. сайты (обязательный шаг в `main.py run`, отдельно `main.py find-official-links`):** `official_link_finder.py` + `aggregator_apply_parser.py` заполняют `source_url`, `official_url`, `official_url_status` (`is_direct` / `verified` / `not_found` / `unchecked`) по каскаду (whitelist → парсер агрегатора с `SPAM_HOST_DOMAINS` → подбор ATS по латинскому slug без СНГ юр. форм → DuckDuckGo HTML fallback без обхода CAPTCHA → верификация). Если ссылка не найдена (`not_found`), вакансия **не удаляется и не архивируется**.

### Г. Расчет Match Score (0–100%)
Итог рассчитывается по фиксированным весам, группам, бонусам и штрафам (ограничен диапазоном `0–100`):
* **Primary (`skills.primary` + отдельные теги):** `Python` `+10`, `Playwright` `+10`, `API` `+5`, `Backend` `+5`, `Web` `+5`.
* **Secondary (`skills.secondary`, фиксированные баллы без усреднения):** одиночные — `Pytest` `+3`, `Allure` `+3`, `Agile` `+2`, `Docker` `+2`, `RabbitMQ` `+1`; группы (по 1 разу) — `Postman`/`FastAPI`/`Swagger`/`OpenAPI` `+3`, `REST`/`GraphQL` `+3`, `SQL`/`PostgreSQL`/`MySQL`/`MongoDB` `+3`, `GitHub Actions`/`GitLab`/`CI/CD` `+3`.
* **Бонусы:** `role_modifiers` в заголовке (`+5` за совпадение, до `+15`), `Automation` `+10`, `AI / ИИ` `+10`, `Worldwide / из любой точки мира` `+10`, целевой регион/таймзона (`cis_kz`/`asia`/`australia`) `+5`, `Crypto / iGaming` `+5`, `Whitelist (priority company)` `+5`, `RU` (текст существенно на русском) `+5`.
* **Штрафы:** обязательный `ISTQB` `−15` (добавляется в `missing_skills`), `Mobile` в заголовке `−10`, другие языки (`TS`/`JS`/`Java`/`C#`/`.NET`) `−5`, `Selenium` `−5`, высокий английский (`fluent`/`native`/`C1`/`C2`) `−5`.
* В карточке вакансии обязательно указывать:
  * `matched_skills` (совпавшие навыки + сработавшие бонус-теги).
  * `missing_skills` (не закрытые обязательные требования, включая `ISTQB (required)`).

---

## 4. Правила работы с хранилищем и целостностью данных

### ⚠️ КРИТИЧЕСКИЕ ПРАВИЛА (Zero Data Loss & Чистота проекта)
1. **Zero Data Loss в базе SQLite:**  
   Все когда-либо найденные вакансии (включая неактуальные, пропущенные или из черного списка) **навсегда сохраняются в базе SQLite (`data/jobs.db`)**. Это предотвращает повторные дубликаты при новых поисках.
2. **Разделение на активный трекер и архив:**  
   * `job_tracker.md` содержит **только активные вакансии** (в работе, отклики, отложенные). Это предотвращает раздувание файла до 5 000+ строк и зависания модели/IDE.
   * Вакансии со статусами `[❌ Отказ]` и `[🚫 Пропуск]` автоматически выносятся в `data/job_tracker_archive.md`.
3. **Обновления только через скрипты:**  
   Не переписывать Markdown-трекер вручную через LLM-инструменты! Всегда вызывать `.venv/bin/python main.py digest` (отрабатывает за 3 секунды).
4. **Резервное копирование и чистота корня:**  
   Бекапы трекера и ежедневный бэкап `data/jobs.db` (`backup_database(keep=5)`, не чаще 1 раза в день) сохраняются строго в `data/backup/` с авто-ротацией (последние 10 копий трекера, 5 копий БД). В корне проекта не плодить устаревшие дайджесты; единая актуальная табличная HTML-версия с кнопками «Откликнуться напрямую» и «Источник» всегда сохраняется в `digest.html`.
5. **Проверки после правок кода:**  
   Запускать `.venv/bin/pytest -q -m "not live"`, `.venv/bin/ruff check src tests` и `pyright`.

---

## 5. Система статусов жизненного цикла вакансии

| Бейдж статуса | Значение | Действие агента |
| :--- | :--- | :--- |
| `[🔥 NEW]` | Новая вакансия (ранее не встречалась) | Добавить в `digest.html` и в `job_tracker.md` со статусом `[ ] Новая`. |
| `[🔄 UPDATED]` | Обновлена/переопубликована | Добавить в `digest.html` с пометкой даты обновления; обновить `updated_at` в трекере. |
| `[📨 Отклик]` | Отправлен отклик | Сохранять пользовательские заметки и ссылки на отклик в `job_tracker.md`. |
| `[📅 Интервью]`| Назначено собеседование | Сохранять пользовательские заметки о дате и ссылке встречи. |
| `[❌ Отказ]` / `[🚫 Пропуск]` | Отказ или неактуально | Автоматически перемещаются в `data/job_tracker_archive.md`, навсегда исключаются из активного трекера и дайджеста. |

---

## 6. Сценарии команд и диалога

Когда пользователь обращается к агенту, поддерживать следующие сценарии:

1. **Запуск поиска:**
   * *Пользователь:* «Найди свежие вакансии за сегодня» / «Запусти поиск по Азии и Австралии».
   * *Агент:* Запускает поиск через коннекторы, проводит дедупликацию, обновляет `job_tracker.md` и генерирует `digest.html` + `digest.md`.
2. **Генерация сопроводительного письма (Cover Letter):**
   * *Пользователь:* «Напиши Cover Letter для вакансии #3 (или ссылка/название компании)».
   * *Агент:* Следует скиллу `.agents/skills/cover-letter/SKILL.md` и правилам [config/cover_letter_guidelines.md](file:///Users/vsu/PersonalProjects/job_search/config/cover_letter_guidelines.md) (выбор резюме из `cv/current/{en,ru}/`, 3 боли + AI-пункт, тело ≤ 1200 символов, приветствие с компанией, мягкое заключение).
3. **Управление черным списком:**
   * *Пользователь:* «Добавь компанию X в черный список».
   * *Агент:* Обновляет `config/search_profile.yaml` и помечает существующие вакансии этой компании как `[🚫 Пропуск]`.
4. **Статистика и воронка:**
   * *Пользователь:* «Покажи статистику откликов».
   * *Агент:* Считает воронку из `job_tracker.md` (Всего найдено / Откликов / Собеседований / Отказов / Офферов).
5. **Быстрое обновление статуса вакансии из чата:**
   * *Пользователь:* «Отправила резюме в Miro» / «Отказ по EPAM» / «Скрой вакансию X» / «Собеседование в Y на 25.10 в 14:00».
   * *Агент:* Ни в коем случае не читает Markdown-файлы через контекст! Сразу запускает `.venv/bin/python main.py update "<ID_или_компания>" --status <status> --notes "<заметка>" [--url "<ссылка>"]` и дает мгновенный лаконичный ответ.
6. **Пост-проверка новых вакансий по чек-листу:**
   * *Пользователь:* «Проверь новые вакансии по чек-листу» (или сразу после ежедневного поиска по расписанию).
   * *Агент:* Следует скиллу `.agents/skills/job-fit-check/SKILL.md` и правилам [config/fit_checklist.md](file:///Users/vsu/PersonalProjects/job_search/config/fit_checklist.md) — выводит одно компактное сообщение (`✅ Подходят` / `⚠️ Спорно` / `❌ Предлагаю в архив`), не исключает размытые формулировки английского (*«Advanced proficiency in English»*) и ничего не архивирует до подтверждения. *(Глубокая очистка fuzzy-дублей и не-IT ролей — отдельный ручной скилл `.agents/skills/job-dedup-and-cleaning/`.)*
