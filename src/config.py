import html
import os
import re
from pathlib import Path
from typing import Dict, Optional

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from src.models.config_models import ATSBoardConfig, SearchProfile, SearchProfileConfig

# Загрузка переменных окружения из .env
load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _resolve_env_path(env_var: str, default: Path) -> Path:
    """Возвращает путь из переменной окружения (относительно PROJECT_ROOT) или дефолт."""
    raw = (os.getenv(env_var) or "").strip()
    if not raw:
        return default
    path = Path(raw)
    return path if path.is_absolute() else PROJECT_ROOT / path


class AppSettings(BaseModel):
    # Пути
    project_root: Path = PROJECT_ROOT
    config_path: Path = Field(
        default_factory=lambda: _resolve_env_path(
            "SEARCH_PROFILE_PATH", PROJECT_ROOT / "config" / "search_profile.yaml"
        )
    )
    contacts_path: Path = PROJECT_ROOT / "config" / "company_contacts.local.yaml"
    resume_path: Path = Field(
        default_factory=lambda: _resolve_env_path(
            "USER_RESUME_PATH", PROJECT_ROOT / "config" / "user_resume.md"
        )
    )
    cover_letter_guidelines_path: Path = PROJECT_ROOT / "config" / "cover_letter_guidelines.md"
    db_path: Path = Field(
        default_factory=lambda: _resolve_env_path(
            "DATABASE_PATH", PROJECT_ROOT / "data" / "jobs.db"
        )
    )
    templates_dir: Path = PROJECT_ROOT / "src" / "templates"

    # Логирование
    log_level: str = Field(default_factory=lambda: (os.getenv("LOG_LEVEL") or "INFO").strip().upper())

    # API ключи (опциональные)
    hh_access_token: Optional[str] = Field(default_factory=lambda: os.getenv("HH_ACCESS_TOKEN") or None)
    rapidapi_key: Optional[str] = Field(default_factory=lambda: os.getenv("RAPIDAPI_KEY") or None)
    adzuna_app_id: Optional[str] = Field(default_factory=lambda: os.getenv("ADZUNA_APP_ID") or None)
    adzuna_app_key: Optional[str] = Field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY") or None)
    jooble_api_key: Optional[str] = Field(default_factory=lambda: os.getenv("JOOBLE_API_KEY") or None)

    # Настройки HTTP-клиента
    http_timeout: float = 20.0
    user_agent: str = "JobHunter/1.0 (personal job aggregator)"


settings = AppSettings()


def load_company_contacts(contacts_file: Optional[Path] = None) -> Dict[str, str]:
    """Загружает приватные заметки/контакты рекрутеров из локального YAML (в .gitignore)."""
    path = contacts_file or settings.contacts_path
    if not path.exists():
        return {}

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    raw_contacts = data.get("contacts", {}) if isinstance(data, dict) else {}
    return {
        str(k).strip().lower(): str(v).strip()
        for k, v in raw_contacts.items()
        if k and v
    }


def _apply_company_contacts(profile: SearchProfile, contacts: Dict[str, str]) -> None:
    if not contacts:
        return
    for attr in ("lever", "greenhouse", "ashby", "teamtailor", "workable", "recruitee"):
        boards = getattr(profile.ats, attr, [])
        updated = []
        for entry in boards:
            board = ATSBoardConfig(slug=entry) if isinstance(entry, str) else entry
            if not board.notes:
                note = contacts.get(board.slug.lower()) or (
                    contacts.get(board.name.lower()) if board.name else None
                )
                if note:
                    board.notes = note
            updated.append(board)
        setattr(profile.ats, attr, updated)


def load_search_profile(
    config_file: Optional[Path] = None,
    contacts_file: Optional[Path] = None,
) -> SearchProfile:
    """Загружает и валидирует поисковый профиль из YAML файла, подмешивая локальные контакты."""
    path = config_file or settings.config_path
    if not path.exists():
        raise FileNotFoundError(f"Конфигурационный файл не найден: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not data or "search_profile" not in data:
        raise ValueError(f"Некорректная структура YAML файла {path}. Ожидается корневой ключ 'search_profile'.")

    profile = SearchProfileConfig(**data).search_profile
    _apply_company_contacts(profile, load_company_contacts(contacts_file))
    return profile


def load_user_resume(resume_file: Optional[Path] = None) -> str:
    """Загружает текст резюме из markdown файла."""
    path = resume_file or settings.resume_path
    if not path.exists():
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_cover_letter_guidelines(guidelines_file: Optional[Path] = None) -> str:
    """Загружает правила составления сопроводительных писем."""
    path = guidelines_file or settings.cover_letter_guidelines_path
    if not path.exists():
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


_RESUME_VARIANT_FILES: Dict[tuple[str, str], str] = {
    ("mobile", "en"): "cv/current/en/Svetlana_Vidulina_QA_EN.html",
    ("mobile", "ru"): "cv/current/ru/Svetlana_Vidulina_QA_RU.html",
    ("aqa", "en"): "cv/current/en/Svetlana_Vidulina_AQA_EN.html",
    ("aqa", "ru"): "cv/current/ru/Svetlana_Vidulina_AQA_RU.html",
    ("web_back", "en"): "cv/current/en/Svetlana_Vidulina_QA_EN_web_back.html",
    ("web_back", "ru"): "cv/current/ru/Svetlana_Vidulina_QA_RU_web_back.html",
}


def _strip_html_to_text(raw_html: str) -> str:
    """Удаляет script/style и HTML-теги, возвращая читаемый текст резюме."""
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"</?(?:p|div|li|br|h[1-6]|tr)[^>]*>", "\n", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def load_resume_variant(variant: str, lang: str) -> tuple[str, Path]:
    """Загружает нужный вариант резюме из cv/current/{lang}/ с fallback на user_resume.md."""
    lang_norm = "ru" if lang.lower().startswith("ru") else "en"
    rel_path = _RESUME_VARIANT_FILES.get((variant, lang_norm))
    if rel_path:
        full_path = settings.project_root / rel_path
        if full_path.exists():
            raw = full_path.read_text(encoding="utf-8")
            return _strip_html_to_text(raw), full_path
    return load_user_resume(), settings.resume_path
