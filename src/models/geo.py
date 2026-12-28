import re
from typing import NamedTuple, Optional, Pattern, Tuple

RUSSIA_KEYWORDS: Tuple[str, ...] = (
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
    "рубцовск", "майкоп", "ковров", "хасавюрт", "дербент", "ачинск", "елец", "находка", "сурск", "пензенская область",
)

CIS_KEYWORDS: Tuple[str, ...] = (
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
    "снг",
)

EUROPE_KEYWORDS: Tuple[str, ...] = (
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
    "europe", "европа", "emea", "eu", "western europe", "eastern europe", "central europe", "nordics", "baltics", "balkans",
)

ASIA_KEYWORDS: Tuple[str, ...] = (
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
    "apac", "asia", "азия", "southeast asia", "sea", "central asia", "middle east", "ближний восток",
)

AUSTRALIA_KEYWORDS: Tuple[str, ...] = (
    "австралия", "australia", "сидней", "sydney", "мельбурн", "melbourne", "брисбен", "brisbane", "перт", "perth",
    "аделаида", "adelaide", "канберра", "canberra", "голд-кост", "gold coast", "хобарт", "hobart",
    "новая зеландия", "new zealand", "окленд", "auckland", "веллингтон", "wellington", "крайстчерч", "christchurch",
    "anz", "australasia", "oceania", "океания",
)

GLOBAL_KEYWORDS: Tuple[str, ...] = (
    "anywhere", "worldwide", "global", "remote", "удаленно", "удалённо", "любая локация", "везде", "international",
)


class _RegionRule(NamedTuple):
    category: str
    label: str
    short_regex: Optional[Pattern[str]]
    long_keywords: Tuple[str, ...]


def _build_region_rule(
    category: str,
    label: str,
    keywords: Tuple[str, ...],
    *,
    word_boundary_max_len: int = 4,
) -> _RegionRule:
    short_kws = [k for k in keywords if len(k) <= word_boundary_max_len]
    long_kws = tuple(k for k in keywords if len(k) > word_boundary_max_len)
    short_re = (
        re.compile(r"\b(?:" + "|".join(re.escape(k) for k in short_kws) + r")\b")
        if short_kws
        else None
    )
    return _RegionRule(category=category, label=label, short_regex=short_re, long_keywords=long_kws)


_REGION_RULES: Tuple[_RegionRule, ...] = (
    _build_region_rule("russia", "🇷🇺 Россия", RUSSIA_KEYWORDS),
    _build_region_rule("cis_kz", "🇰🇿 СНГ и Казахстан (без РФ)", CIS_KEYWORDS),
    _build_region_rule("europe", "🇪🇺 Европа", EUROPE_KEYWORDS),
    _build_region_rule("asia", "🌏 Азия", ASIA_KEYWORDS),
    _build_region_rule("australia", "🇦🇺 Австралия & ANZ", AUSTRALIA_KEYWORDS),
    _build_region_rule("global", "🌐 Global Remote", GLOBAL_KEYWORDS, word_boundary_max_len=0),
)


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

    for rule in _REGION_RULES:
        if any(k in loc for k in rule.long_keywords):
            return rule.category, rule.label
        if rule.short_regex is not None and rule.short_regex.search(loc):
            return rule.category, rule.label

    return "other", "📍 Другое"
