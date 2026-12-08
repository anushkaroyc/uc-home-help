# UC Home Help — Ask Your Building

A standalone Streamlit prototype for customers whose first eligible Urban Company service went smoothly. It helps them describe their next home or beauty job and find a matching public Urban Company service page. Demonstration vouches show how building-level familiarity might help someone consider a different service.

## Run locally

Use Python 3.11.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
UC_LOCAL_DEV=1 streamlit run app.py
python -m pytest -q
```

Local development uses SQLite. Without an Anthropic key, it uses labelled catalogue phrase matching. Set `ANTHROPIC_API_KEY` in the local Streamlit secrets file to exercise the live model with SQLite. On Windows, activate with `.venv\Scripts\Activate.ps1` and set `$env:UC_LOCAL_DEV = "1"` before running Streamlit.

## Set up the hosted demo

1. Create a Supabase project and run `supabase/schema.sql`, then `supabase/seed.sql` in its SQL Editor. The schema restricts database access to the server role.
2. Copy the project URL and a server-only Supabase secret key from the project settings. Keep the key in Streamlit secrets.
3. In Streamlit Community Cloud, connect the public GitHub repository and select `main`, `app.py` and Python 3.11. Paste these values into **Advanced settings → Secrets** or into the ignored local file `.streamlit/secrets.toml` for local verification.

```toml
ANTHROPIC_API_KEY = "your Anthropic key"
SUPABASE_URL = "your Supabase project URL"
SUPABASE_KEY = "your Supabase server-only key"
```

Use an Anthropic workspace with a spending cap for the public demo. The app uses `claude-sonnet-5-5` with low effort. That model rejects the `temperature` parameter. Leave `UC_LOCAL_DEV` unset on Community Cloud.

## Edit services and links

Edit `catalogue.json` to add or refine services. Add alternative descriptions in English or Hinglish. The same catalogue supplies the routing options and the text describing scope, timing and cost drivers.

The `public_url` fields contain `TODO_VERIFY`. To enable a direct link, manually open and verify the service page in a browser and paste its clean public HTTPS Urban Company URL. The app links to the Urban Company homepage until a specific service URL is configured. It never requests an Urban Company page itself.

## Demo data and boundaries

- Demo Residency and its seeded counts are illustrative. Tester vouches are self-reported, deduplicated per session, building and category, and shown separately. They are not verified household bookings.
- Hosted matching sends job descriptions to Anthropic. The app asks users to omit personal information and keeps recent text in session state. Database analytics persist event metadata, with no message text.
- The app does not place bookings, access customer accounts, message professionals, call Urban Company APIs, scrape pages, quote prices or confirm availability. Link-click events describe outbound clicks only.
- Fixed safety guidance comes before service suggestions when a hazard is detected. It is based on [IndianOil's LPG emergency guidance](https://iocl.com/Recognise%20%26%20Respond%20to%20Pipeline%20Leaks) and the [India emergency response service](https://112.gov.in/). Automated detection cannot cover every situation.
- Repeat booking lift requires a later study with eligible booking outcome data. This standalone MVP can measure task completion through the outbound link.

See [DEPLOY_CHECKLIST.md](DEPLOY_CHECKLIST.md) for the live acceptance steps.
