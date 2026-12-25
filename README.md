# Pokemonpricetracker
Card prices

## Look up a price

Needs Python 3 and nothing else:

```bash
python3 price.py furret
```

Pick a card from the list to see its Cardmarket prices in pounds.

You can also go straight to a card with its set code and number:

```bash
python3 price.py SM11b 002
```

This finds English and Japanese cards. If a code is used in both languages, both cards are shown.

## Use it as an app

This opens a phone-style app with live prices for every English and Japanese card on TCGdex:

```bash
python3 app.py
```

Then go to http://localhost:8000 in a browser on the same computer. Search by name, by set
code and number, or by set code alone to list the whole set, and add cards to your collection to see what it is worth in total. Your
collection is kept in that browser only.

When you search, the app asks whether you want Japanese cards, English cards or both. To skip the
question, add `JPN` or `Japanese` to a search to see Japanese cards only, or `ENG` or `English` for English
ones. Browsers that support voice search also show a microphone button.

You can also add many cards at once by uploading a CSV file in your collection, such as one saved
from Excel or Google Sheets. Use the columns `set`, `number`, `quantity` and `language`:

```
set,number,quantity,language
SM7,109,1,Japanese
hgss1,21,2,English
```

Or use one `card` column with codes such as `SM7 109`. Without a quantity, the app adds one. Without
a language, it uses the Japanese card if the code exists in both. You see what was found before
anything is added.

eBay sales are only looked up when you press **Check eBay sales** on a card, or **Load eBay prices**
in your collection, which uses one search for each different card. Each result is saved
for a week, so opening the card again does not use another search. This needs the CompSniper key
described below.

Some Japanese cards, mostly older sets and secret rares, have no picture on TCGdex. Checking eBay sales fills in a photo if a
sale has one.

### Put it online

`render.yaml` holds the settings for [Render](https://render.com), which can run the app for free.
On Render, choose **New**, then **Blueprint**, pick this repository, and fill in two values:

- `APP_PASSCODE`: a passcode of your choice, 8 characters or more. The app asks for it once on each device.
- `COMPSNIPER_API_KEY`: your CompSniper key.

Without `APP_PASSCODE`, the app only accepts visits from the computer it runs on. On the free
plan the app sleeps after 15 minutes without use, and takes about a minute to wake up.

## Compare with eBay UK sales

The script can also show what ungraded copies recently sold for on eBay UK: the mean,
median, lowest and highest price, and the latest sales. It looks back 30 days, or 60 or 90:

```bash
python3 price.py SM11b 002 --days 90
```

This needs a free API key from [CompSniper](https://compsniper.com) (100 searches a month).
Set it in the terminal before running the script. On Mac or Linux:

```bash
export COMPSNIPER_API_KEY="your key"
```

On Windows PowerShell:

```powershell
$env:COMPSNIPER_API_KEY="your key"
```

Never save the key in these files or on GitHub. Without a key, the eBay part is skipped.

Sales are matched by their titles, so check the listed sales look right.

## Where Cardmarket prices come from

Prices come from [TCGdex](https://tcgdex.dev), which updates them daily.
They are listed in euros, so the script converts them to pounds using the latest European
Central Bank rate from [Frankfurter](https://frankfurter.dev). If the rate can't be fetched,
the prices are shown in euros instead.
