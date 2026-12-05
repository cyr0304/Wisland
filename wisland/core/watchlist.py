"""腾讯行情代码，按 A 股、港股、美股排列。"""

DEFAULT_WATCHLIST = [
    "sh000001", "sz399001", "sz399006", "sz399673", "sh000688", "sh000698",
    "sz300308", "sh600487", "sz300502", "sz300394", "sh688256", "sh688981",
    "sz002371", "sh601138", "sz300750", "sh688041",
    "hk00700", "hk09988", "hk03690", "hk09618", "hk01024", "hk09888",
    "hk09999", "hk01810", "hk09626",
    "usNVDA", "usANT", "usTSLA", "usGOOGL", "usMSFT", "usAMZN", "usMETA",
    "usAVGO", "usAMD", "usAAPL", "usARM", "usPLTR", "usQQQ",
]


def migrate_watchlist(entries: list) -> list:
    existing = {code.strip().lower().split(".", 1)[0] for code in entries if isinstance(code, str)}
    return [*entries, *(code for code in DEFAULT_WATCHLIST if code.lower() not in existing)]
