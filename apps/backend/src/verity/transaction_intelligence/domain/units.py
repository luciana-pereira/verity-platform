"""Conversão exata de unidade mínima para unidade de exibição, só com inteiros (sem `float`)."""
from verity.transaction_intelligence.domain.model import UINT256_MAX

MAX_DECIMALS = 77  # 10**77 < 2**256 < 10**78


def format_units(amount: int, decimals: int) -> str:
    """`1500000000000000000`, 18 → `"1.5"`. Ponto como separador decimal, sem agrupamento e sem
    arredondamento; a interface localiza a exibição."""
    if isinstance(amount, bool) or not isinstance(amount, int) or not 0 <= amount <= UINT256_MAX:
        raise ValueError("amount must be an integer between 0 and 2**256 - 1")
    if isinstance(decimals, bool) or not isinstance(decimals, int) \
            or not 0 <= decimals <= MAX_DECIMALS:
        raise ValueError("decimals must be an integer between 0 and 77")
    if decimals == 0:
        return str(amount)
    whole, fraction = divmod(amount, 10**decimals)
    digits = str(fraction).rjust(decimals, "0").rstrip("0")
    return f"{whole}.{digits}" if digits else str(whole)
