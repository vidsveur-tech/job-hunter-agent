import re
from typing import Dict, List, Tuple
from src.models.config_models import SearchProfile
from src.models.job import JobPosting, JobStatus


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
        "россия", "russia", "russian federation", "рф", "московская область", "мо область", "подмосковье",
        "ленинградская область", "лен область", "москва", "moscow", "санкт-петербург", "петербург", "питер", "спб",
        "saint petersburg", "st. petersburg", "новосибирск", "екатеринбург", "казань", "нижний новгород", "красноярск",
        "челябинск", "самара", "уфа", "ростов-на-дону", "ростов", "краснодар", "омск", "воронеж", "пермь", "волгоград",
        "саратов", "тюмень", "тольятти", "барнаул", "ижевск", "ульяновск", "иркутск", "владивосток", "ярославль",
        "севастополь", "томск", "оренбург", "кемерово", "новокузнецк", "рязань", "набережные челны", "астрахань",
        "пенза", "киров", "липецк", "чебоксары", "балашиха", "калининград", "тула", "курск", "сочи", "ставрополь",
        "улан-удэ", "тверь", "магнитогорск", "иваново", "брянск", "белгород", "сургут", "владимир", "чита",
        "архангельск", "симферополь", "калуга", "смоленск", "волжский", "якутск", "саранск", "череповец",
        "курган", "вологда", "орел", "орёл", "подольск", "грозный", "владикавказ", "тамбов", "мурманск",
        "петрозаводск", "кострома", "нижневартовск", "новороссийск", "йошкар-ола", "таганрог",
        "комсомольск-на-амуре", "сыктывкар", "нальчик", "нижнекамск", "шахты", "дзержинск", "братск", "орск",
        "ангарск", "энгельс", "благовещенск", "старый оскол", "великий новгород", "королев", "королёв", "псков",
        "мытищи", "бийск", "люберцы", "прокопьевск", "южно-сахалинск", "армавир", "одинцово", "зеленоград",
        "химки", "красногорск", "видное", "домодедово", "долгопрудный", "раменское", "пушкино", "жуковский", "реутов",
        "иннополис", "innopolis", "сколково", "skolkovo", "дубна", "обнинск", "троицк", "пущино", "черноголовка",
        "ногинск", "серпухов", "щелково", "щёлково", "коломна", "электросталь", "хабаровск",
        "петропавловск-камчатский", "магадан", "анапа", "геленджик", "норильск", "пятигорск", "кисловодск",
        "ессентуки", "нефтеюганск", "нефтекамск", "альметьевск", "первоуральск", "димитровград", "камышин",
        "муром", "северодвинск", "великие луки", "батайск", "новочеркасск", "копейск", "новомосковск", "кызыл",
        "рубцовск", "майкоп", "ковров", "хасавюрт", "дербент", "ачинск", "елец", "находка", "сурск", "пензенская область"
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
    WORK_FORMAT_RESTRICTION_PATTERNS = [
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
    OFFICE_LOCATION_PATTERNS = [
        r"\b(?:улица|ул\.|проспект|пр-т|проезд|переулок|пер\.|бульвар|шоссе|набережная|наб\.|д\.\s*\d+|дом\s+\d+|стр\.\s*\d+|корп\.\s*\d+)\b",
        r"\(\s*(?:офис|office|hybrid|гибрид|on-?site)\s*\)",
        r"\bhybrid\b",
    ]

    # Паттерны исключенных регионов и сомнительных сайтов в URL
    EXCLUDED_URL_PATTERNS = [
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
    RUSSIA_ABROAD_ALLOWED_PATTERNS = [
        r"из\s+любой\s+точки\s+мира",
        r"из\s+любой\s+страны",
        r"по\s+всему\s+миру",
        r"из[- ]за\s+(?:границы|рубежа)",
        r"за\s+рубежом",
        r"за\s+пределами\s+(?:рф|россии)",
        r"\bвне\s+(?:рф|россии)\b",
        r"\bworldwide\b",
        r"\bwork\s+from\s+anywhere\b",
        r"\banywhere\s+in\s+the\s+world\b",
    ]

    # Паттерны легаси/миграционных чужих стеков (например Gonkey / Java миграции)
    DISALLOWED_MIGRATION_PATTERNS = [
        r"\b(?:transition|migrate|migrating)\s+(?:from\s+)?java\b",
        r"\bgonkey\b",
    ]

    IDEAL_REGIONS_KEYWORDS = [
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
        "api": [r"\bapi\b", r"\bapis\b", r"\brest[\s_-]*api\b", r"\brestful\b", r"\brest\b", r"\brest[\s_-]*assured\b", r"\bapi[\s-]*(?:тестирован|test|automat)"],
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

    # Паттерны допустимых и недопустимых языков автоматизации
    ALLOWED_LANG_PATTERNS = [
        r"\bpython\b", r"\bpython3\b", r"\bpytest\b", r"\bpy\b",
        r"\bplaywright\b",
        r"\bjavascript\b", r"\bjs\b",
        r"\btypescript\b", r"\bts\b",
    ]
    DISALLOWED_LANG_PATTERNS = {
        "Java": r"\bjava\b(?!script)",
        "Kotlin": r"\bkotlin\b",
        "C#": r"(?:(?:\b|_)c\s*#(?!\w)|(?:\b|_)csharp(?:\b|_)|(?:\b|\s|_)\.net(?:\b|_))",
        "Go": r"\b(?:golang|go\s*lang)\b|\b(?:язык\w*\s+go|стек\s*:\s*go|go\s*(?:developer|engineer|автотест\w*)|на\s+go|go\s*/|/\s*go)\b",
    }

    # Паттерны грейдов Junior / Intern
    JUNIOR_TITLE_PATTERN = r"\b(?:junior|jun|джуниор|джун|младший|intern|стажер|стажёр|trainee|ученик)\b"
    JUNIOR_DESC_PATTERNS = [
        r"\b(?:grade|грейд|level|уровень|позиция|position)\s*[:—\-]\s*(?:junior|jun|джуниор|джун|intern|стажер|стажёр|trainee|ученик)\b",
        r"\b(?:junior|trainee|intern)\s+(?:qa|aqa|tester|тестировщик|инженер|engineer|разработчик|developer)\b",
        r"\b(?:вакансия|позиция)\s+(?:для\s+)?(?:junior|стажера|стажёра|начинающего)\b",
    ]

    # Паттерны AI / LLM / ИИ
    AI_PATTERNS = [
        r"\b(?:ai|ии|llm|genai|generative\s*ai|chatgpt|gpt|openai|claude|нейросет\w*|искусственн\w*\s+интеллект\w*|machine\s*learning|ml)\b"
    ]

    # Паттерны Automation
    AUTOMATION_PATTERNS = [
        r"\b(?:automation|автоматизац\w*|автотест\w*|aqa|sdet|test\s*automation|automated\s*testing)\b"
    ]

    # Целевые домены и ключевые слова Crypto / iGaming (+5 бонусных баллов)
    TARGET_DOMAINS = {"crypto", "igaming", "crypto_igaming"}
    CRYPTO_IGAMING_KEYWORDS = {
        "crypto", "web3", "blockchain", "defi", "usdt", "usdc",
        "stablecoin", "wallet", "smart contract", "token",
        "igaming", "casino", "sportsbook", "betting", "gambling", "slot", "rng",
    }

    def __init__(self, search_profile: SearchProfile):
        self.profile = search_profile

    def _check_disallowed_languages(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 1 и 2:
        - Если указан язык Java, JavaScript, C#, Go, Kotlin для автоматизации и НЕТ альтернативы Python -> исключить.
        - Если указаны разные языки (включая Python) -> оставить.
        - Если язык не указан вовсе -> оставить.
        """
        if not getattr(self.profile, "languages_filter", None) or not self.profile.languages_filter.enabled:
            return False, ""

        combined_text = f"{job.title}\n{job.description_full or ''}\n{' '.join(job.description_summary)}".lower()

        matched_disallowed: List[str] = []
        for lang_name, pat in self.DISALLOWED_LANG_PATTERNS.items():
            if re.search(pat, combined_text):
                matched_disallowed.append(lang_name)

        if matched_disallowed:
            # Если запрещенный язык прямо указан в заголовке (например, 'QA Automation Engineer C#' или 'Senior .NET Test Automation Engineer'),
            # то в заголовке обязательно должен быть указан и разрешенный язык (Python / JS / TS)
            title_lower = job.title.lower()
            title_has_disallowed = any(re.search(pat, title_lower) for pat in self.DISALLOWED_LANG_PATTERNS.values())
            if title_has_disallowed:
                title_has_allowed = any(
                    re.search(pat, title_lower)
                    for pat in [r"\bpython\b", r"\bpython3\b", r"\bpy\b", r"\bjavascript\b", r"\bjs\b", r"\btypescript\b", r"\bts\b"]
                )
                if not title_has_allowed:
                    langs_str = ", ".join(matched_disallowed)
                    return True, f"Язык автоматизации: {langs_str} без альтернативы на Python/JS/TS/Playwright"

            has_allowed_alternative = any(re.search(pat, combined_text) for pat in self.ALLOWED_LANG_PATTERNS)
            if not has_allowed_alternative:
                langs_str = ", ".join(matched_disallowed)
                return True, f"Язык автоматизации: {langs_str} без альтернативы на Python/JS/TS/Playwright"

        return False, ""

    def _check_freshness(self, job: JobPosting) -> Tuple[bool, str]:
        """Проверяет свежесть вакансии по published_at относительно profile.max_age_days."""
        max_days = self.profile.max_age_days
        if not max_days or max_days <= 0:
            return False, ""
        raw = job.published_at
        if not raw or not str(raw).strip():
            return False, ""

        from datetime import datetime, timezone

        s = str(raw).strip()
        dt = None
        if s.isdigit():
            ts = int(s)
            if ts > 1_000_000_000_000:
                ts /= 1000
            try:
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            except (ValueError, OSError):
                return False, ""
        else:
            if s.endswith("Z"):
                s = s[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
            except ValueError:
                return False, ""

        age_days = (datetime.now(timezone.utc) - dt).days
        if age_days > max_days:
            return True, f"Вакансия устарела ({age_days} дн. > {max_days} дн.)"
        return False, ""

    def _check_grade_level(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 5:
        - Если грейд не указан или указан middle/senior/lead -> подходит.
        - Если указан junior/intern/trainee/стажер -> не подходит (исключить).
        """
        if not getattr(self.profile, "grades_filter", None) or not self.profile.grades_filter.enabled:
            return False, ""

        title_lower = job.title.lower()
        if re.search(self.JUNIOR_TITLE_PATTERN, title_lower):
            return True, f"Грейд Junior / Intern в названии: '{job.title}'"

        desc_lower = (job.description_full or "").lower()
        for pat in self.JUNIOR_DESC_PATTERNS:
            if re.search(pat, desc_lower):
                return True, "Грейд Junior / Intern в описании вакансии"

        return False, ""

    def _check_salary_threshold(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Правило 3 и 4:
        - Без указания зарплаты -> оставить (True подходит).
        - Зарплата ниже 150 000 руб или эквивалента в USD/EUR -> исключить.
        - Если указан диапазон, где верхняя планка >= 150 000 руб -> оставить.
        """
        sal = job.salary
        if not sal or (sal.from_amount is None and sal.to_amount is None):
            return False, ""  # Правило 3: без указания зарплаты берем

        min_rub = getattr(self.profile.salary, "min_amount_rub", 150000) or 150000
        rates = getattr(self.profile.salary, "rates_to_rub", {}) or {
            "RUB": 1.0, "RUR": 1.0, "USD": 92.0, "EUR": 100.0, "KZT": 0.19, "BYN": 28.0, "GEL": 34.0, "GBP": 118.0
        }

        curr = (sal.currency or "RUB").upper().strip()
        rate = rates.get(curr)
        if rate is None:
            if curr in ("$", "USDT"):
                rate = rates.get("USD", 92.0)
            elif curr == "€":
                rate = rates.get("EUR", 100.0)
            elif curr == "₸":
                rate = rates.get("KZT", 0.19)
            elif curr == "£":
                rate = rates.get("GBP", 118.0)
            else:
                rate = 1.0

        # Нормализация годовой зарплаты для зарубежных источников
        from_amt = sal.from_amount
        to_amt = sal.to_amount

        if curr in ("USD", "EUR", "GBP"):
            if to_amt and to_amt > 15000:
                to_amt = to_amt / 12.0
            if from_amt and from_amt > 15000:
                from_amt = from_amt / 12.0

        # Если есть верхняя планка (до N): проверяем, может ли она достигать 150k
        if to_amt is not None:
            to_rub = to_amt * rate
            if to_rub < min_rub:
                return True, f"Зарплата ниже 150 000 руб (макс. ~{int(to_rub):,} руб: {sal.display()})"
        elif from_amt is not None:
            from_rub = from_amt * rate
            if from_rub < min_rub:
                return True, f"Зарплата ниже 150 000 руб (~{int(from_rub):,} руб: {sal.display()})"

        return False, ""

    def is_blacklisted(self, job: JobPosting) -> Tuple[bool, str]:
        """
        Проверяет вакансию по черному списку компаний, стоп-словам, исключенным регионам,
        таймзонам, грейду, языкам и зарплате.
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

        # 2. Проверка обязательных ключевых слов в названии должности (Mandatory match)
        if self.profile.keywords.mandatory_any:
            has_mandatory = any(
                re.search(rf"\b{re.escape(kw.lower())}\b", title_lower)
                for kw in self.profile.keywords.mandatory_any
            )
            if not has_mandatory:
                return True, f"В названии нет обязательных ключевых слов ({', '.join(self.profile.keywords.mandatory_any)})"

        # 3. Проверка стоп-слов в названии
        for stop_title in self.profile.blacklist.stop_words_in_title:
            escaped = re.escape(stop_title.lower()).replace(r"\*", r"\w*")
            pattern = rf"\b{escaped}\b"
            if re.search(pattern, title_lower):
                return True, f"Стоп-слово в названии: '{stop_title}'"

        # 4. Проверка исключенных регионов в локации, названии и описании
        reg_cat, _ = classify_region(job.location)
        excluded_lower = [r.lower() for r in self.profile.excluded_regions]
        allow_russia_abroad = any(
            re.search(pat, desc_lower) for pat in self.RUSSIA_ABROAD_ALLOWED_PATTERNS
        )

        # Если локация относится к России и Россия исключена профилем (если нет маркера работы из-за границы)
        if (
            reg_cat == "russia"
            and not allow_russia_abroad
            and any(r in excluded_lower for r in ("russia", "россия", "рф", "russian federation"))
        ):
            return True, f"Исключенный регион: Россия / город РФ (локация: '{job.location}')"

        for ex_region in self.profile.excluded_regions:
            ex_reg_lower = ex_region.lower()
            if allow_russia_abroad and classify_region(ex_reg_lower)[0] == "russia":
                continue
            pattern = rf"\b{re.escape(ex_reg_lower)}\b"
            # 4.1 В локации или заголовке
            if re.search(pattern, loc_lower) or re.search(pattern, title_lower):
                return True, f"Исключенный регион: '{ex_region}' (локация/заголовок: '{job.location} | {job.title}')"
            # 4.2 В описании в связке с локализацией (based, located, reside, citizens, remote in)
            context_pattern = rf"\b(?:only|based|located|reside|authorized|living|legal|citizens?|residents?|remote\s+(?:in|within))\s+(?:in\s+)?{re.escape(ex_reg_lower)}\b"
            if re.search(context_pattern, desc_lower):
                return True, f"Исключенный регион по контексту описания: '{ex_region}'"

        # 5. Проверка стоп-слов в описании
        for stop_desc in self.profile.blacklist.stop_words_in_description:
            escaped = re.escape(stop_desc.lower()).replace(r"\*", r"\w*")
            pattern = rf"\b{escaped}\b"
            if re.search(pattern, desc_lower):
                return True, f"Стоп-фраза в описании: '{stop_desc}'"

        # 6. Проверка строгой фильтрации таймзон и ограничений по Америке (если включена)
        if self.profile.timezones.strict_filter:
            for tz_pat in self.AMERICA_TIMEZONE_PATTERNS:
                if re.search(tz_pat, desc_lower) or re.search(tz_pat, title_lower):
                    return True, f"Неподходящий часовой пояс / ограничение локации (Америка/UTC-)"

        # 6.1 Проверка офисного / гибридного формата при remote_only
        if self.profile.work_format.remote_only:
            if not job.is_remote:
                return True, "Вакансия помечена источником как не удаленная (is_remote=False)"

            if re.search(r"\b(?:hybrid|гибрид|on-?site)\b", title_lower):
                return True, f"Гибридный или офисный формат в заголовке: '{job.title}'"

            remote_confirm_patterns = [
                r"\bremote\b(?!\s+(?:desktop|control|access|server|execution|code|device|repository))",
                r"\bremotely\b",
                r"\bудален\w*", r"\bудалён\w*", r"\bдистанционн\w*",
                r"\bwork\s+from\s+home\b", r"\bwfh\b", r"\banywhere\b", r"\bteletrabajo\b",
                r"\bhome[\s-]*(?:office|based)\b", r"\btélétravail\b", r"\bpraca\s+zdalna\b",
                *self.RUSSIA_ABROAD_ALLOWED_PATTERNS,
            ]
            loc_has_remote_override = any(re.search(pat, loc_lower) for pat in remote_confirm_patterns) or allow_russia_abroad

            for loc_pat in self.OFFICE_LOCATION_PATTERNS:
                if re.search(loc_pat, loc_lower) and not loc_has_remote_override:
                    return True, f"Офисный адрес или гибрид в локации: '{job.location}'"

            for wf_pat in self.WORK_FORMAT_RESTRICTION_PATTERNS:
                if re.search(wf_pat, desc_lower) or re.search(wf_pat, title_lower) or re.search(wf_pat, loc_lower):
                    return True, f"Не подходит формат работы (офис / гибрид / локальная привязка к стране)"

            # Обязательное подтверждение удаленки для пустых описаний
            # (для непустых — полагаемся на is_remote от источника, т.к. remote-only борды не всегда пишут 'remote' в тексте)
            full_content = f"{title_lower} {loc_lower} {desc_lower}"
            has_remote_sign = any(re.search(pat, full_content) for pat in remote_confirm_patterns)
            if not desc_lower.strip() and not has_remote_sign:
                return True, "Пустое описание без подтверждения удаленного формата (remote / удаленка)"

        # 6.2 Проверка ссылок на исключенные регионы (US, Costa Rica, LATAM)
        direct_url_lower = (job.direct_url or "").lower()
        for url_pat in self.EXCLUDED_URL_PATTERNS:
            if re.search(url_pat, direct_url_lower):
                return True, f"Ссылка ведет на исключенный регион / агрегатор США ({url_pat})"

        # 6.3 Проверка миграционных/непрофильных стеков (Java-миграции, Gonkey)
        for mig_pat in self.DISALLOWED_MIGRATION_PATTERNS:
            if re.search(mig_pat, desc_lower):
                return True, f"Непрофильный переходный стек ({mig_pat})"

        # 7. Правило 5: Проверка грейда (Junior / Intern отсекаются)
        is_junior, junior_reason = self._check_grade_level(job)
        if is_junior:
            return True, junior_reason

        # 8. Правило 1 и 2: Проверка языков (Java/JavaScript/C#/Go/Kotlin без Python отсекаются)
        is_bad_lang, lang_reason = self._check_disallowed_languages(job)
        if is_bad_lang:
            return True, lang_reason

        # 9. Правило 3 и 4: Проверка минимальной зарплаты
        is_low_sal, sal_reason = self._check_salary_threshold(job)
        if is_low_sal:
            return True, sal_reason

        # 10. Проверка свежести по published_at (без даты — не отсеивается)
        is_stale, stale_reason = self._check_freshness(job)
        if is_stale:
            return True, stale_reason

        return False, ""

    def _match_skill(self, skill: str, text_lower: str) -> bool:
        """Проверяет наличие навыка в тексте с учетом синонимов и границ слов."""
        key = skill.lower().strip()
        # Игнорируем слово manual при расчете навыков (Правило 6)
        if key in ("manual", "ручное", "ручной"):
            return False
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

        is_tracked_by_user = (
            job.status in (JobStatus.APPLIED, JobStatus.INTERVIEW, JobStatus.OFFER, JobStatus.BOOKMARKED)
            or bool(job.applied_url and job.applied_url.strip())
        )

        is_blocked, reason = self.is_blacklisted(job)
        if is_blocked and not is_tracked_by_user:
            job.match_score = 0
            if not job.custom_notes:
                job.custom_notes = f"Отфильтровано: {reason}"
            return job

        combined_text = f"{job.title}\n{job.description_full or ''}\n{' '.join(job.description_summary)}"
        text_lower = combined_text.lower()
        title_lower = job.title.lower()
        loc_lower = (job.location or "").lower()

        # 1. Совпадение первичных навыков (Primary skills: вес до 45 баллов)
        matched_primary: List[str] = []
        missing_primary: List[str] = []
        for skill in self.profile.skills.primary:
            if self._match_skill(skill, text_lower):
                matched_primary.append(skill)
            else:
                missing_primary.append(skill)

        # 2. Совпадение вторичных навыков (Secondary skills: вес до 20 баллов)
        matched_secondary: List[str] = []
        for skill in self.profile.skills.secondary:
            if self._match_skill(skill, text_lower):
                matched_secondary.append(skill)

        # 3. Совпадение роли и модификаторов в названии (до 15 баллов)
        role_points = 0
        for kw in self.profile.keywords.mandatory_any:
            if re.search(rf"\b{re.escape(kw.lower())}\b", title_lower):
                role_points += 10
                break

        for mod in self.profile.keywords.role_modifiers:
            if re.search(rf"\b{re.escape(mod.lower())}\b", title_lower):
                role_points += 5

        role_score = min(role_points, 15)  # макс 15 баллов

        # 4. Правило 6: Бонус за Automation (дополнительные баллы второй очереди: 10 баллов)
        automation_bonus = 0
        has_automation = any(re.search(pat, text_lower) for pat in self.AUTOMATION_PATTERNS)
        if has_automation:
            scoring_rules = getattr(self.profile, "scoring_rules", None)
            automation_bonus = scoring_rules.automation_bonus if scoring_rules else 10
            if "Automation" not in matched_primary and "Automation" not in matched_secondary:
                matched_secondary.append("Automation")

        # 5. Правило 7: Бонус за AI / LLM / ИИ (дополнительные баллы: 10 баллов)
        ai_bonus = 0
        has_ai = any(re.search(pat, text_lower) for pat in self.AI_PATTERNS)
        if has_ai:
            scoring_rules = getattr(self.profile, "scoring_rules", None)
            ai_bonus = scoring_rules.ai_ml_bonus if scoring_rules else 10
            if "AI / ИИ" not in matched_secondary:
                matched_secondary.append("AI / ИИ")

        # 6. Бонус за идеальный целевой регион / часовой пояс (UTC+5..+12, Казахстан, Азия, ANZ)
        timezone_bonus = 0
        if any(r in loc_lower for r in self.IDEAL_REGIONS_KEYWORDS) or reg_cat in ("cis_kz", "asia", "australia"):
            timezone_bonus = 5

        # 7. Бонус +5 баллов за Crypto / iGaming (по домену TARGET_BOARDS или ключевым словам)
        crypto_igaming_bonus = 0
        has_target_domain = bool(job.domain and job.domain.lower() in self.TARGET_DOMAINS)
        has_crypto_igaming_kw = any(kw in text_lower for kw in self.CRYPTO_IGAMING_KEYWORDS)
        if has_target_domain or has_crypto_igaming_kw:
            scoring_rules = getattr(self.profile, "scoring_rules", None)
            crypto_igaming_bonus = getattr(scoring_rules, "crypto_igaming_bonus", 5) if scoring_rules else 5

        # 8. Штраф за Mobile в заголовке (не баним жестко, но понижаем в выдаче)
        mobile_penalty = 10 if re.search(r"\bmobile\b", title_lower) else 0

        # 9. Расчет составляющих скора
        primary_total = len(self.profile.skills.primary) or 1
        primary_score = (len(matched_primary) / primary_total) * 45.0  # макс 45 баллов

        if self.profile.skills.secondary:
            sec_saturation = min(5, len(self.profile.skills.secondary))
            secondary_score = min(20.0, (len(matched_secondary) / sec_saturation) * 20.0)  # макс 20 баллов
        else:
            secondary_score = 0.0

        total_score = int(
            primary_score
            + secondary_score
            + role_score
            + automation_bonus
            + ai_bonus
            + timezone_bonus
            + crypto_igaming_bonus
            - mobile_penalty
        )
        total_score = max(0, min(100, total_score))

        job.match_score = total_score
        job.matched_skills = matched_primary + matched_secondary
        job.missing_skills = missing_primary

        return job

