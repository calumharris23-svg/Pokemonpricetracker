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
