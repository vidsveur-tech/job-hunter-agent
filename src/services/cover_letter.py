import re
from typing import Optional

from src.models.job import JobPosting

PORTFOLIO_URL = "https://sveta-qa.vercel.app"

_MOBILE_RE = re.compile(
    r"\b(?:ios|android|appium|xcuitest|espresso|mobile\s+(?:qa|testing|test|app|apps|automation|engineer))\b"
    r"|мобильн\w+\s+(?:приложен\w*|тестирован\w*|qa)",
    re.IGNORECASE,
)

_AQA_TITLE_RE = re.compile(
    r"\b(?:aqa|sdet|automation|automated)\b|автоматиз\w*|автотест\w*",
    re.IGNORECASE,
)

_NICE_TO_HAVE_SPLIT_RE = re.compile(
    r"\b(?:nice[\s-]to[\s-]have|bonus(?:\s+points?)?|plus(?:\s+if)?|preferred|optional|desirable)\b"
    r"|будет\s+(?:плюсом|преимуществом)|желательно",
    re.IGNORECASE,
)

_AUTOMATION_KEYWORD_RE = re.compile(
    r"\b(?:test\s+automation|qa\s+automation|automation\s+(?:framework|testing|tests|engineer)|playwright|pytest|selenium|automated\s+tests?)\b"
    r"|автотест\w*|автоматизац\w+\s+тестирован\w*",
    re.IGNORECASE,
)

_EXP_RANGE_RE = re.compile(
    r"\b(\d+)\s*[-–—]\s*(\d+)\s*\+?\s*(?:years?|yrs?|лет|года|год)\b",
    re.IGNORECASE,
)

_EXP_SINGLE_RE = re.compile(
    r"\b(\d+)\s*\+?\s*(?:years?|yrs?|лет|года|год)\b",
    re.IGNORECASE,
)

_EXP_CONTEXT_RE = re.compile(
    r"(?:experience|опыт|стаж|minimum|at\s+least|от|минимум)",
    re.IGNORECASE,
)


class CoverLetterService:
    def __init__(self, user_resume_text: str = ""):
        self.resume_text = user_resume_text

    def detect_language(self, job: JobPosting) -> str:
        """Определяет целевой язык вакансии (ru или en) по основному тексту."""
        text = job.description_full or job.title
        cyrillic_chars = len(re.findall(r"[\u0400-\u04FF]", text))
        if cyrillic_chars > 50:
            return "ru"
        if not job.description_full and cyrillic_chars >= 3:
            return "ru"
        return "en"

    def select_resume_variant(self, job: JobPosting) -> str:
        """Выбирает вариант резюме: 'mobile' -> 'aqa' -> 'web_back'."""
        title = job.title or ""
        desc = job.description_full or " ".join(job.description_summary)
        combined = f"{title}\n{desc}"

        if _MOBILE_RE.search(title) or _MOBILE_RE.search(desc):
            return "mobile"

        if _AQA_TITLE_RE.search(title):
            return "aqa"

        # Игнорируем секцию nice-to-have / будет плюсом при проверке обязательности automation
        required_part = _NICE_TO_HAVE_SPLIT_RE.split(desc, maxsplit=1)[0]
        if _AUTOMATION_KEYWORD_RE.search(required_part):
            return "aqa"

        # Если description пустое, проверяем хотя бы combined
        if not desc.strip() and _AUTOMATION_KEYWORD_RE.search(combined):
            return "aqa"

        return "web_back"

    def detect_experience_label(self, job: JobPosting) -> str:
        """Определяет безопасную формулировку лет опыта: '4+' или '6+'."""
        text = f"{job.title or ''}\n{job.description_full or ' '.join(job.description_summary)}"

        matched_high = False
        matched_low = False

        # Диапазоны вида 3–5 years / 2-4 года
        range_spans: list[tuple[int, int]] = []
        for match in _EXP_RANGE_RE.finditer(text):
            low, high = int(match.group(1)), int(match.group(2))
            if high > 15 or low > 15:
                continue
            range_spans.append(match.span())
            if high >= 5:
                matched_high = True
            elif high >= 1:
                matched_low = True

        # Одиночные упоминания вида 3+ years / от 2 лет (вне уже учтённых диапазонов)
        for match in _EXP_SINGLE_RE.finditer(text):
            if any(start <= match.start() < end for start, end in range_spans):
                continue
            window_start = max(0, match.start() - 50)
            window_end = min(len(text), match.end() + 50)
            if not _EXP_CONTEXT_RE.search(text[window_start:window_end]):
                continue
            years = int(match.group(1))
            if years == 0 or years > 15:
                continue
            if years >= 5:
                matched_high = True
            else:
                matched_low = True

        if matched_high:
            return "6+"
        if matched_low:
            return "4+"
        return "6+"

    def generate_cover_letter(self, job: JobPosting) -> str:
        """Генерирует fallback-шаблон сопроводительного письма по новым правилам."""
        lang = self.detect_language(job)
        exp_label = self.detect_experience_label(job)
        variant = self.select_resume_variant(job)
        matched_str = (
            ", ".join(job.matched_skills[:6])
            if job.matched_skills
            else "Python, Playwright, Pytest, API testing, CI/CD"
        )

        if lang == "ru":
            years_word = "года" if exp_label == "4+" else "лет"
            ai_point = (
                "AI в автоматизации: внедряю AI-агентов (MCP, Gemini, Antigravity) для анализа падений, "
                "Root-Cause Analysis и ускорения генерации тест-кейсов с финальным контролем (HITL)."
                if variant == "aqa"
                else "AI в тестировании: использую AI-агентов (MCP, Gemini, Antigravity) для ускорения "
                "тест-дизайна, анализа логов и первичного разбора причин дефектов (RCA)."
            )
            return f"""Здравствуйте, команда {job.company}!

Меня заинтересовала позиция {job.title}. У меня {exp_label} {years_word} практического опыта в обеспечении качества, и мне интересен ваш продукт.

* Ключевой стек под задачи роли: {matched_str}.
* Практика: выстраивала надёжные проверки Web и API, локализацию дефектов и прозрачную отчётность о качестве релизов.
* Процессы: настраивала стабильный цикл тестирования и взаимодействие с разработкой для снижения регрессий и re-open rate.
* {ai_point}

Работаю самостоятельно, быстро вхожу в новый домен и тесно сотрудничаю с командой — со мной тестирование не узкое горлышко, а надёжная и своевременная обратная связь о состоянии продукта. Ищу хорошую команду, сложные задачи и динамичный темп разработки.

Буду рада обсудить, как смогу помочь с развитием качества продукта, укрепить интеграции и поддержать стабильность релизов вашей команды.

С уважением,
Светлана Видулина
{PORTFOLIO_URL}
"""

        ai_point_en = (
            "AI in QA automation: I integrate AI agents (MCP, Gemini, Antigravity) into QA workflows for "
            "failure triage, root-cause analysis, and faster test-case generation with HITL validation."
            if variant == "aqa"
            else "AI in testing: I use AI agents (MCP, Gemini, Antigravity) to speed up test design, "
            "log analysis, and initial root-cause investigation (RCA)."
        )
        return f"""Dear {job.company} Hiring Team,

I am applying for the {job.title} role. I bring {exp_label} years of hands-on experience in software quality and am genuinely interested in your product.

* Core stack aligned with the role: {matched_str}.
* Hands-on delivery: built resilient Web and API checks, accelerated defect localization, and improved release visibility.
* Quality processes: collaborated closely with engineering to prevent regressions and keep quality gates practical.
* {ai_point_en}

I work independently, pick up new domains quickly, and stay closely aligned with the team — with me, testing is never a bottleneck, but reliable and timely feedback on product health. I am looking for a strong team, complex challenges, and a fast-paced environment.

I would be glad to discuss how I can contribute to the automation foundation, strengthen integrations, and support reliable releases as your team scales.

Best regards,
Svetlana Vidulina
{PORTFOLIO_URL}
"""

    def generate_ai_prompt(
        self,
        job: JobPosting,
        *,
        guidelines: str = "",
        resume_text: Optional[str] = None,
        resume_label: str = "",
    ) -> str:
        """Генерирует полный промпт для ИИ-ассистента без обрезки текста вакансии и резюме."""
        lang = self.detect_language(job)
        variant = self.select_resume_variant(job)
        exp_label = self.detect_experience_label(job)
        vacancy_url = job.official_url or job.direct_url
        description = job.description_full if job.description_full else " ".join(job.description_summary)
        selected_resume = (
            resume_text
            if resume_text is not None
            else (
                self.resume_text
                or "Senior QA Automation Engineer (Python, Playwright, Pytest, API, CI/CD, SQL, Docker)"
            )
        )
        guidelines_block = f"\n---\nПравила составления (cover_letter_guidelines.md):\n{guidelines}\n" if guidelines else ""
        resume_header = f" ({resume_label})" if resume_label else f" (вариант: {variant})"

        return f"""Пожалуйста, напиши сопроводительное письмо (Cover Letter) на {'русском' if lang == 'ru' else 'английском'} языке строго по правилам ниже.

* **Должность:** {job.title}
* **Компания:** {job.company}
* **Локация:** {job.location}
* **Рекомендуемый вариант резюме:** {variant}
* **Рекомендуемая формулировка опыта:** {exp_label}
* **AI-пункт:** {'auto' if variant == 'aqa' else 'manual'}
* **Совпавшие навыки:** {', '.join(job.matched_skills)}
* **Ссылка на вакансию:** {vacancy_url}

Полное описание вакансии:
{description}

---
Данные из моего резюме{resume_header}:
{selected_resume}
{guidelines_block}"""
