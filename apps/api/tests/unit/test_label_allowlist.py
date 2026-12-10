from app.integrations.koha.labels import (
    ITEM_FILTER_FIELDS,
    ITEM_SEARCH_FIELDS,
    ITEM_SORT_FIELDS,
    RECORDED_ITEM_KEYS,
)


def test_allowlist_is_a_subset_of_recorded_keys():
    used = set(ITEM_SEARCH_FIELDS) | set(ITEM_FILTER_FIELDS) | set(ITEM_SORT_FIELDS)
    mapped = (used - {"collection"}) | (
        {"collection_code"} if "collection" in used else set()
    )
    assert mapped <= set(RECORDED_ITEM_KEYS)
    assert "ccode" not in ITEM_FILTER_FIELDS or "ccode" in RECORDED_ITEM_KEYS