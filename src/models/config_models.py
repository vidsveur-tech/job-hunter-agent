from typing import List, Optional
from pydantic import BaseModel, Field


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


class BlacklistConfig(BaseModel):
    companies: List[str] = Field(default_factory=list)
    stop_words_in_title: List[str] = Field(default_factory=list)
    stop_words_in_description: List[str] = Field(default_factory=list)


class SalaryConfig(BaseModel):
    min_amount: Optional[float] = 0
    currency: Optional[str] = "USD"


class TimezonesConfig(BaseModel):
    min_utc: int = 0
    max_utc: int = 12
    ideal_min_utc: Optional[int] = 5
    ideal_max_utc: Optional[int] = 12
    strict_filter: bool = True


class SearchProfile(BaseModel):
    keywords: KeywordsConfig = Field(default_factory=KeywordsConfig)
    work_format: WorkFormatConfig = Field(default_factory=WorkFormatConfig)
    target_regions: List[str] = Field(default_factory=list)
    excluded_regions: List[str] = Field(default_factory=list)
    timezones: TimezonesConfig = Field(default_factory=TimezonesConfig)
    skills: SkillsConfig = Field(default_factory=SkillsConfig)
    blacklist: BlacklistConfig = Field(default_factory=BlacklistConfig)
    salary: SalaryConfig = Field(default_factory=SalaryConfig)


class SearchProfileConfig(BaseModel):
    search_profile: SearchProfile

