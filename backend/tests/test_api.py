"""HTTP API: auth, ownership checks, response shapes, deletion cleanup."""

import pytest
from fastapi.testclient import TestClient

import routes.shorts
import routes.video
from dependencies import get_current_user_id
from main import app


@pytest.fixture
def client(fake_db, fake_storage, monkeypatch):
    started = []
    monkeypatch.setattr(routes.video, "run_localization", lambda *a: started.append(("video", a)))
    monkeypatch.setattr(routes.video, "run_audio_localization", lambda *a: started.append(("audio", a)))
    monkeypatch.setattr(routes.shorts, "run_shorts_generation", lambda *a: started.append(("shorts", a)))
    monkeypatch.setattr(routes.video, "run_after_review", lambda *a: started.append(("after_review", a)))
    app.dependency_overrides[get_current_user_id] = lambda: "user_a"
    with TestClient(app) as c:
        c.started = started
        yield c
    app.dependency_overrides.clear()


def own_key(name="clip.mp4"):
    return f"uploads/user_a/abc/{name}"


def test_protected_routes_require_auth(fake_db, fake_storage):
    app.dependency_overrides.clear()
    with TestClient(app) as c:
        for method, path in [("post", "/api/video/upload-url"), ("post", "/api/video/localize"),
                             ("get", "/api/video/job/x"), ("get", "/api/video/history"),
                             ("delete", "/api/video/x"), ("get", "/api/shorts/sources")]:
            assert getattr(c, method)(path).status_code in (401, 422), path
        assert c.get("/api/video/job/x").status_code == 401


def test_public_routes(client):
    assert client.get("/").status_code == 200
    health = client.get("/api/health").json()
    assert set(health["services"]) == {"gemini", "storage", "database", "ffmpeg"}
    codes = [l["code"] for l in client.get("/api/video/languages").json()["languages"]]
    assert codes == ["hindi", "tamil", "bengali", "telugu", "marathi", "gujarati", "kannada", "malayalam", "urdu"]


def test_upload_url_is_scoped_to_user(client):
    r = client.post("/api/video/upload-url", json={"file_name": "my clip.mp4", "content_type": "video/mp4"})
    assert r.status_code == 200
    assert r.json()["file_key"].startswith("uploads/user_a/")
    bad = client.post("/api/video/upload-url", json={"file_name": "x.exe", "content_type": "application/x-msdownload"})
    assert bad.status_code == 400


def test_localize_starts_job(client, fake_db):
    r = client.post("/api/video/localize", json={"file_key": own_key(), "target_language": "tamil"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    assert fake_db.videos[job_id]["target_language"] == "tamil"
    assert client.started[0][0] == "video"


def test_localize_audio_records_job_type(client, fake_db):
    job_id = client.post("/api/video/localize-audio", json={"file_key": own_key()}).json()["job_id"]
    assert fake_db.videos[job_id]["job_type"] == "audio_dub"
    assert client.started[0][0] == "audio"


def test_cannot_process_someone_elses_upload(client):
    r = client.post("/api/video/localize", json={"file_key": "uploads/user_b/abc/x.mp4"})
    assert r.status_code == 403


def test_unknown_language_is_rejected(client):
    r = client.post("/api/video/localize", json={"file_key": own_key(), "target_language": "klingon"})
    assert r.status_code == 422


def test_job_status_is_private(client, fake_db):
    fake_db.create_job("theirs", "user_b", "uploads/user_b/x/a.mp4", "hindi")
    fake_db.create_job("mine", "user_a", own_key(), "hindi")
    assert client.get("/api/video/job/theirs").status_code == 404
    assert client.get("/api/video/job/theirs/analysis").status_code == 404
    mine = client.get("/api/video/job/mine").json()
    assert mine["status"] == "pending" and "results" not in mine
    assert mine["input_url"] == f"https://cdn.test/{own_key()}"


def test_completed_job_has_results(client, fake_db):
    fake_db.create_job("done", "user_a", own_key(), "hindi")
    fake_db.complete_job("done", output_s3_key="outputs/done/v.mp4",
                         results={"segments": [{"translated_text": "नमस्ते", "start_time": "00:01", "end_time": "00:02"}],
                                  "cultural_analysis": [{"type": "idiom"}]})
    body = client.get("/api/video/job/done").json()
    assert body["results"]["output_url"] == "https://cdn.test/outputs/done/v.mp4"
    analysis = client.get("/api/video/job/done/analysis").json()
    assert analysis["segments"][0]["translated_text"] == "नमस्ते"
    assert analysis["cultural_analysis"] == [{"type": "idiom"}]


def test_metadata_needs_transcript(client, fake_db, monkeypatch):
    fake_db.create_job("pending", "user_a", own_key(), "hindi")
    assert client.post("/api/video/metadata", json={"job_id": "pending"}).status_code == 400
    fake_db.create_job("done", "user_a", own_key(), "hindi")
    fake_db.complete_job("done", output_s3_key="o", results={"segments": [{"translated_text": "नमस्ते"}]})
    monkeypatch.setattr(routes.video.gemini_service, "generate_metadata",
                        lambda text, lang: {"title": "t", "description": "d", "tags": [], "language": lang})
    assert client.post("/api/video/metadata", json={"job_id": "done"}).json()["title"] == "t"


def test_history_lists_only_my_videos_with_stats(client, fake_db):
    fake_db.create_job("a1", "user_a", own_key("a.mp4"), "hindi")
    fake_db.complete_job("a1", output_s3_key="outputs/a1/v.mp4", results={"words_localized": 12})
    fake_db.create_job("a2", "user_a", own_key("b.mp4"), "tamil")
    fake_db.create_job("raw", "user_a", own_key("c.mp4"), "original", "raw_upload")
    fake_db.create_job("b1", "user_b", "uploads/user_b/x/z.mp4", "hindi")
    body = client.get("/api/video/history").json()
    assert {v["job_id"] for v in body["videos"]} == {"a1", "a2"}
    assert body["stats"] == {"total_projects": 2, "languages_used": 2, "words_localized": 12}
    done = next(v for v in body["videos"] if v["job_id"] == "a1")
    assert done["output_url"] == "https://cdn.test/outputs/a1/v.mp4"


def test_delete_removes_files_and_shorts(client, fake_db, fake_storage):
    fake_db.create_job("a1", "user_a", own_key(), "hindi")
    fake_db.complete_job("a1", output_s3_key="outputs/a1/v.mp4", whatsapp_s3_key="outputs/a1/w.mp4",
                         subtitle_s3_key="outputs/a1/s.vtt", results={})
    fake_db.create_short("s1", "a1", "user_a", "clip", 0, 5, "shorts/a1/s1.mp4")
    assert client.delete("/api/video/a1").status_code == 200
    assert "a1" not in fake_db.videos and not fake_db.shorts
    assert set(fake_storage.deleted) == {"outputs/a1/v.mp4", "outputs/a1/w.mp4", "outputs/a1/s.vtt",
                                         "shorts/a1/s1.mp4", own_key()}
    assert client.delete("/api/video/a1").status_code == 404


def test_deleting_a_short_localization_keeps_the_short(client, fake_db, fake_storage):
    fake_db.create_short("s1", "src", "user_a", "clip", 0, 5, "shorts/src/s1.mp4")
    fake_db.create_job("loc", "user_a", "shorts/src/s1.mp4", "hindi")
    client.delete("/api/video/loc")
    assert "shorts/src/s1.mp4" not in fake_storage.deleted


def test_shorts_flow(client, fake_db, fake_storage):
    fake_db.create_job("src", "user_a", own_key(), "hindi")
    assert client.post("/api/shorts/generate", json={"source_job_id": "src"}).status_code == 400  # not done
    fake_db.complete_job("src", output_s3_key="outputs/src/v.mp4", results={})
    assert client.post("/api/shorts/generate", json={"source_job_id": "src"}).status_code == 200
    assert client.started[-1][0] == "shorts"

    fake_db.create_short("s1", "src", "user_a", "clip", 0, 5, "shorts/src/s1.mp4")
    clips = client.get("/api/shorts/source/src").json()["shorts"]
    assert clips[0]["clip_url"] == "https://cdn.test/shorts/src/s1.mp4"
    # localizing my own short is allowed, and the dub is named after the Short
    dub_id = client.post("/api/video/localize", json={"file_key": "shorts/src/s1.mp4"}).json()["job_id"]
    assert client.get(f"/api/video/job/{dub_id}").json()["title"] == "clip (Short)"
    named = {v["job_id"]: v["title"] for v in client.get("/api/video/history").json()["videos"]}
    assert named[dub_id] == "clip (Short)" and named["src"] is None
    assert client.delete("/api/shorts/s1").status_code == 200
    assert "shorts/src/s1.mp4" in fake_storage.deleted
    assert client.delete("/api/shorts/s1").status_code == 404


def test_shorts_from_upload_creates_source(client, fake_db):
    r = client.post("/api/shorts/generate-from-upload", json={"file_key": own_key()})
    source = fake_db.videos[r.json()["source_job_id"]]
    assert source["job_type"] == "raw_upload" and source["status"] == "complete"
    assert client.post("/api/shorts/generate-from-upload",
                       json={"file_key": "uploads/user_b/x/a.mp4"}).status_code == 403


def test_cors_headers_on_unhandled_errors(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(routes.video.db_service, "get_user_history", boom)
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/api/video/history", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 500
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_rename_project(client, fake_db):
    fake_db.create_job("a1", "user_a", own_key("raw-export-final-v3.mp4"), "hindi")
    fake_db.create_job("b1", "user_b", "uploads/user_b/x/z.mp4", "hindi")

    r = client.patch("/api/video/a1", json={"name": "  Kanda poha   recipe  "})
    assert r.status_code == 200 and r.json()["title"] == "Kanda poha recipe"   # whitespace tidied
    assert client.get("/api/video/job/a1").json()["title"] == "Kanda poha recipe"
    history = client.get("/api/video/history").json()["videos"]
    assert history[0]["title"] == "Kanda poha recipe"
    # the stored file is untouched, so downloads and processing keep working
    assert fake_db.videos["a1"]["input_file"] == own_key("raw-export-final-v3.mp4")

    assert client.patch("/api/video/a1", json={"name": "x" * 500}).status_code == 422
    assert len(client.patch("/api/video/a1", json={"name": "y" * 150}).json()["title"]) == 120

    # an empty name goes back to the file name
    assert client.patch("/api/video/a1", json={"name": ""}).json()["title"] is None

    # someone else's project
    assert client.patch("/api/video/b1", json={"name": "mine now"}).status_code == 404
    assert fake_db.videos["b1"]["display_name"] is None


def test_rename_beats_short_title(client, fake_db):
    fake_db.create_short("s1", "src", "user_a", "clip", 0, 5, "shorts/src/s1.mp4")
    fake_db.create_job("loc", "user_a", "shorts/src/s1.mp4", "hindi")
    assert client.get("/api/video/job/loc").json()["title"] == "clip (Short)"
    client.patch("/api/video/loc", json={"name": "Hindi teaser"})
    assert client.get("/api/video/job/loc").json()["title"] == "Hindi teaser"


def test_rename_short(client, fake_db):
    fake_db.create_short("s1", "src", "user_a", "Welcome to the Kitchen", 0, 5, "shorts/src/s1.mp4")
    fake_db.create_short("s2", "src", "user_b", "theirs", 0, 5, "shorts/src/s2.mp4")
    fake_db.create_job("dub", "user_a", "shorts/src/s1.mp4", "hindi")

    r = client.patch("/api/shorts/s1", json={"title": "  Poha in   60 seconds "})
    assert r.status_code == 200 and r.json()["title"] == "Poha in 60 seconds"
    assert client.get("/api/shorts/source/src").json()["shorts"][0]["title"] == "Poha in 60 seconds"
    # a dub made from the Short follows the new name; the clip file is untouched
    assert client.get("/api/video/job/dub").json()["title"] == "Poha in 60 seconds (Short)"
    assert fake_db.shorts["s1"]["s3_key"] == "shorts/src/s1.mp4"

    assert client.patch("/api/shorts/s1", json={"title": "   "}).status_code == 400
    assert len(client.patch("/api/shorts/s1", json={"title": "z" * 150}).json()["title"]) == 120
    assert client.patch("/api/shorts/s2", json={"title": "mine"}).status_code == 404
    assert fake_db.shorts["s2"]["title"] == "theirs"


def test_rename_shorts_source_video(client, fake_db):
    """The source video on the Shorts page is a job, so the project rename covers it."""
    r = client.post("/api/shorts/generate-from-upload", json={"file_key": own_key("raw.mp4")})
    source_id = r.json()["source_job_id"]
    assert client.patch(f"/api/video/{source_id}", json={"name": "Full cooking episode"}).status_code == 200
    assert client.get(f"/api/video/job/{source_id}").json()["title"] == "Full cooking episode"


def test_whatsapp_copy_on_request(client, fake_db, monkeypatch):
    import tasks
    runs = []
    monkeypatch.setattr(tasks, "_whatsapp_state", {})
    monkeypatch.setattr(tasks, "run_whatsapp_copy", lambda *a: runs.append(a))
    fake_db.create_job("big", "user_a", own_key(), "hindi")
    fake_db.complete_job("big", output_s3_key="outputs/big/v.mp4", results={}, file_size_mb=120.0)

    assert client.post("/api/video/big/whatsapp").json() == {"status": "processing"}
    assert runs == [("big", "outputs/big/v.mp4", "hindi")]
    # A second click while it is being made starts nothing new.
    client.post("/api/video/big/whatsapp")
    assert len(runs) == 1
    assert client.get("/api/video/job/big").json()["results"]["whatsapp_status"] == "processing"

    fake_db.set_whatsapp_key("big", "outputs/big/w.mp4")
    tasks._whatsapp_state.clear()
    body = client.post("/api/video/big/whatsapp").json()
    assert body["status"] == "ready" and body["whatsapp_url"].endswith("outputs/big/w.mp4")


def test_whatsapp_copy_refused_when_not_needed(client, fake_db):
    fake_db.create_job("small", "user_a", own_key(), "hindi")
    fake_db.complete_job("small", output_s3_key="outputs/small/v.mp4", results={}, file_size_mb=4.0)
    assert client.post("/api/video/small/whatsapp").status_code == 400
    fake_db.create_job("running", "user_a", own_key(), "hindi")
    assert client.post("/api/video/running/whatsapp").status_code == 400
    fake_db.create_job("theirs", "user_b", "uploads/user_b/x/z.mp4", "hindi")
    assert client.post("/api/video/theirs/whatsapp").status_code == 404


def test_run_whatsapp_copy_end_to_end(fake_db, fake_storage, tmp_path):
    import tasks
    from tests.conftest import make_video
    fake_db.create_job("j", "user_a", own_key(), "hindi")
    fake_storage.put("outputs/j/v.mp4", make_video(str(tmp_path / "v.mp4"), seconds=6))
    tasks.claim_whatsapp_copy("j")
    tasks.run_whatsapp_copy("j", "outputs/j/v.mp4", "hindi")
    assert tasks.whatsapp_status("j") is None
    assert fake_db.videos["j"]["whatsapp_url"] == "outputs/j/whatsapp_hindi.mp4"
    assert "outputs/j/whatsapp_hindi.mp4" in fake_storage.objects


def test_shorts_runs_show_progress_failure_retry_and_dismiss(client, fake_db):
    fake_db.create_job("src", "user_a", own_key("talk.mp4"), "hindi")
    fake_db.complete_job("src", output_s3_key="outputs/src/v.mp4", results={})
    body = client.post("/api/shorts/generate", json={"source_job_id": "src"}).json()
    run_id = body["run_id"]
    assert client.started[-1] == ("shorts", (run_id, "src", "user_a", "outputs/src/v.mp4", 5))

    runs = client.get("/api/shorts/runs").json()["runs"]
    assert [(r["run_id"], r["status"], r["source_job_id"], r["source_title"]) for r in runs] == \
        [(run_id, "pending", "src", "talk.mp4")]
    assert client.delete(f"/api/shorts/runs/{run_id}").status_code == 400      # still going

    fake_db.fail_job(run_id, "Processing failed: no moments", "no moments")
    run = client.get("/api/shorts/runs").json()["runs"][0]
    assert run["status"] == "failed" and run["error"] == "no moments"

    retried = client.post(f"/api/shorts/runs/{run_id}/retry").json()
    assert run_id not in fake_db.videos and retried["source_job_id"] == "src"
    assert client.started[-1][1][0] == retried["run_id"]

    fake_db.fail_job(retried["run_id"], "x", "x")
    assert client.delete(f"/api/shorts/runs/{retried['run_id']}").status_code == 200
    assert client.get("/api/shorts/runs").json()["runs"] == []
    # Runs never show up as projects.
    assert all(v["job_id"] == "src" for v in client.get("/api/video/history").json()["videos"])


def test_other_users_runs_are_hidden(client, fake_db):
    fake_db.create_job("r1", "user_b", "outputs/x/v.mp4", "original", "shorts", source_job_id="x")
    assert client.get("/api/shorts/runs").json()["runs"] == []
    assert client.post("/api/shorts/runs/r1/retry").status_code == 404


def test_failed_dub_can_be_tried_again_from_the_same_upload(client, fake_db, fake_storage):
    fake_db.create_job("bad", "user_a", own_key("talk.mp4"), "tamil", "audio_dub")
    fake_db.rename_job("user_a", "bad", "My talk")
    assert client.post("/api/video/bad/retry").status_code == 400        # not failed yet
    fake_db.fail_job("bad", "Processing failed: x", "x")
    new_id = client.post("/api/video/bad/retry").json()["job_id"]
    assert "bad" not in fake_db.videos
    new = fake_db.videos[new_id]
    assert (new["input_file"], new["target_language"], new["job_type"], new["display_name"]) == \
        (own_key("talk.mp4"), "tamil", "audio_dub", "My talk")
    assert client.started[-1] == ("audio", (new_id, "user_a", own_key("talk.mp4"), "tamil"))
    assert own_key("talk.mp4") not in fake_storage.deleted                 # the upload is kept
    fake_db.create_job("theirs", "user_b", "uploads/user_b/x/z.mp4", "hindi")
    fake_db.fail_job("theirs", "x", "x")
    assert client.post("/api/video/theirs/retry").status_code == 404


def test_review_pauses_then_voices_the_edited_script(client, fake_db):
    job_id = client.post("/api/video/localize", json={"file_key": own_key(), "review": True}).json()["job_id"]
    assert client.started[-1] == ("video", (job_id, "user_a", own_key(), "hindi", True, None))
    draft = [{"start_time": "00:01.00", "end_time": "00:02.00", "original_text": "Hi", "translated_text": "नमस्कार"},
             {"start_time": "00:03.00", "end_time": "00:04.00", "original_text": "Bye", "translated_text": "अलविदा"}]
    assert client.post(f"/api/video/{job_id}/approve", json={}).status_code == 400   # not paused yet
    fake_db.save_for_review(job_id, draft, {}, [])
    fake_db.videos[job_id]["updated_at"] = "2020-01-01T00:00:00Z"          # waiting for hours is fine
    body = client.get(f"/api/video/job/{job_id}").json()
    assert body["status"] == "review" and body["review"]["segments"][0]["translated_text"] == "नमस्कार"

    edits = {"lines": [{"index": 0, "translated_text": "  नमस्ते   दोस्तों "}, {"index": 9, "translated_text": "x"}]}
    assert client.post(f"/api/video/{job_id}/approve", json=edits).json()["status"] == "pending"
    assert client.started[-1] == ("after_review", (job_id, "user_a"))
    approved = __import__("json").loads(fake_db.videos[job_id]["approved_segments"])
    assert [l["translated_text"] for l in approved] == ["नमस्ते दोस्तों", "अलविदा"]


def test_review_refuses_an_empty_script(client, fake_db):
    fake_db.create_job("j", "user_a", own_key(), "hindi")
    fake_db.save_for_review("j", [{"start_time": "00:01", "end_time": "00:02", "translated_text": "एक"}], {}, [])
    r = client.post("/api/video/j/approve", json={"lines": [{"index": 0, "translated_text": "   "}]})
    assert r.status_code == 400


def test_one_upload_dubbed_into_several_languages(client, fake_db):
    body = client.post("/api/video/localize", json={
        "file_key": own_key(), "target_languages": ["tamil", "urdu", "tamil"], "source_language": "english"}).json()
    assert len(body["job_ids"]) == 2 and body["job_id"] == body["job_ids"][0]
    assert [fake_db.videos[j]["target_language"] for j in body["job_ids"]] == ["tamil", "urdu"]
    assert client.started[-1][1][-2:] == (False, "english")
    bad = client.post("/api/video/localize", json={"file_key": own_key(), "source_language": "<script>"})
    assert bad.status_code == 422


def test_unsure_language_can_be_heard_again(client, fake_db):
    fake_db.create_job("j", "user_a", own_key(), "hindi", "audio_dub")
    fake_db.save_for_review("j", [{"start_time": "00:01", "end_time": "00:02", "translated_text": "एक"}],
                            {"source_language": "tamil", "source_unsure": True, "review_requested": False}, [])
    review = client.get("/api/video/job/j").json()["review"]
    assert review["source_language"] == "tamil" and review["source_unsure"] is True
    assert client.post("/api/video/j/reanalyze", json={"source_language": "telugu"}).json()["status"] == "pending"
    assert client.started[-1] == ("audio", ("j", "user_a", own_key(), "hindi", False, "telugu"))
    assert fake_db.videos["j"]["status"] == "pending"

