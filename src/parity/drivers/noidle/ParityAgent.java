// A helper that stays on the device for one run, so that reading the screen, tapping and typing need no new process.
//
// `uiautomator dump` starts a Java program for each reading and then waits for one quiet second: about 2.5 s a time on
// the emulator, and each `adb shell input ...` about 0.25 s (measured 2026-12-21; three quarters of an Android step was
// this plumbing). This program connects once, with uiautomator's own classes as NoIdleDump does, and answers requests
// on a local socket that adb forwards. Only one UiAutomation can be connected: stop this program before running
// `uiautomator dump`.
//
//   CLASSPATH=/data/local/tmp/parity-noidle.dex:/system/framework/uiautomator.jar \
//       app_process /system/bin ParityAgent <socket name>
//
// Request: one line, words separated by blanks, texts in base64. Answer: a 4-byte length, then UTF-8 text (or a PNG)
// that starts with "OK" or "ERR". Texts of an answer are separated by the character U+0001.
//   observe <quiet ms> <first ms> <max ms>  wait until the screen is quiet, then: facts, layout XML, tooltips, a
//                                           short message shown, what the scrolling areas hold out of view, and the
//                                           parts of a text that can be tapped on their own
//   show <number> <label>                   bring one of those into view
//   tap <x> <y> | swipe <x1> <y1> <x2> <y2> <ms> | key <code> [meta] | text <base64>
//   set <l> <t> <r> <b> <base64>            replace the text of the field with these bounds (or the focused one)
//   where                                   the activity in front and whether the keyboard shows
//   shot                                    "OK" when the picture is taken, then a second answer: the PNG
//   quit

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.UiAutomation;
import android.content.ComponentName;
import android.graphics.Bitmap;
import android.graphics.Point;
import android.graphics.Rect;
import android.graphics.RectF;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.os.Bundle;
import android.os.Parcelable;
import android.os.SystemClock;
import android.text.Spanned;
import android.text.style.ClickableSpan;
import android.text.style.URLSpan;
import android.util.Base64;
import android.util.SparseArray;
import android.view.Display;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;

public class ParityAgent {
    private static UiAutomation automation;
    private static volatile long lastEvent;  // when the app last reported a change
    private static volatile long lastInput;  // when this program last sent a touch, a key or a text
    private static volatile String said = "";  // the last short message (toast), which is in no window's tree
    private static volatile long saidAt;
    private static final char SEP = '\u0001';

    public static void main(String[] args) {
        try {
            Class<?> wrapperClass = Class.forName("com.android.uiautomator.core.UiAutomationShellWrapper");
            Object wrapper = wrapperClass.getConstructor().newInstance();
            wrapperClass.getMethod("connect").invoke(wrapper);
            // The same tree as `uiautomator dump`: nodes Android calls unimportant are included.
            wrapperClass.getMethod("setCompressedLayoutHierarchy", boolean.class).invoke(wrapper, false);
            automation = (UiAutomation) wrapperClass.getMethod("getUiAutomation").invoke(wrapper);
            AccessibilityServiceInfo info = automation.getServiceInfo();
            info.flags |= AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS;
            automation.setServiceInfo(info);
            automation.setOnAccessibilityEventListener(new UiAutomation.OnAccessibilityEventListener() {
                @Override public void onAccessibilityEvent(AccessibilityEvent event) {
                    CharSequence owner = event.getPackageName();
                    CharSequence kind = event.getClassName();
                    if (event.getEventType() == AccessibilityEvent.TYPE_NOTIFICATION_STATE_CHANGED && kind != null
                            && kind.toString().startsWith("android.widget.Toast") && !event.getText().isEmpty()) {
                        StringBuilder words = new StringBuilder(owner == null ? "" : owner).append('\t');
                        for (CharSequence part : event.getText()) {
                            words.append(part).append(' ');
                        }
                        said = words.toString().replaceAll("[\\r\\n\\u0001]+", " ").trim();
                        saidAt = SystemClock.uptimeMillis();
                    }
                    if (owner == null || !owner.toString().equals("com.android.systemui")) {
                        lastEvent = SystemClock.uptimeMillis();
                    }
                }
            });
            LocalServerSocket server = new LocalServerSocket(args[0]);
            System.out.println("PARITY_AGENT_READY");
            while (true) {
                final LocalSocket socket = server.accept();
                Thread worker = new Thread(new Runnable() {
                    @Override public void run() { serve(socket); }
                });
                worker.setDaemon(true);
                worker.start();
            }
        } catch (Throwable error) {
            System.out.println("PARITY_AGENT_ERROR " + cause(error));
            System.exit(2);
        }
    }

    private static Throwable cause(Throwable error) {
        while (error.getCause() != null) {
            error = error.getCause();
        }
        return error;
    }

    private static void serve(LocalSocket socket) {
        try {
            BufferedReader in = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.UTF_8));
            DataOutputStream out = new DataOutputStream(socket.getOutputStream());
            String line;
            while ((line = in.readLine()) != null) {
                byte[] answer;
                try {
                    if (line.trim().equals("shot")) {
                        // Two answers: "OK" once the picture is taken, then the PNG, which takes longer.
                        Bitmap full = automation.takeScreenshot();
                        answer = (full == null ? "ERR no screenshot" : "OK").getBytes(StandardCharsets.UTF_8);
                        if (full != null) {
                            out.writeInt(answer.length);
                            out.write(answer);
                            out.flush();
                            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
                            full.compress(Bitmap.CompressFormat.PNG, 100, bytes);
                            answer = bytes.toByteArray();
                        }
                    } else {
                        answer = handle(line.trim().split(" "));
                    }
                } catch (Throwable error) {
                    answer = ("ERR " + cause(error)).getBytes(StandardCharsets.UTF_8);
                }
                out.writeInt(answer.length);
                out.write(answer);
                out.flush();
                if (line.trim().equals("quit")) {
                    System.exit(0);
                }
            }
        } catch (Throwable closed) {
            // The tool closed this connection.
        } finally {
            try {
                socket.close();
            } catch (Throwable ignored) {
                // Nothing left to close.
            }
        }
    }

    private static int number(String word) {
        return Integer.parseInt(word);
    }

    private static String decoded(String word) {
        return new String(Base64.decode(word, Base64.DEFAULT), StandardCharsets.UTF_8);
    }

    private static byte[] ok(String text) {
        return ("OK" + text).getBytes(StandardCharsets.UTF_8);
    }

    private static byte[] handle(String[] words) throws Exception {
        String command = words[0];
        if (command.equals("observe")) {
            return observe(number(words[1]), number(words[2]), number(words[3]));
        }
        if (command.equals("where")) {
            return ok(" keyboard=" + (keyboard() ? 1 : 0) + " activity=" + activity());
        }
        if (command.equals("tap")) {
            touch(number(words[1]), number(words[2]), number(words[1]), number(words[2]), 40);
            return ok("");
        }
        if (command.equals("swipe")) {
            touch(number(words[1]), number(words[2]), number(words[3]), number(words[4]), number(words[5]));
            return ok("");
        }
        if (command.equals("key")) {
            key(number(words[1]), words.length > 2 ? number(words[2]) : 0);
            return ok("");
        }
        if (command.equals("text")) {
            String text = decoded(words[1]);
            KeyEvent[] events = KeyCharacterMap.load(KeyCharacterMap.VIRTUAL_KEYBOARD).getEvents(text.toCharArray());
            if (events == null) {
                return "ERR no keys for this text".getBytes(StandardCharsets.UTF_8);
            }
            for (KeyEvent event : events) {
                inject(KeyEvent.changeTimeRepeat(event, SystemClock.uptimeMillis(), 0));
            }
            return ok("");
        }
        if (command.equals("set")) {
            return set(new Rect(number(words[1]), number(words[2]), number(words[3]), number(words[4])),
                    words.length > 5 ? decoded(words[5]) : "");
        }
        if (command.equals("press")) {
            return press(new Rect(number(words[1]), number(words[2]), number(words[3]), number(words[4])));
        }
        if (command.equals("show")) {
            return show(number(words[1]), words.length > 2 ? decoded(words[2]) : "");
        }
        if (command.equals("quit")) {
            return ok("");
        }
        return ("ERR unknown request " + command).getBytes(StandardCharsets.UTF_8);
    }

    // ----- input -----

    private static void inject(InputEvent event) {
        lastInput = SystemClock.uptimeMillis();
        if (!automation.injectInputEvent(event, true)) {
            throw new IllegalStateException("Android refused the input");
        }
    }

    private static void touch(int x1, int y1, int x2, int y2, int duration) {
        long down = SystemClock.uptimeMillis();
        motion(MotionEvent.ACTION_DOWN, down, x1, y1);
        if (x1 != x2 || y1 != y2) {
            long end = down + duration;
            for (long now = SystemClock.uptimeMillis(); now < end; now = SystemClock.uptimeMillis()) {
                float part = (now - down) / (float) duration;
                motion(MotionEvent.ACTION_MOVE, down, x1 + (x2 - x1) * part, y1 + (y2 - y1) * part);
                SystemClock.sleep(8);
            }
            motion(MotionEvent.ACTION_MOVE, down, x2, y2);
        } else {
            SystemClock.sleep(duration);
        }
        motion(MotionEvent.ACTION_UP, down, x2, y2);
    }

    private static void motion(int action, long down, float x, float y) {
        // The touch says it comes from a finger, as the one of `input tap` does. Without a tool type Android's file
        // list ignored every tap on a file (Trackhop #96, 2026-12-22).
        MotionEvent.PointerProperties finger = new MotionEvent.PointerProperties();
        finger.id = 0;
        finger.toolType = MotionEvent.TOOL_TYPE_FINGER;
        MotionEvent.PointerCoords point = new MotionEvent.PointerCoords();
        point.x = x;
        point.y = y;
        point.pressure = action == MotionEvent.ACTION_UP ? 0 : 1;
        point.size = 1;
        MotionEvent event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, 1,
                new MotionEvent.PointerProperties[] {finger}, new MotionEvent.PointerCoords[] {point},
                0, 0, 1, 1, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0);
        inject(event);
        event.recycle();
    }

    private static void key(int code, int meta) {
        long now = SystemClock.uptimeMillis();
        for (int action : new int[] {KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP}) {
            inject(new KeyEvent(now, SystemClock.uptimeMillis(), action, code, 0, meta,
                    KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0, InputDevice.SOURCE_KEYBOARD));
        }
    }

    // The focused field, or the only field with these bounds. The answer names what took the text: its bounds.
    private static byte[] set(Rect bounds, String text) throws Exception {
        fresh();
        AccessibilityNodeInfo root = automation.getRootInActiveWindow();
        AccessibilityNodeInfo field = root == null ? null : field(root, bounds, 0);
        if (field == null) {
            return "ERR no such field".getBytes(StandardCharsets.UTF_8);
        }
        Bundle arguments = new Bundle();
        arguments.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        lastInput = SystemClock.uptimeMillis();
        if (!field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, arguments)) {
            return "ERR the field takes no text".getBytes(StandardCharsets.UTF_8);
        }
        return ok("");
    }

    private static AccessibilityNodeInfo field(AccessibilityNodeInfo node, Rect bounds, int depth) {
        if (node == null || depth > 100) {
            return null;
        }
        if (node.isEditable()) {
            Rect box = new Rect();
            node.getBoundsInScreen(box);
            if (box.equals(bounds)) {
                return node;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo found = field(node.getChild(i), bounds, depth + 1);
            if (found != null) {
                return found;
            }
        }
        return null;
    }

    // A control's own click action. An app can report several rows as one control, of which one reacts: Flutter joins the
    // labels of a card, and the middle of the card is none of its rows (BeeCount #574, 2026-12-24).
    private static byte[] press(Rect bounds) throws Exception {
        fresh();
        AccessibilityNodeInfo root = automation.getRootInActiveWindow();
        AccessibilityNodeInfo control = root == null ? null : control(root, bounds, 0);
        if (control == null) {
            return "ERR no such control".getBytes(StandardCharsets.UTF_8);
        }
        lastInput = SystemClock.uptimeMillis();
        if (!control.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
            return "ERR the control takes no click".getBytes(StandardCharsets.UTF_8);
        }
        return ok("");
    }

    // The innermost control with these bounds.
    private static AccessibilityNodeInfo control(AccessibilityNodeInfo node, Rect bounds, int depth) {
        if (node == null || depth > 100) {
            return null;
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo found = control(node.getChild(i), bounds, depth + 1);
            if (found != null) {
                return found;
            }
        }
        Rect box = new Rect();
        node.getBoundsInScreen(box);
        return node.isClickable() && node.isEnabled() && box.equals(bounds) ? node : null;
    }

    // ----- reading -----

    private static void fresh() {
        try {
            UiAutomation.class.getMethod("clearCache").invoke(automation);  // Android 14 and later
        } catch (Throwable older) {
            try {
                automation.setServiceInfo(automation.getServiceInfo());  // this clears the cache too
            } catch (Throwable ignored) {
                // The nodes are read as they are.
            }
        }
    }

    // Quiet: the app reported a change after the last input and none for `quiet` ms, or none at all for `first` ms.
    private static boolean settle(int quiet, int first, int max) throws InterruptedException {
        long end = SystemClock.uptimeMillis() + max;
        while (true) {
            long now = SystemClock.uptimeMillis();
            boolean answered = lastEvent > lastInput;
            if (answered ? now - lastEvent >= quiet : now - lastInput >= first) {
                return true;
            }
            if (now >= end) {
                return false;
            }
            Thread.sleep(15);
        }
    }

    private static byte[] observe(int quiet, int first, int max) throws Exception {
        boolean idle = settle(quiet, first, max);
        fresh();
        long seen = lastEvent;
        File out = new File("/data/local/tmp/parity_agent_" + Thread.currentThread().getId() + ".xml");
        SparseArray<List<AccessibilityWindowInfo>> all = automation.getWindowsOnAllDisplays();
        Class<?> dumper = Class.forName("com.android.uiautomator.core.AccessibilityNodeInfoDumper");
        Class<?> globalClass = Class.forName("android.hardware.display.DisplayManagerGlobal");
        Object global = globalClass.getMethod("getInstance").invoke(null);
        Method dump = null;
        for (Method method : dumper.getMethods()) {
            if (method.getName().equals("dumpWindowsToFile") && method.getParameterTypes().length == 3) {
                dump = method;
            }
        }
        if (dump == null) {
            return "ERR this Android cannot dump all windows".getBytes(StandardCharsets.UTF_8);
        }
        dump.invoke(null, all, out, global);
        String xml = new String(Files.readAllBytes(out.toPath()), StandardCharsets.UTF_8);
        out.delete();
        StringBuilder tips = new StringBuilder();
        for (AccessibilityWindowInfo window : automation.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_APPLICATION) {
                collectTooltips(window.getRoot(), tips, 0);
            }
        }
        StringBuilder parts = new StringBuilder();
        for (AccessibilityWindowInfo window : automation.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_APPLICATION) {
                textParts(window.getRoot(), parts, 0);
            }
        }
        StringBuilder beyond = new StringBuilder();
        for (Beyond part : beyond(beyond)) {
            beyond.append(part.line()).append('\n');
        }
        // A change that arrived while the tree was being read: the reading may mix two screens.
        boolean steady = lastEvent == seen;
        return ok(" idle=" + (idle && steady ? 1 : 0) + " keyboard=" + (keyboard() ? 1 : 0) + " activity=" + activity()
                + SEP + xml + SEP + tips + SEP + (saidAt >= lastInput ? said : "") + SEP + beyond + SEP + parts);
    }

    private static boolean keyboard() {
        for (AccessibilityWindowInfo window : automation.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD) {
                return true;
            }
        }
        return false;
    }

    private static String activity() throws Exception {
        Object service = Class.forName("android.app.ActivityTaskManager").getMethod("getService").invoke(null);
        Object task = service.getClass().getMethod("getFocusedRootTaskInfo").invoke(service);
        if (task == null) {
            return "";
        }
        ComponentName top = (ComponentName) Class.forName("android.app.TaskInfo").getField("topActivity").get(task);
        return top == null ? "" : top.flattenToShortString();
    }

    // ----- what the scrolling areas hold outside the part that is shown -----

    private static final int MOST_BEYOND = 60;

    /** One control or text that is part of a scrolling area of this screen, but not in view. */
    private static final class Beyond {
        AccessibilityNodeInfo node;
        String way;  // where it is, seen from what is shown: down, up, right or left
        String label;

        String line() {
            StringBuilder flags = new StringBuilder();
            flags.append(node.isClickable() ? "c" : "").append(node.isLongClickable() ? "l" : "")
                    .append(node.isCheckable() ? "k" : "").append(node.isChecked() ? "x" : "")
                    .append(node.isEnabled() ? "e" : "").append(node.isEditable() ? "t" : "")
                    .append(node.isPassword() ? "p" : "").append(node.isSelected() ? "s" : "")
                    .append(node.isFocusable() ? "f" : "");
            return "N\t" + way + "\t" + plain(node.getClassName()) + "\t" + flags + "\t" + plain(node.getText()) + "\t"
                    + plain(node.getContentDescription()) + "\t" + plain(node.getHintText()) + "\t"
                    + plain(node.getViewIdResourceName()) + "\t" + inner(node);
        }
    }

    private static String plain(CharSequence text) {
        String words = text == null ? "" : text.toString().replaceAll("[\\s\u0001]+", " ").trim();
        return words.length() > 160 ? words.substring(0, 160) : words;
    }

    private static String own(AccessibilityNodeInfo node) {
        String text = plain(node.getText());
        return text.length() > 0 ? text : plain(node.getContentDescription());
    }

    private static String inner(AccessibilityNodeInfo node) {
        StringBuilder words = new StringBuilder();
        inner(node, words, 0);
        return plain(words);
    }

    private static void inner(AccessibilityNodeInfo node, StringBuilder words, int depth) {
        for (int i = 0; i < node.getChildCount() && depth < 20 && words.length() < 160; i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                String label = own(child);
                if (label.length() > 0 && words.indexOf(label) < 0) {
                    words.append(words.length() > 0 ? " " : "").append(label);
                }
                inner(child, words, depth + 1);
            }
        }
    }

    // The parts in reading order. Which way each area can still move goes to `areas`, one line each.
    private static List<Beyond> beyond(StringBuilder areas) {
        List<Beyond> found = new ArrayList<>();
        for (AccessibilityWindowInfo window : automation.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_APPLICATION) {
                areas(window.getRoot(), areas, found, 0);
            }
        }
        return found;
    }

    private static void areas(AccessibilityNodeInfo node, StringBuilder areas, List<Beyond> found, int depth) {
        if (node == null || depth > 100 || !node.isVisibleToUser()) {
            return;
        }
        boolean forward = false;
        boolean back = false;
        for (AccessibilityNodeInfo.AccessibilityAction action : node.getActionList()) {
            int id = action.getId();
            forward |= id == AccessibilityNodeInfo.ACTION_SCROLL_FORWARD;
            back |= id == AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD;
        }
        if (node.isScrollable() || forward || back) {
            Rect box = new Rect();
            node.getBoundsInScreen(box);
            areas.append("A\t[").append(box.left).append(',').append(box.top).append("][").append(box.right).append(',')
                    .append(box.bottom).append("]\t").append(forward ? "f" : "").append(back ? "b" : "").append('\t')
                    .append(plain(node.getClassName())).append('\n');
            int before = found.size();
            hidden(node, box, found, 0);
            if (plain(node.getClassName()).contains("ViewPager")) {
                // The pages beside the one shown are screens of their own, with a way of their own to them. WordPress keeps its post
                // settings beside the editor and lets nobody swipe there: "Slug" was offered on the editor and could not be reached.
                Rect part = new Rect();
                for (int i = found.size() - 1; i >= before; i--) {
                    found.get(i).node.getBoundsInScreen(part);
                    if (part.left >= box.right || part.right <= box.left) {
                        found.remove(i);
                    }
                }
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            areas(node.getChild(i), areas, found, depth + 1);
        }
    }

    private static void hidden(AccessibilityNodeInfo node, Rect area, List<Beyond> found, int depth) {
        for (int i = 0; i < node.getChildCount() && depth < 60 && found.size() < MOST_BEYOND; i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child == null || (child.isVisibleToUser() && child.isScrollable())) {
                continue;  // an area inside this one speaks for itself
            }
            boolean control = child.isClickable() || child.isLongClickable() || child.isCheckable() || child.isEditable();
            if (!child.isVisibleToUser() && (control || own(child).length() > 0)) {
                Rect box = new Rect();
                child.getBoundsInScreen(box);
                Beyond part = new Beyond();
                part.node = child;
                part.way = box.top >= area.bottom ? "down" : box.bottom <= area.top ? "up"
                        : box.left >= area.right ? "right" : box.right <= area.left ? "left" : "";
                String label = own(child);
                part.label = label.length() > 0 ? label : inner(child);
                if (part.way.length() > 0) {
                    found.add(part);
                }
                if (control) {
                    continue;  // its texts are its label
                }
            }
            hidden(child, area, found, depth + 1);
        }
    }

    // Brings the part with this number (as the last reading counted them) and this label into view.
    private static byte[] show(int number, String label) throws Exception {
        fresh();
        List<Beyond> found = beyond(new StringBuilder());
        if (number < 0 || number >= found.size() || !found.get(number).label.equals(label)) {
            return "ERR the screen has changed".getBytes(StandardCharsets.UTF_8);
        }
        lastInput = SystemClock.uptimeMillis();
        if (!found.get(number).node.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SHOW_ON_SCREEN.getId())) {
            return "ERR the application does not bring it into view".getBytes(StandardCharsets.UTF_8);
        }
        return ok("");
    }

    // ----- the parts of a text that can be tapped on their own -----

    private static final int MOST_PARTS = 30;

    // A text can hold parts that react to a tap while the text as a whole does not: Nextcloud Deck draws the boxes of a
    // card's description as such parts, and the layout names only the whole text (Deck #1720, 2026-12-23). One line each:
    // where the part's first line of letters is, and its words. A web address is left out: it leads out of the app.
    private static void textParts(AccessibilityNodeInfo node, StringBuilder lines, int depth) {
        if (node == null || depth > 100) {
            return;
        }
        CharSequence text = node.getText();
        if (text instanceof Spanned && node.isVisibleToUser() && node.isEnabled() && !node.isEditable()) {
            Spanned spanned = (Spanned) text;
            ClickableSpan[] spans = spanned.getSpans(0, spanned.length(), ClickableSpan.class);
            for (int i = 0; i < spans.length && i < MOST_PARTS; i++) {
                int from = spanned.getSpanStart(spans[i]);
                int to = Math.min(spanned.getSpanEnd(spans[i]), from + 200);
                boolean whole = node.isClickable() && from == 0 && spanned.getSpanEnd(spans[i]) == spanned.length();
                if (from < 0 || to <= from || whole || spans[i] instanceof URLSpan) {
                    continue;
                }
                String words = plain(spanned.subSequence(from, to));
                Rect box = place(node, from, to - from);
                if (words.length() > 0 && box != null) {
                    if (from == 0 || spanned.charAt(from - 1) == '\n') {
                        // What is drawn before the first letter of a line, such as a box to tick, belongs to the part.
                        Rect all = new Rect();
                        node.getBoundsInScreen(all);
                        box.left = Math.max(Math.min(box.left, all.left), 0);
                    }
                    lines.append('[').append(box.left).append(',').append(box.top).append("][").append(box.right)
                            .append(',').append(box.bottom).append("]\t").append(words).append('\n');
                }
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            textParts(node.getChild(i), lines, depth + 1);
        }
    }

    // Where the first line of these letters is on the screen; null when the application does not tell, or it is not shown.
    private static Rect place(AccessibilityNodeInfo node, int start, int length) {
        String key = AccessibilityNodeInfo.EXTRA_DATA_TEXT_CHARACTER_LOCATION_KEY;
        Bundle asked = new Bundle();
        asked.putInt(AccessibilityNodeInfo.EXTRA_DATA_TEXT_CHARACTER_LOCATION_ARG_START_INDEX, start);
        asked.putInt(AccessibilityNodeInfo.EXTRA_DATA_TEXT_CHARACTER_LOCATION_ARG_LENGTH, length);
        if (!node.refreshWithExtraData(key, asked)) {
            return null;
        }
        Parcelable[] letters = node.getExtras().getParcelableArray(key);
        RectF line = null;
        for (int i = 0; letters != null && i < letters.length; i++) {
            RectF letter = (RectF) letters[i];
            if (letter == null || letter.width() <= 0) {
                continue;
            }
            if (line == null) {
                line = new RectF(letter);
            } else if (Math.abs(letter.top - line.top) < line.height() / 2) {
                line.union(letter);
            } else {
                break;
            }
        }
        if (line == null) {
            return null;
        }
        Rect box = new Rect();
        line.round(box);
        return box;
    }

    private static void collectTooltips(AccessibilityNodeInfo node, StringBuilder lines, int depth) {
        if (node == null || depth > 100) {
            return;
        }
        if (node.isVisibleToUser()) {
            CharSequence tip = node.getTooltipText();
            if (tip != null && tip.toString().trim().length() > 0) {
                Rect box = new Rect();
                node.getBoundsInScreen(box);
                lines.append('[').append(box.left).append(',').append(box.top).append("][")
                        .append(box.right).append(',').append(box.bottom).append("]\t")
                        .append(tip.toString().replaceAll("[\\t\\r\\n\\u0001]+", " ").trim()).append('\n');
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            collectTooltips(node.getChild(i), lines, depth + 1);
        }
    }
}
