"""Show the current Cardmarket price of a Pokémon card.

Usage: python3 price.py furret
"""
import json
import sys
from urllib.parse import quote
from urllib.request import urlopen

API = "https://api.tcgdex.net/v2/en"


def get(path):
    """Fetch a page from the TCGdex API and turn its JSON into Python data."""
    with urlopen(f"{API}/{path}", timeout=20) as response:
        return json.load(response)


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


def show_prices(card):
    """Print the Cardmarket prices of one card."""
    print(f"\n{card['name']} - {card['set']['name']} #{card['localId']}")
    prices = (card.get("pricing") or {}).get("cardmarket")
    if not prices:
        sys.exit("No Cardmarket price for this card.")
    # Holo prices use the same field names with "-holo" on the end.
    for title, suffix in (("Normal", ""), ("Holo", "-holo")):
        for label, field in (("trend", "trend"), ("lowest", "low"), ("30-day average", "avg30")):
            price = prices.get(field + suffix)
            if price:  # skips missing prices, which arrive as null or 0
                print(f"  {title} {label}: {price:.2f} {prices['unit']}")
    print(f"  Updated: {prices['updated'][:10]}")


def main():
    name = " ".join(sys.argv[1:]).strip() or input("Card name: ").strip()
    if not name:
        sys.exit("Please type a card name.")
    cards = get(f"cards?name={quote(name)}")
    if not cards:
        sys.exit(f"No cards found for '{name}'.")
    card = choose(cards)
    show_prices(get(f"cards/{quote(card['id'])}"))


if __name__ == "__main__":
    try:
        main()
    except OSError as error:  # covers no connection, timeouts and API errors
        sys.exit(f"Could not get data from TCGdex: {error}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nCancelled.")
