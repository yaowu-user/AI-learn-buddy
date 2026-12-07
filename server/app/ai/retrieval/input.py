from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

_URL_PREFIXES = ("http://", "https://")
_UNSAFE_SCHEME = re.compile(r"^(javascript|data|file|ftp|ws|wss):", re.IGNORECASE)
_PRIVATE_HOSTNAMES = {"localhost", "0.0.0.0", "::1"}
_PRIVATE_SUFFIXES = (".localhost", ".local", ".internal", ".lan")
_CJK_PATTERN = re.compile(r"[\u4e00-\u9fff]")


class InvalidInputError(ValueError):
    """用户输入了不支持的链接（非法协议或内网地址）。"""


@dataclass
class InputInfo:
    input_type: str  # keyword | url
    source_url: str | None = None
    topic: str = ""


@dataclass
class LocaleInfo:
    code: str = "global"  # zh-CN / en-US / en-GB / ja-JP / global
    language: str = ""
    country: str | None = None

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "language": self.language,
            "country": self.country,
        }


@dataclass
class RetrievalPlan:
    input_type: str
    locale: LocaleInfo
    goal: str
    source_url: str | None = None
    preferred_tools: list[str] = field(default_factory=list)
    search_depth: str = "basic"
    country: str | None = None
    language: str = ""
    complex_topic: bool = False

    def to_dict(self) -> dict:
        return {
            "input_type": self.input_type,
            "locale": self.locale.code,
            "goal": self.goal,
            "source_url": self.source_url,
            "preferred_tools": list(self.preferred_tools),
            "search_depth": self.search_depth,
            "country": self.country,
            "language": self.language,
            "complex_topic": self.complex_topic,
        }


def _host_is_private(hostname: str) -> bool:
    host = hostname.strip().strip("[]").lower().rstrip(".")
    if not host:
        return True
    if host in _PRIVATE_HOSTNAMES:
        return True
    if any(host.endswith(suffix) for suffix in _PRIVATE_SUFFIXES):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # 域名不做 DNS 解析，交由 Tavily 侧抓取；字面量内网地址必须拒绝
        return False
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
    )


def validate_url(url: str) -> str:
    """只允许 http/https，拒绝内网与本机地址。返回规范化后的链接。"""
    text = (url or "").strip()
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        raise InvalidInputError("只支持 http 或 https 链接")
    if not parsed.hostname:
        raise InvalidInputError("链接缺少有效域名")
    if parsed.username or parsed.password:
        raise InvalidInputError("链接不能包含账号密码")
    if _host_is_private(parsed.hostname):
        raise InvalidInputError("不支持本机或内网地址")
    return text


def classify_input(topic: str) -> InputInfo:
    """识别关键词与网页链接；链接必须以 http(s) 开头并通过安全校验。"""
    text = (topic or "").strip()
    lowered = text.lower()
    if lowered.startswith(_URL_PREFIXES):
        return InputInfo(input_type="url", source_url=validate_url(text), topic=text)
    if "://" in text or _UNSAFE_SCHEME.match(lowered):
        raise InvalidInputError("只支持 http 或 https 链接")
    return InputInfo(input_type="keyword", topic=text)


def _parse_accept_language(value: str | None) -> list[str]:
    if not value:
        return []
    items: list[tuple[float, int, str]] = []
    for index, part in enumerate(value.split(",")):
        piece = part.strip()
        if not piece:
            continue
        quality = 1.0
        if ";" in piece:
            tag, *params = piece.split(";")
            piece = tag.strip()
            for param in params:
                param = param.strip()
                if param.startswith("q="):
                    try:
                        quality = float(param[2:])
                    except ValueError:
                        quality = 0.0
        if piece:
            items.append((quality, index, piece))
    items.sort(key=lambda item: (-item[0], item[1]))
    return [tag for _quality, _index, tag in items]


def _locale_from_tag(tag: str) -> LocaleInfo | None:
    normalized = (tag or "").replace("_", "-").strip()
    lowered = normalized.lower()
    if not lowered:
        return None
    if lowered.startswith("zh"):
        if "tw" in lowered or "hk" in lowered or "hant" in lowered:
            return LocaleInfo(code="zh-CN", language="zh", country="china")
        return LocaleInfo(code="zh-CN", language="zh", country="china")
    if lowered.startswith("en-gb"):
        return LocaleInfo(code="en-GB", language="en", country="united_kingdom")
    if lowered.startswith("en"):
        return LocaleInfo(code="en-US", language="en", country="united_states")
    if lowered.startswith("ja"):
        return LocaleInfo(code="ja-JP", language="ja", country="japan")
    return None


def resolve_locale(
    accept_language: str | None = None,
    client_locale: str | None = None,
) -> LocaleInfo:
    """客户端显式 locale 优先，其次 Accept-Language，最后按全球范围处理。"""
    for tag in (client_locale, *_parse_accept_language(accept_language)):
        locale = _locale_from_tag(tag or "")
        if locale is not None:
            return locale
    return LocaleInfo()


def _has_cjk(text: str) -> bool:
    return bool(_CJK_PATTERN.search(text))


def _looks_complex(topic: str) -> bool:
    text = topic.strip()
    if len(text) > 24:
        return True
    if re.search(r"\d", text) and re.search(r"[A-Za-z]", text):
        return True
    # 纯英文/缩写主题通常较新或存在歧义，走深度搜索；中文主题优先轻量搜索
    if not _has_cjk(text) and re.search(r"[A-Za-z]", text):
        return True
    return False


def plan_retrieval(
    *,
    input_type: str,
    topic: str,
    locale: LocaleInfo,
    source_url: str | None = None,
) -> RetrievalPlan:
    """根据输入类型、主题语言与复杂度生成检索计划（供 Agent 参考与落库）。"""
    chinese_topic = _has_cjk(topic)
    if chinese_topic:
        language = "zh"
        country = "china"
    elif locale.language == "en":
        language = "en"
        country = locale.country
    elif locale.language:
        language = locale.language
        country = locale.country
    else:
        language = "en" if re.search(r"[A-Za-z]", topic) else ""
        country = None

    complex_topic = _looks_complex(topic)
    if input_type == "url":
        return RetrievalPlan(
            input_type="url",
            locale=locale,
            goal="读取网页全文并补充必要检索",
            source_url=source_url,
            preferred_tools=["tavily_extract", "tavily_search_quick"],
            search_depth="basic",
            country=country,
            language=language,
            complex_topic=complex_topic,
        )
    return RetrievalPlan(
        input_type="keyword",
        locale=locale,
        goal="按主题复杂度检索可靠资料",
        source_url=None,
        preferred_tools=(
            ["tavily_search_deep"]
            if complex_topic
            else ["tavily_search_quick", "tavily_search_local"]
        ),
        search_depth="advanced" if complex_topic else "basic",
        country=country,
        language=language,
        complex_topic=complex_topic,
    )
