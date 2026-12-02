from scripts import build_demo


def test_demo_builds_on_the_fixture(con, tmp_path):
    build_demo.main(con=con, docs=tmp_path)
    page = (tmp_path / "index.html").read_text()
    assert "Provider margin workspaces" in page and "kit/demo.css" in page
    assert "–" not in page and "—" not in page     # house rule: no en or em dashes
