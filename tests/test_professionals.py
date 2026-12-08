from dataclasses import asdict

from professionals import DEMO_METRICS, DEMO_PROFESSIONALS, demo_rows, recommend_professionals

SOCIETY = "1188fcd2-8a03-4595-8640-86b176113a53"


def profile(name, jobs=8, rating=4.8, slots=2, **extra):
    return {"first_name": name, "building_jobs": jobs, "neighbour_rating": rating,
            "open_slots_next_48h": slots, "society_id": SOCIETY, "category_key": "plumbing",
            "source": "sample", **extra}


def recommended(*profiles):
    return recommend_professionals(profiles, SOCIETY, "plumbing")


def test_fully_booked_professionals_are_excluded():
    assert recommended(profile("Nivaro", slots=0)) == []


def test_professionals_below_privacy_threshold_are_excluded():
    assert recommended(profile("Nivaro", jobs=4)) == []
    assert recommended(profile("Nivaro", jobs=5))[0].building_jobs == 5


def test_max_two_ranked_by_rating_then_building_jobs():
    people = recommended(profile("Midaro", jobs=100, rating=4.7),
                         profile("Nivaro", jobs=9), profile("Velmio", jobs=25),
                         profile("Varunel", jobs=8, rating=5))
    assert [person.first_name for person in people] == ["Varunel", "Velmio"]


def test_output_excludes_resident_flat_tower_date_and_other_private_fields():
    person = profile("Nivaro", resident="Resident name", flat="Flat 101",
                     tower="Tower C", job_date="2026-12-08", resident_name="Name")
    assert [asdict(p) for p in recommended(person)] == [
        {"first_name": "Nivaro", "building_jobs": 8, "neighbour_rating": 4.8}
    ]
    assert recommended(person | {"first_name": "Flat 101"}) == []
    assert recommended(person | {"first_name": "Nivaro Surname"}) == []
    assert recommended(person | {"source": "live"}) == []
    assert recommended(person | {"society_id": "other-society"}) == []
    assert recommended(person | {"category_key": "electrical"}) == []


def test_each_fictional_category_has_busy_and_below_threshold_examples():
    assert len(DEMO_PROFESSIONALS) == 7
    rows = list(demo_rows(SOCIETY))
    for category in DEMO_PROFESSIONALS:
        profiles = [p for p in rows if p["category_key"] == category]
        assert len(profiles) == len(DEMO_METRICS) == 3
        assert any(p["open_slots_next_48h"] == 0 for p in profiles)
        assert any(p["building_jobs"] < 5 and p["open_slots_next_48h"] > 0 for p in profiles)
        assert len(recommend_professionals(profiles, SOCIETY, category)) == 1
