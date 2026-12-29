import pytest

from src.models.config_models import (
    BlacklistConfig,
    KeywordsConfig,
    SearchProfile,
    SkillsConfig,
    TimezonesConfig,
    WorkFormatConfig,
)
from src.models.job import JobPosting
from src.services.scorer import JobScorer


@pytest.fixture
def scorer():
    profile = SearchProfile(
        keywords=KeywordsConfig(
            mandatory_any=[
                "QA",
                "Quality Assurance",
                "Quality Engineer",
                "Test Engineer",
                "Test Automation",
                "AQA",
                "SDET",
                "Тестировщик",
            ],
            role_modifiers=["engineer", "automation", "architect", "senior", "middle"],
        ),
        work_format=WorkFormatConfig(remote_only=True),
        target_regions=["Kazakhstan", "Europe", "UK", "Worldwide Remote"],
        excluded_regions=[
            "Russia",
            "Россия",
            "РФ",
            "Russian Federation",
            "USA",
            "US",
            "United States",
            "Canada",
            "LATAM",
        ],
        timezones=TimezonesConfig(
            min_utc=0,
            max_utc=12,
            ideal_min_utc=5,
            ideal_max_utc=12,
            strict_filter=True,
        ),
        skills=SkillsConfig(
            primary=["Python", "Playwright", "API"],
            secondary=["Docker", "Pytest", "CI/CD", "Allure", "Jira", "SQL"],
        ),
        blacklist=BlacklistConfig(
            companies=["IgniteTech"],
        ),
    )
    return JobScorer(profile)


def test_non_qa_epam_jobs_are_filtered_out(scorer):
    """
    Проверяет, что не-QA вакансии EPAM (Data Engineer, Python Developer, DevOps, Platform Engineer)
    автоматически отсекаются правилом обязательных ключевых слов (Match Score = 0).
    """
    non_qa_jobs = [
        JobPosting(
            external_id="epam_data_eng_1",
            source="EPAM Systems",
            title="Lead Data Engineer with Terraform",
            company="EPAM Systems",
            location="Kazakhstan / Remote",
            is_remote=True,
            direct_url="https://careers.epam.com/en/vacancy/lead-data-engineer",
            description_full="Python, SQL, BigQuery, Terraform data pipelines.",
        ),
        JobPosting(
            external_id="epam_python_dev_2",
            source="EPAM Systems",
            title="Senior Python Developer",
            company="EPAM Systems",
            location="Kazakhstan / Remote",
            is_remote=True,
            direct_url="https://careers.epam.com/en/vacancy/senior-python-developer",
            description_full="Backend software engineering with FastAPI and Django.",
        ),
        JobPosting(
            external_id="epam_devops_3",
            source="EPAM Systems",
            title="Data DevOps Engineer with Azure, Databricks",
            company="EPAM Systems",
            location="Poland / Remote",
            is_remote=True,
            direct_url="https://careers.epam.com/en/vacancy/data-devops",
            description_full="CI/CD, Kubernetes, Docker, Terraform.",
        ),
        JobPosting(
            external_id="epam_platform_4",
            source="EPAM Systems",
            title="Senior Platform Engineer",
            company="EPAM Systems",
            location="Armenia / Remote",
            is_remote=True,
            direct_url="https://careers.epam.com/en/vacancy/senior-platform-engineer",
            description_full="Platform infrastructure and cloud services.",
        ),
    ]

    for job in non_qa_jobs:
        scored = scorer.score_job(job)
        assert scored.match_score == 0, f"Вакансия '{job.title}' не должна была пройти (Match Score = {scored.match_score})"
        is_blocked, reason = scorer.is_blacklisted(job)
        assert is_blocked is True
        assert "обязательных ключевых слов" in reason


def test_qa_epam_jobs_pass_scoring(scorer):
    """
    Проверяет, что целевые QA/Automation вакансии EPAM успешно проходят скоринг и фильтры.
    """
    qa_job = JobPosting(
        external_id="epam_qa_1",
        source="EPAM Systems",
        title="Senior Test Automation Engineer in Python",
        company="EPAM Systems",
        location="Kazakhstan / Remote",
        is_remote=True,
        direct_url="https://careers.epam.com/en/vacancy/senior-test-automation-python",
        description_full="Python, Playwright, Pytest, Docker, CI/CD, API test automation framework architecture.",
    )

    scored = scorer.score_job(qa_job)
    assert scored.match_score > 50, f"QA вакансия '{qa_job.title}' должна была получить высокий балл, получено: {scored.match_score}"
    assert "Python" in scored.matched_skills
    assert "Playwright" in scored.matched_skills
    assert scored.region_category == "cis_kz"


def test_non_qa_miro_jobs_are_filtered_out(scorer):
    """
    Проверяет, что не-QA вакансии Miro (Product, Designer, Finance, Support, Solution Architect)
    автоматически отсекаются правилом обязательных ключевых слов (Match Score = 0).
    """
    non_qa_miro_jobs = [
        JobPosting(
            external_id="miro_1",
            source="Miro",
            title="Accounts Payable Manager",
            company="Miro",
            location="Amsterdam / Europe / Remote",
            is_remote=True,
            direct_url="https://miro.com/careers/vacancy/8640328002/",
            description_full="Finance and accounts management.",
        ),
        JobPosting(
            external_id="miro_2",
            source="Miro",
            title="AI Integrations Engineer",
            company="Miro",
            location="Amsterdam / Europe / Remote",
            is_remote=True,
            direct_url="https://miro.com/careers/vacancy/8613206002/",
            description_full="IT and integrations.",
        ),
        JobPosting(
            external_id="miro_3",
            source="Miro",
            title="Senior Product Designer",
            company="Miro",
            location="Europe / Remote",
            is_remote=True,
            direct_url="https://miro.com/careers/vacancy/8654691002/",
            description_full="Product design, Figma, user experience.",
        ),
        JobPosting(
            external_id="miro_4",
            source="Miro",
            title="Solutions Architect",
            company="Miro",
            location="Amsterdam / Remote",
            is_remote=True,
            direct_url="https://miro.com/careers/vacancy/8546570002/",
            description_full="Enterprise solution architecture.",
        ),
    ]

    for job in non_qa_miro_jobs:
        scored = scorer.score_job(job)
        assert scored.match_score == 0, f"Miro вакансия '{job.title}' не должна была пройти (Match Score = {scored.match_score})"
        is_blocked, reason = scorer.is_blacklisted(job)
        assert is_blocked is True
        assert "обязательных ключевых слов" in reason


def test_qa_miro_jobs_pass_scoring(scorer):
    """
    Проверяет, что QA/AQA вакансии Miro успешно проходят скоринг.
    """
    qa_miro_job = JobPosting(
        external_id="miro_qa_1",
        source="Miro",
        title="Senior QA Automation Engineer",
        company="Miro",
        location="Amsterdam / Europe / Remote",
        is_remote=True,
        direct_url="https://miro.com/careers/vacancy/9999999999/",
        description_full="We are looking for a Senior QA Automation Engineer with Python, Playwright, Docker, CI/CD to build test automation suites for Miro canvas.",
    )

    scored = scorer.score_job(qa_miro_job)
    assert scored.match_score >= 50, f"QA Miro вакансия должна была пройти с высоким баллом, получено: {scored.match_score}"
    assert "Python" in scored.matched_skills
    assert "Playwright" in scored.matched_skills
    assert scored.region_category == "europe"


def test_non_qa_jetbrains_jobs_are_filtered_out(scorer):
    """
    Проверяет, что не-QA вакансии JetBrains (Sales, Finance, AI Tech Lead, Backoffice)
    автоматически отсекаются правилом обязательных ключевых слов (Match Score = 0).
    """
    non_qa_jb_jobs = [
        JobPosting(
            external_id="jb_1",
            source="JetBrains",
            title="Account Manager (China)",
            company="JetBrains",
            location="Shanghai, China",
            is_remote=False,
            direct_url="https://job-boards.eu.greenhouse.io/jetbrains/jobs/4881348101",
            description_full="Sales and account management.",
        ),
        JobPosting(
            external_id="jb_2",
            source="JetBrains",
            title="Accounts Payable Specialist",
            company="JetBrains",
            location="Prague, Czech Republic",
            is_remote=False,
            direct_url="https://job-boards.eu.greenhouse.io/jetbrains/jobs/4932739101",
            description_full="Finance and accounting.",
        ),
        JobPosting(
            external_id="jb_3",
            source="JetBrains",
            title="AI Technical Lead - C++ Ecosystem",
            company="JetBrains",
            location="Munich, Germany / Remote",
            is_remote=True,
            direct_url="https://job-boards.eu.greenhouse.io/jetbrains/jobs/4901288101",
            description_full="Leading AI technical initiatives for C++ developer tools.",
        ),
    ]

    for job in non_qa_jb_jobs:
        scored = scorer.score_job(job)
        assert scored.match_score == 0, f"JetBrains вакансия '{job.title}' не должна была пройти (Match Score = {scored.match_score})"
        is_blocked, reason = scorer.is_blacklisted(job)
        assert is_blocked is True
        assert "обязательных ключевых слов" in reason


def test_qa_jetbrains_jobs_pass_scoring(scorer):
    """
    Проверяет, что QA вакансии JetBrains успешно проходят скоринг и попадают в целевую выборку.
    """
    qa_jb_job = JobPosting(
        external_id="jb_qa_1",
        source="JetBrains",
        title="QA Automation Engineer (IDEA Ultimate QA)",
        company="JetBrains",
        location="Belgrade, Serbia; Berlin, Germany; Prague, Czech Republic; Remote, Germany; Yerevan, Armenia",
        is_remote=True,
        direct_url="https://job-boards.eu.greenhouse.io/jetbrains/jobs/4947673101",
        description_full="We are looking for QA Automation Engineer for IDEA Ultimate QA. Python, Playwright, Pytest, Docker, CI/CD, API automation.",
    )

    scored = scorer.score_job(qa_jb_job)
    assert scored.match_score > 50, f"QA JetBrains вакансия должна была пройти с высоким баллом, получено: {scored.match_score}"
    assert "Python" in scored.matched_skills
    assert "Playwright" in scored.matched_skills


def test_ignitetech_jobs_are_blacklisted(scorer):
    """
    Проверяет, что вакансии компании IgniteTech блокируются черным списком компаний.
    """
    ignite_job = JobPosting(
        external_id="ignite_1",
        source="LinkedIn",
        title="Lead QA Automation Engineer",
        company="IgniteTech",
        location="Worldwide Remote",
        is_remote=True,
        direct_url="https://example.com/ignitetech-qa",
        description_full="Python, Playwright, Pytest, API testing automation.",
    )

    is_blocked, reason = scorer.is_blacklisted(ignite_job)
    assert is_blocked is True
    assert "IgniteTech" in reason

    scored = scorer.score_job(ignite_job)
    assert scored.match_score == 0


