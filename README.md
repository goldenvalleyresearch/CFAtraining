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
  css/style.css
  js/main.js
netlify.toml     # tells Netlify to publish the site/ folder
```

Plain HTML/CSS/JS, hosted on Netlify. No build step.

## Secrets

Never commit API keys. When automatic price updates are added, the key goes in Netlify's environment variables.
