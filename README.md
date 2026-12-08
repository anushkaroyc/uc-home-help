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

Local development uses SQLite. Without a Groq key, it uses labelled catalogue phrase matching. Set `GROQ_API_KEY` in the local Streamlit secrets file to exercise the live model with SQLite. On Windows, activate with `.venv\Scripts\Activate.ps1` and set `$env:UC_LOCAL_DEV = "1"` before running Streamlit.

## Set up the hosted demo

1. Create a free [Groq Console](https://console.groq.com/) account and create a key under **API Keys**. Keep the account on the Free plan.
2. Create a blank [Google Sheet](https://sheets.google.com/). Copy the ID between `/d/` and `/edit` in its URL.
3. Create a project in [Google Cloud Console](https://console.cloud.google.com/) and enable **Google Sheets API**. In **IAM & Admin → Service Accounts**, create a service account, then use **Keys → Add key → Create new key → JSON**. For this setup, the Sheet's sharing permission provides access.
4. **Share the sheet with the service account email** (the JSON file's `client_email`) and grant **Editor** access. Keep the spreadsheet private and keep the downloaded JSON key out of the repo.
5. In Streamlit Community Cloud, use the public repository's `main` branch, `app.py` and Python 3.11. Paste the new values into **Manage app → Settings → Secrets**. During a new deployment, use **Advanced settings → Secrets**.

```toml
GROQ_API_KEY = "your Groq key"
SHEET_ID = "ID from your Google Sheet URL"

[gcp_service_account]
type = "service_account"
project_id = "value from the JSON file"
private_key_id = "value from the JSON file"
private_key = "-----BEGIN PRIVATE KEY-----\nreplace with the key from the JSON file\n-----END PRIVATE KEY-----\n"
client_email = "value from the JSON file"
client_id = "value from the JSON file"
token_uri = "https://oauth2.googleapis.com/token"
```

Keep the literal `\n` escapes from the JSON file in the double-quoted TOML key. For local setup, place this same TOML in the ignored `.streamlit/secrets.toml`. Leave `UC_LOCAL_DEV` unset on Community Cloud.

The hosted app creates the `societies`, `vouches`, `events` and `professionals` tabs and seeds Demo Residency on first connection. To run setup manually, run `python seed.py` with the same local secrets. Re-running setup keeps existing data and adds any missing sample categories. The free-tier setup uses no paid services or billing configuration. Provider quotas apply, including Groq request limits. Google Sheets uniqueness is enforced by the app within one Streamlit process. Use a single app instance as the writer.

## Edit services and links

Edit `catalogue.json` to add or refine services. Add alternative descriptions in English or Hinglish. The same catalogue supplies the routing options and the text describing scope, timing and cost drivers.

The `public_url` fields contain `TODO_VERIFY`. To enable a direct link, manually open and verify the service page in a browser and paste its clean public HTTPS Urban Company URL. The app links to the Urban Company homepage until a specific service URL is configured. It never requests an Urban Company page itself.

## Demo data and boundaries

- Demo Residency and its seeded counts are illustrative. Tester vouches are self-reported, deduplicated per session, building and category, and shown separately. They are not verified household bookings.
- Building recommendations use fictional sample profiles. A profile appears only for the same society and category, with open slots and at least five building jobs. Requests preview the proposed flow and log an anonymous event. They do not contact anyone.
- Hosted matching sends job descriptions to Groq. The app asks users to omit personal information and keeps recent text in session state. The private Sheet stores event metadata, with no message text.
- The app does not place bookings, access customer accounts, message professionals, call Urban Company APIs, scrape pages, quote prices or confirm availability. Link-click events describe outbound clicks only.
- Fixed safety guidance comes before service suggestions when a hazard is detected. It is based on [IndianOil's LPG emergency guidance](https://iocl.com/Recognise%20%26%20Respond%20to%20Pipeline%20Leaks) and the [India emergency response service](https://112.gov.in/). Automated detection cannot cover every situation.
- Repeat booking lift requires a later study with eligible booking outcome data. This standalone MVP can measure task completion through the outbound link.

See [DEPLOY_CHECKLIST.md](DEPLOY_CHECKLIST.md) for the live acceptance steps.
