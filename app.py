"""Run the card price app, then open http://localhost:8000 in a browser.

Usage: python3 app.py
To reach it from other devices, set APP_PASSCODE first (see README).
"""
import csv
import hashlib
import hmac
import io
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlsplit

import price
from ebay import find_sales

HERE = Path(__file__).parent
SAVED = HERE / "saved_sales"  # eBay results are kept here so searches are not wasted
SAVE_DAYS = 7
SALE_DAYS = 90
PAGE = 20
PASSCODE = os.environ.get("APP_PASSCODE", "").strip()
# What a signed-in browser keeps, instead of the passcode itself.
TICKET = hmac.new(PASSCODE.encode(), b"card price app", hashlib.sha256).hexdigest()
PUBLIC = ("/icon.png", "/pattern.svg", "/manifest.json")  # needed for the home screen icon
one_guess = threading.Lock()
FILES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/icon.png": ("icon.png", "image/png"),
         "/pattern.svg": ("pattern.svg", "image/svg+xml"),
         "/manifest.json": ("manifest.json", "application/json")}
LANGUAGE_WORDS = {"ja": r"\b(japanese|japan|jpn|jp)\b", "en": r"\b(english|eng)\b"}
# The column names a CSV file can use, in lower case.
COLUMNS = {"card": ("card", "code", "card code"),
           "set": ("set", "set code", "set id", "set name", "expansion"),
           "number": ("number", "card number", "no", "no.", "num", "#", "collector number"),
           "name": ("name", "card name"),
           "quantity": ("quantity", "qty", "count", "amount", "copies"),
           "language": ("language", "lang")}
MOST_ROWS = 300
ENDING = r"(ex|gx|vmax|vstar|v)$"  # endings that are written the same in Japanese


def hourly():
    """A number that changes every 6 hours, so remembered prices do not get old."""
    return int(time.time() // 21600)


@lru_cache(maxsize=5000)
def fetch(path, language, _hour):
    try:
        return price.get(path, language)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def get(path, language):
    return fetch(path, language, hourly())


@lru_cache(maxsize=2)
def rate(_hour):
    return price.get_rate()


def digital_sets():
    """Sets from the Pokémon TCG Pocket phone game, which are not real cards."""
    return {s["id"] for s in get("series/tcgp", "en")["sets"]}


def by_code(text):
    """Find cards from text like "SM7 109", "SM7109" or "SM11b 002/049"."""
    typed = re.sub(r"/\w+$", "", text.strip().lower())
    parts = re.split(r"[\s-]+", typed)
    joined = "".join(parts)  # voice search can add spaces, such as "SM 7 109"
    set_ids = {s["id"] for language in ("en", "ja") for s in get("sets", language)}
    if len(parts) == 2:  # "SM10 5" is card 5 of SM10, never card 05 of SM1
        set_ids = {s for s in set_ids if s.lower() == parts[0]} or set_ids
    found = {}
    for set_id in set_ids:
        name = set_id.lower()
        number = joined[len(name):]
        if joined.startswith(name) and re.fullmatch(r"[a-z]*\d{1,3}", number):
            for card, language in price.find_by_code(set_id, number.upper()):
                found[language, card["id"]] = None
    return sorted(found, reverse=True)  # "ja" before "en"


def by_set(text):
    """List a whole set from just its code, such as "SM10", with the Japanese set first."""
    found = []
    for language in ("ja", "en"):
        for s in get("sets", language):
            if s["id"].lower() == re.sub(r"\s", "", text).lower():
                cards = (get(f"sets/{quote(s['id'])}", language) or {}).get("cards") or []
                found += [(language, c["id"]) for c in cards]
    return found


def by_name(text):
    """Find cards by English or Japanese name, with Japanese cards first."""
    english = [c for c in get(f"cards?name={quote(text)}", "en") or []
               if c["id"].rsplit("-", 1)[0] not in digital_sets()]
    japanese = {c["id"]: c for c in get(f"cards?name={quote(text)}", "ja") or []}
    if english:
        # Japanese cards have Japanese names, so match them by Pokédex number.
        closest = min(english, key=lambda c: len(c["name"]))
        numbers = (get(f"cards/{quote(closest['id'])}", "en") or {}).get("dexId") or []
        ending = re.search(r"\s" + ENDING, text.lower())
        for number in numbers:
            for card in get(f"cards?dexId=eq:{int(number)}", "ja") or []:
                if not ending or card["name"].lower().endswith(ending[1]):
                    japanese[card["id"]] = card
    return [("ja", i) for i in japanese] + [("en", c["id"]) for c in english]


def english_name(card, language):
    """Give a Japanese Pokémon card its English name, such as "Rayquaza GX"."""
    if language == "en" or not card.get("dexId"):
        return card["name"]
    same = get(f"cards?dexId=eq:{int(card['dexId'][0])}", "en")
    if not same:
        return card["name"]
    name = min((c["name"] for c in same), key=len)
    if card["name"].startswith("メガ") and card["dexId"][0] not in (154, 469):  # not Meganium or Yanmega
        name = f"Mega {name}"
    ending = re.search(ENDING, card["name"], re.IGNORECASE)
    return f"{name} {ending[0]}" if ending else name


def picture(card, language):
    """Return the address of a card's TCGdex picture, or None."""
    if card.get("image"):
        return f"{card['image']}/high.webp"
    # TCGdex has thousands of Japanese pictures that its card list leaves out, so work out where
    # one would be. If it is not there, the app shows an eBay photo or the card's code instead.
    set_id = card["set"]["id"]
    series = re.match(r"SM|SV|S|M", set_id)
    if language != "ja" or not series:
        return None
    return f"https://assets.tcgdex.net/ja/{series[0]}/{quote(set_id)}/{quote(card['localId'])}/high.webp"


def saved_sales(language, card_id):
    """Return saved eBay results for a card if they are recent enough."""
    file = SAVED / f"{language}-{re.sub(r'[^A-Za-z0-9.+-]', '_', card_id)}.json"
    if file.exists() and time.time() - file.stat().st_mtime < SAVE_DAYS * 86400:
        return file, json.loads(file.read_text())
    return file, None


def summary(key):
    """Return what the app shows for one card, with prices in pounds."""
    language, card_id = key
    card = get(f"cards/{quote(card_id)}", language)
    if not card:
        return None
    prices = (card.get("pricing") or {}).get("cardmarket") or {}
    pounds = rate(hourly())

    def amount(field):
        value = prices.get(field) or prices.get(field + "-holo")
        return round(value * (pounds or 1), 2) if value else None

    sales = saved_sales(language, card_id)[1]
    total = (card["set"].get("cardCount") or {}).get("official")
    return {"key": f"{language}:{card['id']}", "name": english_name(card, language),
            "japanese": card["name"] if language == "ja" else "", "set": card["set"]["name"],
            "code": card["set"]["id"], "number": card["localId"] + (f"/{total:03}" if total else ""),
            "rarity": card.get("rarity") or "", "type": (card.get("types") or [""])[0], "language": "Japanese" if language == "ja" else "English",
            "trend": amount("trend"), "low": amount("low"), "average": amount("avg30"),
            "symbol": "£" if pounds else "€", "picture": picture(card, language), "sales": sales}


def summaries(keys):
    with ThreadPoolExecutor(20) as pool:
        return [c for c in pool.map(summary, keys) if c]


def split_language(text):
    """Take words like "JPN" out of a search. Returns the rest, and the languages asked for."""
    wanted = [language for language, words in LANGUAGE_WORDS.items() if re.search(words, text, re.IGNORECASE)]
    for words in LANGUAGE_WORDS.values():
        text = re.sub(words, " ", text, flags=re.IGNORECASE)
    return " ".join(text.split()), wanted


def search(text, page):
    text, wanted = split_language(text)
    keys = (by_set(text) or by_code(text) or by_name(text)) if text else []
    if wanted:
        keys = [key for key in keys if key[0] in wanted]
    return {"total": len(keys), "cards": summaries(keys[page * PAGE:(page + 1) * PAGE])}


def read_rows(data):
    """Turn a CSV file into a list of (row number, {column: text})."""
    try:
        text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # how Excel on Windows often saves
    first = text.lstrip().split("\n", 1)[0]
    divider = max(",;\t", key=first.count)
    rows = [(n, [cell.strip() for cell in row])
            for n, row in enumerate(csv.reader(io.StringIO(text), delimiter=divider), start=1) if any(c.strip() for c in row)]
    if not rows:
        return []
    names = [next((c for c, words in COLUMNS.items() if cell.lower() in words), "") for cell in rows[0][1]]
    if any(names):
        rows = rows[1:]
    else:  # no headings, so go by whether the first cell is just a set code
        set_ids = {s["id"].lower() for language in ("en", "ja") for s in get("sets", language)}
        names = ["set", "number", "quantity"] if rows[0][1][0].lower() in set_ids else ["card", "quantity"]
    return [(n, {name: cell for name, cell in zip(names, row) if name}) for n, row in rows]


def match_row(row):
    """Return (card key, whether the language was a guess) for one CSV row."""
    set_code, set_language = row.get("set", ""), None
    for language in ("en", "ja"):  # a set's name works as well as its code, and says which language
        for s in get("sets", language):
            if s["name"].lower() == set_code.lower():
                set_code, set_language = s["id"], language
    code = row.get("card") or (f"{set_code} {row['number']}" if set_code and row.get("number") else "")
    text, wanted = split_language(f"{code or row.get('name', '')} {row.get('language', '')}")
    if row.get("language", "").lower() in ("ja", "en"):
        wanted, text = [row["language"].lower()], text.rsplit(" ", 1)[0]
    if not text:
        raise LookupError("no card given")
    if set_language and not wanted:
        wanted = [set_language]
    codes = [k for k in by_code(text) if not wanted or k[0] in wanted]
    names = [] if codes or row.get("number") else [k for k in by_name(text) if not wanted or k[0] in wanted]
    found = codes or names
    if not found:
        raise LookupError(f"could not find {text}")
    if len(names) > 1:
        raise LookupError(f"{text} matches {len(found)} cards, so add the set and number")
    return found[0], len({k[0] for k in codes}) > 1  # Japanese comes first


def import_cards(data):
    """Match every row of a CSV file to a card, without adding anything yet."""
    try:
        rows = read_rows(data)
    except csv.Error:
        raise LookupError("That file could not be read as a CSV.")
    if len(rows) > MOST_ROWS:
        raise LookupError(f"That file has {len(rows)} rows. The most at once is {MOST_ROWS}.")

    def match(numbered):
        number, row = numbered
        amount = re.search(r"\d+", row.get("quantity") or "1")
        if not amount or not 1 <= int(amount[0]) <= 999:
            return None, 0, False, f"Row {number}: the quantity should be from 1 to 999"
        try:
            key, guessed = match_row(row)
            return key, int(amount[0]), guessed, None
        except LookupError as error:
            return None, 0, False, f"Row {number}: {error}"

    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(match, rows))
    amounts = {}
    for key, amount, _, _ in results:
        if key:
            amounts[f"{key[0]}:{key[1]}"] = amounts.get(f"{key[0]}:{key[1]}", 0) + amount
    return {"cards": summaries([card_key(k) for k in amounts]), "amounts": amounts,
            "guessed": sum(guessed for _, _, guessed, _ in results), "problems": [p for *_, p in results if p]}


def sales_for(key):
    """Return eBay sales for a card, searching only if nothing recent is saved."""
    language, card_id = key
    file, result = saved_sales(language, card_id)
    if result:
        return result
    card = get(f"cards/{quote(card_id)}", language)
    if not card:
        raise LookupError("card not found")
    sales, _ = find_sales(card, language, SALE_DAYS)
    result = {"checked": time.strftime("%Y-%m-%d"), "days": SALE_DAYS, "count": len(sales),
              "median": median(s["price"] for s in sales) if sales else None,
              "picture": next((s["fullResThumbnailUrl"] for s in sales if s.get("fullResThumbnailUrl")), None),
              "latest": [{"date": s["endedAt"][:10], "price": s["price"], "unsure": s["unsure"],
                          "postage": float(s.get("shippingPrice") or 0), "url": s["url"].split("?")[0]}
                         for s in sales[:5]]}
    SAVED.mkdir(exist_ok=True)
    file.write_text(json.dumps(result))
    return result


def card_key(text):
    """Turn "ja:SM7-109" into ("ja", "SM7-109")."""
    language, _, card_id = text.partition(":")
    if language not in ("en", "ja") or not card_id:
        raise LookupError("card not found")
    return language, card_id


class App(BaseHTTPRequestHandler):
    def signed_in(self):
        cookies = [c.strip() for c in self.headers.get("Cookie", "").split(";")]
        return not PASSCODE or any(hmac.compare_digest(c.encode(), f"ticket={TICKET}".encode()) for c in cookies)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path == "/api/import" and self.signed_in() and size <= 1_000_000:
            data = self.rfile.read(size)
            return self.answer("/api/import", lambda: import_cards(data))
        if self.path != "/login" or size > 1000:
            self.close_connection = True
            return self.send(404, b"Not found", "text/plain")
        guess = parse_qs(self.rfile.read(size).decode(errors="replace")).get("passcode", [""])[0].strip()
        with one_guess:  # one try at a time, and a wait after a wrong one, to slow down guessing
            if not hmac.compare_digest(guess.encode(), PASSCODE.encode()):
                time.sleep(1)
                return self.redirect("/?wrong")
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        self.redirect("/", f"ticket={TICKET}; Max-Age=31536000; Path=/; HttpOnly; SameSite=Lax{secure}")

    def redirect(self, place, cookie=None):
        self.send_response(303)
        self.send_header("Location", place)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        url = urlsplit(self.path)
        asked = {name: values[0] for name, values in parse_qs(url.query).items()}
        if url.path not in PUBLIC and not self.signed_in():
            if url.path == "/":
                return self.send(200, (HERE / "static" / "login.html").read_bytes(), "text/html; charset=utf-8")
            return self.send(401, b'{"error": "Please reload and enter your passcode."}', "application/json")
        if url.path in FILES:
            name, kind = FILES[url.path]
            self.send(200, (HERE / "static" / name).read_bytes(), kind)
        elif url.path == "/api/search":
            self.answer(url.path, lambda: search(asked.get("q", "")[:80], int(asked.get("page", 0))))
        elif url.path == "/api/cards":
            self.answer(url.path, lambda: summaries([card_key(k) for k in asked.get("keys", "").split(",") if k][:200]))
        elif url.path == "/api/sales":
            self.answer(url.path, lambda: sales_for(card_key(asked.get("key", ""))))
        else:
            self.send(404, b"Not found", "text/plain")

    def answer(self, path, work):
        """Do the work and send its result, or a message saying what went wrong."""
        try:
            self.send(200, json.dumps(work()).encode(), "application/json")
        except LookupError as error:
            self.send(502, json.dumps({"error": str(error)}).encode(), "application/json")
        except (OSError, ValueError) as error:
            print(f"Problem with {path}: {error}")
            message = {"error": "Could not reach the card database. Try again in a minute."}
            self.send(502, json.dumps(message).encode(), "application/json")

    def send(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # keep the terminal quiet


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    host = "0.0.0.0" if PASSCODE else "127.0.0.1"  # without a passcode, only this computer can connect
    print(f"Open http://localhost:{port} in your browser. Press Ctrl+C to stop.", flush=True)
    try:
        ThreadingHTTPServer((host, port), App).serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
