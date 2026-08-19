import re
from typing import Dict, List, Tuple
from src.models.config_models import SearchProfile
from src.models.job import JobPosting


def classify_region(location: str) -> Tuple[str, str]:
    """
    Классифицирует локацию вакансии по регионам, странам и городам.
    Возвращает кортеж (region_category, region_label).
    Категории:
    - 'russia': '🇷🇺 Россия'
    - 'cis_kz': '🇰🇿 СНГ и Казахстан (без РФ)'
    - 'europe': '🇪🇺 Европа'
    - 'asia': '🌏 Азия'
    - 'australia': '🇦🇺 Австралия & ANZ'
    - 'global': '🌐 Global Remote'
    - 'other': '📍 Другое'
    """
    loc = (location or "").lower()

    # 1. Россия (города, регионы, обозначения)
    russia_keywords = [
        "россия", "russia", "russian federation", "рф", "московская область", "ленинградская область", "лен область",
        "москва", "moscow", "санкт-петербург", "петербург", "питер", "спб", "saint petersburg", "st. petersburg",
        "новосибирск", "екатеринбург", "казань", "нижний новгород", "красноярск", "челябинск", "самара", "уфа",
        "ростов-на-дону", "ростов", "краснодар", "омск", "воронеж", "пермь", "волгоград", "саратов", "тюмень",
        "тольятти", "барнаул", "ижевск", "ульяновск", "иркутск", "владивосток", "ярославль", "севастополь",
        "томск", "оренбург", "кемерово", "новокузнецк", "рязань", "набережные челны", "астрахань", "пенза",
        "киров", "липецк", "чебоксары", "балашиха", "калининград", "тула", "курск", "сочи", "ставрополь",
        "улан-удэ", "тверь", "магнитогорск", "иваново", "брянск", "белгород", "сургут", "владимир", "чита",
        "архангельск", "симферополь", "калуга", "смоленск", "волжский", "якутск", "саранск", "череповец",
        "курган", "вологда", "орел", "орёл", "подольск", "грозный", "владикавказ", "тамбов", "мурманск",
        "петрозаводск", "кострома", "нижневартовск", "новороссийск", "йошкар-ола", "таганрог",
        "комсомольск-на-амуре", "сыктывкар", "нальчик", "нижнекамск", "шахты", "дзержинск", "братск", "орск",
        "ангарск", "энгельс", "благовещенск", "старый оскол", "великий новгород", "королев", "королёв", "псков",
        "мытищи", "бийск", "люберцы", "прокопьевск", "южно-сахалинск", "армавир", "одинцово", "зеленоград",
        "химки", "красногорск", "видное", "домодедово", "долгопрудный", "раменское", "пушкино", "жуковский", "реутов"
    ]
    if any(re.search(rf"\b{re.escape(k)}\b", loc) if len(k) <= 4 else k in loc for k in russia_keywords):
        return "russia", "🇷🇺 Россия"

    # 2. СНГ и Казахстан (без России)
    cis_keywords = [
        "казахстан", "kazakhstan", "kz", "алматы", "almaty", "астана", "astana", "шымкент", "shymkent",
        "караганда", "karaganda", "актобе", "aktobe", "атырау", "atyrau", "актау", "aktau", "павлодар", "pavlodar",
        "усть-каменогорск", "семей", "костанай", "кызылорда", "уральск", "петропавловск", "тараз",
        "беларусь", "belarus", "белоруссия", "минск", "minsk", "брест", "brest", "гомель", "gomel", "гродно", "grodno", "витебск", "могилев",
        "узбекистан", "uzbekistan", "ташкент", "tashkent", "самарканд", "samarkand",
        "кыргызстан", "киргизия", "kyrgyzstan", "бишкек", "bishkek",
        "армения", "armenia", "ереван", "yerevan",
        "грузия", "georgia", "тбилиси", "tbilisi", "батуми", "batumi",
        "азербайджан", "azerbaijan", "баку", "baku",
        "молдова", "moldova", "молдавия", "кишинев", "chisinau",
        "таджикистан", "tajikistan", "душанбе", "dushanbe",
        "туркменистан", "turkmenistan", "ашхабад", "ashgabat",
        "снг"
    ]
    if any(re.search(rf"\b{re.escape(k)}\b", loc) if len(k) <= 4 else k in loc for k in cis_keywords):
        return "cis_kz", "🇰🇿 СНГ и Казахстан (без РФ)"

    # 3. Европа (страны, города, объединения)
    europe_keywords = [
        "германия", "germany", "deutschland", "берлин", "berlin", "мюнхен", "munich", "франкфурт", "frankfurt", "гамбург", "hamburg", "кёльн", "cologne", "дюссельдорф", "dusseldorf", "штутгарт", "stuttgart", "ганновер", "hanover", "hannover", "дрезден", "лейпциг", "нюрнберг",
        "великобритания", "uk", "united kingdom", "great britain", "англия", "england", "лондон", "london", "манчестер", "manchester", "бирмингем", "эдинбург",
        "польша", "poland", "polska", "варшава", "warsaw", "краков", "krakow", "вроцлав", "wroclaw", "гданьск", "gdansk", "познань",
        "нидерланды", "голландия", "netherlands", "holland", "амстердам", "amsterdam", "роттердам", "rotterdam", "гаага", "утрехт",
        "франция", "france", "париж", "paris", "лион", "lyon", "марсель",
        "испания", "spain", "españa", "мадрид", "madrid", "барселона", "barcelona", "валенсия", "valencia", "севилья", "малага",
        "италия", "italy", "italia", "рим", "rome", "милан", "milan", "турин",
        "португалия", "portugal", "лиссабон", "lisbon", "порту", "porto",
        "чехия", "czech", "czechia", "czech republic", "прага", "prague", "брно", "brno",
        "румыния", "romania", "бухарест", "bucharest", "клуж", "cluj", "тимишоара", "timisoara",
        "сербия", "serbia", "белград", "belgrade", "нови сад", "novi sad",
        "черногория", "montenegro", "подгорица", "podgorica", "будва", "budva", "тиват", "tivat", "бар",
        "кипр", "cyprus", "лимасол", "limassol", "никосия", "nicosia", "пафос", "ларнака",
        "швейцария", "switzerland", "swiss", "цюрих", "zurich", "женева", "geneva",
        "австрия", "austria", "вена", "vienna", "зальцбург",
        "швеция", "sweden", "стокгольм", "stockholm", "гётеборг",
        "норвегия", "norway", "осло", "oslo",
        "финляндия", "finland", "хельсинки", "helsinki",
        "дания", "denmark", "копенгаген", "copenhagen",
        "ирландия", "ireland", "дублин", "dublin",
        "бельгия", "belgium", "брюссель", "brussels",
        "греция", "greece", "афины", "athens",
        "болгария", "bulgaria", "софия", "sofia", "пловдив",
        "венгрия", "hungary", "будапешт", "budapest",
        "хорватия", "croatia", "загреб", "zagreb", "сплит",
        "словакия", "slovakia", "братислава", "bratislava",
        "словения", "slovenia", "любляна", "ljubljana",
        "эстония", "estonia", "таллин", "таллинн", "tallinn",
        "латвия", "latvia", "рига", "riga",
        "литва", "lithuania", "вильнюс", "vilnius", "каунас",
        "люксембург", "luxembourg", "мальта", "malta", "исландия", "iceland",
        "албания", "albania", "босния", "bosnia", "северная македония", "macedonia",
        "europe", "европа", "emea", "eu", "western europe", "eastern europe", "central europe", "nordics", "baltics", "balkans"
    ]
    if any(re.search(rf"\b{re.escape(k)}\b", loc) if len(k) <= 4 else k in loc for k in europe_keywords):
        return "europe", "🇪🇺 Европа"

    # 4. Азия
    asia_keywords = [
        "сингапур", "singapore", "гонконг", "hong kong", "малайзия", "malaysia", "куала-лумпур", "kuala lumpur", "пенанг",
        "филиппины", "philippines", "манила", "manila", "себу",
        "таиланд", "thailand", "бангкок", "bangkok", "пхукет", "phuket", "чиангмай",
        "вьетнам", "vietnam", "хошимин", "сайгон", "ho chi minh", "ханой", "hanoi", "дананг",
        "индонезия", "indonesia", "бали", "bali", "джакарта", "jakarta",
        "япония", "japan", "токио", "tokyo", "осака", "osaka",
        "южная корея", "корея", "south korea", "korea", "сеул", "seoul",
        "тайвань", "taiwan", "тайбэй", "taipei",
        "индия", "india", "бангалор", "bangalore", "bengaluru", "мумбаи", "mumbai", "дели", "delhi",
        "оаэ", "uae", "united arab emirates", "дубай", "dubai", "абу-даби", "abu dhabi",
        "турция", "turkey", "стамбул", "istanbul", "анталья", "antalya", "анкара",
        "китай", "china", "камбоджа", "cambodia", "саудовская аравия", "saudi arabia", "эр-рияд", "riyadh",
        "катар", "qatar", "доха", "doha",
        "apac", "asia", "азия", "southeast asia", "sea", "central asia", "middle east", "ближний восток"
    ]
    if any(re.search(rf"\b{re.escape(k)}\b", loc) if len(k) <= 4 else k in loc for k in asia_keywords):
        return "asia", "🌏 Азия"

    # 5. Австралия & Океания
    aus_keywords = [
        "австралия", "australia", "сидней", "sydney", "мельбурн", "melbourne", "брисбен", "brisbane", "перт", "perth", "аделаида", "adelaide", "канберра", "canberra", "голд-кост", "gold coast", "хобарт", "hobart",
        "новая зеландия", "new zealand", "окленд", "auckland", "веллингтон", "wellington", "крайстчерч", "christchurch",
        "anz", "australasia", "oceania", "океания"
    ]
    if any(re.search(rf"\b{re.escape(k)}\b", loc) if len(k) <= 4 else k in loc for k in aus_keywords):
        return "australia", "🇦🇺 Австралия & ANZ"

    # 6. Global Remote / Везде
    global_keywords = [
        "anywhere", "worldwide", "global", "remote", "удаленно", "удалённо", "любая локация", "везде", "international"
    ]
    if any(k in loc for k in global_keywords):
        return "global", "🌐 Global Remote"

    return "other", "📍 Другое"


class JobScorer:
    # Паттерны ограничений по региону Америка и отрицательным таймзонам
    AMERICA_TIMEZONE_PATTERNS = [
        r"\b(?:only|based|located|reside|authorized|living|legal)\s+(?:in|to\s+work\s+in)\s+(?:the\s+)?(?:us|usa|united states|canada|latam|latin america|north america|south america)\b",
        r"\b(?:us|usa|canada|latam|latin america|north america|south america)\s+(?:only|citizens?|residents?)\b",
        r"\b(?:est|pst|cst|mst|edt|pdt|cdt|mdt)\s+(?:time\s*zone|timezone|hours|working\s*hours)\b",
        r"\b(?:utc|gmt)\s*[-−]\s*[1-9]\b",
    ]

    IDEAL_REGIONS_KEYWORDS = [
        "kazakhstan", "казахстан", "almaty", "алматы", "astana", "астана",
        "singapore", "сингапур", "hong kong", "гонконг", "malaysia", "малайзия",
        "philippines", "филиппины", "thailand", "таиланд", "vietnam", "вьетнам",
        "australia", "австралия", "sydney", "melbourne", "new zealand", "новая зеландия",
        "apac", "anz", "asia", "азия", "central asia", "bali",
    ]

    # Словарь синонимов и паттернов для навыков
    SKILL_PATTERNS: Dict[str, List[str]] = {
        "python": [r"\bpython\b", r"\bpython3\b", r"\bpy\b"],
        "playwright": [r"\bplaywright\b"],
        "api": [r"\bapi\b", r"\bapis\b", r"\brest[\s_-]*api\b", r"\brestful\b", r"\bapi[\s-]*(?:тестирован|test|automat)"],
        "docker": [r"\bdocker\b", r"\bcontainerization\b", r"\bконтейнериз"],
        "allure": [r"\ballure\b", r"\ballure[\s_-]*report\b", r"\ballure[\s_-]*testops\b"],
        "jira": [r"\bjira\b", r"\bджира\b"],
        "github actions": [r"\bgithub[\s_-]*actions?\b", r"\bgh[\s_-]*actions?\b"],
        "fastapi": [r"\bfastapi\b", r"\bfast[\s_-]*api\b"],
        "ci/cd": [r"\bci[\s/_-]*cd\b", r"\bci\b", r"\bcontinuous[\s_-]*integration\b"],
        "selenium": [r"\bselenium\b", r"\bselenium[\s_-]*webdriver\b"],
        "postman": [r"\bpostman\b"],
        "gitlab ci/cd": [r"\bgitlab(?:[\s/_-]*ci(?:[\s/_-]*cd)?)?\b"],
        "sql": [r"\bsql\b", r"\brdbms\b"],
        "pytest": [r"\bpytest\b", r"\bpy\.test\b"],
        "mongodb": [r"\bmongodb\b", r"\bmongo\b"],
        "postgresql": [r"\bpostgresql\b", r"\bpostgres\b", r"\bpsql\b"],
        "mysql": [r"\bmysql\b"],
        "rest": [r"\brest\b", r"\brestful\b", r"\brest[\s_-]*api\b"],
        "graphql": [r"\bgraphql\b", r"\bgql\b"],
        "k6": [r"\bk6\b"],
        "kubernetes": [r"\bkubernetes\b", r"\bk8s\b"],
    }

    def __init__(self, search_profile: SearchProfile):
        self.profile = search_profile

    def is_blacklisted(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Проверяет вакансию по черному списку компаний, стоп-словам, исключенным регионам и таймзонам.
        Возвращает (is_blacklisted, reason).
        """
        title_lower = job.title.lower()
        company_lower = job.company.lower()
        loc_lower = (job.location or "").lower()
        desc_lower = (job.description_full or "").lower()

        # 1. Проверка компании
        for black_comp in self.profile.blacklist.companies:
            if black_comp.lower() in company_lower:
                return True, f"Компания '{job.company}' в черном списке ({black_comp})"

        # 2. Проверка стоп-слов в названии
        for stop_title in self.profile.blacklist.stop_words_in_title:
            pattern = rf"\b{re.escape(stop_title.lower())}\b"
            if re.search(pattern, title_lower):
                return True, f"Стоп-слово в названии: '{stop_title}'"

        # 3. Проверка исключенных регионов в локации вакансии
        for ex_region in self.profile.excluded_regions:
            pattern = rf"\b{re.escape(ex_region.lower())}\b"
            if re.search(pattern, loc_lower):
                return True, f"Исключенный регион: '{ex_region}' (локация: '{job.location}')"

        # 4. Проверка стоп-слов в описании
        for stop_desc in self.profile.blacklist.stop_words_in_description:
            pattern = rf"\b{re.escape(stop_desc.lower())}\b"
            if re.search(pattern, desc_lower):
                return True, f"Стоп-фраза в описании: '{stop_desc}'"

        # 5. Проверка обязательных ключевых слов в названии должности (Mandatory match)
        if self.profile.keywords.mandatory_any:
            has_mandatory = any(
                re.search(rf"\b{re.escape(kw.lower())}\b", title_lower)
                for kw in self.profile.keywords.mandatory_any
            )
            if not has_mandatory:
                return True, f"В названии нет обязательных ключевых слов ({', '.join(self.profile.keywords.mandatory_any)})"

        # 6. Проверка строгой фильтрации таймзон и ограничений по Америке (если включена)
        if self.profile.timezones.strict_filter:
            for tz_pat in self.AMERICA_TIMEZONE_PATTERNS:
                if re.search(tz_pat, desc_lower) or re.search(tz_pat, title_lower):
                    return True, f"Неподходящий часовой пояс / ограничение локации (Америка/UTC-)"

        return False, ""

    def _match_skill(self, skill: str, text_lower: str) -> bool:
        """Проверяет наличие навыка в тексте с учетом синонимов и границ слов."""
        key = skill.lower().strip()
        if key in self.SKILL_PATTERNS:
            return any(re.search(pat, text_lower) for pat in self.SKILL_PATTERNS[key])
        pattern = rf"(?:\b|\_){re.escape(key)}(?:\b|\_)"
        return bool(re.search(pattern, text_lower))

    def score_job(self, job: JobPosting) -> JobPosting:
        """
        Вычисляет Match Score (0–100%), список совпавших и недостающих навыков,
        а также определяет региональную категорию вакансии.
        """
        # Классифицируем регион локации
        reg_cat, reg_label = classify_region(job.location)
        job.region_category = reg_cat
        job.region_label = reg_label

        is_blocked, reason = self.is_blacklisted(job)
        if is_blocked:
            job.match_score = 0
            job.custom_notes = f"Отфильтровано: {reason}"
            return job

        combined_text = f"{job.title}\n{job.description_full or ''}\n{' '.join(job.description_summary)}"
        text_lower = combined_text.lower()
        title_lower = job.title.lower()
        loc_lower = (job.location or "").lower()

        # 1. Совпадение первичных навыков (Primary skills: вес до 50 баллов)
        matched_primary: List[str] = []
        missing_primary: List[str] = []
        for skill in self.profile.skills.primary:
            if self._match_skill(skill, text_lower):
                matched_primary.append(skill)
            else:
                missing_primary.append(skill)

        # 2. Совпадение вторичных навыков (Secondary skills: вес до 25 баллов)
        matched_secondary: List[str] = []
        for skill in self.profile.skills.secondary:
            if self._match_skill(skill, text_lower):
                matched_secondary.append(skill)

        # 3. Совпадение роли и модификаторов в названии (до 20 баллов)
        role_points = 0
        for kw in self.profile.keywords.mandatory_any:
            if re.search(rf"\b{re.escape(kw.lower())}\b", title_lower):
                role_points += 10
                break

        for mod in self.profile.keywords.role_modifiers:
            if re.search(rf"\b{re.escape(mod.lower())}\b", title_lower):
                role_points += 5

        role_score = min(role_points, 20)  # макс 20 баллов

        # 4. Бонус за идеальный целевой регион / часовой пояс (UTC+5..+12, Казахстан, Азия, ANZ)
        timezone_bonus = 0
        if any(r in loc_lower for r in self.IDEAL_REGIONS_KEYWORDS) or reg_cat in ("cis_kz", "asia", "australia"):
            timezone_bonus = 5

        # 5. Расчет составляющих скора
        primary_total = len(self.profile.skills.primary) or 1
        primary_score = (len(matched_primary) / primary_total) * 50.0  # макс 50 баллов

        if self.profile.skills.secondary:
            # Насыщение вторичного стека (5–6 инструментов дают полный балл)
            sec_saturation = min(6, len(self.profile.skills.secondary))
            secondary_score = min(25.0, (len(matched_secondary) / sec_saturation) * 25.0)  # макс 25 баллов
        else:
            secondary_score = 0.0

        total_score = int(primary_score + secondary_score + role_score + timezone_bonus)
        total_score = max(0, min(100, total_score))

        job.match_score = total_score
        job.matched_skills = matched_primary + matched_secondary
        job.missing_skills = missing_primary

        return job

