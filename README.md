# Surfalindo

Emails you when the surf is worth it.

Fetches wave and wind forecasts from [Open-Meteo](https://open-meteo.com)
(no API key required), scores each configured spot, and sends a plain-text
email listing every rideable window it finds.

## Configure

    cp spots.example.yaml spots.yaml

Edit `spots.yaml` with your spots and recipient address. It is gitignored:
your coordinates never enter version control.

Do not know your beach's `shore_normal_deg`? Take two points along the
coastline either side of it and run:

    surfalindo bearing 40.0100,1.0100 40.0300,1.0400

By default, alerts are limited to daylight hours: sunrise minus
`daylight_margin_min` to sunset plus `daylight_margin_min` (30 minutes by
default). Set `thresholds.daylight_only: false` in `spots.yaml` to also get
alerted for night sessions.

## Run

    surfalindo check --dry-run    # print the email, send nothing
    surfalindo check              # send if there is anything to report
