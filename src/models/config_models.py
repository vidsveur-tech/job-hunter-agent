from typing import Dict, List, Optional, Union
from pydantic import BaseModel, Field


class ATSBoardConfig(BaseModel):
    slug: str
    name: Optional[str] = None
    domain: Optional[str] = None
    notes: Optional[str] = None


class KeywordsConfig(BaseModel):
    mandatory_any: List[str] = Field(default_factory=list)
    role_modifiers: List[str] = Field(default_factory=list)


class WorkFormatConfig(BaseModel):
    remote_only: bool = True
    allow_hybrid: bool = False
    languages: List[str] = Field(default_factory=lambda: ["ru", "en"])


class SkillsConfig(BaseModel):
    primary: List[str] = Field(default_factory=list)
    secondary: List[str] = Field(default_factory=list)


class WhitelistConfig(BaseModel):
    companies: List[str] = Field(default_factory=list)


class BlacklistConfig(BaseModel):
    companies: List[str] = Field(default_factory=list)
    stop_words_in_title: List[str] = Field(default_factory=list)
    stop_words_in_description: List[str] = Field(default_factory=list)


class SalaryConfig(BaseModel):
    min_amount: Optional[float] = 150000
    min_amount_rub: Optional[float] = 150000
    currency: Optional[str] = "RUB"
    rates_to_rub: Dict[str, float] = Field(default_factory=lambda: {
        "RUB": 1.0,
        "RUR": 1.0,
        "USD": 92.0,
        "EUR": 100.0,
        "KZT": 0.19,
        "BYN": 28.0,
        "GEL": 34.0,
        "GBP": 118.0,
    })


class LanguagesFilterConfig(BaseModel):
    enabled: bool = True
    disallowed_without_python: List[str] = Field(default_factory=lambda: [
        "java", "javascript", "js", "c#", "csharp", ".net", "go", "golang", "kotlin"
    ])
    allowed_alternatives: List[str] = Field(default_factory=lambda: [
        "python", "python3", "pytest", "py"
    ])


class GradesFilterConfig(BaseModel):
    enabled: bool = True
    disallowed_grades: List[str] = Field(default_factory=lambda: [
        "junior", "jun", "джуниор", "джун", "младший", "intern", "стажер", "стажёр", "trainee", "ученик"
    ])


class ScoringRulesConfig(BaseModel):
    automation_bonus: int = 10
    ai_ml_bonus: int = 10
    crypto_igaming_bonus: int = 5


class TimezonesConfig(BaseModel):
    min_utc: int = 0
    max_utc: int = 12
    ideal_min_utc: Optional[int] = 5
    ideal_max_utc: Optional[int] = 12
    strict_filter: bool = True


class ATSConfig(BaseModel):
    lever: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)
    greenhouse: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)
    ashby: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)
    teamtailor: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)
    workable: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)
    recruitee: List[Union[str, ATSBoardConfig]] = Field(default_factory=list)


class SearchProfile(BaseModel):
    keywords: KeywordsConfig = Field(default_factory=KeywordsConfig)
    work_format: WorkFormatConfig = Field(default_factory=WorkFormatConfig)
    target_regions: List[str] = Field(default_factory=list)
    excluded_regions: List[str] = Field(default_factory=list)
    timezones: TimezonesConfig = Field(default_factory=TimezonesConfig)
    skills: SkillsConfig = Field(default_factory=SkillsConfig)
    whitelist: WhitelistConfig = Field(default_factory=WhitelistConfig)
    blacklist: BlacklistConfig = Field(default_factory=BlacklistConfig)
    salary: SalaryConfig = Field(default_factory=SalaryConfig)
    languages_filter: LanguagesFilterConfig = Field(default_factory=LanguagesFilterConfig)
    grades_filter: GradesFilterConfig = Field(default_factory=GradesFilterConfig)
    scoring_rules: ScoringRulesConfig = Field(default_factory=ScoringRulesConfig)
    ats: ATSConfig = Field(default_factory=ATSConfig)
    max_age_days: Optional[int] = 30


class SearchProfileConfig(BaseModel):
    search_profile: SearchProfile

