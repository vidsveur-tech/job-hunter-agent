import hashlib
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    NEW = "new"              # [ ] Новая
    BOOKMARKED = "bookmarked"  # [⭐] В закладках
    POSTPONED = "postponed"    # [⏳] Отложенные
    APPLIED = "applied"      # [📨] Отклик отправлен
    INTERVIEW = "interview"  # [📅] Собеседование
    OFFER = "offer"          # [🎉] Оффер
    REJECTED = "rejected"    # [❌] Отказ
    ARCHIVED = "archived"    # [🚫] Пропуск (скрыть)

    @property
    def icon(self) -> str:
        icons = {
            JobStatus.NEW: "[ ]",
            JobStatus.BOOKMARKED: "[⭐]",
            JobStatus.POSTPONED: "[⏳]",
            JobStatus.APPLIED: "[📨]",
            JobStatus.INTERVIEW: "[📅]",
            JobStatus.OFFER: "[🎉]",
            JobStatus.REJECTED: "[❌]",
            JobStatus.ARCHIVED: "[🚫]",
        }
        return icons.get(self, "[ ]")

    @property
    def label_ru(self) -> str:
        labels = {
            JobStatus.NEW: "Новая",
            JobStatus.BOOKMARKED: "В закладках",
            JobStatus.POSTPONED: "Отложенные",
            JobStatus.APPLIED: "Отклик отправлен",
            JobStatus.INTERVIEW: "Собеседование",
            JobStatus.OFFER: "Оффер",
            JobStatus.REJECTED: "Отказ",
            JobStatus.ARCHIVED: "Пропуск",
        }
        return labels.get(self, "Новая")

    @classmethod
    def from_tracker_symbol(cls, symbol: str) -> "JobStatus":
        clean = symbol.strip()
        if "⭐" in clean:
            return cls.BOOKMARKED
        if "⏳" in clean or "отложен" in clean.lower():
            return cls.POSTPONED
        if "📨" in clean or "отклик" in clean.lower():
            return cls.APPLIED
        if "📅" in clean or "собесед" in clean.lower():
            return cls.INTERVIEW
        if "🎉" in clean or "оффер" in clean.lower():
            return cls.OFFER
        if "❌" in clean or "отказ" in clean.lower():
            return cls.REJECTED
        if "🚫" in clean or "пропуск" in clean.lower():
            return cls.ARCHIVED
        return cls.NEW

    @classmethod
    def infer_status(cls, symbol: str = "", notes: str = "", applied_url: str = "") -> "JobStatus":
        """
        Умно определяет статус:
        1. Если пользователь явно поставил иконку (⭐, 📨, 📅, 🎉, ❌, 🚫) — использует её.
        2. Если иконка дефолтная ([ ]), анализирует текст заметок и ссылку на отклик.
        """
        clean_symbol = symbol.strip() if symbol else ""
        if clean_symbol and clean_symbol not in ["[ ]", "[]", "[🔥 NEW]", ""]:
            for icon_char in ["⭐", "⏳", "📨", "📅", "🎉", "❌", "🚫"]:
                if icon_char in clean_symbol:
                    return cls.from_tracker_symbol(clean_symbol)

        notes_lower = notes.lower() if notes else ""

        # 1. Отказ (высокий приоритет среди завершенных статусов)
        if any(w in notes_lower for w in ["отказ", "rejected", "rejection"]):
            return cls.REJECTED

        # 2. Оффер
        if any(w in notes_lower for w in ["оффер", "offer"]):
            return cls.OFFER

        # 3. Собеседование / Интервью
        if any(w in notes_lower for w in ["собесед", "интервью", "interview"]):
            return cls.INTERVIEW

        # 4. Отправка резюме / Отклик
        # Исключаем будущее намерение ("надо отправить", "нужно отправить", "хочу отправить")
        is_future_intent = any(w in notes_lower for w in [
            "надо отправить", "нужно отправить", "хочу отправить", "планирую",
            "стоит отправить", "надо откликнуться", "нужно откликнуться"
        ])
        is_applied_action = any(w in notes_lower for w in [
            "отправила", "отправил", "откликнулась", "откликнулся", "подала", "подал",
            "applied", "отклик отправлен", "резюме отправлено"
        ])

        if is_applied_action and not is_future_intent:
            return cls.APPLIED

        if applied_url and applied_url.strip().startswith("http"):
            return cls.APPLIED

        # 5. Пропуск / Архив (подозрительно, низкая зарплата, не интересует, не заинтересована, не подходит и т.д.)
        archived_markers = [
            "пропуск", "подозрительн", "низкая зарплата", "очень низкая зарплата",
            "маленькая зарплата", "низкая зп", "маленькая зп",
            "не интересует", "неинтересует", "не интересуют", "неинтересуют",
            "не интересен", "не интересна", "не интересно", "неинтересно",
            "не заинтересован", "не заинтересована", "не подходит", "неподходит",
            "не хочу", "нехочу", "не нужен", "не нужно", "отклик не нужен",
            "не понравилось", "без отклика", "без отлика", "не it", "не айти", "а я нет"
        ]
        if any(w in notes_lower for w in archived_markers):
            # Но если пользователь явно написал "Отправила резюме", то отправка в приоритете
            if not is_applied_action:
                return cls.ARCHIVED

        # 6. Отложенные (на потом, позже, отложить)
        postponed_markers = [
            "отлож", "отложено", "отложить", "на потом", "позже", "отложила", "snooze", "postpone"
        ]
        if any(w in notes_lower for w in postponed_markers):
            return cls.POSTPONED

        # 7. Закладки
        if any(w in notes_lower for w in ["закладк", "сохранил", "bookmark"]):
            return cls.BOOKMARKED

        if clean_symbol:
            return cls.from_tracker_symbol(clean_symbol)

        return cls.NEW


class OfficialUrlStatus(str, Enum):
    VERIFIED = "verified"
    IS_DIRECT = "is_direct"
    NOT_FOUND = "not_found"
    UNCHECKED = "unchecked"


class SalaryInfo(BaseModel):
    raw: Optional[str] = "Не указана"
    from_amount: Optional[float] = None
    to_amount: Optional[float] = None
    currency: Optional[str] = None
    gross: Optional[bool] = None

    def display(self) -> str:
        if self.from_amount and self.to_amount:
            curr = f" {self.currency}" if self.currency else ""
            return f"{int(self.from_amount):,} – {int(self.to_amount):,}{curr}"
        elif self.from_amount:
            curr = f" {self.currency}" if self.currency else ""
            return f"от {int(self.from_amount):,}{curr}"
        elif self.to_amount:
            curr = f" {self.currency}" if self.currency else ""
            return f"до {int(self.to_amount):,}{curr}"
        return self.raw or "Не указана"


def generate_canonical_hash(company: str, title: str, external_id: str = "") -> str:
    """
    Генерирует канонический хэш вакансии для надежной дедупликации.
    Связка (company + title) уникальна: агрегаторы часто отдают одну и ту же вакансию
    с разными случайными query-токенными external_id.
    """
    norm_comp = "".join(ch for ch in company.lower().strip() if ch.isalnum())
    norm_title = "".join(ch for ch in title.lower().strip() if ch.isalnum())
    # Если заголовок или компания пустые, подмешиваем id
    if not norm_comp or not norm_title:
        norm_id = str(external_id).strip()
        raw = f"{norm_comp}::{norm_title}::{norm_id}"
    else:
        raw = f"{norm_comp}::{norm_title}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class JobPosting(BaseModel):
    id: str = ""
    external_id: str
    source: str
    title: str
    company: str
    location: str = "Remote"
    is_remote: bool = True
    direct_url: str = ""
    source_url: str = ""
    official_url: Optional[str] = None
    official_url_status: str = OfficialUrlStatus.UNCHECKED.value
    salary: SalaryInfo = Field(default_factory=SalaryInfo)
    match_score: int = 0
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    description_summary: List[str] = Field(default_factory=list)
    description_full: Optional[str] = ""
    published_at: Optional[str] = None
    updated_at: Optional[str] = None
    first_seen_at: Optional[str] = None
    region_category: str = "global"
    region_label: str = "🌐 Global Remote"
    status: JobStatus = JobStatus.NEW
    status_flag: str = "[🔥 NEW]"
    custom_notes: Optional[str] = ""
    applied_url: Optional[str] = ""
    domain: Optional[str] = None

    def __init__(self, **data):
        super().__init__(**data)
        if not self.source_url and self.direct_url:
            self.source_url = self.direct_url
        elif not self.direct_url and self.source_url:
            self.direct_url = self.source_url
        if not self.id:
            self.id = generate_canonical_hash(self.company, self.title, self.external_id)
        if not self.first_seen_at:
            self.first_seen_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
