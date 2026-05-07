from sentence_transformers import SentenceTransformer

# Shared sentence-transformers model loaded once at startup.
MODEL = SentenceTransformer("all-MiniLM-L6-v2")
