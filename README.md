# Golden Valley Research

An educational site documenting CFA Level I study through:

- **Model Portfolio**: a $100,000 paper portfolio built with CFA portfolio management principles (launches after the portfolio management readings)
- **CFA Notebook**: Level I topics explained and applied
- **Options Lab**: options basics and paper-traded strategy write-ups
- **Market Views**: monthly comparison of major money managers' outlooks

## Structure

```
site/            # everything Netlify publishes
  index.html
  portfolio.html
  cfa.html
  options.html
  market-views.html
  options-lesson-3.html   # Pricing intuition
  options-lesson-4.html   # The Greeks
  options-lesson-5.html   # Volatility
  options-lesson-6.html   # Black-Scholes
  formula-sheet.html
  css/style.css
  js/main.js
  js/options-math.js   # shared Black-Scholes / options math for all calculators
  js/charts.js         # small SVG chart helper
  js/lesson-3.js ... lesson-6.js   # interactive tools for each lesson
netlify.toml     # tells Netlify to publish the site/ folder
```

Plain HTML/CSS/JS, hosted on Netlify. No build step.

## Secrets

Never commit API keys. When automatic price updates are added, the key goes in Netlify's environment variables.
