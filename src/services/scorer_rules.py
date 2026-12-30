import re
from typing import Dict, FrozenSet, List, Optional, Pattern, Tuple

# Паттерны ограничений по региону Америка и отрицательным таймзонам
AMERICA_TIMEZONE_PATTERNS: List[str] = [
    r"\b(?:only|based|located|reside|authorized|living|legal|candidates|remotely\s+within)\s+(?:in|to\s+work\s+in)?\s*(?:the\s+)?(?:contiguous\s+)?(?:us|usa|united states|canada|latam|latin america|north america|south america)\b",
    r"\b(?:us|usa|usc|canada|latam|latin america|north america|south america)\s+(?:only|citizens?|residents?|based)\b",
    # 2026-12-28: ослаблено (убран вариант '|team'), чтобы не резать глобальные компании с распределённой командой в PST/EST.
    # Если пойдёт шум — вернуть '|team'.
    r"\b(?:est|pst|cst|mst|edt|pdt|cdt|mdt|pt|et|ct|mt)\s+(?:time\s*zone|timezone|hours|working\s*hours)\b",
    r"\b(?:work|working)\s+in\s+(?:est|pst|cst|mst|edt|pdt|cdt|mdt)\b",
    r"\b(?:pacific|eastern|central|mountain)\s+(?:time|standard\s+time|daylight\s+time)\b",
    r"\baligned\s+with\s+(?:the\s+)?(?:pacific|eastern|central|mountain|us)\b",
    r"\b(?:within\s+us\s+eastern|us\s+eastern\s*\(?est\)?)\b",
    r"\b(?:utc|gmt)\s*[-−]\s*(?:1[0-2]|[1-9])\b",
    r"\b(?:located|based|reside|living|remote|remotely|work|working|only|position|role|hiring)\s+(?:in|from|within)?\s*(?:tampa|florida|california|new york|texas|seattle|boston|austin|chicago|san francisco|miami|atlanta|denver)\b|\b(?:tampa|florida|california|new york|texas|seattle|boston|austin|chicago|san francisco|miami|atlanta|denver)\s+(?:only|based|residents?|office|remote)\b",
    r"\b(?:only\s+w2|w2\s+only|w2\s+contract|c2c)\b",
    # 2026-12-28: ослаблено — убран голый r"\b(?:latin\s*america|mexico\s+or\s+argentina)\b",
    # т.к. отсеивал глобальные вакансии, где LATAM просто упомянут в списке регионов компании.
    # Ограничения 'latin america only/based/located' по-прежнему ловятся паттернами выше.
]

# Паттерны офисной / гибридной работы и строгих локальных привязок при remote_only
WORK_FORMAT_RESTRICTION_PATTERNS: List[str] = [
    r"\b(?:fully|strictly|100%|primarily)\s+(?:an\s+)?on[- ]?site\b",
    r"\bon[- ]?site\s+(?:position|role|presence|working\s+mode)\b",
    r"\boffice[- ]based\s+(?:role|position)\b",
    r"^office[- ]based\s*[-–—]",
    r"\brequired\s+on[- ]?site\s+presence\b",
    r"\bin\s+an\s+onsite\s+working\b",
    r"\bdesigned\s+as\s+['\"‘’]?(?:onsite|on-site|hybrid)\b",
    r"\b\d+\s+giorni\s+onsite\b",
    r"(?<!no\s)(?<!not\s)(?<!optional\s)\bon\s+site\s+(?:only|role|position|work|days?|requirement|required|presence|team|office)\b",
    r"(?<!option to )(?<!welcome to )(?<!optional )\bwork\s+from\s+(?:our|the|an?)\s+office\b",
    r"\bregular\s+work\s+from\s+office\b",
    r"\bworking\s+from\s+the\s+office\s+\d+",
    r"\b\d+\s*(?:-\s*\d+\s*)?days?\s+(?:per|a)\s+week\s+(?:in|at|from)\s+(?:the\s+|our\s+|an?\s+\w+\s+)?office\b",
    r"\bbased\s+at\s+our\s+office\b",
    r"\benvironmental\s+conditions:?\s+office\b",
    r"\bhybrid[- ]by[- ]design\b",
    r"\bhybrid\s+(?:work\s+model|model|role|position|working|work\s+position)\b",
    r"\b(?:working\s+mode|working\s+model|work\s+mode|type\s+of\s+work)\s*:\s*hybrid\b",
    r"\bon\s+a\s+hybrid\s+basis\b",
    r"\bhybrid\s*[–—\-]\s*\d+\s*days?\b",
    r"\bhybrid\s+with\s+potential\s+remote\b",
    r"\bh[íi]brido\b",
    r"\bpresencial\b",
    r"\bvor\s+ort\b",
    r"\bsur\s+site\b",
    r"\bpraca\s+hybrydowa\b",
    r"\blavoro\s+ibrido\b",
    r"\bpotential\s+remote\s+work\s+within\s+[a-zа-я]+\b",
    r"\bremote(?:ly)?\s+within\s+(?:the\s+)?(?:contiguous\s+)?(?!taiwan|thailand|singapore|australia|new zealand|europe|eu|emea|apac|uk|united kingdom|kazakhstan|malaysia|philippines|hong kong)[a-zа-я]+\b",
    r"\bopportunity\s+to\s+work\s+remotely\s+within\s+(?!taiwan|thailand|singapore|australia|new zealand|europe|eu|emea|apac|uk|united kingdom|kazakhstan|malaysia|philippines|hong kong)[a-zа-я]+\b",
    r"\bwork\s+remotely\s+within\s+(?!taiwan|thailand|singapore|australia|new zealand|europe|eu|emea|apac|uk|united kingdom|kazakhstan|malaysia|philippines|hong kong)[a-zа-я]+\b",
    r"\bdv\s+cleared\b",
    r"\bsecurity\s+clearance\b",
    # Русские маркеры офиса / гибрида / территории работодателя
    r"\(\s*офис\s*\)",
    r"\[\s*офис\s*\]",
    r"\bработа\s+в\s+офисе\b",
    r"\bтолько\s+(?:в\s+)?офис(?:е)?\b",
    r"\bполный\s+день\s+в\s+офисе\b",
    r"\bофисный\s+формат\b",
    r"\bна\s+месте\s+работодателя\b",
    r"\bтерритори[яи]\s+работодателя\b",
    r"\bформат(?:\s+работы)?\s*:\s*(?:офис|гибрид)\b",
    r"\bгибридн(?:ый|ом)\s+(?:формат|график|режим)\b",
    r"\bтолько\s+гибрид\b",
    r"\b\d+\s*дн\w*\s+(?:в\s+неделю\s+)?в\s+офисе\b",
]

# Паттерны уличных/офисных адресов в поле location
OFFICE_LOCATION_PATTERNS: List[str] = [
    r"\b(?:улица|ул\.|проспект|пр-т|проезд|переулок|пер\.|бульвар|шоссе|набережная|наб\.|д\.\s*\d+|дом\s+\d+|стр\.\s*\d+|корп\.\s*\d+)\b",
    r"\(\s*(?:офис|office|hybrid|гибрид|on-?site)\s*\)",
    r"\bhybrid\b",
]

# Паттерны исключенных регионов и сомнительных сайтов в URL
EXCLUDED_URL_PATTERNS: List[str] = [
    r"/us/job/",
    r"/jobs/us/",
    r"bebee\.com/us/",
    r"us\.trabajo\.org",
    r"trabajo\.org/job-",
    r"united-states",
    r"costa-rica",
    r"latam-based",
    r"-spain--e[0-9a-f]+",
    r"/-in-remote,us",
    r"/-in-[a-z-]+,(?:ca|ny|tx|va|fl|il|wa|ma|nj|ga|nc|pa|oh|mi|co|az)\b",
]

# Маркеры, разрешающие работу из-за границы для вакансий с локацией в РФ
RUSSIA_ABROAD_ALLOWED_PATTERNS: List[str] = [
    r"из\s+любой\s+точки\s+мира",
    r"из\s+любой\s+страны",
    r"по\s+всему\s+миру",
    r"из[- ]за\s+(?:границы|рубежа)",
    r"за\s+рубежом",
    r"за\s+пределами\s+(?:рф|россии)",
    r"\bвне\s+(?:рф|россии)\b",
    r"\b(?:remote(?:ly)?|hiring|hire|work(?:ing)?|open|available|from|anywhere|distributed)\s+worldwide\b",
    r"\bworldwide\s+(?:remote|role|position|hiring|candidates?|eligibility)\b",
    r"\bwork\s+from\s+anywhere\b",
    r"\banywhere\s+in\s+the\s+world\b",
]

# Паттерны подтверждения удаленной работы
REMOTE_CONFIRM_PATTERNS: List[str] = [
    r"\bremote\b(?!\s+(?:desktop|control|access|server|execution|code|device|repository))",
    r"\bremotely\b",
    r"\bудален\w*",
    r"\bудалён\w*",
    r"\bдистанционн\w*",
    r"\bwork\s+from\s+home\b",
    r"\bwfh\b",
    r"\banywhere\b",
    r"\bteletrabajo\b",
    r"\bhome[\s-]*(?:office|based)\b",
    r"\btélétravail\b",
    r"\bpraca\s+zdalna\b",
    *RUSSIA_ABROAD_ALLOWED_PATTERNS,
]

# Паттерны легаси/миграционных чужих стеков (например Gonkey / Java миграции)
DISALLOWED_MIGRATION_PATTERNS: List[str] = [
    r"\b(?:transition|migrate|migrating)\s+(?:from\s+)?java\b",
    r"\bgonkey\b",
]

IDEAL_REGIONS_KEYWORDS: List[str] = [
    "kazakhstan", "казахстан", "almaty", "алматы", "astana", "астана",
    "singapore", "сингапур", "hong kong", "гонконг", "malaysia", "малайзия",
    "philippines", "филиппины", "thailand", "таиланд", "vietnam", "вьетнам",
    "taiwan", "тайвань", "taipei", "тайбэй",
    "australia", "австралия", "sydney", "melbourne", "new zealand", "новая зеландия",
    "apac", "anz", "asia", "азия", "central asia", "bali",
]

# Словарь синонимов и паттернов для навыков
SKILL_PATTERNS: Dict[str, List[str]] = {
    "python": [r"\bpython\b", r"\bpython3\b", r"\bpy\b"],
    "playwright": [r"\bplaywright\b"],
    "api": [
        r"\bapi\b", r"\bapis\b", r"\bapi[\s-]*(?:тестирован\w*|тест\w*|test\w*|automat\w*)",
        r"\b(?:endpoints?|эндпоинт\w*)\b",
        r"\bhttp[\s-]*(?:requests?|запрос\w*)\b",
    ],
    "backend": [r"\bbackend\b", r"\bback[- ]?end\b", r"\bбэкенд\w*\b", r"\bбэкэнд\w*\b", r"\bбэк[- ]?энд\w*\b", r"\bбэк[- ]?енд\w*\b", r"\bсерверн\w+\s+(?:част\w+|логик\w+|тестирован\w+)\b", r"\bmicroservices?\b", r"\bмикросервис\w*\b"],
    "web": [
        r"\bweb[\s-]*(?:app|apps|application|applications|ui|ux|testing|test|automation|qa|aqa|platform|platforms|portal|portals|service|services|product|products|client|clients|based|frontend|front-end|browser|interface)\b",
        r"\bfrontend\b", r"\bfront[- ]?end\b", r"\bфронтенд\w*\b",
        r"\bвеб[\s-]*(?:приложен\w*|интерфейс\w*|сервис\w*|платформ\w*|портал\w*|тестирован\w*|клиент\w*|продукт\w*|автоматизац\w*|сайт\w*)\b",
        r"\bui[\s/_-]+(?:test\w*|automat\w*|qa)\b",
        r"\bbrowser[\s-]*(?:test\w*|automat\w*)\b",
        r"\bdev[\s_-]*tools\b",
    ],
    "docker": [r"\bdocker\b", r"\bcontainerization\b", r"\bконтейнериз"],
    "allure": [r"\ballure\b", r"\ballure[\s_-]*report\b", r"\ballure[\s_-]*testops\b"],
    "jira": [r"\bjira\b", r"\bджира\b"],
    "github actions": [r"\bgithub[\s_-]*actions?\b", r"\bgh[\s_-]*actions?\b"],
    "fastapi": [r"\bfastapi\b", r"\bfast[\s_-]*api\b"],
    "ci/cd": [r"\bci[\s/_-]*cd\b", r"\bci\b", r"\bcontinuous[\s_-]*integration\b"],
    "selenium": [r"\bselenium\b", r"\bselenium[\s_-]*webdriver\b"],
    "postman": [r"\bpostman\b"],
    "gitlab": [r"\bgitlab\b"],
    "gitlab ci/cd": [r"\bgitlab(?:[\s/_-]*ci(?:[\s/_-]*cd)?)?\b"],
    "agile": [r"\bagile\b", r"\bscrum\b", r"\bkanban\b"],
    "swagger": [r"\bswagger\b", r"\bopenapi\b"],
    "rabbitmq": [r"\brabbit[\s_-]*mq\b", r"\brabbit\b"],
    "sql": [r"\bsql\b", r"\brdbms\b"],
    "pytest": [r"\bpytest\b", r"\bpy\.test\b"],
    "mongodb": [r"\bmongodb\b", r"\bmongo\b"],
    "postgresql": [r"\bpostgresql\b", r"\bpostgres\b", r"\bpsql\b"],
    "mysql": [r"\bmysql\b"],
    "rest": [
        r"\brest[\s_-]*(?:api|apis|service|services|endpoint|endpoints|client|assured|test\w*|automat\w*)\b",
        r"\brestful\b",
    ],
    "graphql": [r"\bgraphql\b", r"\bgql\b"],
    "k6": [r"\bk6\b"],
    "kubernetes": [r"\bkubernetes\b", r"\bk8s\b"],
}

# Паттерны допустимых и недопустимых языков автоматизации
ALLOWED_LANG_PATTERNS: List[str] = [
    r"\bpython\b", r"\bpython3\b", r"\bpytest\b", r"\bpy\b",
    r"\bjavascript\b", r"\bjs\b",
    r"\btypescript\b", r"\bts\b",
]
TITLE_ALLOWED_LANG_PATTERNS: List[str] = [
    r"\bpython\b", r"\bpython3\b", r"\bpy\b",
    r"\bjavascript\b", r"\bjs\b",
    r"\btypescript\b", r"\bts\b",
]
DISALLOWED_LANG_PATTERNS: Dict[str, str] = {
    "Java": r"\bjava\b(?!script)",
    "Kotlin": r"\bkotlin\b",
    "C#": r"(?:(?:\b|_)c\s*#(?!\w)|(?:\b|_)csharp(?:\b|_)|(?:\b|\s|_)\.net(?:\b|_))",
    "Go": r"\b(?:golang|go\s*lang)\b|\b(?:язык\w*\s+go|стек\s*:\s*go|go\s*(?:developer|engineer|автотест\w*)|на\s+go|go\s*/|/\s*go)\b",
}

# Паттерны грейдов Junior / Intern
JUNIOR_TITLE_PATTERN: str = r"\b(?:junior|jun|джуниор|джун|младший|intern|internship|стажер|стажёр|стажировк\w*|trainee|traineeship|ученик)\b"
JUNIOR_DESC_PATTERNS: List[str] = [
    r"\b(?:grade|грейд|level|уровень|позиция|position)\s*[:—\-]\s*(?:junior|jun|джуниор|джун|intern|стажер|стажёр|trainee|ученик)\b",
    r"\b(?:junior|trainee|intern)\s+(?:qa|aqa|tester|тестировщик|инженер|engineer|разработчик|developer)\b",
    r"\b(?:вакансия|позиция)\s+(?:для\s+)?(?:junior|стажера|стажёра|начинающего)\b",
]

# Паттерны AI / LLM / ИИ
AI_PATTERNS: List[str] = [
    r"\b(?:ai|ии|llm|genai|generative\s*ai|chatgpt|gpt|openai|claude|нейросет\w*|искусственн\w*\s+интеллект\w*|machine\s*learning|ml)\b"
]

# Паттерны Automation
AUTOMATION_PATTERNS: List[str] = [
    r"\b(?:automation|автоматизац\w*|автотест\w*|aqa|sdet|test\s*automation|automated\s*testing)\b"
]

# Целевые домены и ключевые слова Crypto / iGaming (+5 бонусных баллов)
TARGET_DOMAINS: FrozenSet[str] = frozenset({"crypto", "igaming", "crypto_igaming"})
CRYPTO_IGAMING_KEYWORDS: FrozenSet[str] = frozenset({
    "crypto", "web3", "blockchain", "defi", "usdt", "usdc",
    "stablecoin", "wallet", "smart contract", "token",
    "igaming", "casino", "sportsbook", "betting", "gambling", "slot", "rng",
})

# Предкомпилированные регулярные выражения для горячего пути фильтрации и скоринга
AMERICA_TIMEZONE_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in AMERICA_TIMEZONE_PATTERNS)
WORK_FORMAT_RESTRICTION_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in WORK_FORMAT_RESTRICTION_PATTERNS)
OFFICE_LOCATION_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in OFFICE_LOCATION_PATTERNS)
EXCLUDED_URL_RES: Tuple[Tuple[str, Pattern[str]], ...] = tuple((p, re.compile(p)) for p in EXCLUDED_URL_PATTERNS)
RUSSIA_ABROAD_ALLOWED_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in RUSSIA_ABROAD_ALLOWED_PATTERNS)
REMOTE_CONFIRM_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in REMOTE_CONFIRM_PATTERNS)
DISALLOWED_MIGRATION_RES: Tuple[Tuple[str, Pattern[str]], ...] = tuple(
    (p, re.compile(p)) for p in DISALLOWED_MIGRATION_PATTERNS
)
SKILL_RES: Dict[str, Tuple[Pattern[str], ...]] = {
    skill: tuple(re.compile(p) for p in patterns)
    for skill, patterns in SKILL_PATTERNS.items()
}
ALLOWED_LANG_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in ALLOWED_LANG_PATTERNS)
TITLE_ALLOWED_LANG_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in TITLE_ALLOWED_LANG_PATTERNS)
DISALLOWED_LANG_RES: Tuple[Tuple[str, Pattern[str]], ...] = tuple(
    (lang, re.compile(p)) for lang, p in DISALLOWED_LANG_PATTERNS.items()
)
JUNIOR_TITLE_RE: Pattern[str] = re.compile(JUNIOR_TITLE_PATTERN)
JUNIOR_DESC_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in JUNIOR_DESC_PATTERNS)
AI_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in AI_PATTERNS)
AUTOMATION_RES: Tuple[Pattern[str], ...] = tuple(re.compile(p) for p in AUTOMATION_PATTERNS)
HYBRID_ONSITE_TITLE_RE: Pattern[str] = re.compile(r"\b(?:hybrid|гибрид|on-?site)\b")
MOBILE_TITLE_RE: Pattern[str] = re.compile(r"\bmobile\b")
OTHER_LANG_PENALTY_RE: Pattern[str] = re.compile(
    r"\b(?:typescript|ts|javascript|js|java)\b|(?:(?:\b|_)c\s*#(?!\w)|(?:\b|_)csharp(?:\b|_)|(?:\b|\s|_)\.net(?:\b|_))"
)
SELENIUM_RE: Pattern[str] = re.compile(r"\bselenium\b|\bselenium[\s_-]*webdriver\b")
HIGH_ENGLISH_PENALTY_RE: Pattern[str] = re.compile(
    r"\bfluent\b(?!\s+(?:api|interface|ui|design|builder)\b)"
    r"|\bnative[\s/-]*(?:level\s+)?(?:in\s+)?english\b"
    r"|\benglish\b[^\n.;]{0,30}\bnative\b"
    r"|\b[cс][12]\b"
    r"|\b(?:свободн(?:ый|ым|ое|ого)\s+(?:владение\s+)?английск\w*|носител\w*\s+английск\w*)\b"
)
_CYRILLIC_RE: Pattern[str] = re.compile(r"[а-яёА-ЯЁ]")
_LATIN_RE: Pattern[str] = re.compile(r"[a-zA-Z]")
_HEBREW_RE: Pattern[str] = re.compile(r"[\u0590-\u05FF]")


def is_russian_text(text: str) -> bool:
    """Возвращает True, если текст вакансии существенно на русском языке."""
    cyrillic_count = len(_CYRILLIC_RE.findall(text))
    if cyrillic_count < 10:
        return False
    latin_count = len(_LATIN_RE.findall(text))
    return (cyrillic_count / (cyrillic_count + latin_count)) >= 0.2


_WORD_RE: Pattern[str] = re.compile(r"[^\W\d_]+", re.UNICODE)
_EN_STOP_WORDS: FrozenSet[str] = frozenset({
    "the", "and", "with", "for", "you", "your", "our", "will", "are", "that",
    "from", "have", "this", "about", "role", "team", "experience", "work",
    "working", "skills", "years", "strong",
})
_NON_EN_RU_STOP_WORDS: Dict[str, FrozenSet[str]] = {
    "de": frozenset({"und", "der", "die", "das", "mit", "für", "ein", "eine", "wir", "sind", "oder", "nicht", "auf", "ist", "wird", "über", "auch", "als", "bei", "nach", "aus", "sowie", "unser", "ihre", "du", "dich", "sie"}),
    "nl": frozenset({"het", "een", "van", "voor", "met", "dat", "zijn", "op", "aan", "bij", "uit", "niet", "maar", "ook", "wij", "ons", "jouw", "je", "jij", "als", "naar", "door", "wordt", "over", "hebt", "werken", "binnen"}),
    "fr": frozenset({"les", "des", "une", "pour", "dans", "avec", "sur", "par", "est", "sont", "vous", "nous", "notre", "votre", "aux", "plus", "qui", "que", "cette", "être", "avoir", "chez", "tout", "fait"}),
    "es": frozenset({"los", "las", "una", "para", "con", "por", "del", "que", "como", "más", "sobre", "nuestro", "tu", "sus", "está", "son", "esta", "este", "pero", "entre", "también", "desde", "hasta", "trabajo", "equipo"}),
    "it": frozenset({"della", "degli", "delle", "nella", "sono", "con", "per", "che", "non", "una", "uno", "anche", "più", "nostro", "lavoro", "team", "come", "questa", "questo", "essere", "avere", "tutti"}),
    "pt": frozenset({"para", "com", "por", "uma", "dos", "das", "não", "mais", "nosso", "nossa", "você", "sobre", "como", "esta", "este", "são", "está", "ser", "ter", "pelo", "pela", "seus", "suas", "trabalho", "equipe"}),
    "pl": frozenset({"oraz", "jest", "się", "dla", "nie", "jak", "lub", "pracy", "nasz", "naszej", "przez", "jako", "możesz", "będziesz", "przy", "nad", "pod", "tego", "tym", "który", "która", "zespół", "doświadczenie"}),
    "cs": frozenset({"pro", "jsme", "jste", "nebo", "jako", "bude", "být", "jsou", "máme", "naše", "vaše", "práce", "tým", "který", "která", "také", "při", "nad", "pod", "tento", "tato", "zkušenosti", "vám", "nás"}),
    "hu": frozenset({"hogy", "egy", "vagy", "mint", "nem", "van", "lesz", "már", "még", "csak", "kell", "több", "nálunk", "csapat", "munka", "tapasztalat", "és", "az", "ez", "akik", "amely"}),
    "ro": frozenset({"pentru", "sau", "este", "sunt", "care", "mai", "din", "prin", "către", "nostru", "noastră", "echipa", "experiență", "lucru", "într", "fost", "avea", "cu", "la", "pe", "în", "și"}),
}


def detect_non_en_ru_language(text: str) -> Optional[str]:
    """
    Определяет язык описания вакансии по характерным стоп-словам.
    Проверяется только если текст достаточно длинный (>= 80 символов, >= 15 слов)
    и не является русским. Возвращает ISO-код языка (например, 'de', 'nl') или None.
    """
    if not text or len(text.strip()) < 80:
        return None
    if is_russian_text(text):
        return None
    words = [w.lower() for w in _WORD_RE.findall(text[:2000])]
    if len(words) < 15:
        return None
    if len(_HEBREW_RE.findall(text)) >= 20:
        return "he"

    en_hits = sum(1 for w in words if w in _EN_STOP_WORDS)
    best_lang: Optional[str] = None
    best_hits = 0
    for lang, stop_words in _NON_EN_RU_STOP_WORDS.items():
        hits = sum(1 for w in words if w in stop_words)
        if hits > best_hits:
            best_lang = lang
            best_hits = hits

    if best_lang and best_hits >= 4 and best_hits > en_hits * 1.2:
        return best_lang
    return None

_ISTQB_REQ_KW = (
    r"(?:required|mandatory|must[\s-]?have|is\s+a\s+must|essential|обязател\w*|требует\w*)"
)
_ISTQB_OPT_RE: Pattern[str] = re.compile(
    r"\b(?:nice\s+to\s+have|plus|preferred|bonus|desirable|advantage|optional|"
    r"not\s+required|no\s+istqb|желател\w*|плюс\w*|не\s+обязател\w*)\b"
)
ISTQB_REQUIRED_RES: Tuple[Pattern[str], ...] = (
    re.compile(rf"\bistqb\b[^;\n]{{0,60}}\b{_ISTQB_REQ_KW}\b"),
    re.compile(rf"\b{_ISTQB_REQ_KW}\b[^;\n]{{0,40}}\bistqb\b"),
)


def has_required_istqb(text_lower: str) -> bool:
    """Возвращает True, если в тексте указано обязательное требование сертификата ISTQB."""
    if "istqb" not in text_lower:
        return False
    for pattern in ISTQB_REQUIRED_RES:
        for match in pattern.finditer(text_lower):
            if not _ISTQB_OPT_RE.search(match.group(0)):
                return True
    return False
