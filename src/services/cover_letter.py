import re
from typing import Optional
from src.models.job import JobPosting


class CoverLetterService:
    def __init__(self, user_resume_text: str = ""):
        self.resume_text = user_resume_text

    def detect_language(self, job: JobPosting) -> str:
        """Определяет целевой язык вакансии (ru или en)."""
        combined = f"{job.title} {job.description_full or ''}"
        # Проверяем наличие кириллицы
        cyrillic_chars = len(re.findall(r"[\u0400-\u04FF]", combined))
        if cyrillic_chars > 50:
            return "ru"
        return "en"

    def generate_cover_letter(self, job: JobPosting) -> str:
        """Генерирует готовое персонализированное сопроводительное письмо."""
        lang = self.detect_language(job)
        matched_str = ", ".join(job.matched_skills[:6]) if job.matched_skills else "Python, Playwright, Pytest, API testing, CI/CD"

        if lang == "ru":
            letter = f"""Здравствуйте!

Меня заинтересовала позиция **{job.title}** в компании **{job.company}**.

Мой стек и практический опыт автоматизации тестирования отлично соотносятся с задачами вашей команды:
* **Автоматизация:** {matched_str}.
* **Практика:** Опыт построения надежных E2E и API тест-пайплайнов с нуля, параллелизации прогонов и интеграции проверок в CI/CD (GitLab CI, GitHub Actions).
* **Качество и процессы:** Глубокое понимание тест-дизайна, работа с базами данных (SQL), мониторинг качества и опыт выстраивания прозрачной отчетности (Allure).

Буду рад обсудить, как мой опыт автоматизации и оптимизации процессов поможет команде {job.company} повысить надежность и скорость релизов.

Ссылка на вакансию: {job.direct_url}
С уважением!
"""
        else:
            letter = f"""Dear Hiring Team at {job.company},

I am writing to express my strong interest in the **{job.title}** position.

With a solid background in QA Automation and software quality engineering, my skill set aligns closely with your requirements:
* **Core Stack & Tools:** {matched_str}.
* **Hands-on Experience:** Designing resilient E2E & REST API test automation frameworks from scratch, executing parallel test suites, and integrating automated checks into CI/CD pipelines (GitLab CI / GitHub Actions).
* **Engineering Impact:** Reducing regression execution times, improving test coverage, and implementing clear quality gates and metrics.

I would welcome the opportunity to discuss how my technical expertise can contribute to the success of {job.company}'s engineering initiatives.

Vacancy URL: {job.direct_url}
Best regards!
"""
        return letter

    def generate_ai_prompt(self, job: JobPosting) -> str:
        """Генерирует промпт для IDE/ИИ-ассистента для глубокой кастомизации отклика."""
        lang = self.detect_language(job)
        return f"""Пожалуйста, напиши идеальное сопроводительное письмо (Cover Letter) на {'русском' if lang == 'ru' else 'английском'} языке для вакансии:
* **Должность:** {job.title}
* **Компания:** {job.company}
* **Локация:** {job.location}
* **Совпавшие навыки:** {', '.join(job.matched_skills)}
* **Ссылка на вакансию:** {job.direct_url}

Краткое описание вакансии:
{job.description_full[:800] if job.description_full else ' '.join(job.description_summary)}

---
Данные из моего резюме:
{self.resume_text[:1200] if self.resume_text else 'Senior QA Automation Engineer (Python, Playwright, Pytest, API, CI/CD, SQL, Docker)'}
"""
