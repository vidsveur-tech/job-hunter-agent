# Чек-лист пост-проверки вакансий (Fit Checklist)

Единый источник правды (SSOT) для смысловой пост-проверки новых вакансий (`status='new'`) после `main.py run`. Не дублирует базовые regex-списки из `config/search_profile.yaml`, а описывает **скрытые блокеры**, которые код может пропустить.

**База кандидата:** Португалия (ВНЖ, Full-time & B2B Remote), языки работы — `RU` и `EN` (до `B2`), стек — Python / Playwright / Pytest / API / CI/CD / AI.

---

## Вердикты
- **`fit` (`✅ Подходит`)** — явных блокеров нет (отсутствие упоминания B2B/contractor само по себе НЕ снижает вердикт).
- **`maybe` (`⚠️ Спорно`)** — неоднозначная ситуация, стоит глянуть глазами.
- **`reject` (`❌ В архив`)** — найден явный жёсткий блокер с точной цитатой из текста вакансии.

---

## 1. Локация / резидентство / право на работу (`geo`)
- **`reject` (ТОЛЬКО при явном ограничении):**
  - Прямые ограничения на страну ≠ Португалия: *«UK only»*, *«Singapore only»*, *«Poland only»*, *«must reside in X»*, *«only candidates based in X»*, *«work permit / right to work in X»*, *«local hire only»*, *«no visa sponsorship»* (когда требуется локальное оформление в стране X).
- **`fit` (НЕ отправлять в `maybe`):**
  - Просто указана конкретная страна (`Poland`, `Kyrgyzstan`, `Armenia` и т.п.) без упоминания обязательного резидентства, разрешения на работу или запрета B2B/remote.
  - Явно указано `Worldwide`, `Remote from anywhere`, `EU/EMEA remote`, `Portugal`.
- **`maybe` (особый случай — Таиланд):**
  - **Thailand**: подходит только если предоставляют **спонсорство визы** (`visa sponsorship`). Без упоминания визы или при локальной вилке в THB — помечай `maybe` с пометкой *«нужно уточнить visa sponsorship»*; при явном `no visa sponsorship` / `local hire only` — `reject`.

## 2. Формат работы (`format`)
- **`reject`:**
  - Замаскированный офис/гибрид в другом городе: *«monthly team days in London»*, *«quarterly on-site»*, *«occasional on-site required»*, *«hybrid after probation»*.
- **`fit`:**
  - Полный remote либо *«optional office / welcome to visit»*.

## 3. Таймзона / график (`timezone`)
- **`reject`:**
  - Жёсткий overlap с Americas: *«EST/PST/CST business hours»*, *«UTC-4..-8»*, *«must overlap with US East/West Coast»*.
- **`fit`:**
  - EU / CET / GMT / UTC+0..+6 или async.

## 4. Стек / язык программирования / грейд (`stack`)
- **`reject`:**
  - Ядро роли — неподходящий язык без Python (`Java-only`, `C#/.NET-only`, `JS/TS-only`), чистая разработка, DevOps/SRE, hardware/не-софт QA (`non_sw`).
  - Жёсткий `ISTQB required`.
  - Грейд `Junior / Intern` или чистый `People Manager / Director` без QA-практики.
- **`maybe`:**
  - Гибридный стек (`JavaScript / Python`), `Team Lead` с hands-on.

## 5. Язык работы (`language`)
- **`reject`:**
  - Обязательный рабочий язык, кроме `RU` и `EN` (например, `DE`, `FR`, `PL`, `ES`).
  - Жёсткое требование `C1 / C2 / native English`.
- **`fit` (НЕ исключать):**
  - Размытые формулировки без указанного уровня, например *«Advanced proficiency in English»* / *«Excellent English»* / *«Strong English»*.

## 6. Качество объявления (`other`)
- **`maybe`:**
  - Шаблонное агентство без названия продукта/клиента или слишком обрезанное описание (< 200 символов).

---

## Структурированный результат проверки (внутренний формат)
```json
{
  "id": "<16-char hash>",
  "verdict": "fit | maybe | reject",
  "blocker_category": "geo | format | timezone | stack | language | non_sw | other | null",
  "quote": "<короткая точная цитата из description_full>",
  "reason": "<1 короткая фраза на русском>"
}
```
