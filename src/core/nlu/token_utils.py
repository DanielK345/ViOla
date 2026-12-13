"""Token-sequence helpers shared by route extraction and change detection."""

from __future__ import annotations

import unicodedata

_TRAILING_CONNECTOR_TOKEN_SEQUENCES = (
    ("và", "sau", "đó"),
    ("sau", "đó"),
    ("và", "rồi"),
    ("rồi",),
    ("và",),
)


_TRAILING_ACTION_TOKEN_PREFIXES = (
    ("gọi", "cho", "tôi"),
    ("gọi", "giúp", "tôi"),
    ("gọi", "lại", "cho", "tôi"),
    ("nhắn", "cho", "tôi"),
    ("nhắn", "giúp", "tôi"),
    ("nhắn", "biển", "số"),
    ("báo", "cho", "tôi"),
    ("báo", "lại", "cho", "tôi"),
    ("liên", "hệ", "với", "tôi"),
    ("đặt", "xe"),
    ("đặt", "chuyến"),
    ("xác", "nhận", "chuyến"),
    ("xác", "nhận", "giúp", "tôi"),
    ("tính", "giá"),
    ("ước", "tính", "giá"),
    ("cho", "tôi", "biết"),
    ("giúp", "tôi"),
    ("giúp", "mình"),
    ("nói", "lại"),
    ("đọc", "lại"),
)


_TRAILING_POLITE_SUFFIX_TOKEN_SEQUENCES = (
    ("được", "không"),
    ("giúp", "tôi"),
    ("giúp", "mình"),
    ("nhé",),
    ("nha",),
    ("ạ",),
)


_TRAILING_REMARK_TOKEN_PREFIXES = (
    ("nhưng",),
    ("tuy", "nhiên"),
    ("tiện", "thể"),
    ("ngoài", "ra"),
    ("tôi", "muốn"),
    ("tôi", "cần"),
    ("tôi", "đang"),
    ("mình", "muốn"),
    ("mình", "cần"),
    ("bạn", "hãy"),
    ("bạn", "gọi"),
    ("trời", "đang"),
    ("trời", "mưa"),
)


_MAX_CHANGE_ENTITY_CHARS = 200


_MAX_CHANGE_ENTITY_TOKENS = 24


def _tokens_start_with(
    tokens: tuple[str, ...],
    start: int,
    prefix: tuple[str, ...],
) -> bool:
    return tokens[start : start + len(prefix)] == prefix


def _tokens_start_with_any(
    tokens: tuple[str, ...],
    start: int,
    prefixes: tuple[tuple[str, ...], ...],
) -> bool:
    return any(_tokens_start_with(tokens, start, prefix) for prefix in prefixes)


def _trim_trailing_non_entity_clause(value: str) -> str:
    """Extract one bounded entity span with a single token scan."""

    entity = " ".join(unicodedata.normalize("NFC", value).split()).strip(" ,.!?;:")
    sentence_end = next(
        (index for index, character in enumerate(entity) if character in ".!?;"),
        len(entity),
    )
    raw_tokens = entity[:sentence_end].rstrip(" ,").split()
    folded_tokens = tuple(token.casefold().strip(" ,:") for token in raw_tokens)
    cut_at = len(raw_tokens)

    for index in range(len(folded_tokens)):
        if index > 0 and _tokens_start_with_any(
            folded_tokens,
            index,
            _TRAILING_REMARK_TOKEN_PREFIXES,
        ):
            cut_at = index
            break
        if raw_tokens[index].endswith(",") and _tokens_start_with_any(
            folded_tokens,
            index + 1,
            _TRAILING_ACTION_TOKEN_PREFIXES,
        ):
            cut_at = index + 1
            break
        connector_length = next(
            (
                len(connector)
                for connector in _TRAILING_CONNECTOR_TOKEN_SEQUENCES
                if _tokens_start_with(folded_tokens, index, connector)
            ),
            None,
        )
        if connector_length is not None and _tokens_start_with_any(
            folded_tokens,
            index + connector_length,
            _TRAILING_ACTION_TOKEN_PREFIXES,
        ):
            cut_at = index
            break

    raw_tokens = raw_tokens[:cut_at]
    folded_tokens = folded_tokens[:cut_at]
    while folded_tokens:
        suffix_length = next(
            (
                len(suffix)
                for suffix in _TRAILING_POLITE_SUFFIX_TOKEN_SEQUENCES
                if len(folded_tokens) >= len(suffix) and folded_tokens[-len(suffix) :] == suffix
            ),
            None,
        )
        if suffix_length is None:
            break
        raw_tokens = raw_tokens[:-suffix_length]
        folded_tokens = folded_tokens[:-suffix_length]

    entity = " ".join(raw_tokens).strip(" ,")
    if len(entity) > _MAX_CHANGE_ENTITY_CHARS or len(raw_tokens) > _MAX_CHANGE_ENTITY_TOKENS:
        return ""
    return entity


def _find_token_sequence(
    tokens: tuple[str, ...],
    sequences: tuple[tuple[str, ...], ...],
    *,
    start: int = 0,
) -> tuple[int, tuple[str, ...]] | None:
    return next(
        (
            (index, sequence)
            for index in range(start, len(tokens))
            for sequence in sequences
            if _tokens_start_with(tokens, index, sequence)
        ),
        None,
    )
