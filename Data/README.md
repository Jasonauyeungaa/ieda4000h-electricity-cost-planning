# Data sources

- NSW1 wholesale prices and demand are from AEMO's monthly archive. The retained historical
  data cover November 2016 to October 2026. See `prediction/processed/history_manifest.json`
  for hashes, counts and interval rules. The model uses A$/MWh and fixed NEM time UTC+10.
  https://www.aemo.com.au/energy-systems/electricity/national-electricity-market-nem/data-nem/aggregated-data
- `evaluation/` contains the saved 4000F forecast evaluation inputs consumed by the 4000H
  scheduling scripts. The November forward outcome holds 48 prices from the linked AEMO
  November NSW1 CSV, with the source snapshot hash.
  https://nemweb.com.au/Reports/CURRENT/WebData/NEM/PRICEANDDEMAND/
- The WorkSwarm test uses a verified historical market notice as the trigger. The two forecast
  price paths, remaining work, tariff and site details are declared synthetic inputs.
  https://www.aemo.com.au/market-notices
- AEMO copyright terms apply to AEMO material.
  https://www.aemo.com.au/privacy-and-legal-notices/copyright-permissions
