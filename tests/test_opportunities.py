from pmw.opportunities import MIN_CODES, all_flags, cross_flags, payer_flags


def test_flags_run_on_the_fixture(con):
    flags = all_flags(con)
    assert all(f["status"] == "awaiting analyst approval" for f in flags)
    assert payer_flags(con) == []          # fixture has fewer than MIN_CODES codes per subcategory
    assert MIN_CODES == 10
    x = cross_flags(con)
    assert all(f["numbers"]["weighted_rate_index"] < 95 for f in x)
