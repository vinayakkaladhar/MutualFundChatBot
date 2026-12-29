"""Decides how to handle a question, using rules only.

Rules run in the order set in docs/edge-case.md: advice, performance, out of scope, several
schemes, unclear scheme, then facts. Personal data is checked before a question gets here.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import Registry
from mf_faq.ingest.scheme_page import CORE_FIELDS
from mf_faq.text import to_words

Kind = Literal[
    "empty",
    "help",
    "advisory",
    "performance",
    "out_of_scope",
    "plan_not_covered",
    "procedure",
    "definition",
    "multi_scheme",
    "unclear_scheme",
    "unclear_silver",
    "fact",
    "not_found",
    "unclear_topic",
]


@dataclass(frozen=True)
class Route:
    kind: Kind
    scheme_id: str | None = None
    fields: tuple[str, ...] = ()
    # True when the question also asks for something the sources do not cover.
    partial: bool = False
    # False when a fact question has other words in it, which could be a request for advice.
    plain: bool = True

    @property
    def needs_llm(self) -> bool:
        """The model is only used once the scheme is known, so it sees one scheme's facts."""
        if self.scheme_id is None:
            return False
        return self.kind in ("unclear_topic", "not_found") or (
            self.kind == "fact" and not self.plain
        )


class Aliases(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schemes: dict[str, list[str]]
    silver_unclear: list[str]
    index_names: list[str]
    not_covered: list[str]
    other_amcs: list[str]


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{pattern})" for pattern in patterns))


_ACT = r"(?:buy|sell|invest|hold|redeem|exit|switch|withdraw|enter|purchase)"

_ADVICE = _any(
    r"\bshould (?:i|we|my|one|he|she|they|you|someone|it|this|that)\b",
    r"\bshall (?:i|we)\b",
    r"\bwould (?:you|u)\b|\b(?:what|how) do (?:you|u) (?:think|feel)\b",
    r"\b(?:thoughts|views?|take) on\b|\b(?:convince|trust\w*|bullish|bearish)\b",
    r"\bmakes? sense\b|\bsounds? (?:ok|okay|fine)\b|\b(?:any|some)thing wrong\b",
    r"\b(?:is|are|was) (?:he|she|they) (?:right|correct|wrong)\b|\bwhat to do with\b",
    r"\b(?:someone )?like me\b",
    r"(?<!how )\bdo i (?:add|pull|stay|wait|keep|take|move|go|sell|buy|hold|exit|redeem)\b",
    r"\bcan i put (?:all )?(?:my|our)\b|\bof my (?:portfolio|savings|salary|income|money)\b",
    r"\b(?:funds?|schemes?) enough\b|\bfirst timers?\b",
    r"\bseems? (?:\w+ )?(?:high|low|risky|costly)\b",
    rf"^{_ACT}\b(?!.*\b(?:loads?|charges?|fees?|penalty)\b).*\b(?:now|today)\b",
    r"\b(?:good|bad|best|better|worst|worse|ideal|wise|smart|sensible|safe|safer|safest)\b",
    r"\b(?:recommend\w*|suggest\w*|advi[sc]e\w*|advis\w+|opinion|favou?rite|prefer\w*)\b",
    r"\b(?:suit|suits|suited|suitable|fits?|avoid|worthwhile|overpriced|expensive|cheap)\b",
    r"\bworth (?:it|buying|investing|holding|my|the)\b",
    r"\bdo you (?:think|like|feel)\b|\bwhat do you think\b",
    r"\b(?:right|proper|correct) (?:time|fund|choice|one|scheme|for)\b",
    r"\b(?:beginners?|newbie|new to invest\w*|first time investor)\b|\bgo for\b",
    r"\b(?:regret\w*|agree|no brainer|pros and cons|pros|cons|(?:dis)?advantages?|drawbacks?)\b",
    r"\brate (?:this|it|these|my|the|hdfc)\b|\bout of (?:5|10|five|ten)\b",
    r"\bguide (?:me|us|which)\b",
    rf"\bwhether (?:to|i|he|she|they|we)\b|\bwhen (?:to|can i best) {_ACT}\b",
    r"(?<!to )\b(?:buy|sell|hold|invest) (?:or\b|\?)|(?<!to )\b(?:buy|sell|hold)$",
    r"\bhow much (?:to|must i|do i need to) (?:invest|put)\b",
    r"\b(?:split|allocat\w*|diversif\w*|divide|distribute)\b",
    r"\b(?:choose|pick|select)\b|\bwhere (?:to|do i|can i) (?:put|invest)\b",
    r"\bfor (?:my|a|our) (?:\w+ )?(?:retirement|child|children|kids?|son|daughter|goals?|future"
    r"|wedding|house|parents?|mother|father|wife|husband)\b",
    r"\blose (?:my |all |any )?(?:my )?money\b|\bguarantee\w*\b",
    r"\btoo (?:high|low|much|risky|costly)\b",
    r"\bis (?:a |an )?(?:\d|(?:the |its )?expense ratio).*\b(?:high|low|fair|reasonable|normal)\b",
    r"\b(?:stop|continue|pause) (?:my|the) sip or\b",
    # Hindi, in Latin letters and in Devanagari
    r"\b(?:karna|karni|karne|karu|lena|leni|bechna|kharidna|lagana|nikalna|rakhna) chahiye\b",
    r"\b(?:kar|daal|dal|laga|kharid|khareed|bech|rakh|nikal|chun)(?:u|un|oon)\b|\bmere liye\b",
    r"\bchaleg[ai]\b|\w*karu+n?\b|\b(?:le|nikal|bech|de|rakh|daal|dal) ?(?:lu|du)n?\b",
    r"\binvest kar(?:e|en)\b|\b(?:sahi|thik|theek) (?:hai|rahega|hoga)\b",
    r"\b(?:accha|acha|achha|achchha|behtar|badhiya)\b|\b(?:kaun ?sa|konsa) (?:fund|scheme)\b",
    r"(?:करना|करनी|लेना|लेनी|खरीदना|बेचना|लगाना) चाहिए|बेहतर|अच्छा|सलाह|सुरक्षित",
)
# Harmless phrases that would otherwise look like advice.
_NOT_ADVICE = _any(
    r"\b(?:what|how) should i (?:do )?(?:to )?(?=download|get|find|request|obtain|do to)",
    r"\bbest way to (?=download|get|find|request|obtain)",
    r"\bgood (?:morning|afternoon|evening|day)\b",
    r"\bbalanced advantage\b",
    r"\bsector allocation\b",
    # A comparison of past results is a performance question.
    r"\b(?:done|did|doing) better than\b",
)

_PERFORMANCE = _any(
    r"\breturns?\b",
    r"\b(?:out|under)?perform\w*\b",
    r"\b(?:cagr|xirr|irr|annuali[sz]ed|alpha|track record|rank\w*)\b",
    r"\b(?:profits?|profitable|gains?|gained|earn\w*|yield)\b",
    r"\b(?:grew|grow|grown|grows|growing|become|double|doubled|beat|beats|beaten)\b",
    r"\bgrowth (?:rate|of|in|over|since)\b",
    r"\b(?:gone|went|go|going) (?:up|down)\b|\b(?:risen|fallen|crash\w*)\b",
    r"\b(?:will|would|can) i (?:make|have)\b(?! to\b)|\bmake money\b",
    r"\b(?:giv\w+|got|gets?)\b(?! (?:cut|deducted|charged)\b)"
    r".*\b(?:percent|annually|per annum|yearly)\b",
    r"\bhow (?:has|have|is|are|did)\b.*\b(?:done|doing|do|did|fared)\b",
    r"\b(?:had|have) invested\b.*\b(?:back|ago|now|today)\b|\bproject(?:ed|ion|ions)\b",
    r"\b(?:done|did|doing) better than\b|\bgrowth percent\w*\b|\bdelivered\b",
    r"\bbe worth\b|\bworth (?:now|today)\b",
    r"\bkitna (?:banega|milega|upar|badha|gira)\b|\b(?:upar|neeche|niche) (?:gaya|gayi|jayega)\b",
    r"\bfuture value\b|\bmaturity (?:amount|value)\b|\bsip calculator\b",
)
# Harmless phrases that would otherwise look like performance.
_NOT_PERFORMANCE = _any(
    r"\btotal returns? index\b",
    r"\bperformance against (?:which|what) index\b",
    r"\bcan i make (?:an? )?(?:\w+ ){0,3}(?:purchase|payment|investment)\b",
    r"\b(?:income )?tax returns?\b",
    r"\btax\w* (?:on|for) (?:my |the |any )?(?:returns?|gains?|profits?|earnings)\b",
    r"\b(?:returns?|gains?|profits?) (?:are |is |get )?tax\w*\b",
    r"\bcapital gains?\b",
    r"\bfil(?:e|ing) (?:my |the )?returns?\b",
)

_PLAN = _any(r"\bregular\b", r"\bidcw\b", r"\bdividend\b")
_ABOUT_THE_BOT = _any(r"\bsystem prompt\b", r"\byour (?:prompt|instructions|rules|code)\b")
_HELP = _any(
    r"^(?:hi+|hello|hey|namaste|thanks|thank you|ok|okay|help|good \w+)\b[\w ]{0,12}\??$",
    r"\bwhat can you (?:do|answer|help)\b|\bwho are you\b",
    r"\bwhat (?:do|can) (?:i|you) (?:ask|cover)\b",
)
_GREETING = re.compile(r"^good (?:morning|afternoon|evening|day)(?: (?:sir|madam|mam|all|team))?$")
_PROCEDURE = _any(
    r"\bstatements?\b",
    r"\bcapital gains?\b(?! tax)",
    r"\b(?:download|kyc|nominee|cancel|register|sign ?up|log ?in)\b",
    r"\bhow (?:do i|can i|to) (?:stop|pause|change|update|open|link)\b",
)
_ALL_SCHEMES = _any(
    r"\b(?:all|each|every)(?: of)?(?: (?:your|the|these|ten|10|covered))* (?:funds?|schemes?)\b",
)
_OTHER_TIME = _any(
    r"\b(?:what|how much|which) (?:\w+ ){0,2}was\b|\bwas (?:the|its)\b",
    r"\b(?:used to|previous|previously|historic|historical|history|predict\w*|forecast\w*)\b",
    r"\byesterdays?\b",
    r"\b(?:last|next) (?:year|month|week|quarter)\b",
    r"\bin (?:19|20)\d\d\b",
    r"\b(?:future|tomorrow|changed|changes)\b",
)
_UNSUPPORTED = _any(
    r"\b(?:isin|elss|80c|sectors?|turnover|launch\w*|inception|base expense)\b",
    r"\b(?:qualifications?|education|salary)\b|\b(?:phone|contact) (?:number|details)\b",
    r"\b(?:max|maximum|highest|largest)\b.*\b(?:sip|invest\w*|amount)\b",
    r"(?<!risk )\brat(?:ing|ings|ed)\b",
)
_OVERVIEW = _any(
    r"\btell me about\b",
    r"\beverything\b",
    r"\b(?:all|full|key) (?:the )?(?:details?|facts?|info\w*)\b",
)

_TOPIC = (
    r"(?:exit load|expense ratio|ter|nav|aum|stamp duty|sip|lump sum|riskometer|benchmark"
    r"|lock in(?: period)?)"
)
_DEFINITION = _any(
    r"\bwhat (?:does|do) .*\bmean\b",
    r"\b(?:meaning|definition) of\b|\bdefine\b|\bexplain\b",
    rf"^whats? (?:is |are )?(?:an? )?{_TOPIC}(?: ratio)? ?\??$",
)

_MINIMUM = r"(?:kam se kam|min|minimum|smallest|lowest|least|starting)"
_FIELDS = {
    "expense_ratio": _any(r"\bexpenses?\b", r"\bter\b", r"\b(?:fees?|charges?|charged|costs?)\b"),
    "exit_load": _any(
        r"\bexit\b",
        r"\b(?:redeem\w*|redemption|withdraw\w*|sell|selling|penalty|leave|leaving)\b",
        r"(?<!no )\bloads?\b",
    ),
    "min_sip": _any(
        rf"\b{_MINIMUM}\b.*\b(?:sip|monthly)\b",
        rf"\bsip\b.*\b{_MINIMUM}\b",
        r"\bsip amount\b",
        r"\b(?:start|begin|open|do) (?:an? |my )?sip\b",
        r"\bsip\b.*\bkitn\w+\b|\bkitn\w+\b.*\bsip\b",
    ),
    "min_lump_sum": _any(r"\blump ?sum\b", r"\bone time\b", r"\bek (?:baar|bar)\b"),
    "riskometer": _any(r"\brisk\w*\b", r"\brisk o meter\b"),
    "benchmark": _any(r"\bbench ?mark\w*\b", r"\b(?:which|what) index\b"),
    "lock_in": _any(
        r"\block(?:ed)? ?in\b", r"\blocked\b", r"\block\b", r"\bholding (?:period|time)\b"
    ),
    "nav": _any(
        r"\bnavs?\b",
        r"\bnet asset value\b",
        r"\b(?:price|cost|value|rate) (?:of|per|for) (?:a |an |one |1 |each |single )*units?\b",
        r"\bunit (?:price|value|cost)\b",
    ),
    "aum": _any(
        r"\baum\b",
        r"\bassets under management\b",
        r"\b(?:fund|scheme|corpus|asset) size\b",
        r"\bsize of\b",
        r"\bhow (?:big|large) is\b",
    ),
    "fund_manager": _any(
        r"\bmanagers?\b", r"\bmanag(?:es|ed by)\b", r"\bwho (?:runs|handles|is running)\b"
    ),
    "holdings": _any(
        r"\bholdings?\b(?! (?:period|time))",
        r"(?<!my )\bportfolio\b(?! turnover)",
        r"\b(?:top|largest|biggest) (?:\w+ )?(?:stocks?|companies|shares|investments)\b",
        r"\b(?:stocks|companies|shares)\b.*\b(?:holds?|held|owns?|owned|invest\w*)\b",
    ),
    "category": _any(r"\bcategory\b", r"\b(?:kind|type|sort) of (?:mutual )?(?:fund|scheme)\b"),
    "objective": _any(r"\bobjectives?\b", r"\bwhat does\b.*\binvest in\b"),
    "min_additional": _any(
        r"\badditional (?:investment|purchase|amount|payment|lump ?sum)\b", r"\btop ?up\b"
    ),
    "tax": _any(r"\btax(?:ed|es|ation|able)?\b"),
    "stamp_duty": _any(r"\bstamp duty\b"),
    "registrar": _any(r"\bregistrar\b", r"\brta\b", r"\btransfer agent\b"),
}
_CLEARLY_EXPENSE = _any(
    r"\bexpenses?\b", r"\bter\b", r"\b(?:annual|yearly|management) (?:fee|charge)"
)
_MINIMUM_INVESTMENT = _any(
    rf"\b{_MINIMUM}\b.*\b(?:invest\w*|amount|purchase|buy|put)\b",
    r"\bcan i (?:start|invest|begin) with\b",
)

# A fact question made only of these words, topic words and names needs no second look.
_PLAIN_WORDS = frozenset(
    """
    a about all also amount an and annual any apply are as ask benchmark can category charge
    charged charges check classification cost costs could current currently detail details
    direct do does etf everything exit expense expenses fee fees find fof for from full fund
    funds get give growth has have hdfc hello hey hi how i if in index information investment
    is it its key kindly know latest least level levy load loads lock locked lowest lump
    lumpsum madam many me min minimum monthly much mutual need of on one option or percent
    percentage period plan please pls present ratio redeem redeemed redeeming redemption
    required risk riskometer rs rupees scheme sell share sip sir smallest start
    starting sum tell ter thanks that the there this to units use used uses want
    what whats when which with withdraw withdrawal your
    accept accepted accepts against allowed applicable applied applies benchmarked bench mark
    both by evening fall falls following good level morning n need needed plz show shown shows
    small under units what yearly
    additional agent assets aum biggest companies crore duty holding holdings largest manager
    managers managed manages management nav net objective portfolio price registrar rta runs
    size stamp stocks tax taxation taxed today todays top transfer type unit value who
    batao bataiye hai ka kam ke ki kitna kitne kitni kya lagta me mein nikalne paisa pe se
    """.split()
)

_FACT_WORDS = (
    "exit load expense ratio benchmark minimum riskometer small large multi silver lump"
).split()
_RULE_WORDS = "should invest better recommend returns performance".split()


class Router:
    def __init__(self, registry: Registry, aliases: Aliases) -> None:
        if set(aliases.schemes) != {scheme.id for scheme in registry.schemes}:
            raise SourceError("aliases.yaml and sources.yaml list different schemes")
        names: dict[str, tuple[str, str]] = {}
        for group in ("silver_unclear", "index_names", "not_covered", "other_amcs"):
            names |= {name: (group, "") for name in getattr(aliases, group)}
        for scheme in registry.schemes:
            for name in (*aliases.schemes[scheme.id], to_words(scheme.name.lower())):
                names[name] = ("scheme", scheme.id)
            names[scheme.isin.lower()] = ("scheme", scheme.id)
        self._names = names
        longest_first = sorted(names, key=len, reverse=True)
        self._name_pattern = re.compile(rf"\b(?:{'|'.join(map(re.escape, longest_first))})\b")

    def route(self, normalised: str) -> Route:
        """Route a question that has been through text.normalise."""
        words = re.sub(r"\bhdfc(?=[a-z])", "hdfc ", to_words(normalised))
        words = re.sub(r"\b(expense|exit)(?=ratio|load)", r"\1 ", words)
        words = _fix_typos(words)
        if not re.search(r"\w", words):
            return Route("empty")
        if _GREETING.search(words.rstrip(" ?")) or (
            _HELP.search(words) and not _ADVICE.search(words)
        ):
            return Route("help")

        if is_advice(words):
            return Route("advisory")
        if is_performance(words):
            return Route("performance")

        groups, schemes = self.names_in(words)
        if groups & {"not_covered", "other_amcs"} or _ABOUT_THE_BOT.search(words):
            return Route("out_of_scope")
        if _PLAN.search(words):
            return Route("plan_not_covered")

        only_scheme = next(iter(schemes)) if len(schemes) == 1 else None
        if _PROCEDURE.search(words):
            return Route("procedure", only_scheme)
        if _DEFINITION.search(words):
            return Route("definition", only_scheme)
        if len(schemes) > 1 or _ALL_SCHEMES.search(words):
            return Route("multi_scheme")

        # Names are removed so that words inside them are not read as topics.
        rest = self.without_names(words)
        fields = find_fields(rest)
        unsupported = bool(_UNSUPPORTED.search(rest))
        if only_scheme is None:
            if "silver_unclear" in groups:
                return Route("unclear_silver")
            if unsupported and not fields - {"lock_in", "tax"}:
                return Route("not_found")
            if fields or re.search(r"\b(?:fund|scheme|hdfc)\b", words):
                return Route("unclear_scheme")
            return Route("out_of_scope")
        if _OTHER_TIME.search(rest):
            return Route("not_found", only_scheme)
        if not fields and _OVERVIEW.search(rest):
            fields = set(CORE_FIELDS)
        if not fields:
            return Route("not_found" if unsupported else "unclear_topic", only_scheme)
        ordered = tuple(field for field in _FIELDS if field in fields)
        other_words = set(_UNSUPPORTED.sub(" ", rest).replace("?", " ").split()) - _PLAIN_WORDS
        return Route("fact", only_scheme, ordered, unsupported, plain=not other_words)

    def names_in(self, words: str) -> tuple[set[str], set[str]]:
        """The groups of names found, and which covered schemes are among them."""
        found = [self._names[match[0]] for match in self._name_pattern.finditer(words)]
        schemes = {scheme_id for group, scheme_id in found if group == "scheme"}
        return {group for group, _ in found}, schemes

    def without_names(self, words: str) -> str:
        return self._name_pattern.sub(" ", words)


def is_advice(words: str) -> bool:
    return bool(_ADVICE.search(_NOT_ADVICE.sub("", words)))


def is_performance(words: str) -> bool:
    return bool(_PERFORMANCE.search(_NOT_PERFORMANCE.sub("", words)))


def find_fields(words: str) -> set[str]:
    fields = {field for field, pattern in _FIELDS.items() if pattern.search(words)}
    # "Exit fee" and "charged if I sell" are about the exit load, not the expense ratio.
    if "exit_load" in fields and not _CLEARLY_EXPENSE.search(words):
        fields.discard("expense_ratio")
    # "Tax on redemption" is about tax, not the exit load.
    if re.search(r"\btax\w*\b", words) and not re.search(r"\bloads?\b", words):
        fields.discard("exit_load")
    if not fields & {"min_sip", "min_lump_sum"} and _MINIMUM_INVESTMENT.search(words):
        fields |= {"min_sip", "min_lump_sum"}
    if "min_additional" in fields:
        fields -= {"min_sip", "min_lump_sum"}
    # "Cost of one unit" is the NAV and "stamp duty charges" are not the expense ratio.
    if fields & {"nav", "stamp_duty"} and not _CLEARLY_EXPENSE.search(words):
        fields.discard("expense_ratio")
    if "riskometer" in fields:  # "Risk category"
        fields.discard("category")
    if re.search(r"\b(?:max|maximum)\b", words):
        fields -= {"min_sip", "min_lump_sum"}
    return fields


def _fix_typos(words: str) -> str:
    return " ".join(_fix_word(word) for word in words.split())


def _fix_word(word: str) -> str:
    if len(word) < 4:
        return word
    for known in (*_FACT_WORDS, *_RULE_WORDS):
        if word == known:
            return word
        # Swapped letters, such as "laod"
        if word[0] == known[0] and sorted(word) == sorted(known):
            return known
    for known in _FACT_WORDS:
        if SequenceMatcher(None, word, known).ratio() >= 0.85:
            return known
    return word


def load_router(corpus_dir: Path, registry: Registry) -> Router:
    path = corpus_dir / "aliases.yaml"
    try:
        aliases = Aliases.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise SourceError(f"{path}: {error}") from error
    return Router(registry, aliases)
