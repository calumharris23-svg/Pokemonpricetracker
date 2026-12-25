# Pokemonpricetracker
Card prices

## Look up a price

Needs Python 3 and nothing else:

```bash
python3 price.py furret
```

Pick a card from the list to see its Cardmarket prices in euros.

You can also go straight to a card with its set code and number:

```bash
python3 price.py SM11b 002
```

This finds English and Japanese cards. If a code is used in both languages, both cards are shown.

Prices come from [TCGdex](https://tcgdex.dev), which updates them daily.
