import os
from pathlib import Path
from typing import Optional
import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field

from src.models.config_models import SearchProfile, SearchProfileConfig

# Загрузка переменных окружения из .env
load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class AppSettings(BaseModel):
    # Пути
    project_root: Path = PROJECT_ROOT
    config_path: Path = PROJECT_ROOT / "config" / "search_profile.yaml"
    resume_path: Path = PROJECT_ROOT / "config" / "user_resume.md"
    db_path: Path = PROJECT_ROOT / "data" / "jobs.db"
    templates_dir: Path = PROJECT_ROOT / "src" / "templates"
    
    # API ключи (опциональные)
    rapidapi_key: Optional[str] = Field(default_factory=lambda: os.getenv("RAPIDAPI_KEY"))
    adzuna_app_id: Optional[str] = Field(default_factory=lambda: os.getenv("ADZUNA_APP_ID"))
    adzuna_app_key: Optional[str] = Field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY"))
    jooble_api_key: Optional[str] = Field(default_factory=lambda: os.getenv("JOOBLE_API_KEY"))

    # Настройки HTTP-клиента
    http_timeout: float = 20.0
    user_agent: str = "JobHunterAgent/1.0 (QA Automation Job Searcher; mailto:contact@example.com)"


def load_search_profile(config_file: Optional[Path] = None) -> SearchProfile:
    """Загружает и валидирует поисковый профиль из YAML файла."""
    path = config_file or (PROJECT_ROOT / "config" / "search_profile.yaml")
    if not path.exists():
        raise FileNotFoundError(f"Конфигурационный файл не найден: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not data or "search_profile" not in data:
        raise ValueError(f"Некорректная структура YAML файла {path}. Ожидается корневой ключ 'search_profile'.")

    profile_config = SearchProfileConfig(**data)
    return profile_config.search_profile


def load_user_resume(resume_file: Optional[Path] = None) -> str:
    """Загружает текст резюме из markdown файла."""
    path = resume_file or (PROJECT_ROOT / "config" / "user_resume.md")
    if not path.exists():
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


settings = AppSettings()
