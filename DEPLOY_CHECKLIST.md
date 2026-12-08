# Deploy and verify

- [ ] Push the source files to a new public GitHub repository. Confirm `.streamlit/secrets.toml`, local databases and the virtual environment are ignored.
- [ ] Create a Google Sheet, enable Google Sheets API in a Google Cloud project, and share the Sheet with the service account as Editor. Keep the Sheet private.
- [ ] In Streamlit Community Cloud, point to the repository, branch `main`, entry point `app.py`, and Python 3.11. Configure the Groq key and Google Sheet credentials in Advanced settings. Deploy and copy the resulting public URL.
- [ ] Confirm `societies`, `vouches`, `events` and `professionals` were created and Demo Residency has 11 seeded categories.
- [ ] Open the public URL in a private window or on a logged-out phone. At approximately 375 px, check wrapping, submission, quick replies, the building tab and the public link. Time “describe → get the right service → open link” with a first-time reviewer against the 60-second target.
- [ ] Use the prompts below with a live Groq free-tier key. Each case should reach a useful result in at most two clarifications. Verify that safety appears first. Check the logs contain metadata only and that the click path never implies a booking.
- [ ] Confirm sample data stays labelled, self-reported vouches stay separate, duplicate clicks do not add extra vouches, and counts below threshold use locality only when the locality qualifies.
- [ ] In Demo Residency, ask for plumbing. Confirm every shown professional has a sample tag and open slots in the next two days, and that a request shows the explainer and logs only `pro_request_demo`. Check a service with no eligible profile keeps the ordinary building line.
- [ ] Measure the live end-to-end response distribution, reporting cold starts separately. Confirm whether p95 meets the eight-second target. Verify a friendly retry state for API failure.
- [ ] If direct service links are needed for review, replace the catalogue placeholders with manually verified URLs and rerun the link checks.

| Prompt | Expected route |
|---|---|
| kitchen sink choked water not going | Sink or drain blockage |
| AC se paani tapak raha hai | AC repair or appropriate servicing |
| geyser makes noise and water is lukewarm | Geyser repair, with servicing if relevant |
| need threading and waxing before saturday | Waxing and threading, without confirming availability |
| cockroaches in kitchen | General pest control |
| smell of gas in kitchen | Safety first and contact the gas supplier |
| switch is sparking | Safety first and electrical assessment only after the hazard is addressed |
| fan making noise | Fan installation or repair |
| haircut at home for my dad | Haircut and grooming |
| book me a cab | Out of scope |
