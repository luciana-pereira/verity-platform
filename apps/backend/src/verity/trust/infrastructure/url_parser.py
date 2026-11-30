"""Adaptador WHATWG URL com `ada-url` (Q-DEP-4). Sem rede: só análise de texto."""

import ada_url

from verity.trust.domain.ports import ParsedUrl, UrlParseError


class AdaUrlParser:
    def parse(self, text: str) -> ParsedUrl:
        try:
            url = ada_url.URL(text)
        except ValueError as error:
            raise UrlParseError("invalid URL") from error
        return ParsedUrl(
            scheme=url.protocol.removesuffix(":"),
            username=url.username,
            password=url.password,
            hostname=url.hostname,
            port=url.port,
            is_ip=url.host_type in (ada_url.HostType.IPV4, ada_url.HostType.IPV6),
        )

    def to_unicode(self, host: str) -> str:
        return str(ada_url.idna_to_unicode(host))
