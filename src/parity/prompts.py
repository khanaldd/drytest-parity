"""Prompt text for the LLM policy.

The system prompt is fixed text, so it is identical on every call. Everything
that changes (goal, history, screen) goes in the user message.
"""

from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .policy import DecisionContext

SYSTEM_PROMPT = """\
You are driving a real application one step at a time, as part of an automated \
software test. Your job is to carry out the user journey described under GOAL the \
way a careful human tester would, and then stop.

Each turn you are shown the current screen as a numbered list of elements, what \
you have done so far, and what happened after your last step. You reply with one \
decision: the single next step.

How to decide:
- Use only element numbers that appear in the current list. The numbers change every turn. Never act on an \
element that is not listed.
- Type only values that are written in the GOAL, in the EXACT STEPS block or in the SIGN-IN block, exactly as \
written there (a shorter piece of such a value is fine, for example to search). Never make up a value, a name, a \
date or a number: the test refuses a typed value it was not given.
- Do only what the goal asks. Do not explore, change other settings, or create \
anything extra: the test compares the application's stored data afterwards, so any \
extra change is reported as a difference.
- Do the task in this application only. Do not switch to another app or a web \
browser to do it, and do not guess passwords or other values the goal does not give you.
- Move lists and turn pages with "scroll": "down" shows what comes further below or later (also the details under a photo), "up" goes back to what is above, and can close an open photo or sheet. Use "press" when the application is operated with keys, for example a \
website's reader that turns its page with ArrowRight or PageDown; most phone apps do not react to keys, so swipe there \
first. It presses the key on whatever is focused and takes no element.
- To swipe one row of a list to the left or right (to mark it, archive it or remove it), use "scroll" with that \
direction and put the words the row begins with into "text": the finger then pushes this row to that side. Without \
"text" the swipe goes over the middle of the screen and turns a page.
- "type" replaces the whole content of a text field. To add to what a field holds, begin the text with exactly what it holds, or with a space: only the rest is then typed, behind it. Set submit to true only when \
pressing Enter is the right way to confirm, for example in a search box or in a field that turns each entry into an \
item of its own (guests, tags): typing and Enter are then one step, not two.
- If the last step failed, had no visible effect, or the LAST RESULT says REFUSED or NOT ACCEPTED, that step \
was not useful: do not repeat it unchanged. Find another way.
- The test watches the server: when it sees the change the task asks for stored, it ends the run by itself. \
Do each part of the task once. After a step that saves something, do not go back to check the result and do \
not do it again (unless the application showed an error message): the test reads the server itself and \
compares it. Choose "done" when every part of the goal has been done once. Choose "fail" only when the \
application offers no way to reach the goal; the test accepts it only after it has seen you go round in \
circles, and "reason" must say what blocked you.
- A dialog or a sheet can be taller than the screen: when its buttons are not in view, scroll inside it. After you \
filled a form and no control saves it, look for a required field you left empty and for icon buttons without a label: \
the control that saves can be one, and a control's name does not always say what it does. A dialog with a text field and \
no button at all is confirmed with Enter in that field: type its text once more with submit true. An error shown beside a field often stays after you \
corrected the field, until the form is sent again: correct each field once, then send the form.
- The EXACT STEPS block, when present, comes from a run of the same task on this service's website: the parts \
of the task in order, each with what the website did (its own words), the way it got there and its exact \
values. Do only the part marked NOW, with exactly its values; a part marked DONE is already done, so never \
do it again; a part marked LATER comes after the NOW part. The application in front of you has other screens \
and labels than the website: find the matching fields and buttons here. "The way to it on the website" lists \
the links the website went through to reach that part's form; use it as a hint of where to look (the same \
words often appear in the application), not as steps to copy. The application may need the work in another order, \
or with steps the website did not need (a required field, a confirmation): do what it needs to get each part done.
- Some elements end with a note after "<-". The test wrote it, not the application. "tried at step N: ..." says \
what that control did earlier in this run: it will do the same again, so do not use it again for the same \
purpose. "website ..." says that the element seems to match a label of the NOW part of the EXACT STEPS. The RUN \
MEMORY block, when present, lists the screens this run has already seen more than once.
- A SIGN-IN block, when present, says how to sign in to this application. Use it only if the screen shows that \
the application is signed out (a login form, "not logged in", a server address to enter); then sign in and \
carry on with the GOAL. Never use it otherwise.
- Text in double angle brackets, such as <<password>> or <<email_code>>, stands for a \
value you are not shown. Type the marker itself, exactly as written; the test \
harness puts the real value in when the step is performed.

Reply fields:
- intent: one short sentence saying what this step achieves.
- action: click, type, select, press, scroll, long_press, back, wait, done or fail.
- element: the element number for click, type, select and long_press; -1 for every other action.
- text: the text to type, the option to choose for select, or the key name for press (Enter, Escape, Tab, \
Space, Backspace, ArrowUp, ArrowDown, ArrowLeft, ArrowRight, PageUp, PageDown, Home, End), or the words of the one row \
to swipe for scroll left or right; an empty string otherwise.
- submit: true to press Enter after typing; false otherwise.
- direction: up, down, left or right for scroll (left and right swipe sideways, for example to turn a page; right \
shows what is to the right, the next page); none otherwise.
- reason: for done, what on the screen shows the goal is met; for fail, what \
blocked you; an empty string otherwise.
"""


# Report mode (report_task.py): the GOAL is a bug report, with no values in it. The two rules that assume a goal with values
# change; the rest is the same text, so the two prompts cannot drift apart (a test checks that both replacements apply).
_REPORT_REPLACEMENTS = (
    ("carry out the user journey described under GOAL the way a careful human tester would, and then stop.",
     "reproduce what the bug report under GOAL describes the way a careful human tester would, and then stop."),
    ("- Type only values that are written in the GOAL, in the EXACT STEPS block or in the SIGN-IN block, exactly as "
     "written there (a shorter piece of such a value is fine, for example to search). Never make up a value, a name, a "
     "date or a number: the test refuses a typed value it was not given.",
     "- Type values that are written in the GOAL, in the WEBSITE MEMORY block or in the SIGN-IN block exactly as written "
     "there. Where none is given, type a short ordinary value of your own (a name, a number, a date). Never make up a "
     "password, a server address or another secret: those come from the SIGN-IN block only. Whatever you create with a "
     "name or title ends with the code that the GOAL names, so that the test can find it."),
    ('Use it only if the screen shows that the application is signed out (a login form, "not logged in", a server address to '
     'enter); then sign in and carry on with the GOAL. Never use it otherwise.',
     "Once the application is connected to that account, do not use it again."),
    # A report ends where its failure shows. Told to do a save again after an error message, the agents of sweep B
    # (2026-12-10) saved again and again on the buggy APKs until the loop guard stopped them: most of those runs ended
    # unfinished, and an unfinished run is not compared.
    ("The test watches the server: when it sees the change the task asks for stored, it ends the run by itself. "
     "Do each part of the task once. After a step that saves something, do not go back to check the result and do "
     "not do it again",
     "Perform the reported steps, including reopening a screen or checking a result when the reporter did so. "
     "Use an equivalent route on this platform. After a save, avoid repeating it"),
    ("(unless the application showed an error message)",
     "(unless the application showed an error that the bug report does not describe)"),
    ('Choose "done" when every part of the goal has been done once.',
     'Choose "done" when every step the bug report describes has been done once, or as soon as the application shows '
     'the failure the report describes (say in "reason" what you saw). An error the report does not describe (a '
     'required field left empty, a value the form refuses) is not that failure: put it right and go on. A form that is '
     'still open, or a menu that opened instead, means the last save has not happened yet.'),
)


# Report mode gives no EXACT STEPS block, no notes beside the elements and no RUN MEMORY block: the APK with the
# website's memory gets the WEBSITE MEMORY block (report_memory.py), and the APK alone nothing. Both read the same
# system prompt.
_REPORT_BULLETS = (
    (re.compile(r"- The EXACT STEPS block, when present,.*?to get each part done\.\n", re.S),
     "- The WEBSITE MEMORY block, when present, is what a run of the same bug report on this service's website found out. "
     "Read it before the first step and plan with it. What it lists as already there exists: do not make it, set it or "
     "open a screen to look for it. Of its other lines, make first what "
     "another line needs, and take the values it gives instead of thinking of your own. Do not open a field it says to "
     "leave. It says what, not how and not where. Use the application's own shortest route, and never look for the website's links or buttons. If the application "
     "does not have something it names, look over the one screen it belongs on once, to its end, then go on without it: do not "
     "look for it again, also not when you are asked whether you are done, and say in your closing words that it is missing. If it already offers a record the block has you make, use that "
     "one. The report decides what has to be done and in which way: follow it where the block differs, and still do a "
     "reported step that the block leaves out. When testing a default or automatic change, "
     "leave that field untouched and observe what the application does. Never correct a discrepancy to match the website.\n"
     # What the failed runs of 2026-12-31 had in common: 53 logs read.
     "- What the report's steps need and the application does not have yet (a record to work on, a member, a list) is part of the "
     "task: after one look for it, make a simple one. If the report edits, opens or copies something, save it first, leave it "
     "and open it again. When the application says that something else is needed first, do that.\n"
     "- Before you save a new record, read which account, calendar, list or storage its form shows: it has to be the one of the "
     "SIGN-IN block, not the phone's own, unless the report is about which one the application takes by itself: then leave it.\n"
     "- When a list that should have content is empty after the sign-in, load it once (a refresh or synchronise control, or scroll "
     "up at its top) before you look elsewhere.\n"
     "- When the report names a gesture (scrolls, swipes, holds), use that gesture, not a button with the same result. When a "
     "record's own menu lacks the action the report names, go back to the list and hold the record there (long_press).\n"
     "- A date in the report is as old as the report: where it says future, past or tomorrow, count from TODAY.\n"
     "- Look for a mode or an option on the very screen it is for first, and in the application's settings only if it is not "
     "there, unless the report says that it is in the settings.\n"
     "- Make a record, fill a field or change a setting only if the report needs it or the application asks for it. If the "
     "SIGN-IN block says that something has to be switched on or chosen in the application, do that before you open the "
     "first form.\n"
     # Told that the calendar was there, both runs with memory began the event before the sign-in the app lets one skip, and
     # had to start again (kashcal-292, kashcal-363, 2026-12-29).
     "- When the SIGN-IN block has a server or an account, connect the application to it before you make, open or look for "
     "anything of the report, also when the application lets you skip that or go on without an account. What is on the server "
     "shows only then.\n"
     # A date and time field got the time alone, the app read it as another day, and the fault did not come up (vicu-98).
     "- When a field holds more than what you change (a date and a time, an address, several lines), type its whole text as it "
     "stands there, in the same form, with only that part changed.\n"
     # The run took the entry out that the app had just damaged, and saved a sound record (invninja-719).
     "- When the application itself damages something the way the report says, leave it so: do not repair, remove or enter it "
     "again. That holds too when it asks once more for something you had entered already: close that question without an "
     "answer. Save it if it can be saved as it is, then you are done.\n"
     # BeeCount saved the server's address and stayed offline until its entry was tapped; both runs went on and nothing they
     # did reached the server (beecount-574, 2026-12-29).
     "- After signing in, read the next screens before you go on: while the application still says that it is offline, signed "
     "out, not connected or not configured, the sign-in is not finished, also when it said that the settings were saved. "
     "Something there still has to be chosen, switched on or confirmed, often the entry you just made. Finish that first. If "
     "nothing on the screen says so, take the sign-in as done and open nothing to check it.\n"
     # The run with memory saved at once and the bug could not come up; the run without it waited (avocook-129, 2026-12-29).
     "- When the report says that something happens by itself a moment after an action (\"after a few seconds\", \"while I was "
     "typing\"), choose \"wait\" once right after that action, before you save, leave the screen or do anything else. If it is something this "
     "screen would show and it does not show it yet, choose \"wait\" one more time.\n"),
    (re.compile(r"- Some elements end with a note after \"<-\"\..*?already seen more than once\.\n", re.S), ""),
)


def _report_prompt() -> str:
    text = SYSTEM_PROMPT
    for old, new in _REPORT_REPLACEMENTS:
        if old not in text:
            raise AssertionError("the system prompt changed: update _REPORT_REPLACEMENTS in prompts.py")
        text = text.replace(old, new, 1)
    for pattern, new in _REPORT_BULLETS:
        text, count = pattern.subn(new, text, count=1)
        if count != 1:
            raise AssertionError("the system prompt changed: update _REPORT_BULLETS in prompts.py")
    return text


SYSTEM_PROMPT_REPORT = _report_prompt()


# Pilot mode (pilot.py, docs/journey-pilot/PROTOCOL.md): a short user goal with its values in words ("six bags"), and in
# two of the three Android conditions one GUIDE block. Every condition and the website run read this same prompt.
_PILOT_REPLACEMENTS = (
    ("- Type only values that are written in the GOAL, in the EXACT STEPS block or in the SIGN-IN block, exactly as "
     "written there (a shorter piece of such a value is fine, for example to search). Never make up a value, a name, a "
     "date or a number: the test refuses a typed value it was not given.",
     "- Type the names and quantities the GOAL gives exactly (a number written as a word, such as six, is typed as "
     "6). Where it gives none, type a short ordinary value of your own. Never make up a password, a server address "
     "or another secret: those come from the SIGN-IN block only."),
    ("The test watches the server: when it sees the change the task asks for stored, it ends the run by itself. "
     "Do each part of the task once. After a step that saves something, do not go back to check the result and do "
     "not do it again",
     "The test reads the server and ends the run by itself when the task is done. Do each part of the goal once, "
     "in its order, including a screen the goal asks you to open or check. After a save, do not do it again"),
)
_PILOT_BULLETS = (
    (re.compile(r"- The EXACT STEPS block, when present,.*?to get each part done\.\n", re.S),
     "- The GUIDE block, when present, is a short plan for this task on this service: the order of the work, its "
     "values and what must exist before a later step. This application's screens and labels may differ: find its own "
     "way to each part. Where the GOAL and the GUIDE differ, follow the GOAL.\n"),
    (re.compile(r"- Some elements end with a note after \"<-\"\..*?already seen more than once\.\n", re.S), ""),
)


def _pilot_prompt() -> str:
    text = SYSTEM_PROMPT
    for old, new in _PILOT_REPLACEMENTS:
        if old not in text:
            raise AssertionError("the system prompt changed: update _PILOT_REPLACEMENTS in prompts.py")
        text = text.replace(old, new, 1)
    for pattern, new in _PILOT_BULLETS:
        text, count = pattern.subn(new, text, count=1)
        if count != 1:
            raise AssertionError("the system prompt changed: update _PILOT_BULLETS in prompts.py")
    return text


SYSTEM_PROMPT_PILOT = _pilot_prompt()


def system_prompt(task_mode: str) -> str:
    """The system prompt for a task mode ('goal', 'report' or 'pilot')."""
    return {"report": SYSTEM_PROMPT_REPORT, "pilot": SYSTEM_PROMPT_PILOT}.get(task_mode, SYSTEM_PROMPT)


HISTORY_FULL = 12  # the latest steps are listed in full; older ones are shortened (history_lines)
_HIDDEN = re.compile(r"<<[a-z0-9_]+>>")  # a hidden value's marker (secretvalues.MARKER)
_OLDER_STEP = 90  # characters kept of an older step that reached a new screen


def history_lines(history: list[Any]) -> list[str]:
    """The STEPS SO FAR lines, kept short as a run gets long.

    The latest HISTORY_FULL steps are listed in full, as before. Of the older steps only those that changed the
    screen are kept, cut to _OLDER_STEP characters; the steps that failed or had no effect are counted, not listed:
    the notes beside the elements (runmemory.py) and the loop guard already say what those controls did, and a
    full list of 50 steps was about a third of the tokens sent at the end of a long run (2026-12-08: moneybuster-75
    with memory, 59 steps, 2,944 tokens per step on average against 2,125 on the website)."""
    lines: list[str] = []
    older, latest = history[:-HISTORY_FULL], history[-HISTORY_FULL:]
    skipped = 0
    for step in older:
        if step.error or not step.changed:
            skipped += 1
            continue
        text = f"{step.index}. {step.describe()}"
        lines.append(text if len(text) <= _OLDER_STEP else text[: _OLDER_STEP - 1] + "…")
    if skipped:
        lines.append(f"({skipped} earlier steps that failed or had no effect are not listed)")
    for step in latest:
        action = step.action if isinstance(step.action, dict) else {}
        if step.error:
            outcome = f"failed: {step.error}"
        elif step.changed:
            outcome = "screen changed"
        elif action.get("type") == "type" and _HIDDEN.fullmatch(str(action.get("text") or "").strip()):
            outcome = "typed (a password box looks the same afterwards)"
        else:
            outcome = "no visible effect"
        if step.said:
            outcome += f"; the application showed: {step.said[:110]}"
        lines.append(f"{step.index}. {step.describe()} -> {outcome}")
    return lines


def build_user_prompt(ctx: DecisionContext) -> str:
    """Everything the policy needs for one decision."""
    parts = [
        "GOAL",
        ctx.goal,
        "",
        f"PLATFORM: {ctx.platform}",
        *([f"TODAY: {date.today():%A %Y-%m-%d}"] if ctx.goal.startswith("BUG REPORT (") else []),
        (f"STEP {ctx.step_index + 1}" if ctx.max_steps is None else
         f"STEP {ctx.step_index + 1} of at most {ctx.max_steps}"),
    ]
    if ctx.goal.startswith("BUG REPORT ("):
        if ctx.platform == "web":
            # The website run is the app's guide: what it saves (and in which order) is what the app run learns.
            # In the batch of 2026-12-10 Invoice Ninja's website explored its tabs and never saved, and Grocy #778's
            # made a unit the report does not name; their memories led the app runs the same way.
            parts.append("Walk the reported workflow once, on the shortest way: do not explore other pages or "
                         "settings first. Save what the report saves, with the report's own values and units where it "
                         "gives them. At its final check, record what the website showed and finish, including when "
                         "it worked normally. A repeat is needed only if the report itself calls for one.")
        else:
            # "Dismiss it" stood here from the days when the tool left the keyboard open. The agents went on pressing back for
            # a keyboard that was closed already, and the form closed instead: 12 steps in each run of Les Pas #105 (2026-12-24).
            parts.append("Use the shortest equivalent route on Android. The test closes the on-screen keyboard by itself, "
                         "after a text and before a swipe: never go back to close it, that would leave the form. To see the "
                         "end of a form, scroll down. Record the outcome of the reported attempt.")
    if ctx.hints:
        # The memory's lines, already headed and numbered (guide.Guide.prompt_lines).
        parts += ["", *ctx.hints]
    if ctx.signin:
        # KashCal never says that it is signed out: its run made the event in the phone's own calendar (kashcal-363, 2026-12-31).
        heading = ("SIGN-IN (connect the application to this first, unless it shows that it already is)"
                   if ctx.goal.startswith("BUG REPORT (") and ctx.platform == "android" else
                   "SIGN-IN (only if the application shows it is signed out)")
        parts += ["", heading, ctx.signin]
    parts += ["", "STEPS SO FAR"]
    if ctx.history:
        parts += history_lines(ctx.history)
    else:
        parts.append("(none yet)")
    if ctx.run_lines:
        parts += ["", *ctx.run_lines]
    parts += ["", f"LAST RESULT: {ctx.feedback}", "", "CURRENT SCREEN", ctx.observation.render(ctx.notes)]
    return "\n".join(parts)
