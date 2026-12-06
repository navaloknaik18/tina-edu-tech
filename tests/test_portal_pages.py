import pytest


@pytest.mark.parametrize(
    "path, heading",
    [
        ("/", "Welcome back"),
        ("/assistant", "Ask TINA"),
        ("/careers", "Career navigator"),
        ("/learning", "Learning studio"),
        ("/notes", "Study notes"),
        ("/programming-lab", "Programming lab"),
        ("/labs/physics", "Physics lab"),
        ("/labs/chemistry", "Chemistry lab"),
        ("/projects", "Project studio"),
        ("/studio", "AI creation studio"),
        ("/jobs", "Jobs &amp; internships"),
        ("/hackathons", "Hackathon planner"),
        ("/resources", "Resources library"),
        ("/progress", "My progress"),
        ("/profile", "Student profile"),
        ("/settings", "Settings &amp; privacy"),
        ("/careers/aiml", "Career roadmap"),
        ("/classic", "TINA"),
    ],
)
def test_portal_pages_render(client, path, heading):
    response = client.get(path)
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert heading.encode() in response.data
    if path != "/classic":
        assert b"portal.css" in response.data


def test_portal_navigation_links_all_primary_pages(client):
    response = client.get("/")
    for path in (
        b'href="/assistant"',
        b'href="/careers"',
        b'href="/learning"',
        b'href="/notes"',
        b'href="/programming-lab"',
        b'href="/labs/physics"',
        b'href="/projects"',
        b'href="/studio"',
        b'href="/jobs"',
        b'href="/hackathons"',
        b'href="/resources"',
        b'href="/progress"',
        b'href="/profile"',
        b'href="/settings"',
    ):
        assert path in response.data


def test_jobs_page_does_not_claim_to_have_live_listings(client):
    response = client.get("/jobs")
    assert b"No verified listings yet" in response.data
    assert b"feed connected" in response.data


def test_programming_page_keeps_code_execution_disabled(client):
    response = client.get("/programming-lab")
    assert b"Run \xc2\xb7 unavailable" in response.data
    assert b"does not run student code in the Flask server" in response.data
