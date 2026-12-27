from app import split_shares, xlm
def test_split_exact():
    assert split_shares(300_000_000, 3) == [100_000_000]*3
    s = split_shares(100, 3); assert s == [34,33,33] and sum(s)==100
    s = split_shares(10_000_001, 3); assert sum(s)==10_000_001
def test_xlm():
    assert xlm(10_000_000)=="1" and xlm(1)=="0.0000001"
