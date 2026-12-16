import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("watch_versions", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "watch_versions.py")
watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watch)


def test_same_different_and_unavailable_are_distinct():
    def get(url):
        if "boom" in url:
            raise OSError("offline")
        if url.startswith("https://api.github.com/"):
            return [{"tag_name": "draft", "draft": True}, {"tag_name": "v1", "published_at": "2026-01-01"}, {"tag_name": "v2", "published_at": "2026-02-01"}]
        return {"info": {"version": "1.0"}}

    components = [{"name": "a", "source": "pypi", "id": "a", "qualified": "1.0"}, {"name": "g", "source": "github", "id": "o/r", "qualified": "v1"},
                  {"name": "b", "source": "pypi", "id": "boom", "qualified": "1.0"}]
    assert [r["state"] for r in watch.compare(components, get)] == ["SAME", "DIFFERENT", "UNAVAILABLE"]
