// Moto Mouse: lets this laptop's mouse and keyboard work on the phone that sits between two screens.
//
// How it works
//   1. Windows tells this program about each mouse movement (a "mouse hook"). When the pointer is about to go
//      from one screen to the other, the program holds it there and sends the movement to the phone instead.
//   2. The phone's companion page draws its own pointer and presses what's under it.
//   3. When that pointer leaves the far side of the phone, the real one appears on the other screen.
//   4. Clicking a box you can type in on the phone sends the keyboard there too, until you click away or leave.
//
// It also runs the phone's Deck page: a button there sends its number, and the list of what each one does stays
// here on the laptop (see "The deck" below). The phone can't add to that list or change it.
//
// What it doesn't do: the rest of the time it can't see the keyboard (only its own Ctrl+Alt+M shortcut), and while
// it's off it can't see the mouse either. It only talks to this laptop and the phone, by cable or home Wi-Fi.
// It saves its settings, the phone's Wi-Fi address, and which router is home, but nothing you do with it.
//
// It has no window, just an icon by the clock. Start it with "Start Moto Mouse.cmd".
//
// Written for the C# 5 compiler that comes with Windows, so nothing has to be installed to build it.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class MotoMouse
{
    const int Port = 47800; // the companion page looks for this one
    const string Page = "https://assignment-tracker-lovat-two.vercel.app"; // the only site allowed to connect

    const int RelayPort = 47801; // where the phone's helper waits for this program (PhoneRelay.java)
    const int WifiPort = 5555;   // the usual one for Android debugging over Wi-Fi

    // ---------- Shared between threads, only touched while holding "gate" ----------
    static readonly object gate = new object();
    static bool onPhone, typing, paused, sideways, holding, swallowLeftUp, swallowRightUp, swallowMiddleUp;
    static double x, y;            // the pointer on the phone, in the page's own pixels
    static double width, height;   // the page's size, 0 until it says
    static RECT first, second;     // the screens before and after the phone: left and right, or top and bottom
    static DateTime lastPong, crossed, cameBack;
    static Link phone;
    static bool noMouse;           // the page is open, but its own mouse switch is off
    static bool deckOpen;          // the page that's open is the Deck
    static readonly List<string> outbox = new List<string>();
    static readonly AutoResetEvent mail = new AutoResetEvent(false);

    [STAThread]
    static int Main()
    {
        bool onlyOne;
        using (new Mutex(true, "MotoMouse", out onlyOne))
        {
            if (!onlyOne) return 1; // its icon is already there
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch (EntryPointNotFoundException) { SetProcessDPIAware(); }
            Settings.Load();
            Deck.Load();
            paused = Settings.Is("off");

            TcpListener listener = StartListening();
            if (listener == null)
            {
                // The first version of this program could leave adb running with the port still open
                Phone.CloseLeftovers();
                for (int i = 0; i < 10 && listener == null; i++) { Thread.Sleep(300); listener = StartListening(); }
            }
            if (listener != null) StartThread(delegate { Listen(listener); });
            else problem = "Another program is using port " + Port + ". Restart the laptop.";

            StartThread(SendMail);
            StartThread(Watch);
            StartThread(MouseThread);
            StartThread(Phone.Look);
            StartThread(Phone.Dial);
            Tray.Run(); // until Quit
            Phone.Stop();
            return 0;
        }
    }

    static TcpListener StartListening()
    {
        TcpListener listener = new TcpListener(IPAddress.Loopback, Port); // this laptop only, so no firewall question
        KeepPrivate(listener.Server);
        try { listener.Start(); return listener; }
        catch (SocketException) { listener.Stop(); return null; }
    }

    // Programs started from here (adb) would otherwise get a copy of the connection, and keep it open after this one ends
    static void KeepPrivate(Socket socket) { SetHandleInformation(socket.Handle, 1, 0); }

    static void TurnOnOrOff()
    {
        lock (gate)
        {
            paused = !paused;
            LetGo();
            if (deckOpen) Send(paused ? "off" : "on");
        }
        PostThreadMessage(mouseThread, Changed, IntPtr.Zero, IntPtr.Zero);
        Settings.Set("off", paused ? "yes" : "");
    }

    static void StartThread(ThreadStart work)
    {
        Thread thread = new Thread(work);
        thread.IsBackground = true;
        thread.Start();
    }

    // ---------- The mouse ----------
    static HookProc hook; // kept here so it isn't cleaned up while Windows still uses it
    static IntPtr mouseHandle; // zero while it's off or there's no phone
    static volatile string problem; // something only the person can fix

    static void MouseThread()
    {
        mouseThread = GetCurrentThreadId();
        keyHook = OnKey;
        MSG msg;
        PeekMessage(out msg, IntPtr.Zero, 0, 0, 0); // gives this thread its message queue, before anything is sent to it
        Thread.CurrentThread.Priority = ThreadPriority.Highest;
        hook = OnMouse;
        if (!RegisterHotKey(IntPtr.Zero, 1, 0x4003, 0x4D)) // Ctrl+Alt+M
        {
            // Never run without the way out
            problem = "Another program already uses Ctrl+Alt+M. Close it, then start Moto Mouse again.";
        }
        while (GetMessage(out msg, IntPtr.Zero, 0, 0) > 0)
        {
            if (msg.message == Changed) { FollowMouse(); FollowKeys(); }
            if (msg.message == 0x0312) TurnOnOrOff();
        }
    }

    const uint Changed = 0x8000;
    static uint mouseThread;

    static bool WantsMouse()
    {
        // The end of a press that started on the phone still has to be kept from Windows
        return problem == null && ((!paused && phone != null && !noMouse) || swallowLeftUp || swallowRightUp || swallowMiddleUp);
    }

    static void FollowMouse()
    {
        bool want;
        lock (gate) want = WantsMouse();
        if (want && mouseHandle == IntPtr.Zero)
        {
            mouseHandle = SetWindowsHookEx(14, hook, GetModuleHandle(null), 0);
            if (mouseHandle == IntPtr.Zero) problem = "Windows didn't let Moto Mouse follow the mouse (error " + Marshal.GetLastWin32Error() + ").";
        }
        else if (!want && mouseHandle != IntPtr.Zero && UnhookWindowsHookEx(mouseHandle)) mouseHandle = IntPtr.Zero;
    }

    // ---------- The keyboard ----------
    static HookProc keyHook;
    static IntPtr keyHandle;                      // zero whenever nothing is being typed on the phone
    static readonly long[] taken = new long[256]; // when each key that went to the phone was last seen held down

    static void SetTyping(bool on)
    {
        if (typing == on) return;
        typing = on;
        PostThreadMessage(mouseThread, Changed, IntPtr.Zero, IntPtr.Zero);
    }

    // Starts or stops following the keyboard. It only stops once the last key is up, so a held Enter
    // that finishes something on the phone isn't also pressed on the laptop
    static void FollowKeys()
    {
        bool want;
        lock (gate)
        {
            want = typing;
            for (int key = 0; key < 256; key++) want = want || Held(key);
        }
        if (want && keyHandle == IntPtr.Zero) keyHandle = SetWindowsHookEx(13, keyHook, GetModuleHandle(null), 0);
        else if (!want && keyHandle != IntPtr.Zero && UnhookWindowsHookEx(keyHandle)) keyHandle = IntPtr.Zero;
    }

    static bool Held(int key) { return taken[key] != 0 && DateTime.UtcNow.Ticks - taken[key] < 12000000; } // 1.2 seconds, longer than key repeat takes

    static IntPtr OnKey(int code, IntPtr message, IntPtr info)
    {
        if (code >= 0)
        {
            try
            {
                KEY key = (KEY)Marshal.PtrToStructure(info, typeof(KEY));
                lock (gate) if (HandleKey(key, (key.flags & 128) != 0)) return new IntPtr(1);
            }
            catch (Exception)
            {
                lock (gate) LetGo();
            }
        }
        return CallNextHookEx(IntPtr.Zero, code, message, info);
    }

    static bool HandleKey(KEY key, bool up)
    {
        int code = (int)(key.code & 255);
        bool held = Held(code);
        if (up)
        {
            taken[code] = 0;
            return held;
        }
        if (typing && onPhone)
        {
            string send = Meaning(key, code);
            if (send == null) return false;
            if (send != "") Send(send);
        }
        else if (!held) return false;
        taken[code] = DateTime.UtcNow.Ticks;
        return true;
    }

    // What to tell the phone, "" for a key that does nothing there, or null to leave it to Windows
    static string Meaning(KEY key, int code)
    {
        bool ctrl = Down(0x11), alt = Down(0x12);
        if (Down(0x5B) || Down(0x5C) || (alt && !ctrl)) return null; // Windows key, Alt+Tab and so on
        switch (code)
        {
            case 0x08: return "press Backspace";
            case 0x09: return ctrl ? null : Down(0x10) ? "press BackTab" : "press Tab";
            case 0x0D: return "press Enter";
            case 0x1B: return ctrl ? null : "press Escape";
            case 0x23: return "press End";
            case 0x24: return "press Home";
            case 0x25: return "press ArrowLeft";
            case 0x26: return "press ArrowUp";
            case 0x27: return "press ArrowRight";
            case 0x28: return "press ArrowDown";
            case 0x2E: return ctrl && alt ? null : "press Delete";
        }
        string text = Typed(key, code, ctrl && alt); // Ctrl+Alt is how some keyboards type extra letters
        if (text == "") return null;                 // Shift, volume, F keys
        if (ctrl && !alt) return code == 0x41 ? "press SelectAll" : "";
        return "text " + text;
    }

    // The letters a key makes with the keyboard language in use, as hex so anything fits
    static string Typed(KEY key, int code, bool altGr)
    {
        byte[] state = new byte[256];
        if (Down(0x10)) state[0x10] = 128;
        if ((GetKeyState(0x14) & 1) != 0) state[0x14] = 1; // Caps Lock
        if (altGr) state[0x11] = state[0x12] = 128;
        StringBuilder made = new StringBuilder(8);
        IntPtr layout = GetKeyboardLayout(GetWindowThreadProcessId(GetForegroundWindow(), IntPtr.Zero));
        int count = ToUnicodeEx((uint)code, key.scan, state, made, made.Capacity, 4, layout); // 4: don't disturb half-made accents
        string text = "";
        for (int i = 0; i < count && i < made.Length; i++) if (!char.IsControl(made[i])) text += ((int)made[i]).ToString("x4");
        return text;
    }

    static IntPtr OnMouse(int code, IntPtr message, IntPtr info)
    {
        if (code >= 0)
        {
            try
            {
                MOUSE mouse = (MOUSE)Marshal.PtrToStructure(info, typeof(MOUSE));
                lock (gate) if (Handle((int)message, mouse)) return new IntPtr(1); // Windows never sees this one
            }
            catch (Exception)
            {
                lock (gate) LetGo(); // whatever happens, the mouse stays usable
            }
        }
        return CallNextHookEx(IntPtr.Zero, code, message, info);
    }

    // True when the phone gets this instead of Windows
    static bool Handle(int message, MOUSE mouse)
    {
        const int Move = 0x200, LeftDown = 0x201, LeftUp = 0x202, RightDown = 0x204, RightUp = 0x205, MiddleDown = 0x207, MiddleUp = 0x208, Wheel = 0x20A;

        // Windows shouldn't get the end of a press that started on the phone
        if (!onPhone)
        {
            if (message == LeftUp && swallowLeftUp) { swallowLeftUp = false; return true; }
            if (message == RightUp && swallowRightUp) { swallowRightUp = false; return true; }
            if (message == MiddleUp && swallowMiddleUp) { swallowMiddleUp = false; return true; }
            return message == Move && Crossing(mouse.pt);
        }

        if (message == Move)
        {
            POINT real;
            if (!GetCursorPos(out real)) return true;
            x += (mouse.pt.x - real.x) * Settings.Speed; // the real pointer stays still, so this is just the movement
            y += (mouse.pt.y - real.y) * Settings.Speed;
            double along = sideways ? x : y, length = sideways ? width : height;
            if (!holding && along < 0) { ComeBack(first, true); return true; }
            if (!holding && along >= length) { ComeBack(second, false); return true; }
            x = Math.Max(0, Math.Min(width - 1, x));
            y = Math.Max(0, Math.Min(height - 1, y));
            SendMove();
        }
        else if (message == LeftDown) { holding = swallowLeftUp = true; Send("down"); }
        else if (message == LeftUp)
        {
            if (!swallowLeftUp) return false;
            holding = swallowLeftUp = false;
            Send("up");
        }
        else if (message == RightDown) swallowRightUp = true;
        else if (message == RightUp) { if (!swallowRightUp) return false; swallowRightUp = false; }
        else if (message == MiddleDown) swallowMiddleUp = true;
        else if (message == MiddleUp) { if (!swallowMiddleUp) return false; swallowMiddleUp = false; }
        else if (message == Wheel) Send("wheel " + Number(-(short)(mouse.mouseData >> 16)));
        return true;
    }

    static bool Crossing(POINT to)
    {
        if (paused || noMouse || !Ready()) return false;
        POINT from;
        RECT a, b;
        if (!GetCursorPos(out from) || !ScreenAt(from, out a) || !ScreenAt(to, out b) || a.Same(b)) return false;
        // Not while dragging something, and not while Ctrl is held
        if (Down(1) || Down(2) || Down(4) || Down(0x11)) return false;
        if ((DateTime.UtcNow - cameBack).TotalMilliseconds < 60) return true; // just came back, so don't bounce

        bool forward;
        if (b.left >= a.right) { sideways = true; forward = true; }
        else if (b.right <= a.left) { sideways = true; forward = false; }
        else { sideways = false; forward = b.top >= a.bottom; }
        first = forward ? a : b;
        second = forward ? b : a;
        double across = sideways ? (to.y - a.top) / (double)(a.bottom - a.top) : (to.x - a.left) / (double)(a.right - a.left);
        across = Math.Max(0, Math.Min(1, across));
        x = sideways ? (forward ? 0 : width - 1) : across * (width - 1);
        y = sideways ? across * (height - 1) : (forward ? 0 : height - 1);
        onPhone = true;
        crossed = DateTime.UtcNow;
        holding = false;
        SendMove();
        return true;
    }

    // Puts the real pointer on the screen it's leaving towards, at the matching spot
    static void ComeBack(RECT screen, bool atEnd)
    {
        const int Inside = 3;
        int px, py;
        if (sideways)
        {
            px = atEnd ? screen.right - 1 - Inside : screen.left + Inside;
            py = screen.top + (int)(Math.Max(0, Math.Min(1, y / height)) * (screen.bottom - screen.top - 1));
        }
        else
        {
            px = screen.left + (int)(Math.Max(0, Math.Min(1, x / width)) * (screen.right - screen.left - 1));
            py = atEnd ? screen.bottom - 1 - Inside : screen.top + Inside;
        }
        LetGo();
        cameBack = DateTime.UtcNow;
        SetCursorPos(px, py);
        SetCursorPos(px, py); // the first one can land wrong when the screens use different scaling
    }

    static void LetGo()
    {
        if (!onPhone) return;
        onPhone = holding = false;
        SetTyping(false);
        Send("hide");
    }

    static bool Ready()
    {
        return phone != null && (noMouse || (width > 0 && height > 0)) && (DateTime.UtcNow - lastPong).TotalSeconds < 5;
    }

    static bool Down(int key) { return (GetAsyncKeyState(key) & 0x8000) != 0; }

    // ---------- Talking to the phone ----------
    static string Number(double n) { return n.ToString("0.#", CultureInfo.InvariantCulture); }

    static void SendMove()
    {
        // Only the newest position matters, so the pointer never falls behind
        if (outbox.Count > 0 && outbox[outbox.Count - 1].StartsWith("move ")) outbox.RemoveAt(outbox.Count - 1);
        Send("move " + Number(x) + " " + Number(y));
    }

    static void Send(string text)
    {
        if (phone == null) return;
        outbox.Add(text);
        mail.Set();
    }

    static void SendMail()
    {
        while (true)
        {
            mail.WaitOne();
            Link to;
            string[] texts;
            lock (gate) { to = phone; texts = outbox.ToArray(); outbox.Clear(); }
            if (to == null) continue;
            try { foreach (string text in texts) to.Write(text); }
            catch (Exception) { to.Close(); }
        }
    }

    // Checks that the phone still answers. If it doesn't, the mouse goes back to Windows
    static void Watch()
    {
        int turn = 0, round = 0;
        while (true)
        {
            Thread.Sleep(250);
            if (++round % 4 == 0 && Deck.Load()) lock (gate) if (deckOpen) SendDeck();
            lock (gate)
            {
                // It's asked less often while the mouse is on the laptop, so the wait starts at the crossing
                DateTime since = lastPong > crossed ? lastPong : crossed;
                if (onPhone && (phone == null || (DateTime.UtcNow - since).TotalSeconds > 1.5)) LetGo();
                if (WantsMouse() != (mouseHandle != IntPtr.Zero) || (keyHandle != IntPtr.Zero && !typing)) PostThreadMessage(mouseThread, Changed, IntPtr.Zero, IntPtr.Zero);
                if (phone != null && (onPhone || ++turn % 6 == 0)) Send("ping");
            }
        }
    }

    static void Listen(TcpListener listener)
    {
        while (true)
        {
            try
            {
                TcpClient client = listener.AcceptTcpClient();
                StartThread(delegate { Serve(client, false); });
            }
            catch (SocketException) { Thread.Sleep(500); }
        }
    }

    static void Serve(TcpClient client, bool early)
    {
        Link link = null;
        try
        {
            KeepPrivate(client.Client);
            link = Link.Open(client, early);
            if (link == null) return;
            Link old;
            lock (gate)
            {
                LetGo();
                old = phone;
                phone = link;
                width = height = 0;
                noMouse = deckOpen = false;
                outbox.Clear();
                lastPong = DateTime.UtcNow;
            }
            if (old != null) old.Close(); // the newest page wins
            string text;
            while ((text = link.Read()) != null)
            {
                string[] parts = text.Split(' ');
                int press = -1;
                lock (gate)
                {
                    if (phone != link) return;
                    lastPong = DateTime.UtcNow;
                    if (parts[0] == "mouse" && parts.Length == 2)
                    {
                        noMouse = parts[1] == "0";
                        if (noMouse) LetGo();
                    }
                    if (parts[0] == "deck") { deckOpen = true; SendDeck(); }
                    if (parts[0] == "run" && parts.Length == 2 && deckOpen && !paused && !int.TryParse(parts[1], out press)) press = -1;
                    if (parts[0] == "type") SetTyping(onPhone && parts.Length == 2 && parts[1] == "1");
                    double w, h;
                    if (parts[0] == "size" && parts.Length == 3 && double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out w)
                        && double.TryParse(parts[2], NumberStyles.Float, CultureInfo.InvariantCulture, out h) && w >= 100 && h >= 100 && w < 10000 && h < 10000)
                    {
                        width = w;
                        height = h;
                    }
                }
                if (press >= 0) Deck.Press(press, link); // not while holding the gate, since the mouse waits for that
            }
        }
        catch (Exception) { } // unplugged or closed, and the page connects again by itself
        finally
        {
            lock (gate) if (link != null && phone == link) { LetGo(); phone = null; outbox.Clear(); }
            client.Close();
        }
    }

    // ---------- The deck ----------
    // Tells the page what buttons there are. It gets their names and pictures, but not what they do
    static void SendDeck()
    {
        List<Deck.Button> buttons = Deck.Buttons;
        Send("buttons " + buttons.Count);
        for (int i = 0; i < buttons.Count; i++) Send("button " + i + " " + buttons[i].Icon + " " + Hex(buttons[i].Name));
        Send(paused ? "off" : "on");
    }

    // The same way typed letters are sent, so any language and emoji fit
    static string Hex(string text)
    {
        StringBuilder hex = new StringBuilder();
        foreach (char c in text) hex.Append(((int)c).ToString("x4"));
        return hex.ToString();
    }

    static class Deck
    {
        public class Button { public string Name, Icon, Open, With = ""; public ushort[] Keys; public bool Lock; }

        const int Most = 24, LongestName = 20; // what fits on a phone, and in one message
        public static volatile List<Button> Buttons = new List<Button>();
        public static volatile string Trouble = ""; // the first line that couldn't be understood
        static DateTime saved = DateTime.MinValue;

        public static string FileName { get { return Path.Combine(Settings.Folder, "deck-buttons.txt"); } }

        const string Starter =
            "# The buttons on the Moto's Deck. Save this file, and they change on the Moto right away.\r\n" +
            "#\r\n" +
            "# One button on each line:   Name = what it does\r\n" +
            "# They show in this order, up to 24. Lines that start with # are skipped.\r\n" +
            "#\r\n" +
            "# press   Presses keys, like   press Ctrl+Shift+M   or   press Win+D\r\n" +
            "#         It also knows PlayPause, NextSong, LastSong, VolumeUp, VolumeDown, Mute and PrintScreen\r\n" +
            "# open    Opens a site, program, file or folder, like   open https://youtube.com   or   open notepad\r\n" +
            "# lock    Locks the laptop\r\n" +
            "\r\n" +
            "Play or pause = press PlayPause\r\n" +
            "Next song = press NextSong\r\n" +
            "Volume down = press VolumeDown\r\n" +
            "Volume up = press VolumeUp\r\n" +
            "Mute = press Mute\r\n" +
            "Screenshot = press Win+PrintScreen\r\n" +
            "Lock laptop = lock\r\n" +
            "Open tracker = open https://assignmentracker.streamlit.app/\r\n";

        // Reads the list if it changed since last time. True if it did
        public static bool Load()
        {
            try
            {
                if (!File.Exists(FileName)) File.WriteAllText(FileName, Starter, new UTF8Encoding(true)); // so every Notepad reads it right
                DateTime time = File.GetLastWriteTimeUtc(FileName);
                if (time == saved) return false;
                string[] lines = File.ReadAllLines(FileName);
                saved = time;
                List<Button> found = new List<Button>();
                string trouble = "";
                for (int i = 0; i < lines.Length; i++)
                {
                    string line = lines[i].Trim();
                    if (line == "" || line[0] == '#') continue;
                    string wrong = found.Count == Most ? "there's only room for " + Most + " buttons" : null;
                    Button button = wrong == null ? Understand(line, out wrong) : null;
                    if (button != null) found.Add(button);
                    else if (trouble == "") trouble = "Line " + (i + 1) + " of your deck buttons was skipped: " + wrong + ".";
                }
                Buttons = found;
                Trouble = trouble;
                if (trouble != "") Log(trouble);
                return true;
            }
            catch (IOException) { return false; } // still being saved, so it's read again in a second
            catch (UnauthorizedAccessException) { return false; }
        }

        static Button Understand(string line, out string wrong)
        {
            wrong = "it should look like   Name = press Ctrl+M";
            int at = line.IndexOf('=');
            if (at < 1) return null;
            Button button = new Button();
            button.Name = line.Substring(0, at).Trim();
            if (button.Name.Length > LongestName) button.Name = button.Name.Substring(0, LongestName - 1).TrimEnd() + "\u2026";
            string action = line.Substring(at + 1).Trim();
            int space = action.IndexOf(' ');
            string what = (space < 0 ? action : action.Substring(0, space)).ToLowerInvariant(), rest = space < 0 ? "" : action.Substring(space + 1).Trim();
            if (button.Name == "") return null;
            if (what == "lock") { button.Lock = true; button.Icon = "lock"; }
            else if (what == "press" && rest != "")
            {
                List<ushort> keys = new List<ushort>();
                foreach (string part in rest.Split('+'))
                {
                    ushort key = KeyNamed(part.Trim());
                    if (key == 0) { wrong = "there's no key called \"" + part.Trim() + "\""; return null; }
                    keys.Add(key);
                }
                button.Keys = keys.ToArray();
                button.Icon = PictureOf(keys[keys.Count - 1]);
            }
            else if (what == "open" && rest != "")
            {
                // A program in quotes can have more after it: open "C:\Games\game.exe" -windowed
                int end = rest[0] == '"' ? rest.IndexOf('"', 1) : -1;
                button.Open = end > 0 ? rest.Substring(1, end - 1) : rest;
                if (end > 0) button.With = rest.Substring(end + 1).Trim();
                button.Icon = rest.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || rest.StartsWith("https://", StringComparison.OrdinalIgnoreCase) ? "web" : "app";
            }
            else
            {
                wrong = "after the = it needs press, open or lock";
                return null;
            }
            return button;
        }

        static string PictureOf(ushort key)
        {
            switch (key)
            {
                case 0xB3: return "play";
                case 0xB0: return "next";
                case 0xB1: return "last";
                case 0xAE: return "quieter";
                case 0xAF: return "louder";
                case 0xAD: return "mute";
                case 0x2C: return "picture";
                default: return "keys";
            }
        }

        static readonly Dictionary<string, ushort> names = new Dictionary<string, ushort>(StringComparer.OrdinalIgnoreCase)
        {
            { "Ctrl", 0x11 }, { "Control", 0x11 }, { "Shift", 0x10 }, { "Alt", 0x12 }, { "Win", 0x5B }, { "Windows", 0x5B },
            { "Enter", 0x0D }, { "Esc", 0x1B }, { "Escape", 0x1B }, { "Tab", 0x09 }, { "Space", 0x20 }, { "Backspace", 0x08 }, { "Delete", 0x2E }, { "Insert", 0x2D },
            { "Home", 0x24 }, { "End", 0x23 }, { "PageUp", 0x21 }, { "PageDown", 0x22 }, { "Left", 0x25 }, { "Up", 0x26 }, { "Right", 0x27 }, { "Down", 0x28 },
            { "PrintScreen", 0x2C }, { "PlayPause", 0xB3 }, { "NextSong", 0xB0 }, { "LastSong", 0xB1 }, { "VolumeUp", 0xAF }, { "VolumeDown", 0xAE }, { "Mute", 0xAD },
            { "Plus", 0xBB }, { "Minus", 0xBD }, { "Comma", 0xBC }, { "Period", 0xBE }
        };

        // Its Windows key number, or 0 if there's no such key
        static ushort KeyNamed(string name)
        {
            ushort key;
            if (names.TryGetValue(name, out key)) return key;
            char c = name.Length == 1 ? char.ToUpperInvariant(name[0]) : ' ';
            if ((c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')) return c;
            int f;
            if (name.Length > 1 && (name[0] == 'F' || name[0] == 'f') && int.TryParse(name.Substring(1), NumberStyles.None, CultureInfo.InvariantCulture, out f) && f >= 1 && f <= 24) return (ushort)(0x6F + f);
            return 0;
        }

        // Does what a button says, then tells the page how it went
        public static void Press(int number, Link from)
        {
            List<Button> buttons = Buttons;
            if (number >= buttons.Count) return;
            Button button = buttons[number];
            if (button.Open == null) { Answer(number, from, button.Lock ? LockWorkStation() : PressKeys(button.Keys)); return; }
            // Opening something can take a while, and the phone is still waiting to be heard
            StartThread(delegate
            {
                bool worked = true;
                try
                {
                    // Windows puts a new window in front only for the program that was used last, and this counts as using it
                    INPUT[] nothing = new INPUT[1];
                    SendInput(1, nothing, Marshal.SizeOf(typeof(INPUT)));
                    ProcessStartInfo start = new ProcessStartInfo(Environment.ExpandEnvironmentVariables(button.Open), button.With);
                    start.UseShellExecute = true;
                    using (Process.Start(start)) { }
                }
                catch (Exception e)
                {
                    worked = false;
                    Log("The \"" + button.Name + "\" button didn't work: " + e.Message);
                }
                Answer(number, from, worked);
            });
        }

        static void Answer(int number, Link to, bool worked)
        {
            lock (gate) if (phone == to) Send((worked ? "ran " : "failed ") + number);
        }

        // Down in order, then up in the opposite order, all in one go so nothing else gets in between
        static bool PressKeys(ushort[] keys)
        {
            INPUT[] inputs = new INPUT[keys.Length * 2];
            for (int i = 0; i < keys.Length; i++)
            {
                inputs[i] = KeyInput(keys[i], false);
                inputs[inputs.Length - 1 - i] = KeyInput(keys[i], true);
            }
            return SendInput((uint)inputs.Length, inputs, Marshal.SizeOf(typeof(INPUT))) == inputs.Length;
        }

        static INPUT KeyInput(ushort key, bool up)
        {
            INPUT input = new INPUT();
            input.type = 1;
            input.what.key.code = key;
            input.what.key.scan = (ushort)MapVirtualKey(key, 0); // some games only look at this one
            bool extended = (key >= 0x21 && key <= 0x2E) || key == 0x5B || (key >= 0xAD && key <= 0xB3);
            input.what.key.flags = (extended ? 1u : 0u) | (up ? 2u : 0u);
            return input;
        }
    }

    // One WebSocket connection: just the small part of the standard that's needed here
    class Link
    {
        TcpClient client;
        NetworkStream stream;

        // "early" is when this program connected first, and the page is still to come
        public static Link Open(TcpClient client, bool early)
        {
            client.NoDelay = true;
            Link link = new Link();
            link.client = client;
            link.stream = client.GetStream();
            link.stream.ReadTimeout = early ? 20000 : 5000;
            link.stream.WriteTimeout = 2000;
            StringBuilder head = new StringBuilder();
            while (!head.ToString().EndsWith("\r\n\r\n"))
            {
                int b = link.stream.ReadByte();
                if (b < 0 || head.Length > 8000) return null;
                head.Append((char)b);
                link.stream.ReadTimeout = 5000;
            }
            string key = "", origin = "";
            foreach (string line in head.ToString().Split(new[] { "\r\n" }, StringSplitOptions.None))
            {
                int colon = line.IndexOf(':');
                if (colon < 0) continue;
                string name = line.Substring(0, colon).Trim().ToLowerInvariant(), value = line.Substring(colon + 1).Trim();
                if (name == "sec-websocket-key") key = value;
                if (name == "origin") origin = value;
            }
            // Other websites open on this laptop could try this address too, so they're turned away
            if (key == "" || origin != Page)
            {
                link.Raw("HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                return null;
            }
            string accept;
            using (SHA1 sha = SHA1.Create()) accept = Convert.ToBase64String(sha.ComputeHash(Encoding.ASCII.GetBytes(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")));
            link.Raw("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + accept + "\r\n\r\n");
            link.stream.ReadTimeout = 10000; // pings go out more often than this
            return link;
        }

        void Raw(string text)
        {
            byte[] bytes = Encoding.ASCII.GetBytes(text);
            stream.Write(bytes, 0, bytes.Length);
        }

        // Only the mail thread calls this. Everything sent is short plain text
        public void Write(string text)
        {
            byte[] body = Encoding.ASCII.GetBytes(text);
            byte[] frame = new byte[body.Length + 2];
            frame[0] = 0x81;
            frame[1] = (byte)body.Length;
            Buffer.BlockCopy(body, 0, frame, 2, body.Length);
            stream.Write(frame, 0, frame.Length);
        }

        // The next text message, or null when the page says goodbye or sends something unexpected
        public string Read()
        {
            while (true)
            {
                byte[] start = Bytes(2);
                int kind = start[0] & 15, length = start[1] & 127;
                if ((start[1] & 128) == 0 || length > 125) return null;
                byte[] mask = Bytes(4), body = Bytes(length);
                for (int i = 0; i < length; i++) body[i] ^= mask[i % 4];
                if (kind == 1) return Encoding.ASCII.GetString(body);
                if (kind == 8) return null;
            }
        }

        byte[] Bytes(int count)
        {
            byte[] bytes = new byte[count];
            for (int got = 0; got < count; )
            {
                int n = stream.Read(bytes, got, count - got);
                if (n <= 0) throw new EndOfStreamException();
                got += n;
            }
            return bytes;
        }

        public void Close() { client.Close(); }
    }

    // ---------- Finding the phone: the cable first, then home Wi-Fi ----------
    static class Phone
    {
        public static volatile string Status = "Starting\u2026";
        static string adb;
        static volatile string via = "";    // how the phone was reached: "cable" or "Wi-Fi"
        static volatile string prepared = "";        // the phone that's ready for Wi-Fi since it was plugged in
        static string relayFor = "";
        static volatile Process relay;      // the helper on the phone, for when it can't reach this laptop by itself
        static DateTime lastWifi, lastCheck;

        public static void Look()
        {
            bool started = false, was = false;
            while (true)
            {
                bool connected, off, busy;
                lock (gate) { connected = Ready(); off = paused; busy = onPhone; }
                if (was && !connected) { via = ""; lastWifi = DateTime.MinValue; }
                was = connected;
                string say;
                try
                {
                    if (problem != null) say = problem;
                    else if (adb == null && (adb = FindAdb()) == null) say = "Can't find adb. Put Google's \"platform-tools\" folder next to Moto Mouse.";
                    else if (off) say = "Off";
                    else
                    {
                        if (!started) { Run(adb, "start-server", false); started = true; }
                        say = connected ? null : Reach();
                        // Also learns how it's connected when it already was, and moves back to the cable when that's plugged in
                        if (connected && !busy && (DateTime.UtcNow - lastCheck).TotalSeconds > (via == "" ? 2 : 15) && via != "cable")
                        {
                            lastCheck = DateTime.UtcNow;
                            if (via == "") Reach();
                            else if (Devices().Exists(IsCable)) say = Reach(); // the page connects again in a few seconds
                        }
                        if (say == null) say = "Connected" + (via == "" ? "" : " by " + via);
                    }
                }
                catch (Exception e) { say = "Something went wrong: " + e.Message; }
                if (say != Status) Log(say);
                Status = say;
                Thread.Sleep(connected || off || problem != null ? 500 : 2000);
            }
        }

        // Each device adb knows, as {name, state}. Over Wi-Fi the name is its address
        static List<string[]> Devices()
        {
            List<string[]> found = new List<string[]>();
            foreach (string line in Run(adb, "devices", true).Split('\n'))
            {
                string[] parts = line.Trim().Split('\t');
                if (parts.Length == 2) found.Add(parts);
            }
            return found;
        }

        static bool IsCable(string[] device) { return !device[0].Contains(":") && !device[0].Contains("._tcp") && device[1] == "device"; }

        // Gets as far as it can, and says where things stand
        static string Reach()
        {
            const string Allow = "Look at the Moto. Tick \"Always allow\" and tap Allow.";
            string address = Settings.Get("address"), name = address + ":" + WifiPort;
            List<string[]> devices = Devices();
            List<string[]> cables = devices.FindAll(IsCable);
            string[] wifi = devices.Find(delegate(string[] d) { return d[0] == name; });
            if (cables.Count > 1) return "More than one Android device is plugged in. Unplug the others.";
            if (cables.Count == 1)
            {
                string cable = cables[0][0];
                if (wifi != null) Adb("disconnect " + name); // older phones get confused by having both
                if (prepared != cable)
                {
                    prepared = cable;
                    if (Prepare(cable)) return "Getting Wi-Fi ready\u2026"; // the phone's connection restarts
                }
                return Open(cable, "cable");
            }
            prepared = "";
            if (devices.Exists(delegate(string[] d) { return d[1] == "unauthorized"; })) return Allow;
            const string Cable = "Looking for the Moto. Plug it in and check that USB debugging is on.";
            if (Settings.Is("nowifi"))
            {
                if (wifi != null)
                {
                    StopRelay();
                    if (wifi[1] == "device") Adb("-s \"" + name + "\" usb"); // closes it on the phone too
                    Adb("disconnect " + name);
                }
                return Cable;
            }
            if (address == "") return Cable;
            if ((DateTime.UtcNow - lastWifi).TotalSeconds < 10 && wifi == null) return Status == "Off" || Status == "Starting\u2026" ? Cable : Status;
            lastWifi = DateTime.UtcNow;
            if (!AtHome()) return "Not on your home Wi-Fi. Plug the Moto in to use it here.";
            if (wifi == null || wifi[1] != "device")
            {
                StopRelay();
                if (wifi != null) Adb("disconnect " + name);
                Adb("connect " + name);
                wifi = Devices().Find(delegate(string[] d) { return d[0] == name; });
            }
            if (wifi != null && wifi[1] == "unauthorized") return Allow;
            if (wifi == null || wifi[1] != "device") return "Can't find the Moto on Wi-Fi. If it restarted, plug it in once.";
            return Open(name, "Wi-Fi");
        }

        static string Open(string name, string how)
        {
            string wait = "Found the Moto by " + how + ". Open the companion on it.";
            Process running = relay;
            if (running != null && relayFor == name && !running.HasExited) { via = how; return wait; }
            StopRelay();
            string answer = Adb("-s \"" + name + "\" reverse tcp:" + Port + " tcp:" + Port);
            if (answer.Contains("error")) answer = StartRelay(name);
            if (answer.Contains("error")) return "The Moto is on " + how + ", but the connection didn't work. Trying again\u2026";
            via = how;
            return wait;
        }

        // ---------- Wi-Fi ----------
        // While it's plugged in: turns on debugging over Wi-Fi and remembers where the phone is. True if its connection restarts
        static bool Prepare(string cable)
        {
            string on = "-s \"" + cable + "\" ";
            string port = Adb(on + "shell getprop service.adb.tcp.port").Trim();
            if (Settings.Is("nowifi"))
            {
                if (port != WifiPort.ToString()) return false;
                Adb(on + "usb"); // closes it again
                Thread.Sleep(1500);
                return true;
            }
            string address = "";
            string[] words = Adb(on + "shell ip -f inet addr show wlan0").Split(new[] { ' ', '\n', '\r', '\t' }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i + 1 < words.Length; i++) if (words[i] == "inet") address = words[i + 1].Split('/')[0];
            IPAddress parsed;
            if (!IPAddress.TryParse(address, out parsed)) { Log("The Moto isn't on Wi-Fi"); return false; }
            List<string> routers = Routers(parsed);
            if (routers.Count == 0) { Log("The Moto and the laptop aren't on the same Wi-Fi"); return false; }
            List<string> homes = new List<string>(Settings.Get("home").Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries));
            foreach (string router in routers) if (!homes.Contains(router)) homes.Add(router);
            Settings.Set("home", string.Join(",", homes.ToArray()));
            Settings.Set("address", address);
            if (port == WifiPort.ToString()) return false;
            Adb(on + "tcpip " + WifiPort);
            Thread.Sleep(1500);
            return true;
        }

        // Somebody else's device could have the same address on another network, so it only looks at home
        static bool AtHome()
        {
            string homes = "," + Settings.Get("home") + ",";
            return Routers(null).Exists(delegate(string router) { return homes.Contains("," + router + ","); });
        }

        // The hardware address of each router this laptop uses, or only the ones on the same network as "near"
        static List<string> Routers(IPAddress near)
        {
            List<string> found = new List<string>();
            foreach (NetworkInterface net in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (net.OperationalStatus != OperationalStatus.Up) continue;
                IPInterfaceProperties about = net.GetIPProperties();
                bool same = near == null;
                foreach (UnicastIPAddressInformation mine in about.UnicastAddresses)
                {
                    if (same || mine.Address.AddressFamily != AddressFamily.InterNetwork || mine.IPv4Mask == null) continue;
                    byte[] a = mine.Address.GetAddressBytes(), b = near.GetAddressBytes(), mask = mine.IPv4Mask.GetAddressBytes();
                    if (b.Length != 4 || mask[0] == 0) continue;
                    same = true;
                    for (int i = 0; i < 4; i++) if ((a[i] & mask[i]) != (b[i] & mask[i])) same = false;
                }
                if (!same) continue;
                foreach (GatewayIPAddressInformation gateway in about.GatewayAddresses)
                {
                    byte[] ip = gateway.Address.GetAddressBytes(), mac = new byte[6];
                    int length = 6;
                    if (ip.Length != 4 || gateway.Address.Equals(IPAddress.Any)) continue;
                    if (SendARP(BitConverter.ToInt32(ip, 0), 0, mac, ref length) == 0 && length == 6) found.Add(BitConverter.ToString(mac));
                }
            }
            return found;
        }

        // ---------- The helper on the phone ----------
        static string StartRelay(string name)
        {
            string file = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "phone-relay.jar"), on = "-s \"" + name + "\" ";
            const string There = "/data/local/tmp/moto-mouse.jar";
            if (!File.Exists(file)) return "error: phone-relay.jar is missing";
            string answer = Adb(on + "push \"" + file + "\" " + There);
            if (answer.Contains("error")) return answer;
            answer = Adb(on + "forward tcp:" + RelayPort + " tcp:" + RelayPort);
            if (answer.Contains("error")) return answer;
            Process process = new Process();
            process.StartInfo = new ProcessStartInfo(adb, on + "shell \"CLASSPATH=" + There + " app_process /system/bin PhoneRelay\"");
            process.StartInfo.UseShellExecute = false;
            process.StartInfo.CreateNoWindow = true;
            process.StartInfo.RedirectStandardInput = process.StartInfo.RedirectStandardOutput = process.StartInfo.RedirectStandardError = true;
            ManualResetEvent ready = new ManualResetEvent(false);
            DataReceivedEventHandler heard = delegate(object sender, DataReceivedEventArgs e)
            {
                if (e.Data == null) return;
                Log("Phone helper: " + e.Data);
                if (e.Data.Trim() == "ready") ready.Set();
            };
            process.OutputDataReceived += heard;
            process.ErrorDataReceived += heard;
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            for (int i = 0; i < 80 && !process.HasExited; i++)
            {
                if (!ready.WaitOne(100)) continue;
                relayFor = name;
                relay = process;
                return "";
            }
            End(process);
            return "error: the phone helper didn't start";
        }

        static void StopRelay()
        {
            Process process = relay;
            relay = null;
            if (process != null) End(process);
        }

        static void End(Process process)
        {
            try { process.StandardInput.Close(); } catch (Exception) { } // the helper stops when this closes
            try { if (!process.WaitForExit(1000)) process.Kill(); } catch (Exception) { }
        }

        // With the helper, this program connects first and waits for the page to come through
        public static void Dial()
        {
            while (true)
            {
                Process process = relay;
                try
                {
                    if (process != null && !process.HasExited)
                    {
                        TcpClient client = new TcpClient();
                        client.Connect(IPAddress.Loopback, RelayPort);
                        Serve(client, true);
                    }
                }
                catch (Exception) { }
                Thread.Sleep(300);
            }
        }

        // The Wi-Fi setting changed, so the phone needs preparing again
        public static void Again() { prepared = ""; via = ""; lastWifi = DateTime.MinValue; }

        public static void Stop()
        {
            lock (gate) LetGo();
            StopRelay();
            if (adb != null) Run(adb, "kill-server", false);
        }

        public static void CloseLeftovers()
        {
            string file = FindAdb();
            if (file == null) return;
            Log("Port " + Port + " was still in use, so adb is being restarted");
            Run(file, "kill-server", true);
            foreach (Process process in Process.GetProcessesByName("adb"))
            {
                // Only the copy that belongs to Moto Mouse
                try { if (string.Equals(process.MainModule.FileName, file, StringComparison.OrdinalIgnoreCase)) process.Kill(); }
                catch (Exception) { }
            }
        }

        static string FindAdb()
        {
            string here = AppDomain.CurrentDomain.BaseDirectory;
            List<string> places = new List<string>();
            places.Add(Path.Combine(here, "platform-tools"));
            places.Add(Path.Combine(here, "platform-tools", "platform-tools")); // unzipped into a folder of the same name
            places.Add(Path.Combine(here, "platform-tools-latest-windows", "platform-tools"));
            places.Add(here);
            places.Add(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Android", "Sdk", "platform-tools"));
            foreach (string place in places) if (File.Exists(Path.Combine(place, "adb.exe"))) return Path.Combine(place, "adb.exe");
            return null;
        }

        static string Adb(string arguments)
        {
            string answer = Run(adb, arguments, true);
            if (answer.Contains("error") || answer.Contains("failed")) Log("adb " + arguments + ": " + answer.Trim());
            return answer;
        }

        // Runs adb and gives back what it said, starting with "error" if it didn't work
        static string Run(string file, string arguments, bool read)
        {
            StringBuilder text = new StringBuilder();
            try
            {
                using (Process process = new Process())
               
                {
                    process.StartInfo = new ProcessStartInfo(file, arguments);
                    process.StartInfo.UseShellExecute = false;
                    process.StartInfo.CreateNoWindow = true;
                    process.StartInfo.RedirectStandardOutput = process.StartInfo.RedirectStandardError = read;
                    DataReceivedEventHandler add = delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) lock (text) text.Append(e.Data).Append('\n'); };
                    process.OutputDataReceived += add;
                    process.ErrorDataReceived += add;
                    process.Start();
                    if (read) { process.BeginOutputReadLine(); process.BeginErrorReadLine(); }
                    // adb can leave a helper running that keeps the output open, so this never waits for the end of it
                    if (!process.WaitForExit(15000)) { process.Kill(); return "error: adb didn't answer"; }
                    if (read) Thread.Sleep(150);
                }
            }
            catch (Exception e) { return "error: " + e.Message; }
            lock (text) return text.ToString();
        }
    }

    // ---------- Settings, and what happened since it started ----------
    static class Settings
    {
        static readonly string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MotoMouse");
        static readonly Dictionary<string, string> values = new Dictionary<string, string>();
        public static double Speed = 1;
        public static string Folder { get { return folder; } }
        public static string LogFile { get { return Path.Combine(folder, "log.txt"); } }

        public static void Load()
        {
            try
            {
                Directory.CreateDirectory(folder);
                File.WriteAllText(LogFile, "");
                foreach (string line in File.ReadAllLines(Path.Combine(folder, "settings.txt")))
                {
                    int at = line.IndexOf('=');
                    if (at > 0) values[line.Substring(0, at)] = line.Substring(at + 1);
                }
            }
            catch (IOException) { } // the first time, there's no file yet
            double saved;
            if (double.TryParse(Get("speed"), NumberStyles.Float, CultureInfo.InvariantCulture, out saved) && saved >= 0.1 && saved <= 10) Speed = saved;
        }

        public static string Get(string name)
        {
            string value;
            lock (values) return values.TryGetValue(name, out value) ? value : "";
        }

        public static bool Is(string name) { return Get(name) == "yes"; }

        public static void Set(string name, string value)
        {
            lock (values)
            {
                values[name] = value;
                List<string> lines = new List<string>();
                foreach (KeyValuePair<string, string> pair in values) lines.Add(pair.Key + "=" + pair.Value);
                try { File.WriteAllLines(Path.Combine(folder, "settings.txt"), lines.ToArray()); }
                catch (Exception) { } // it still works until it's closed
            }
        }
    }

    static readonly object logGate = new object();
    static string logged = "";

    static void Log(string text)
    {
        lock (logGate)
        {
            if (text == logged) return;
            logged = text;
            try
            {
                FileInfo file = new FileInfo(Settings.LogFile);
                if (file.Exists && file.Length > 200000) file.Delete();
                File.AppendAllText(Settings.LogFile, DateTime.Now.ToString("MMM d h:mm:ss tt  ", CultureInfo.InvariantCulture) + text + "\r\n");
            }
            catch (Exception) { }
        }
    }

    // ---------- The icon by the clock ----------
    static class Tray
    {
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        static NotifyIcon icon;
        static ToolStripMenuItem status, onOff, wifi, startup, speeds;
        static Icon[] pictures;
        static string told = "", toldDeck = "";

        public static void Run()
        {
            pictures = new[] { Picture(Color.FromArgb(99, 102, 241), false), Picture(Color.FromArgb(217, 119, 6), false), Picture(Color.FromArgb(100, 116, 139), true) };
            status = new ToolStripMenuItem("Starting\u2026");
            status.Enabled = false;
            onOff = Item("On", delegate { TurnOnOrOff(); Show(); });
            onOff.ShortcutKeyDisplayString = "Ctrl+Alt+M";
            speeds = new ToolStripMenuItem("Pointer speed");
            AddSpeed("Slow", 0.5);
            AddSpeed("Normal", 1);
            AddSpeed("Fast", 1.5);
            AddSpeed("Fastest", 2);
            wifi = Item("Use Wi-Fi when it's unplugged", delegate { Settings.Set("nowifi", Settings.Is("nowifi") ? "" : "yes"); Phone.Again(); Show(); });
            startup = Item("Start with Windows", delegate { SetStartup(!StartsWithWindows()); Show(); });
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.AddRange(new ToolStripItem[] { status, new ToolStripSeparator(), onOff, speeds, wifi, startup, new ToolStripSeparator(),
                Item("Edit deck buttons", delegate { Deck.Load(); Notepad(Deck.FileName); }),
                Item("Show details", delegate { Notepad(Settings.LogFile); }),
                Item("Quit", delegate { icon.Visible = false; Application.Exit(); }) });
            menu.Opening += delegate { Show(); };

            icon = new NotifyIcon();
            icon.ContextMenuStrip = menu;
            icon.MouseClick += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Left && problem == null) { TurnOnOrOff(); Show(); } };
            Show();
            icon.Visible = true;
            if (StartsWithWindows()) SetStartup(true); // in case the folder moved
            if (!Settings.Is("welcomed"))
            {
                Settings.Set("welcomed", "yes");
                icon.ShowBalloonTip(8000, "Moto Mouse is here now", "Click this icon to turn it on or off. Right-click it for more.", ToolTipIcon.None);
            }
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
            timer.Interval = 500;
            timer.Tick += delegate { Show(); };
            timer.Start();
            Application.Run();
        }

        static void Notepad(string file) { try { Process.Start("notepad.exe", "\"" + file + "\""); } catch (Exception) { } }

        static ToolStripMenuItem Item(string text, EventHandler click)
        {
            ToolStripMenuItem item = new ToolStripMenuItem(text);
            item.Click += click;
            return item;
        }

        static void AddSpeed(string text, double value)
        {
            ToolStripMenuItem item = Item(text, delegate
            {
                Settings.Speed = value;
                Settings.Set("speed", value.ToString(CultureInfo.InvariantCulture));
                Show();
            });
            item.Tag = value;
            speeds.DropDownItems.Add(item);
        }

        static void Show()
        {
            bool off, connected;
            lock (gate) { off = paused; connected = Ready(); }
            string text = problem ?? (off ? "Off" : Phone.Status == "Off" ? "One moment\u2026" : Phone.Status);
            Icon picture = pictures[off || problem != null ? 2 : connected ? 0 : 1];
            if (icon.Icon != picture) icon.Icon = picture;
            string tip = "Moto Mouse: " + (off && problem == null ? "Off. Click to turn on" : text);
            if (tip.Length > 63) tip = tip.Substring(0, 62) + "\u2026"; // the most Windows allows
            if (icon.Text != tip) icon.Text = tip;
            if (status.Text != text) status.Text = text;
            onOff.Checked = !off;
            wifi.Checked = !Settings.Is("nowifi");
            startup.Checked = StartsWithWindows();
            foreach (ToolStripMenuItem item in speeds.DropDownItems) item.Checked = (double)item.Tag == Settings.Speed;
            // Without a window, this is how it asks for help. Once each time
            bool help = problem != null || text.StartsWith("Can't find adb") || text.StartsWith("Look at the Moto");
            if (help && told != text && icon.Visible) icon.ShowBalloonTip(10000, "Moto Mouse needs you", text, ToolTipIcon.None);
            told = help ? text : "";
            string trouble = Deck.Trouble;
            if (trouble != "" && trouble != toldDeck && icon.Visible) icon.ShowBalloonTip(10000, "Check your deck buttons", trouble, ToolTipIcon.None);
            toldDeck = trouble;
        }

        static bool StartsWithWindows()
        {
            using (RegistryKey key = Registry.CurrentUser.OpenSubKey(RunKey)) return key != null && key.GetValue("MotoMouse") != null;
        }

        static void SetStartup(bool on)
        {
            using (RegistryKey key = Registry.CurrentUser.CreateSubKey(RunKey))
            {
                if (on) key.SetValue("MotoMouse", "\"" + Application.ExecutablePath + "\"");
                else key.DeleteValue("MotoMouse", false);
            }
        }

        // A mouse arrow on a rounded square: blue when connected, orange while looking, gray and crossed out when off
        static Icon Picture(Color color, bool crossed)
        {
            using (Bitmap picture = new Bitmap(32, 32))
            {
                using (Graphics g = Graphics.FromImage(picture))
                using (GraphicsPath square = new GraphicsPath())
                using (Brush fill = new SolidBrush(color))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    square.AddArc(1, 1, 12, 12, 180, 90);
                    square.AddArc(18, 1, 12, 12, 270, 90);
                    square.AddArc(18, 18, 12, 12, 0, 90);
                    square.AddArc(1, 18, 12, 12, 90, 90);
                    square.CloseFigure();
                    g.FillPath(fill, square);
                    g.FillPolygon(Brushes.White, new[] { new PointF(10, 5), new PointF(10, 24), new PointF(14.5f, 20), new PointF(18, 27), new PointF(21.5f, 25.5f), new PointF(18, 18.5f), new PointF(24, 18) });
                    if (crossed)
                    {
                        using (Pen gap = new Pen(color, 7)) g.DrawLine(gap, 5, 27, 27, 5);
                        using (Pen line = new Pen(Color.White, 3)) g.DrawLine(line, 6, 26, 26, 6);
                    }
                }
                return Icon.FromHandle(picture.GetHicon()); // kept until the program ends
            }
        }
    }

    // ---------- Windows ----------
    static bool ScreenAt(POINT at, out RECT screen)
    {
        MONITORINFO info = new MONITORINFO();
        info.cbSize = Marshal.SizeOf(typeof(MONITORINFO));
        IntPtr monitor = MonitorFromPoint(at, 0); // 0 when there's no screen there
        bool found = monitor != IntPtr.Zero && GetMonitorInfo(monitor, ref info);
        screen = info.rcMonitor;
        return found;
    }

    delegate IntPtr HookProc(int code, IntPtr message, IntPtr info);

    [StructLayout(LayoutKind.Sequential)] struct POINT { public int x, y; }
    [StructLayout(LayoutKind.Sequential)] struct RECT
    {
        public int left, top, right, bottom;
        public bool Same(RECT o) { return left == o.left && top == o.top && right == o.right && bottom == o.bottom; }
    }
    [StructLayout(LayoutKind.Sequential)] struct MOUSE { public POINT pt; public uint mouseData, flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)] struct KEY { public uint code, scan, flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)] struct MOUSEINPUT { public int x, y; public uint data, flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Sequential)] struct KEYINPUT { public ushort code, scan; public uint flags, time; public IntPtr extra; }
    [StructLayout(LayoutKind.Explicit)] struct ANYINPUT { [FieldOffset(0)] public MOUSEINPUT mouse; [FieldOffset(0)] public KEYINPUT key; }
    [StructLayout(LayoutKind.Sequential)] struct INPUT { public uint type; public ANYINPUT what; }
    [StructLayout(LayoutKind.Sequential)] struct MSG { public IntPtr hwnd; public uint message; public IntPtr wParam, lParam; public uint time; public POINT pt; }
    [StructLayout(LayoutKind.Sequential)] struct MONITORINFO { public int cbSize; public RECT rcMonitor, rcWork; public uint flags; }

    [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SetWindowsHookEx(int kind, HookProc proc, IntPtr module, uint thread);
    [DllImport("user32.dll", SetLastError = true)] static extern uint SendInput(uint count, INPUT[] inputs, int size);
    [DllImport("user32.dll")] static extern uint MapVirtualKey(uint code, uint kind);
    [DllImport("user32.dll")] static extern bool LockWorkStation();
    [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] static extern bool PostThreadMessage(uint thread, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern short GetKeyState(int key);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, IntPtr process);
    [DllImport("user32.dll")] static extern IntPtr GetKeyboardLayout(uint thread);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int ToUnicodeEx(uint key, uint scan, byte[] state, StringBuilder text, int size, uint flags, IntPtr layout);
    [DllImport("iphlpapi.dll")] static extern int SendARP(int address, int source, byte[] mac, ref int length);
    [DllImport("kernel32.dll")] static extern bool SetHandleInformation(IntPtr handle, uint which, uint value);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr info);
    [DllImport("user32.dll")] static extern int GetMessage(out MSG msg, IntPtr window, uint from, uint to);
    [DllImport("user32.dll")] static extern bool PeekMessage(out MSG msg, IntPtr window, uint from, uint to, uint remove);
    [DllImport("user32.dll")] static extern bool RegisterHotKey(IntPtr window, int id, uint modifiers, uint key);
    [DllImport("user32.dll")] static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] static extern bool GetCursorPos(out POINT point);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(POINT point, uint flags);
    [DllImport("user32.dll")] static extern bool GetMonitorInfo(IntPtr monitor, ref MONITORINFO info);
    [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandle(string name);
}
