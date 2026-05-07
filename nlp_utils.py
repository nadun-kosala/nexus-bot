import re
from sklearn.metrics.pairwise import cosine_similarity

from sentence_model import MODEL

SRI_LANKA_TOURISM_MAP = {
    # Accommodation-related synonyms
    "bungalow": "accommodation",
    "bungalows": "accommodation",
    "homestay": "accommodation",
    "homestays": "accommodation",
    "rest house": "accommodation",
    "rest houses": "accommodation",
    "guest house": "accommodation",
    "guest houses": "accommodation",
    "inn": "accommodation",
    "inns": "accommodation",
    "villa": "accommodation",
    "villas": "accommodation",
    "resort": "accommodation",
    "resorts": "accommodation",

    # Food-related synonyms
    "kottu": "food",
    "kottu roti": "food",
    "hopper": "food",
    "hoppers": "food",
    "appa": "food",
    "rice and curry": "food",
    "rice & curry": "food",
    "string hopper": "food",
    "string hoppers": "food",
    "pol sambol": "food",
    "lamprais": "food",
    "egg hopper": "food",
    "egg hoppers": "food",

    # Cultural event synonyms
    "kandy perahera": "cultural_event",
    "esala perahera": "cultural_event",
    "perahera": "cultural_event",
    "cultural pageant": "cultural_event",
    "religious procession": "cultural_event",
    "temple festival": "cultural_event",
    "festival procession": "cultural_event",

    # Transport-related synonyms
    "tuk-tuk": "transport",
    "tuk tuk": "transport",
    "three-wheeler": "transport",
    "three wheeler": "transport",
    "three wheeled": "transport",
    "rickshaw": "transport",
    "auto rickshaw": "transport",
    "train": "transport",
    "trains": "transport",
    "bus": "transport",
    "buses": "transport",

    # Place or attraction shorthand
    "sigiriya rock": "sigiriya",
    "lion rock": "sigiriya",
    "nine arch bridge": "ella",
    "sacred tooth temple": "kandy temple",
    "tooth relic temple": "kandy temple",
    "yala safari": "yala safari",
    "galle fort": "galle fort",
}

# Sort longer phrases first so multi-word synonyms are replaced before shorter ones.
_SORTED_ENTITY_PATTERNS = sorted(
    SRI_LANKA_TOURISM_MAP.items(),
    key=lambda item: len(item[0].split()),
    reverse=True,
)

DOMAIN_DESCRIPTION = (
    "Sri Lanka tourism, travel packages, sightseeing, hotel bookings, local attractions, "
    "tour itineraries, wildlife safaris, cultural sites, beach resorts, hill country travel, "
    "and travel logistics."
)
CORE_KEYWORDS = [
    "sri lanka",
    "ceylon",
    "tour",
    "tourism",
    "visit",
    "hotel",
    "booking",
    "travel",
    "price",
    "package",
    "sigiriya",
    "ella",
    "kandy",
    "galle",
    "beach",
    "safari",
    "hill",
    "temple",
    "wildlife",
    "itinerary",
    "train",
    "tuk-tuk",
    "tuktuk",
    "homestay",
    "bungalow",
    "perahera",
    "food",
    "curry",
    "tea",
    "resort",
    "airport",
    "visa",
    "local transport",
]

DOMAIN_EMBEDDING = MODEL.encode(DOMAIN_DESCRIPTION, convert_to_numpy=True)


def normalize_entities(text: str) -> str:
    """Replace known Sri Lanka tourism synonyms with base terms for intent matching."""
    if not text:
        return text

    normalized = text.lower()

    for phrase, base_term in _SORTED_ENTITY_PATTERNS:
        pattern = rf"\b{re.escape(phrase)}\b"
        normalized = re.sub(pattern, base_term, normalized, flags=re.IGNORECASE)

    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9\s]", " ", text.lower()).strip()


def is_semantically_relevant(user_query: str) -> bool:
    if not user_query or not user_query.strip():
        return False

    query_embedding = MODEL.encode(user_query, convert_to_numpy=True)
    similarity = cosine_similarity(
        query_embedding.reshape(1, -1), DOMAIN_EMBEDDING.reshape(1, -1)
    )[0][0]
    return similarity >= 0.35


def has_domain_keywords(user_query: str) -> bool:
    normalized = _normalize_text(user_query)
    for keyword in CORE_KEYWORDS:
        if keyword in normalized:
            return True
    return False
