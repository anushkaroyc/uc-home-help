import os
from pathlib import Path
from uuid import UUID, uuid4

import streamlit as st

from agent import AgentError, interpret
from catalogue import load_catalogue
from db import DEMO_ID, THRESHOLD, SheetsStore, SQLiteStore, choose_proof, clean_label, match_name, similar_names, valid_pincode

from llm import make_client
from professionals import ROLE_LABELS

st.set_page_config(page_title="UC Home Help — Ask Your Building", page_icon="🏠", layout="centered")
st.html("""
<style>
.block-container { max-width: 48rem; padding-top: 2.5rem; padding-bottom: 2rem; }
[data-testid="stChatMessage"] { padding: .9rem; }
[data-testid="stButton"] button, [data-testid="stLinkButton"] a { min-height: 44px; }
@media (max-width: 500px) { .block-container { padding-inline: 1rem; padding-top: 2rem; } }
</style>
""")


@st.cache_data
def catalogue_data():
    return load_catalogue()


@st.cache_resource
def local_store(path):
    return SQLiteStore(path)


@st.cache_resource
def production_store(sheet_id, credentials):
    return SheetsStore(sheet_id, credentials)


@st.cache_resource
def model_client(key):
    return make_client(key)


def config(key):
    try:
        return st.secrets.get(key)
    except FileNotFoundError:
        return None


def record(event, category=None):
    try:
        store.event(st.session_state.sid, event, category)
    except Exception:
        # An analytics outage should not interrupt service matching.
        pass


def select_building(society_id):
    st.session_state.pop("pro_requests", None)
    st.session_state.society_id = society_id
    if society_id:
        st.query_params["society"] = society_id
        record("join_society")
    elif "society" in st.query_params:
        del st.query_params["society"]


def load_society():
    selected = st.session_state.get("society_id")
    if "society_id" not in st.session_state:
        selected = st.query_params.get("society", DEMO_ID)
        try:
            selected = str(UUID(selected))
        except (ValueError, AttributeError):
            selected = DEMO_ID
            if "society" in st.query_params:
                del st.query_params["society"]
        st.session_state.society_id = selected
    if not selected:
        return None, []
    try:
        society = store.society(selected)
        return society, store.counts(selected) if society else []
    except Exception:
        st.warning("Building counts are temporarily unavailable. You can still ask about a service.")
        return None, []


def join_form():
    with st.form("join"):
        name = st.text_input("Building or society name", max_chars=80)
        pincode = st.text_input("Six-digit pincode", max_chars=6)
        locality = st.text_input("Locality and city", max_chars=80)
        submitted = st.form_submit_button("Join building", width="stretch")
    if submitted:
        try:
            name, locality = clean_label(name), clean_label(locality)
            if not valid_pincode(pincode):
                raise ValueError("Enter a six-digit pincode.")
            existing = store.societies(pincode)
            exact = match_name(name, existing)
            if exact:
                select_building(exact["id"])
                st.session_state.pop("pending_society", None)
                st.rerun()
            candidates = similar_names(name, existing)
            if candidates:
                st.session_state.pending_society = (name, pincode, locality, candidates)
            else:
                joined = store.join(name, pincode, locality)
                st.session_state.pop("pending_society", None)
                select_building(joined["id"])
                st.rerun()
        except ValueError as exc:
            st.warning(str(exc))
        except Exception:
            st.warning("We couldn’t join the building right now. Please try again.")
    pending = st.session_state.get("pending_society")
    if pending:
        name, pincode, locality, candidates = pending
        st.caption("Choose an existing match or create a separate building.")
        try:
            for row in candidates:
                if st.button(f"Join {row['name']}", key=f"match-{row['id']}", width="stretch"):
                    select_building(row["id"])
                    st.session_state.pop("pending_society", None)
                    st.rerun()
            if st.button("Create a separate building", width="stretch"):
                joined = store.join(name, pincode, locality)
                st.session_state.pop("pending_society", None)
                select_building(joined["id"])
                st.rerun()
        except Exception:
            st.warning("We couldn’t update the building right now. Please try again.")


def render_building(society, counts):
    st.caption("Only aggregate counts are displayed. Leave out names, phone numbers and flat numbers.")
    if st.button("Use Demo Residency", width="stretch"):
        st.session_state.pop("pending_society", None)
        select_building(DEMO_ID)
        st.rerun()
    if society and st.button("Leave current building", width="stretch"):
        select_building(None)
        st.rerun()
    join_form()
    if not society:
        return
    st.subheader(society["name"])
    for category, name in categories.items():
        values = {r["source"]: r["count"] for r in counts
                  if r["scope"] == "building" and r["category_key"] == category}
        parts = []
        if values.get("sample") and society["is_demo"]:
            parts.append(f"{values['sample']} sample")
        if values.get("user", 0) >= THRESHOLD:
            parts.append(f"{values['user']} self-reported")
        if parts:
            st.text(f"{name} · {' + '.join(parts)}")
    if not society["is_demo"]:
        st.caption("Self-reported building counts appear once at least five sessions have vouched.")


def select_example(text):
    st.session_state.ask_text = text


def reset_ask():
    st.session_state.pop("pro_requests", None)
    st.session_state.history = []
    st.session_state.result = None
    st.session_state.pending_text = None
    st.session_state.ask_text = ""
    st.session_state.answer_id = str(uuid4())


def submit(text):
    text = text.strip()
    if not text:
        return
    if st.session_state.asks >= 25:
        st.warning("This demo session has reached its request limit.")
        return
    st.session_state.asks += 1
    if st.session_state.result and st.session_state.result.type != "clarify":
        st.session_state.history = []
    history = [*st.session_state.history, {"role": "user", "content": text[:300]}][-6:]
    if len(history) == 6 and history[0]["role"] == "assistant":
        history = history[1:]
    record("ask")
    try:
        with st.spinner("Finding a service…"):
            answer = interpret(history, services, client=client, local=rules_mode)
    except AgentError as exc:
        st.session_state.pending_text = text
        st.warning(str(exc))
        return
    st.session_state.pending_text = None
    st.session_state.result = answer
    st.session_state.pop("pro_requests", None)
    st.session_state.answer_id = str(uuid4())
    event = "safety_shown" if answer.type == "safety" else answer.type
    record(event, answer.match.category_key if answer.match else None)
    if answer.type == "clarify":
        history.append({"role": "assistant", "content": answer.clarifying_question})
    st.session_state.history = history[-6:]
    st.rerun()


def preview_pro_request(card_key, first_name, category):
    requests = st.session_state.setdefault("pro_requests", {})
    requests[card_key] = first_name
    record("pro_request_demo", category)


@st.fragment
def render_service_actions(service, society_name, recommendations, key):
    requested = st.session_state.get("pro_requests", {}).get(key)
    if recommendations:
        st.markdown("**Recommended by your building**")
        for index, pro in enumerate(recommendations):
            with st.container(border=True):
                avatar, details = st.columns([1, 6])
                avatar.markdown(f"**{pro.first_name[0]}**")
                with details:
                    role = ROLE_LABELS.get(service.category_key, service.category_name)
                    st.markdown(f"**{pro.first_name} · {role}**")
                    st.caption("sample data")
                    st.text(f"{pro.building_jobs} jobs in {society_name} · "
                            f"{pro.neighbour_rating:g}★ from your neighbours")
                    st.caption("Has open slots in the next 2 days")
                    st.button("Request this professional", key=f"request-{key}-{index}",
                              on_click=preview_pro_request,
                              args=(key, pro.first_name, service.category_key))
                    st.caption("If they can't take it, any available UC professional is assigned automatically.")
        st.caption("Counts are anonymous. We never show which homes a professional visited.")
    url, label = service.target
    if requested and any(pro.first_name == requested for pro in recommendations):
        st.info(f"In the Urban Company app, this sends a request to {requested}. They can accept or decline. "
                "If they decline or don't respond, your booking goes to any available professional. "
                "This demo does not send any request.")
        label = "See this service on Urban Company ↗"
    st.link_button(label, url, key=f"link-{key}", type="primary",
                   width="stretch", on_click=record, args=("link_click", service.category_key))


def render_option(match, society, counts, position):
    service = by_key[(match.category_key, match.service_name)]
    key = f"{st.session_state.answer_id}-{position}"
    with st.container(border=True):
        st.caption(service.category_name)
        st.subheader(service.service_name)
        st.text(match.why)
        st.markdown("**What to expect**")
        st.text(service.what_pro_does)
        st.caption(service.typical_duration_text)
        st.markdown("**What affects the cost**")
        st.text(" · ".join(service.cost_drivers))
        st.markdown("**Tell the pro or keep ready**")
        st.text(" ".join(service.prep_tips))
        if society:
            proof = choose_proof(society, counts, service.category_key)
            if proof:
                source = "sample data" if proof.sample else "self-reported demo vouches"
                unit = "sample homes" if proof.sample else "demo sessions"
                st.info(f"Vouched by {proof.count} {unit} in {proof.place} · {source}")
            else:
                st.caption("Building and locality vouch counts are below the display threshold.")
        else:
            st.caption("Use the Your building tab to see available local vouches.")
        recommendations = []
        if society:
            try:
                recommendations = store.professionals(society["id"], service.category_key)
            except Exception:
                # Keep the service answer usable during a recommendations read error.
                pass
        render_service_actions(service, society["name"] if society else "", recommendations, key)
        if society and position == 0 and st.button(
            "Used this service? Add a demo vouch", key=f"vouch-{key}", width="stretch"
        ):
            try:
                added = store.vouch(society["id"], service.category_key, st.session_state.sid)
                if added:
                    record("vouch", service.category_key)
                st.session_state.notice = (
                    "Thanks. Your demo vouch is counted." if added else
                    "You’ve already vouched for this category in this building."
                )
                st.rerun()
            except Exception:
                st.warning("We couldn’t save the vouch. Please try again.")


def render_conversation(society, counts):
    result = st.session_state.result
    if not result:
        return
    for message in st.session_state.history:
        with st.chat_message(message["role"]):
            st.text(message["content"])
    if result.type == "clarify":
        for index, reply in enumerate(result.quick_replies):
            if st.button(reply, key=f"reply-{index}", width="stretch"):
                submit(reply)
    elif result.type == "out_of_scope":
        st.info("This demo covers supported home and beauty services. Try describing a household job.")
    else:
        if result.type == "safety":
            with st.container(border=True):
                st.error("Safety first. Move to safety before looking for a service.")
                for step in result.safety_steps:
                    st.text(step)
            if result.match:
                st.caption("For after the immediate hazard has been addressed")
        if result.match:
            if result.confidence == "low" and result.type == "answer":
                st.info("More than one service could fit. Review the scope before you continue.")
            for i, match in enumerate([result.match, *result.alternatives]):
                render_option(match, society, counts, i)
    st.button("Ask something else", on_click=reset_ask, key="reset")


def render_ask(society, counts):
    if society:
        suffix = " · Demo building" if society["is_demo"] else ""
        st.caption(f"Your building: {society['name']}, {society['locality']}{suffix}. Change it in Your building.")
    if st.session_state.result is None:
        examples = ["Kitchen sink choked", "AC se paani tapak raha hai",
                    "Need threading and waxing", "Cockroaches in kitchen"]
        for text, col in zip(examples, st.columns(4)):
            col.button(text, on_click=select_example, args=(text,), width="stretch")
        if society:
            building_rows = sorted(
                (r for r in counts if r["scope"] == "building" and r["count"] >= THRESHOLD),
                key=lambda r: -r["count"],
            )
            top = list(dict.fromkeys(categories.get(r["category_key"], r["category_key"]) for r in building_rows))[:3]
            if top:
                label = "Demo activity · sample data may be included" if society["is_demo"] else "Self-reported demo activity"
                st.caption(f"{label} · {' · '.join(top)}")
    if st.session_state.notice:
        st.toast(st.session_state.pop("notice"))
        st.session_state.notice = ""
    render_conversation(society, counts)
    if st.session_state.pending_text and st.button("Retry last request", width="stretch"):
        submit(st.session_state.pending_text)
    with st.form("ask", clear_on_submit=True, enter_to_submit=True):
        text = st.text_input("Describe the job", placeholder="e.g. kitchen sink choked or threading before Saturday",
                             key="ask_text", max_chars=300)
        st.caption("Keep it to the job. Leave out names, addresses and phone numbers.")
        clicked = st.form_submit_button("Find a service", type="primary", width="stretch")
    if clicked:
        submit(text)


st.caption("MVP demo · does not book services · sample neighbour data is labelled")
st.title("UC Home Help")
st.write("Describe what you need at home. We’ll help you find an Urban Company service.")
local_mode = os.environ.get("UC_LOCAL_DEV") == "1"
api_key = config("GROQ_API_KEY")
sheet_id = config("SHEET_ID")
credentials = config("gcp_service_account")
if not local_mode and not (api_key and sheet_id and credentials):
    st.error("The demo is waiting for its Groq and Google Sheets configuration.")
    st.stop()

rules_mode = local_mode and not api_key
if rules_mode:
    st.caption("Local development · catalogue phrase matching")
client = model_client(api_key) if api_key else None
try:
    store = local_store(Path(__file__).with_name("local.sqlite3")) if local_mode else production_store(sheet_id, dict(credentials))
except Exception:
    st.error("The demo couldn’t connect to its data store. Try again later.")
    st.stop()
services = catalogue_data()
by_key = {(s.category_key, s.service_name): s for s in services}
categories = {s.category_key: s.category_name for s in services}

defaults = {"sid": str(uuid4()), "history": [], "result": None, "pending_text": None,
            "notice": "", "answer_id": str(uuid4()), "asks": 0}
for key, value in defaults.items():
    st.session_state.setdefault(key, value)
with st.sidebar:
    st.subheader("Ask Your Building")
    with st.expander("Add to home screen"):
        st.write("On iPhone, open in Safari and use Share → Add to Home Screen. "
                 "On Android, open in Chrome and use its menu → Add to Home screen.")
society, counts = load_society()
ask_tab, building_tab = st.tabs(["Ask", "Your building"])
with ask_tab:
    render_ask(society, counts)
with building_tab:
    render_building(society, counts)
with st.expander("About this demo"):
    st.write("Designed for customers who had a successful service and have a different job to solve. "
             "This standalone demo links to public UC pages. It cannot make bookings or message anyone.")
    st.write("Illustrative counts and self-reported demo vouches are separate. A production integration "
             "could ask households to explicitly recommend a service after a completed booking.")
    st.write("In production, recommendations would come from real ratings in your building, "
             "availability would be read from the professional's existing calendar without changing it, "
             "and requests would use UC's existing preferred-professional flow with automatic fallback.")
    st.write("In the hosted demo, the job description is sent to Groq for matching. "
             "In-app event records store anonymous session IDs and event types, with no message text.")
