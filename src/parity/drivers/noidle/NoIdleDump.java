// Reads the layout tree of the screen like `uiautomator dump`, but also on a screen that never becomes idle.
//
// `uiautomator dump` waits until the app has sent no accessibility event for one second, at most ten seconds, and
// otherwise stops with "ERROR: could not get idle state." Some screens change all the time: Grocy Android 3.3.0's
// Purchase page sends a "content changed" event about every 0.1 s, so it can never be dumped. This program does what
// uiautomator's own DumpCommand does (the same classes, from /system/framework/uiautomator.jar), with a short wait
// for idle that is allowed to time out.
//
// Built by build.sh into noidle.dex; the Android driver pushes it to the device and runs it with app_process:
//   CLASSPATH=/data/local/tmp/parity-noidle.dex:/system/framework/uiautomator.jar \
//       app_process /system/bin NoIdleDump /data/local/tmp/parity_noidle_dump.xml
// Exit 0 and the XML in the file, or exit 2 with "ERROR: ..." on stderr.
// The uiautomator classes are hidden API, so they are reached by reflection (this compiles against android.jar).
//
// With --tooltips it writes, instead of the XML, one line per element that has a tooltip: "[l,t][r,b]<TAB>tooltip".
// Flutter labels an icon button only by its tooltip (Android 9 and later), which `uiautomator dump` leaves out, so
// such buttons look unlabelled (the date picker's "Previous month" in Waterfly III, 2026-12-06).

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.UiAutomation;
import android.view.accessibility.AccessibilityWindowInfo;
import java.nio.file.Files;
import android.util.Base64;
import android.graphics.Point;
import android.graphics.Rect;
import android.view.Display;
import android.view.accessibility.AccessibilityNodeInfo;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.lang.reflect.Method;
import java.util.concurrent.TimeoutException;

public class NoIdleDump {
    public static void main(String[] args) {
        boolean tooltips = args.length == 2 && args[0].equals("--tooltips");
        boolean snapshot = args.length == 2 && args[0].equals("--snapshot");
        if (args.length != 1 && !tooltips && !snapshot) {
            System.err.println("ERROR: usage: NoIdleDump [--tooltips|--snapshot] <output file>");
            System.exit(2);
        }
        File out = new File(args[args.length - 1]);
        if (out.exists() && !out.delete()) {
            System.err.println("ERROR: cannot remove the old " + out);
            System.exit(2);
        }
        Object wrapper = null;
        Class<?> wrapperClass = null;
        try {
            wrapperClass = Class.forName("com.android.uiautomator.core.UiAutomationShellWrapper");
            wrapper = wrapperClass.getConstructor().newInstance();
            wrapperClass.getMethod("connect").invoke(wrapper);
            UiAutomation automation = (UiAutomation) wrapperClass.getMethod("getUiAutomation").invoke(wrapper);
            if (snapshot) {
                AccessibilityServiceInfo info = automation.getServiceInfo();
                info.flags |= AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS;
                automation.setServiceInfo(info);
            }
            try {
                automation.waitForIdle(snapshot ? 300 : 500, snapshot ? 1200 : 2000);
            } catch (TimeoutException notIdle) {
                if (snapshot) {
                    System.out.println("PARITY_RECHECK");
                    return;
                }
                // The no-idle mode explicitly permits a non-idle read.
            }
            AccessibilityNodeInfo root = null;
            for (int attempt = 0; attempt < 10 && root == null; attempt++) {
                root = automation.getRootInActiveWindow();
                if (root == null) {
                    Thread.sleep(200);
                }
            }
            if (root == null) {
                System.err.println("ERROR: no window to read");
                System.exit(2);
            }
            if (snapshot && !singleWindow(automation, root)) {
                System.out.println("PARITY_RECHECK");
                return;
            }
            if (tooltips) {
                StringBuilder lines = new StringBuilder();
                collectTooltips(root, lines, 0);
                FileOutputStream stream = new FileOutputStream(out);
                try {
                    stream.write(lines.toString().getBytes(StandardCharsets.UTF_8));
                } finally {
                    stream.close();
                }
                System.exit(0);
            }
            Class<?> globalClass = Class.forName("android.hardware.display.DisplayManagerGlobal");
            Object global = globalClass.getMethod("getInstance").invoke(null);
            Display display = (Display) globalClass.getMethod("getRealDisplay", int.class)
                    .invoke(global, Display.DEFAULT_DISPLAY);
            Point size = new Point();
            display.getRealSize(size);
            Class<?> dumper = Class.forName("com.android.uiautomator.core.AccessibilityNodeInfoDumper");
            Method dump = dumper.getMethod("dumpWindowToFile", AccessibilityNodeInfo.class, File.class,
                    int.class, int.class, int.class);
            dump.invoke(null, root, out, display.getRotation(), size.x, size.y);
            if (!out.isFile() || out.length() == 0) {
                System.err.println("ERROR: nothing was written to " + out);
                System.exit(2);
            }
            if (snapshot) {
                // Both representations come from the same automation session. A pop-up,
                // focus change or second app requires the regular all-windows dump.
                StringBuilder lines = new StringBuilder();
                collectTooltips(root, lines, 0);
                if (!singleWindow(automation, root)) {
                    System.out.println("PARITY_RECHECK");
                    return;
                }
                System.out.println("PARITY_XML " + Base64.encodeToString(Files.readAllBytes(out.toPath()), Base64.NO_WRAP));
                System.out.println("PARITY_TIPS " + Base64.encodeToString(
                        lines.toString().getBytes(StandardCharsets.UTF_8), Base64.NO_WRAP));
                System.out.println("PARITY_DONE");
            }
        } catch (Throwable error) {
            Throwable cause = error.getCause() != null ? error.getCause() : error;
            System.err.println("ERROR: " + cause);
            System.exit(2);
        } finally {
            if (snapshot) {
                out.delete();
            }
            if (wrapper != null) {
                try {
                    wrapperClass.getMethod("disconnect").invoke(wrapper);
                } catch (Throwable ignored) {
                    // The process ends anyway.
                }
            }
            // The automation wrapper starts threads. End them on the recheck path too.
            if (snapshot) {
                System.exit(0);
            }
        }
        System.exit(0);
    }

    private static boolean singleWindow(UiAutomation automation, AccessibilityNodeInfo root) {
        int windows = 0;
        for (AccessibilityWindowInfo window : automation.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_INPUT_METHOD
                    || window.getType() == AccessibilityWindowInfo.TYPE_SYSTEM
                    || window.getType() == AccessibilityWindowInfo.TYPE_ACCESSIBILITY_OVERLAY) {
                continue;
            }
            if (window.getType() != AccessibilityWindowInfo.TYPE_APPLICATION
                    || window.getId() != root.getWindowId() || !window.isActive()) {
                return false;
            }
            windows++;
        }
        return windows == 1;
    }

    // Every visible node with a tooltip, depth first; tabs and line breaks in a tooltip become spaces.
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
                        .append(tip.toString().replaceAll("[\\t\\r\\n]+", " ").trim()).append('\n');
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            collectTooltips(node.getChild(i), lines, depth + 1);
        }
    }
}
