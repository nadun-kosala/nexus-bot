import re
import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

from database.db_queries import get_semantic_knowledge_items
from nlp_utils import has_domain_keywords, is_semantically_relevant
from sentence_model import MODEL

SEMANTIC_THRESHOLD = 0.75

# Local Sri Lankan tourism context mapping used to boost semantic relevance.
TOURISM_CONTEXT_MAP = {
    "sigiriya": "Ancient Fortress",
    "sigiriya rock": "Ancient Fortress",
    "lion rock": "Ancient Fortress",
    "nine arch bridge": "Train Station/Architecture",
    "ella": "Hill Country Town",
    "dalada maligawa": "Temple",
    "temple of the sacred tooth": "Temple",
    "tooth relic temple": "Temple",
    "kandy perahera": "Cultural Pageant",
    "esala perahera": "Cultural Pageant",
    "perahera": "Cultural Pageant",
    "galle fort": "Fortress",
    "yala national park": "National Park",
    "yala safari": "Wildlife Safari",
    "nuwara eliya": "Tea Country",
    "mirissa": "Beach Town",
    "arugam bay": "Surf Destination",
}

_SORTED_TOURISM_CONTEXT_MAP = sorted(
    TOURISM_CONTEXT_MAP.items(),
    key=lambda item: len(item[0].split()),
    reverse=True,
)


def _append_tourism_context(query: str) -> str:
    """Append local tourism category context to the query when a known landmark is present."""
    lower_query = query.lower()
    matched_categories = []

    for phrase, category in _SORTED_TOURISM_CONTEXT_MAP:
        if re.search(rf"\b{re.escape(phrase)}\b", lower_query, flags=re.IGNORECASE):
            matched_categories.append(category)

    if not matched_categories:
        return query

    matched_categories = list(dict.fromkeys(matched_categories))
    return f"{query} {' '.join(matched_categories)}"


def get_semantic_match(user_query: str) -> str | None:
    """Return the best semantic answer for a user query if similarity is high enough."""
    rows = get_semantic_knowledge_items()
    if not rows:
        return None

    questions, answers = zip(*rows)
    boosted_query = _append_tourism_context(user_query)

    try:
        query_embedding = MODEL.encode(boosted_query, convert_to_numpy=True)
        question_embeddings = MODEL.encode(list(questions), convert_to_numpy=True)
    except Exception as exc:
        print(f"[semantic_handler] Encoding error: {exc}")
        return None

    similarities = cosine_similarity(query_embedding.reshape(1, -1), question_embeddings)[0]
    best_idx = int(np.argmax(similarities))
    best_score = float(similarities[best_idx])

    if best_score >= SEMANTIC_THRESHOLD:
        return answers[best_idx]

    return None


def validate_context(user_query: str) -> bool:
    """Allow self-learning only if the query is within Sri Lanka tourism context."""
    return bool(
        is_semantically_relevant(user_query)
        or has_domain_keywords(user_query)
    )
