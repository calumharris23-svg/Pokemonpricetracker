"""Show Cardmarket prices and recent eBay UK sales of a Pokémon card.

Usage: python3 price.py furret        (search by name)
       python3 price.py SM11b 002     (set code and card number)
       python3 price.py SM11b 002 --days 90   (eBay sales over 30, 60 or 90 days)
"""
import argparse
import json
import re
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from ebay import show_sales

API = "https://api.tcgdex.net/v2"
RATE_API = "https://api.frankfurter.dev/v1/latest?base=EUR&symbols=GBP"


def get(path, language="en"):
    """Fetch a page from the TCGdex API and turn its JSON into Python data."""
    with urlopen(f"{API}/{language}/{path}", timeout=20) as response:
        return json.load(response)


def find_by_code(set_code, number):
    """Return (card, language) pairs with this set code and number."""
    # Some sets write card 2 as "2" and others as "002", so try each way.
    numbers = dict.fromkeys([number, number.lstrip("0"), number.zfill(3)])
    found = []
    for language in ("en", "ja"):
        for n in numbers:
            try:
                found.append((get(f"cards/{quote(set_code)}-{quote(n)}", language), language))
                break
            except HTTPError as error:
                if error.code != 404:  # 404 just means there is no such card
                    raise
    return found


def choose(cards):
    """List the matching cards and return the one the user picks."""
    if len(cards) == 1:
        return cards[0]
    # Search results have no set name, but the id is "<set id>-<card number>".
    set_names = {s["id"]: s["name"] for s in get("sets")}
    for number, card in enumerate(cards, start=1):
        set_id = card["id"].rsplit("-", 1)[0]
        print(f"{number:>3}. {card['name']} - {set_names.get(set_id, set_id)} #{card['localId']}")
    answer = input(f"Which card? (1-{len(cards)}) ").strip()
    if not answer.isdecimal() or not 1 <= int(answer) <= len(cards):
        sys.exit("That is not a number from the list.")
    return cards[int(answer) - 1]


def get_rate():
    """Return how many pounds one euro is worth, or None if that is unavailable."""
    try:
        request = Request(RATE_API, headers={"User-Agent": "card-price-script"})
        with urlopen(request, timeout=20) as response:
            return float(json.load(response)["rates"]["GBP"])
    except (OSError, ValueError, KeyError) as error:
        print(f"Could not get the exchange rate ({error}), so Cardmarket prices are in euros.")
        return None


def show_prices(card, rate):
    """Print the Cardmarket prices of one card, in pounds if there is a rate."""
    print(f"\n{card['name']} - {card['set']['name']} #{card['localId']}")
    prices = (card.get("pricing") or {}).get("cardmarket")
    if not prices:
        print("No Cardmarket price for this card.")
        return
    symbol = "£" if rate else "€"
    # Holo prices use the same field names with "-holo" on the end.
    for title, suffix in (("Normal", ""), ("Holo", "-holo")):
        for label, field in (("trend", "trend"), ("lowest", "low"), ("30-day average", "avg30")):
            price = prices.get(field + suffix)
            if price:  # skips missing prices, which arrive as null or 0
                print(f"  {title} {label}: {symbol}{price * (rate or 1):.2f}")
    converted = f" (converted at €1 = £{rate:.4f})" if rate else ""
    print(f"  Updated: {prices['updated'][:10]}{converted}")


def main():
    parser = argparse.ArgumentParser(description="Look up Pokémon card prices.")
    parser.add_argument("card", nargs="*", help="card name, or set code and number")
    parser.add_argument("--days", type=int, choices=(30, 60, 90), default=30, help="how far back to look on eBay")
    options = parser.parse_args()
    name = " ".join(options.card).strip() or input("Card name: ").strip()
    if not name:
        sys.exit("Please type a card name.")
    # Something like "SM11b 002" or "SM11b 002/049" may be a set code and number.
    code = re.fullmatch(r"(\S+)\s+([a-z]*\d+)(/\w+)?", name, re.IGNORECASE)
    if code:
        found = find_by_code(code[1], code[2])
        rate = get_rate() if found else None
        for card, language in found:
            show_prices(card, rate)
            show_sales(card, language, options.days)
        if found:
            return
    cards = get(f"cards?name={quote(name)}")
    if not cards:
        sys.exit(f"No cards found for '{name}'.")
    card = choose(cards)
    card = get(f"cards/{quote(card['id'])}")
    show_prices(card, get_rate())
    show_sales(card, "en", options.days)


if __name__ == "__main__":
    try:
        main()
    except OSError as error:  # covers no connection, timeouts and API errors
        sys.exit(f"Could not get data from TCGdex: {error}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled.")
