"""Public recommendation fields and fictional profiles for the MVP."""
from dataclasses import dataclass
from uuid import UUID, uuid5

MIN_BUILDING_JOBS = 5
ROLE_LABELS = {
    "plumbing": "Plumber",
    "electrical": "Electrician",
    "ac_appliance": "AC & appliance technician",
    "cleaning": "Cleaner",
    "pest_control": "Pest control professional",
    "salon_women": "Salon professional",
    "salon_men": "Barber",
}

# Invented names, job counts, ratings and availability. Each category deliberately
# includes a fully booked profile and a separate profile below the privacy threshold.
DEMO_PROFESSIONALS = {
    "plumbing": ("Nivaro", "Velmio", "Varunel"),
    "electrical": ("Eleshan", "Taviro", "Arvilo"),
    "ac_appliance": ("Zevano", "Tavren", "Sorvian"),
    "cleaning": ("Meruvi", "Luvani", "Veluna"),
    "pest_control": ("Brenilo", "Tavero", "Neruvo"),
    "salon_women": ("Avelira", "Lumeya", "Narivi"),
    "salon_men": ("Zavino", "Virelan", "Riveno"),
}
DEMO_METRICS = ((11, 4.8, 2), (15, 4.9, 0), (4, 5.0, 3))


@dataclass(frozen=True)
class Recommendation:
    first_name: str
    building_jobs: int
    neighbour_rating: float


def demo_rows(society_id):
    for category, names in DEMO_PROFESSIONALS.items():
        for name, (jobs, rating, slots) in zip(names, DEMO_METRICS, strict=True):
            yield {
                "id": str(uuid5(UUID(society_id), f"professional:{category}:{name}")),
                "society_id": society_id,
                "category_key": category,
                "first_name": name,
                "building_jobs": jobs,
                "neighbour_rating": rating,
                "open_slots_next_48h": slots,
                "source": "sample",
            }


def recommend_professionals(rows, society_id, category_key):
    eligible = []
    for row in rows:
        if (row.get("source"), row.get("society_id"), row.get("category_key")) != (
            "sample", society_id, category_key
        ):
            continue
        first_name = row.get("first_name")
        if not isinstance(first_name, str):
            continue
        name = first_name.strip()
        if (not 2 <= len(name) <= 30 or not name.isalpha()
                or name.casefold() in {"flat", "tower", "resident", "unit", "block"}):
            continue
        try:
            jobs = int(str(row["building_jobs"]))
            rating = float(row["neighbour_rating"])
            slots = int(str(row["open_slots_next_48h"]))
        except (KeyError, ValueError, TypeError):
            continue
        if slots > 0 and jobs >= MIN_BUILDING_JOBS and 0 < rating <= 5:
            eligible.append(Recommendation(name, jobs, rating))
    eligible.sort(key=lambda pro: (-pro.neighbour_rating, -pro.building_jobs, pro.first_name.casefold()))
    return eligible[:2]
