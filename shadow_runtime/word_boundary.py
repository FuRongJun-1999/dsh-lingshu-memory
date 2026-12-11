"""Optional word boundaries for the adapter's explicit words mode (#72 G)."""
from functools import lru_cache
import re

# Match the existing posting alphabet. Keep a query's Han runs intact.
_RUN = re.compile(r"[a-z0-9_]+|[\u3400-\u9fff]+")


@lru_cache(maxsize=1)
def tokenizer():
    """Cache only a private dictionary. Never read a shared temporary model."""
    try:
        import jieba
    except ImportError:
        raise ValueError("INVALID_ARGUMENT: words mode requires the word-search extra") from None
    engine = jieba.Tokenizer()
    # The pinned tokenizer's initialize() reads and writes a shared marshal
    # cache. Build only its in-memory prefix dictionary from package data.
    with engine.get_dict_file() as source:
        engine.FREQ, engine.total = engine.gen_pfdict(source)
    engine.initialized = True
    return engine


def word_filter(query):
    """Require each query run as a complete dictionary term or delimited run."""
    required = frozenset(_RUN.findall(query.lower()))
    if not required:
        raise ValueError("INVALID_ARGUMENT: words mode requires Han or ASCII terms")
    engine = tokenizer()

    def matches(body):
        missing = set(required)
        for run in _RUN.findall(body.lower()):
            missing.discard(run)
            if missing and not run.isascii():
                missing.difference_update(engine.cut_for_search(run, HMM=False))
            if not missing:
                return True
        return False

    return matches
