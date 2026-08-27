from __future__ import annotations

from app.db.models.prompts import DemoPrompt
from app.db.seed import DEFAULT_DEMO_PROMPTS, seed_demo_prompts


def test_seeds_all_default_prompts_on_empty_table(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()

    inserted = seed_demo_prompts(db)

    assert inserted == len(DEFAULT_DEMO_PROMPTS)
    assert db.query(DemoPrompt).count() == len(DEFAULT_DEMO_PROMPTS)
    assert any(p.is_malicious for p in db.query(DemoPrompt).all()), "library must include adversarial examples"
    db.close()


def test_seeding_twice_does_not_duplicate(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()

    seed_demo_prompts(db)
    second_run_inserted = seed_demo_prompts(db)

    assert second_run_inserted == 0
    assert db.query(DemoPrompt).count() == len(DEFAULT_DEMO_PROMPTS)
    db.close()


def test_seeding_leaves_admin_added_prompts_alone(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    db.add(DemoPrompt(title="A custom one the admin wrote", content="custom content"))
    db.commit()

    seed_demo_prompts(db)

    titles = {p.title for p in db.query(DemoPrompt).all()}
    assert "A custom one the admin wrote" in titles
    db.close()
