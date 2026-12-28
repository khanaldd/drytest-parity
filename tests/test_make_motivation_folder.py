"""scripts/make_motivation_folder.py: the parts that turn a run into the motivation folder's files."""

import importlib.util
from pathlib import Path

from test_journey_report import FOUND, LOST, make_run

from parity.journey_report import load_run

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("make_motivation_folder", ROOT / "scripts" / "make_motivation_folder.py")
folder_maker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(folder_maker)


def test_logs_lose_local_paths_and_private_chat_addresses():
    text = (f"12:00:01  run1 started\n"
            f"12:00:02  Muse side chat of this run: https://muse.ai/thread/1234\n"
            f"12:00:03  evidence: {folder_maker.ROOT / 'results' / 'x'}\n")
    cleaned = folder_maker.clean(text)
    assert "muse.ai/thread" not in cleaned
    assert str(folder_maker.ROOT) not in cleaned and "<project>" in cleaned
    assert cleaned.startswith("12:00:01  run1 started\n")


def test_each_step_gets_its_place_in_the_recording(tmp_path):
    run = load_run(make_run(tmp_path, "run2", "test-android", "android", "1", "step_limit", LOST, "none"))
    # Steps are logged after they are done; step 1 took 3 s to decide and 1 s to do (make_run's timings).
    log = "\n".join(f"10:{minute:02d}:{second:02d}  [android] milestone-issue  step {n}: x [y]"
                    for n, (minute, second) in enumerate([(0, 10), (1, 0), (3, 0), (3, 30), (4, 0), (4, 10), (4, 20)],
                                                         start=1))
    places = folder_maker.recording_places(run, log)
    # The recording starts about 3 + 1 + 3 s before step 1 is logged (10:00:03).
    assert places[1] == "part 1, 0:06"
    assert places[3] == "part 2, 0:06"  # 10:03:00 is 177 s in, less the 1 s the step took: 176 s = part 2, 0:06
    assert set(places) == set(range(1, 8))


def test_steps_text_has_one_entry_per_step_with_its_note_and_recording_place(tmp_path):
    run = load_run(make_run(tmp_path, "run3", "test-android", "android", "2", "completed", FOUND, "full"))
    text = folder_maker.steps_text(run, {1: "part 1, 0:06"})
    assert text.startswith("Steps of: App 15.1.0, memory full (run3)\n")
    assert 'Step  1  tap "My Repositories"  ->  screen changed  [recording: part 1, 0:06]' in text
    assert '          agent:  "Enter the title"' in text
    assert text.count("\nStep ") == len(FOUND)


def test_recordings_get_names_that_say_which_test_and_which_part(tmp_path):
    source = tmp_path / "run"
    source.mkdir()
    for name in ("recording-01.mp4", "recording-02.mp4"):
        (source / name).write_bytes(b"x")
    names = folder_maker.copy_recordings(source, tmp_path / "out", "1-apk-alone")
    assert names == ["1-apk-alone-part1.mp4", "1-apk-alone-part2.mp4"]
    web = tmp_path / "web"
    web.mkdir()
    (web / "recording.webm").write_bytes(b"x")
    assert folder_maker.copy_recordings(web, tmp_path / "out", "2-website") == ["2-website.webm"]


def test_step_times_count_only_the_journeys_own_first_steps():
    # A run log: the sign-in's steps, the journey's steps, then the replay's steps with the same numbers.
    log = "\n".join([
        '09:58:00  [android] android-login  step 1: Start the setup [click on button "Get started"]',
        '09:58:30  [android] android-login  step 2: Sign in [click on button "Login"]',
        "10:00:00  [android] milestone-issue  step 1: Open my repositories [click]",
        "10:00:40  [android] milestone-issue  step 2: Open Releases [click]",
        "10:00:41  [android] milestone-issue  REPLAY  repeating this run's own steps without the LLM",
        "10:05:00  [android] milestone-issue  step 1: Open my repositories [click]",
        "10:05:10  [android] milestone-issue  step 2: Open Releases [click]",
    ])
    times = folder_maker.step_times(log, "milestone-issue")
    assert sorted(times) == [1, 2]
    assert (times[2] - times[1]).total_seconds() == 40  # the test's own times, not the replay's (10 s) or sign-in's
