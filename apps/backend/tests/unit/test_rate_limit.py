"""Limitador por janela deslizante e identificação do cliente (P-TR-11, SC-15)."""

import pytest
from starlette.types import Scope

from tests.support import FixedClock
from verity.shared.infrastructure.http_security import client_identity
from verity.shared.infrastructure.rate_limit import SlidingWindowRateLimiter


def test_allows_up_to_the_limit_then_blocks_with_the_time_to_wait(clock: FixedClock) -> None:
    limiter = SlidingWindowRateLimiter(clock, limit=3)
    decisions = [limiter.check("a") for _ in range(3)]
    assert [d.allowed for d in decisions] == [True, True, True]
    assert [d.remaining for d in decisions] == [2, 1, 0]
    clock.advance(10)
    blocked = limiter.check("a")
    assert not blocked.allowed and blocked.remaining == 0 and blocked.limit == 3
    assert blocked.retry_after_seconds == 50  # a primeira chamada sai da janela em 60 s


def test_the_window_slides_instead_of_resetting_all_at_once(clock: FixedClock) -> None:
    limiter = SlidingWindowRateLimiter(clock, limit=2)
    assert limiter.check("a").allowed  # t = 0
    clock.advance(30)
    assert limiter.check("a").allowed  # t = 30
    assert not limiter.check("a").allowed
    clock.advance(31)  # t = 61: só a de t = 0 saiu da janela
    assert limiter.check("a").allowed
    assert not limiter.check("a").allowed


def test_refused_attempts_do_not_extend_the_block(clock: FixedClock) -> None:
    limiter = SlidingWindowRateLimiter(clock, limit=1)
    assert limiter.check("a").allowed
    for _ in range(20):
        clock.advance(2)
        assert not limiter.check("a").allowed  # insistir não prolonga o bloqueio
    clock.advance(21)  # 61 s depois do único evento registrado
    assert limiter.check("a").allowed


def test_clients_are_independent(clock: FixedClock) -> None:
    limiter = SlidingWindowRateLimiter(clock, limit=1)
    assert limiter.check("a").allowed
    assert not limiter.check("a").allowed
    assert limiter.check("b").allowed


def test_memory_is_bounded_and_drops_the_least_recently_active(clock: FixedClock) -> None:
    limiter = SlidingWindowRateLimiter(clock, limit=1, max_keys=3)
    for key in ("a", "b", "c"):
        limiter.check(key)
    limiter.check("a")  # "a" fica como a mais recente (e continua bloqueada)
    limiter.check("d")  # excede o teto: descarta "b", a menos recente
    assert limiter.tracked_keys() == 3
    assert not limiter.check("a").allowed  # mantida
    assert limiter.check("b").allowed  # foi descartada, recomeça do zero


@pytest.mark.parametrize("kwargs", [{"limit": 0}, {"limit": 1, "window_seconds": 0},
                                    {"limit": 1, "max_keys": 0}])
def test_invalid_parameters_are_rejected(clock: FixedClock, kwargs: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="positive"):
        SlidingWindowRateLimiter(clock, **kwargs)


def _scope(peer: str | None, *forwarded: str) -> Scope:
    return {"client": (peer, 5000) if peer else None,
            "headers": [(b"x-forwarded-for", value.encode()) for value in forwarded]}


def test_without_a_trusted_proxy_the_forwarded_header_is_ignored() -> None:
    assert client_identity(_scope("10.0.0.1", "1.1.1.1, 2.2.2.2"), 0) == "10.0.0.1"
    assert client_identity(_scope(None), 0) == "unknown"


def test_with_trusted_proxies_the_address_is_counted_from_the_right() -> None:
    header = "6.6.6.6, 1.1.1.1, 2.2.2.2"  # 6.6.6.6 foi escrito pelo cliente
    assert client_identity(_scope("10.0.0.1", header), 1) == "2.2.2.2"
    assert client_identity(_scope("10.0.0.1", header), 2) == "1.1.1.1"
    assert client_identity(_scope("10.0.0.1", "1.1.1.1", "2.2.2.2"), 1) == "2.2.2.2"  # 2 linhas


def test_missing_or_malformed_forwarded_data_falls_back_to_the_peer() -> None:
    assert client_identity(_scope("10.0.0.1"), 1) == "10.0.0.1"
    assert client_identity(_scope("10.0.0.1", "1.1.1.1"), 2) == "10.0.0.1"
    assert client_identity(_scope("10.0.0.1", "not-an-ip"), 1) == "10.0.0.1"
    assert client_identity(_scope("10.0.0.1", ", ,"), 1) == "10.0.0.1"


def test_ipv6_is_grouped_by_prefix_and_ipv4_mapped_becomes_ipv4() -> None:
    first = client_identity(_scope("10.0.0.1", "2001:db8:1:2:aaaa::1"), 1)
    second = client_identity(_scope("10.0.0.1", "2001:db8:1:2:bbbb::9"), 1)
    other = client_identity(_scope("10.0.0.1", "2001:db8:1:3::1"), 1)
    assert first == second == "2001:db8:1:2::/64"
    assert other != first
    assert client_identity(_scope("10.0.0.1", "::ffff:203.0.113.7"), 1) == "203.0.113.7"


# ------------------------------------------------ borda confiável: Cloudflare à frente do Render

# Formato observado no Render (D-HTTP-2): "cliente, Cloudflare, proxy interno".
_RENDER_XFF = "203.0.113.7, 172.71.195.88, 10.226.252.196"


def _edge_scope(*headers: tuple[str, str], peer: str = "10.226.252.196") -> Scope:
    return {"client": (peer, 5000),
            "headers": [(name.encode(), value.encode()) for name, value in headers]}


def test_the_edge_header_identifies_the_client() -> None:
    scope = _edge_scope(("cf-connecting-ip", "203.0.113.7"), ("x-forwarded-for", _RENDER_XFF))
    assert client_identity(scope, 3, "cf-connecting-ip") == "203.0.113.7"
    assert client_identity(scope, 1, "cf-connecting-ip") == "203.0.113.7"  # salto ignorado


def test_without_the_edge_header_the_last_hop_is_the_internal_proxy() -> None:
    # Causa da falha em produção: com 1 salto, a identidade era o proxy interno da conexão.
    scope = _edge_scope(("x-forwarded-for", _RENDER_XFF))
    assert client_identity(scope, 1) == "10.226.252.196"
    assert client_identity(scope, 3) == "203.0.113.7"


def test_a_forged_left_side_does_not_change_the_edge_identity() -> None:
    forged = "198.51.100.9, " + _RENDER_XFF  # o Cloudflare só acrescenta ao que o cliente mandou
    scope = _edge_scope(("cf-connecting-ip", "203.0.113.7"), ("x-forwarded-for", forged))
    assert client_identity(scope, 3, "cf-connecting-ip") == "203.0.113.7"
    assert client_identity(_edge_scope(("x-forwarded-for", forged)), 3) == "203.0.113.7"


@pytest.mark.parametrize("headers", [
    (),                                                              # ausente
    (("cf-connecting-ip", "not-an-ip"),),                            # inválido
    (("cf-connecting-ip", "203.0.113.7, 198.51.100.9"),),            # lista
    (("cf-connecting-ip", "203.0.113.7"), ("cf-connecting-ip", "198.51.100.9")),  # repetido
])
def test_a_missing_or_malformed_edge_header_falls_back(
    headers: tuple[tuple[str, str], ...],
) -> None:
    scope = _edge_scope(*headers, ("x-forwarded-for", _RENDER_XFF))
    assert client_identity(scope, 3, "cf-connecting-ip") == "203.0.113.7"
    assert client_identity(_edge_scope(*headers), 0, "cf-connecting-ip") == "10.226.252.196"


def test_the_edge_header_groups_ipv6_and_unmaps_ipv4() -> None:
    first = _edge_scope(("cf-connecting-ip", "2001:db8:1:2:aaaa::1"))
    second = _edge_scope(("cf-connecting-ip", "2001:db8:1:2:bbbb::9"))
    assert client_identity(first, 0, "cf-connecting-ip") == "2001:db8:1:2::/64"
    assert client_identity(second, 0, "cf-connecting-ip") == "2001:db8:1:2::/64"
    mapped = _edge_scope(("true-client-ip", "::ffff:203.0.113.7"))
    assert client_identity(mapped, 0, "true-client-ip") == "203.0.113.7"


def test_only_the_closed_set_of_edge_headers_is_accepted() -> None:
    scope = _edge_scope(("x-real-ip", "203.0.113.7"))
    with pytest.raises(ValueError, match="unsupported client IP header"):
        client_identity(scope, 0, "x-real-ip")
