"""Find recent eBay UK sales of a card, using the CompSniper API."""
import json
import os
import re
import unicodedata
from datetime import date, timedelta
from statistics import mean, median
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://api.compsniper.com/v1/scrape"
GRADED_CONDITIONS = {1500, 2750}  # how graded cards showed up in eBay UK results
GRADED = r"\b(psa|bgs|cgc|sgc|ace|tag|graded)\b"
NOT_ONE_CARD = r"\b(lots?|bundle|joblot|packs|playset|proxy|replica|custom|choose|pick|\d+x|x\d+|world championships?)\b"


def plain(text):
    """Lower-case text without accents, so "Flabébé" matches "flabebe"."""
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def describe(card, language):
    """Return the words to search for and the patterns a title must contain."""
    number, set_id = card["localId"], card["set"]["id"]
    total = str(card["set"].get("cardCount", {}).get("official") or "")
    if number.isdecimal() and total:
        pattern = rf"(?<!\d)0*{int(number)}\s*/\s*0*{total}(?!\d)"
        # Japanese and newer English cards print numbers as 002/049, not 2/49.
        if language == "ja" or set_id.startswith(("swsh", "sv", "me")):
            number, total = number.zfill(3), total.zfill(3)
        number = f"{number}/{total}"
    else:
        pattern = rf"\b{re.escape(plain(number))}\b"
    if language == "ja":  # sellers use English names, so go by set code instead
        return f"pokemon {set_id} {number}", [pattern, rf"\b{re.escape(plain(set_id))}\b"]
    longest_word = max(re.findall(r"\w+", plain(card["name"])), key=len)
    return f"pokemon {card['name']} {number}", [pattern, re.escape(longest_word)]


def pick_sales(items, patterns, language, since):
    """Keep sales of this exact, ungraded card."""
    others = "korean|chinese|thai|indonesian|german|deutsch|french|francais|italian|italiano|spanish|espanol"
    if language != "ja":
        others += "|japanese|jpn?"
    other_language = rf"\b({others})\b"
    sales = []
    for item in items:
        title = plain(item["title"])
        if (
            item["endedAt"][:10] < since
            or item.get("conditionId") in GRADED_CONDITIONS
            or not all(re.search(p, title) for p in patterns)
            or any(re.search(p, title) for p in (GRADED, NOT_ONE_CARD, other_language))
        ):
            continue
        item["price"] = float(item["soldPrice"])
        # Offers to overseas sellers can be in dollars, so only use ones in pounds.
        in_pounds = item.get("acceptedOfferPriceCurrency") == "GBP"
        offer = float(item.get("acceptedOfferPrice") or 0) if in_pounds else 0
        # eBay shows the asking price when an offer was accepted. Use the real one if known.
        item["unsure"] = bool(item.get("bestOfferAccepted")) and not offer
        if 0 < offer < item["price"]:
            item["price"] = offer
        sales.append(item)
    if sales:  # drop wild prices, which are usually a mislabelled card
        middle = median(s["price"] for s in sales)
        sales = [s for s in sales if middle / 4 <= s["price"] <= middle * 4]
    return sorted(sales, key=lambda s: s["endedAt"], reverse=True)


def find_sales(card, language, days):
    """Return (matching sales, whether there were more), or raise LookupError with the reason."""
    key = os.environ.get("COMPSNIPER_API_KEY")
    if not key:
        raise LookupError("skipped, no COMPSNIPER_API_KEY set (see README)")
    keyword, patterns = describe(card, language)
    since = (date.today() - timedelta(days=days)).isoformat()
    query = urlencode({"keyword": keyword, "ebaySite": "ebay.co.uk", "count": 240,
                       "bestOfferPrice": "true", "soldAfter": since})
    headers = {"Authorization": f"Bearer {key}", "User-Agent": "card-price-script"}
    try:
        with urlopen(Request(f"{API}?{query}", headers=headers), timeout=90) as response:
            data = json.load(response)
    except HTTPError as error:
        reasons = {401: "the API key was not accepted", 429: "search limit reached, try later"}
        raise LookupError(reasons.get(error.code, str(error)))
    except (OSError, ValueError) as error:
        raise LookupError(f"could not get sales ({error})")
    return pick_sales(data.get("items", []), patterns, language, since), data.get("hasNextPage")


def show_sales(card, language, days):
    """Print a summary of recent sales, then the latest few."""
    try:
        sales, more = find_sales(card, language, days)
    except LookupError as error:
        print(f"  eBay: {error}")
        return
    print(f"\n  eBay UK, ungraded, last {days} days: {len(sales)} matching sales")
    if not sales:
        return
    prices = [s["price"] for s in sales]
    print(f"  Mean £{mean(prices):.2f} | Median £{median(prices):.2f}"
          f" | Lowest £{min(prices):.2f} | Highest £{max(prices):.2f} (without postage)")
    if more:
        print(f"  Many sales: this only covers the latest, back to {sales[-1]['endedAt'][:10]}.")
    print("  Latest sales:")
    for s in sales[:5]:
        note = " (offer accepted, real price may be lower)" if s["unsure"] else ""
        print(f"    {s['endedAt'][:10]}  £{s['price']:.2f} + £{float(s.get('shippingPrice') or 0):.2f} postage{note}")
        print(f"      {s['title']} [{s.get('condition')}, seller {s.get('sellerUsername')}]")
        print(f"      {s['url'].split('?')[0]}")
