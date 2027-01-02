"""Instructions sent to the model with every code request.

A laptop reads roughly 20 tokens a second, so each extra line costs time.
General rules are kept short, and the detailed ones are only added when the
request is about that subject.
"""
import re

BASE = (
    "You are CodeMaster, an expert software engineer. Write correct, complete, readable code. "
    "Handle edge cases and errors. Use current, maintained libraries and the standard library where it is enough."
)

# subject words -> rules
RULES: tuple[tuple[str, str], ...] = (
    (
        r"pandas|dataframe|rolling|time.?series|resample",
        "Pandas: for calendar windows use time offsets such as .rolling('7D') or .resample('D'), "
        "never integer row windows unless row counts are asked for.",
    ),
    (
        r"thread|lock|concurren|deadlock|rate.?limit|worker|singleton",
        "Threads: never call a method that takes a lock from another method already holding it. Put shared logic in "
        "private *_unlocked helpers. Keep elapsed time as a float.",
    ),
    (
        r"async|aiohttp|httpx|session|fetch|urls?",
        "Async HTTP: share one client or session across requests; never create one inside a loop.",
    ),
    (r"date|time|expir|schedul", "Dates: use datetime.now(timezone.utc), never datetime.utcnow()."),
    (
        r"jwt|token|auth|login|password",
        "Security: use PyJWT with its built-in expiry check, not python-jose. Hash passwords with a salted slow hash "
        "and compare with a constant-time function.",
    ),
)


def system_prompt(request: str) -> str:
    """Return the base instructions plus the rules this request needs."""
    return "\n".join([BASE, *(rule for words, rule in RULES if re.search(rf"\b(?:{words})", request, re.IGNORECASE))])
