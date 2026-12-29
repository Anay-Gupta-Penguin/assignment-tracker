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
// The one thing it uses the internet for is looking for its own updates (see "Updates" below).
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
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class MotoMouse
{
    const int Version = 8; // goes up by one with every change, which is how older copies know there's an update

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
    static int Main(string[] arguments)
    {
        string how = arguments.Length > 0 ? arguments[0] : "";
        if (how == "--check") return 0; // an update making sure this copy can start
        if (how == "--updated") WaitForOldOne();
        bool onlyOne;
        using (new Mutex(true, "MotoMouse", out onlyOne))
        {
            if (!onlyOne) // it's already running, so opening it again shows its Customize window
            {
                if (how == "") AskForCustomize();
                return 1;
            }
            EventWaitHandle opened = new EventWaitHandle(false, EventResetMode.AutoReset, CustomizeSignal);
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
            StartThread(Updates.Look);
            StartThread(delegate { while (opened.WaitOne()) Tray.WantsCustomize = true; });
            Tray.Run(how == "--updated"); // until Quit
            Phone.Stop();
            return 0;
        }
    }

    const string CustomizeSignal = "MotoMouseCustomize";

    static void AskForCustomize()
    {
        try
        {
            using (EventWaitHandle running = EventWaitHandle.OpenExisting(CustomizeSignal))
            {
                AllowSetForegroundWindow(-1); // this copy was just opened, so it may let the other one come to the front
                running.Set();
            }
        }
        catch (WaitHandleCannotBeOpenedException) { } // still starting
    }

    static void WaitForOldOne()
    {
        for (int i = 0; i < 100; i++)
        {
            bool alone;
            using (new Mutex(false, "MotoMouse", out alone)) if (alone) return;
            Thread.Sleep(200);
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
                    if (parts[0] == "picture" && parts.Length == 2 && deckOpen) SendPicture(parts[1]);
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
        Send("name " + Hex(Deck.Title));
        Send("buttons " + buttons.Count);
        for (int i = 0; i < buttons.Count; i++) Send("button " + i + " " + buttons[i].Icon + " " + Hex(buttons[i].Name) + " " + buttons[i].Color + " " + buttons[i].Kind);
        Send(paused ? "off" : "on");
    }

    // The page keeps the pictures it has, and asks for one of your own when it's new
    static void SendPicture(string icon)
    {
        Deck.Button button = Deck.Buttons.Find(delegate(Deck.Button b) { return b.Image != null && b.Icon == icon; });
        if (button != null) Send("image " + icon + " " + Convert.ToBase64String(button.Image));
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
        public class Button
        {
            public string Name, Action;                // what the list says
            public string Picture = "", Color = "";    // chosen ones, or "" to match what it does and the theme
            public string Icon, Kind, Open, With = ""; // what that comes down to. Kind is the picture for what it does, even if another is shown
            public byte[] Image;                       // the picture, if it's one of your own
            public ushort[] Keys;
            public bool Lock, Customize;
        }

        public const int Most = 24, LongestName = 20; // what fits on a phone, and in one message
        public static readonly string[] Pictures = { "play", "next", "last", "quieter", "louder", "mute", "picture", "lock", "web", "app", "keys", "game", "music", "chat", "mic", "video", "folder", "star", "home", "book", "bolt", "gear" };
        public static readonly string[] Colors = { "red", "orange", "yellow", "green", "blue", "purple", "pink" };
        public static volatile List<Button> Buttons = new List<Button>();
        public static volatile string Trouble = ""; // the first line that couldn't be understood
        static DateTime saved = DateTime.MinValue;
        static readonly object loading = new object();
        static List<string> skipped = new List<string>(); // lines with mistakes, kept so saving doesn't lose them

        // What the deck is called, here and on the phone
        public static string Title { get { string title = Settings.Get("deckname"); return title == "" ? "Moto Deck" : title; } }

        public static string FileName { get { return Path.Combine(Settings.Folder, "deck-buttons.txt"); } }

        const string Top =
            "# The buttons on the Moto. The easy way to change them: right-click the Moto Mouse icon > Customize.\r\n" +
            "# You can also change them here. Save this file, and they change on the Moto right away.\r\n" +
            "#\r\n" +
            "# One button on each line:   Name = what it does\r\n" +
            "# They show in this order, up to 24. Lines that start with # are skipped.\r\n" +
            "#\r\n" +
            "# press   Presses keys, like   press Ctrl+Shift+M   or   press Win+D\r\n" +
            "#         It also knows PlayPause, NextSong, LastSong, VolumeUp, VolumeDown, Mute and PrintScreen\r\n" +
            "# open    Opens a site, program, file or folder, like   open https://youtube.com   or   open notepad\r\n" +
            "# lock    Locks the laptop\r\n" +
            "# customize   Opens the Customize window\r\n" +
            "#\r\n" +
            "# A color or picture can go after the name, like   YouTube [red, video] = open https://youtube.com\r\n" +
            "\r\n";

        const string Starter = Top +
            "Play or pause = press PlayPause\r\n" +
            "Next song = press NextSong\r\n" +
            "Volume down = press VolumeDown\r\n" +
            "Volume up = press VolumeUp\r\n" +
            "Mute = press Mute\r\n" +
            "Screenshot = press Win+PrintScreen\r\n" +
            "Lock laptop = lock\r\n" +
            "Open tracker = open https://assignmentracker.streamlit.app/\r\n";

        // Writes the list from the Customize window. The one before it is kept beside it
        public static void Save(List<Button> buttons, string title)
        {
            lock (loading)
            {
                StringBuilder text = new StringBuilder(Top);
                foreach (Button button in buttons)
                {
                    string look = button.Color + (button.Color != "" && button.Picture != "" ? ", " : "") + button.Picture;
                    text.Append(button.Name + (look == "" ? "" : " [" + look + "]") + " = " + button.Action + "\r\n");
                }
                foreach (string line in skipped) text.Append("# This one had a mistake: " + line + "\r\n");
                if (File.Exists(FileName)) File.Copy(FileName, Path.Combine(Settings.Folder, "deck-buttons-before.txt"), true);
                File.WriteAllText(FileName, text.ToString(), new UTF8Encoding(true));
                Settings.Set("deckname", title);
                saved = DateTime.MinValue;
            }
            Load();
            lock (gate) if (deckOpen) SendDeck();
        }

        // Reads the list if it changed since last time. True if it did
        public static bool Load()
        {
            lock (loading) return Read();
        }

        static bool Read()
        {
            try
            {
                if (!File.Exists(FileName)) File.WriteAllText(FileName, Starter, new UTF8Encoding(true)); // so every Notepad reads it right
                DateTime time = File.GetLastWriteTimeUtc(FileName);
                if (time == saved) return false;
                string[] lines = File.ReadAllLines(FileName);
                List<Button> found = new List<Button>();
                skipped = new List<string>();
                string trouble = "";
                for (int i = 0; i < lines.Length; i++)
                {
                    string line = lines[i].Trim();
                    if (line == "" || line[0] == '#') continue;
                    string wrong = found.Count == Most ? "there's only room for " + Most + " buttons" : null;
                    Button button = wrong == null ? Understand(line, out wrong) : null;
                    if (button != null) { found.Add(button); continue; }
                    skipped.Add(line);
                    if (trouble == "") trouble = "Line " + (i + 1) + " of your deck buttons was skipped: " + wrong + ".";
                }
                Buttons = found;
                Trouble = trouble;
                saved = time; // only now, so a file that was busy is tried again
                if (trouble != "") Log(trouble);
                return true;
            }
            catch (IOException) { return false; } // still being saved, so it's read again in a second
            catch (UnauthorizedAccessException) { return false; }
        }

        // One line of the list, or null and what's wrong with it
        public static Button Understand(string line, out string wrong)
        {
            wrong = "it should look like   Name = press Ctrl+M";
            int at = line.IndexOf('=');
            if (at < 1) return null;
            Button button = new Button();
            button.Name = line.Substring(0, at).Trim();
            int bracket = button.Name.EndsWith("]") ? button.Name.LastIndexOf('[') : -1;
            if (bracket >= 0)
            {
                foreach (string part in button.Name.Substring(bracket + 1, button.Name.Length - bracket - 2).Split(','))
                {
                    string word = part.Trim().ToLowerInvariant();
                    if (word == "") continue;
                    if (Array.IndexOf(Colors, word) >= 0) button.Color = word;
                    else if (Array.IndexOf(Pictures, word) >= 0 || OwnPictures.Has(word)) button.Picture = word;
                    else { wrong = "there's no color or picture called \"" + word + "\""; return null; }
                }
                button.Name = button.Name.Substring(0, bracket).Trim();
            }
            if (button.Name.Length > LongestName) button.Name = button.Name.Substring(0, LongestName - 1).TrimEnd() + "\u2026";
            string action = button.Action = line.Substring(at + 1).Trim();
            int space = action.IndexOf(' ');
            string what = (space < 0 ? action : action.Substring(0, space)).ToLowerInvariant(), rest = space < 0 ? "" : action.Substring(space + 1).Trim();
            if (button.Name == "") return null;
            if (what == "lock") { button.Lock = true; button.Icon = "lock"; }
            else if (what == "customize") { button.Customize = true; button.Icon = "gear"; }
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
                wrong = "after the = it needs press, open, lock or customize";
                return null;
            }
            button.Kind = button.Icon;
            if (Array.IndexOf(Pictures, button.Picture) >= 0) button.Icon = button.Picture;
            else if (button.Picture != "")
            {
                button.Image = File.ReadAllBytes(OwnPictures.FileFor(button.Picture));
                button.Icon = OwnPictures.IconFor(button.Image);
            }
            wrong = "";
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
            { "Plus", 0xBB }, { "Minus", 0xBD }, { "Comma", 0xBC }, { "Period", 0xBE }, { "Semicolon", 0xBA }, { "Slash", 0xBF }, { "Backtick", 0xC0 },
            { "LeftBracket", 0xDB }, { "Backslash", 0xDC }, { "RightBracket", 0xDD }, { "Quote", 0xDE }
        };

        // The other way around: what a key is called, or "" for one that can't be used
        public static string NameOf(int key)
        {
            if ((key >= 'A' && key <= 'Z') || (key >= '0' && key <= '9')) return ((char)key).ToString();
            if (key >= 0x70 && key <= 0x87) return "F" + (key - 0x6F);
            foreach (KeyValuePair<string, ushort> pair in names) if (pair.Value == key) return pair.Key;
            return "";
        }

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
            if (button.Customize)
            {
                Tray.WantsCustomize = true;
                Answer(number, from, true);
                return;
            }
            if (button.Open == null) { Answer(number, from, button.Lock ? LockWorkStation() : PressKeys(button.Keys)); return; }
            // Opening something can take a while, and the phone is still waiting to be heard
            StartThread(delegate
            {
                bool worked = true;
                try
                {
                    CountAsUsed();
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

        // Windows puts a new window in front only for the program that was used last, and this counts as using it
        public static void CountAsUsed()
        {
            INPUT[] nothing = new INPUT[1];
            SendInput(1, nothing, Marshal.SizeOf(typeof(INPUT)));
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

    // ---------- Your own pictures ----------
    // Each one is a small square copy in the "pictures" folder, so the original can be moved or deleted
    static class OwnPictures
    {
        const int Side = 128;                       // sharp on the phone, and still quick to send
        const long Biggest = 40 * 1024 * 1024;

        public static string Folder { get { return Path.Combine(Settings.Folder, "pictures"); } }
        public static string FileFor(string name) { return Path.Combine(Folder, name + ".png"); }
        public static bool Has(string name) { return Clean(name) == name && File.Exists(FileFor(name)); }

        // The page remembers pictures by this, so a different picture always gets a different one
        public static string IconFor(byte[] image)
        {
            using (SHA1 sha = SHA1.Create()) return "own-" + BitConverter.ToString(sha.ComputeHash(image), 0, 8).Replace("-", "").ToLowerInvariant();
        }

        public static List<string> Names()
        {
            List<string> names = new List<string>();
            if (Directory.Exists(Folder))
                foreach (string file in Directory.GetFiles(Folder, "*.png"))
                {
                    string name = Path.GetFileNameWithoutExtension(file).ToLowerInvariant();
                    if (Has(name)) names.Add(name);
                }
            names.Sort(StringComparer.Ordinal);
            return names;
        }

        // Only letters, numbers and dashes, since the name goes in the list of buttons
        static string Clean(string name)
        {
            StringBuilder clean = new StringBuilder();
            foreach (char c in name.ToLowerInvariant())
            {
                if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9')) clean.Append(c);
                else if (clean.Length > 0 && clean[clean.Length - 1] != '-') clean.Append('-');
                if (clean.Length == 24) break;
            }
            return clean.ToString().Trim('-');
        }

        // Makes the small copy and gives back its name
        public static string Add(string file)
        {
            if (new FileInfo(file).Length > Biggest) throw new Exception("it's too big. Use one under 40 MB");
            byte[] image = Shrink(file);
            Directory.CreateDirectory(Folder);
            string start = Clean(Path.GetFileNameWithoutExtension(file));
            if (start == "") start = "picture-of-mine";
            for (int i = 1; ; i++)
            {
                string name = i == 1 ? start : start + "-" + i;
                if (Array.IndexOf(Deck.Pictures, name) >= 0 || Array.IndexOf(Deck.Colors, name) >= 0) continue;
                if (!File.Exists(FileFor(name))) { File.WriteAllBytes(FileFor(name), image); return name; }
                if (IconFor(File.ReadAllBytes(FileFor(name))) == IconFor(image)) return name; // the same one again
            }
        }

        static byte[] Shrink(string file)
        {
            using (MemoryStream from = new MemoryStream(File.ReadAllBytes(file)))
            using (Image image = Open(from, file.EndsWith(".ico", StringComparison.OrdinalIgnoreCase)))
            using (Bitmap small = new Bitmap(Side, Side, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
            using (MemoryStream to = new MemoryStream())
            {
                Upright(image);
                float scale = Math.Min((float)Side / image.Width, (float)Side / image.Height);
                int w = Math.Max(1, (int)Math.Round(image.Width * scale)), h = Math.Max(1, (int)Math.Round(image.Height * scale));
                using (Graphics g = Graphics.FromImage(small))
                using (System.Drawing.Imaging.ImageAttributes edges = new System.Drawing.Imaging.ImageAttributes())
                {
                    g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                    g.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.HighQuality;
                    edges.SetWrapMode(System.Drawing.Drawing2D.WrapMode.TileFlipXY); // or the edges come out faded
                    g.DrawImage(image, new Rectangle((Side - w) / 2, (Side - h) / 2, w, h), 0, 0, image.Width, image.Height, GraphicsUnit.Pixel, edges);
                }
                small.Save(to, System.Drawing.Imaging.ImageFormat.Png);
                return to.ToArray();
            }
        }

        static Image Open(Stream from, bool icon)
        {
            try
            {
                if (!icon) return Image.FromStream(from);
                return BiggestIn(from);
            }
            catch (Exception) { throw new Exception("Windows can't read that kind of picture here. Open it in Paint, save it as a PNG, and use that one"); }
        }

        // An .ico file holds the same picture in many sizes. The big ones are usually whole PNG files, which Icon can't always read
        static Image BiggestIn(Stream from)
        {
            BinaryReader read = new BinaryReader(from);
            read.ReadInt32();
            int count = read.ReadInt16(), most = 0, size = 0, at = 0;
            for (int i = 0; i < count; i++)
            {
                int side = read.ReadByte();
                if (side == 0) side = 256;
                read.ReadBytes(5);
                int depth = read.ReadInt16(), length = read.ReadInt32(), place = read.ReadInt32();
                if (side * 100 + depth <= most) continue;
                most = side * 100 + depth;
                size = length;
                at = place;
            }
            from.Position = at;
            byte[] picture = read.ReadBytes(size);
            if (picture.Length > 8 && picture[0] == 0x89 && picture[1] == 'P') return Image.FromStream(new MemoryStream(picture));
            from.Position = 0;
            using (Icon icon = new Icon(from, most / 100, most / 100)) return icon.ToBitmap();
        }

        // Phone photos are often saved sideways, with a note saying which way is up
        static void Upright(Image image)
        {
            const int Note = 0x112;
            if (Array.IndexOf(image.PropertyIdList, Note) < 0) return;
            byte[] value = image.GetPropertyItem(Note).Value;
            RotateFlipType[] turns = { RotateFlipType.RotateNoneFlipNone, RotateFlipType.RotateNoneFlipX, RotateFlipType.Rotate180FlipNone, RotateFlipType.Rotate180FlipX, RotateFlipType.Rotate90FlipX, RotateFlipType.Rotate90FlipNone, RotateFlipType.Rotate270FlipX, RotateFlipType.Rotate270FlipNone };
            if (value != null && value.Length > 0 && value[0] >= 1 && value[0] <= 8) image.RotateFlip(turns[value[0] - 1]);
        }
    }

    // ---------- Updates ----------
    // Looks at the project on GitHub for a newer copy of this program. Installing one downloads its files, builds them
    // with Windows' own compiler, makes sure the result starts, and only then swaps them in. The old copy stays in
    // the "previous" folder, and if anything goes wrong on the way, this one just keeps running.
    static class Updates
    {
        const string Newest = "https://api.github.com/repos/Anay-Gupta-Penguin/assignment-tracker/commits/main";
        const string Files = "https://raw.githubusercontent.com/Anay-Gupta-Penguin/assignment-tracker/";
        static readonly string[] names = { "MotoMouse.cs", "PhoneRelay.java", "phone-relay.jar", "README.md", "Start Moto Mouse.cmd" };

        public static volatile bool Found, Working, Restart; // there's one, it's busy, and it's time to hand over to the new copy
        public static volatile string News = "";             // something to say once
        static volatile bool asked, install;
        static string commit = "", step = ""; // step is what it was doing, for the log
        static readonly AutoResetEvent wake = new AutoResetEvent(false);

        public static void Check() { asked = true; wake.Set(); }
        public static void Install() { install = true; wake.Set(); }

        public static void Look()
        {
            wake.WaitOne(20000); // lets everything else start first
            while (!Restart)
            {
                Working = true;
                bool byHand = asked || install;
                asked = false;
                try
                {
                    try { ServicePointManager.SecurityProtocol |= (SecurityProtocolType)3072; } catch (NotSupportedException) { } // TLS 1.2, which GitHub needs
                    if (!install || commit == "") FindNewest();
                    bool busy;
                    lock (gate) busy = onPhone;
                    if (Found && install && Editor.IsOpen)
                    {
                        install = false;
                        News = "Close the Customize window first, then install the update.";
                    }
                    if (Found && (install || (Settings.Is("autoupdate") && !busy && !Editor.IsOpen))) Swap();
                    else if (!Found && byHand) News = "You have the newest version.";
                }
                catch (Exception e)
                {
                    Log("Update stopped while " + step + ": " + e.GetType().Name + ": " + e.Message);
                    if (byHand) News = Found ? "The update didn't work, so nothing changed. Right-click the icon > Show details." : "Couldn't look for updates. Check the internet.";
                }
                install = false;
                Working = false;
                if (!Restart) wake.WaitOne(6 * 60 * 60 * 1000);
            }
        }

        static void FindNewest()
        {
            step = "looking for a new version";
            string latest = Encoding.ASCII.GetString(Download(Newest)).Trim();
            if (latest.Length != 40) throw new Exception("GitHub's answer didn't make sense");
            Found = VersionIn(Encoding.UTF8.GetString(Download(Files + latest + "/moto-mouse/MotoMouse.cs"))) > Version;
            commit = latest; // so every file comes from the same moment
        }

        static int VersionIn(string code)
        {
            const string Mark = "const int Version = ";
            int at = code.IndexOf(Mark), number;
            if (at < 0) return 0;
            at += Mark.Length;
            int end = code.IndexOf(';', at);
            return end > at && int.TryParse(code.Substring(at, end - at), NumberStyles.None, CultureInfo.InvariantCulture, out number) ? number : 0;
        }

        static byte[] Download(string address)
        {
            using (WebClient web = new WebClient())
            {
                web.Headers["User-Agent"] = "MotoMouse";
                web.Headers["Accept"] = "application/vnd.github.sha, */*"; // the first part asks for just the commit's name
                return web.DownloadData(address);
            }
        }

        static void Swap()
        {
            step = "downloading it";
            Log("Installing an update");
            string here = AppDomain.CurrentDomain.BaseDirectory, fresh = Path.Combine(here, "update"), old = Path.Combine(here, "previous");
            Patiently(delegate { if (Directory.Exists(fresh)) Directory.Delete(fresh, true); });
            Directory.CreateDirectory(fresh);
            foreach (string name in names) File.WriteAllBytes(Path.Combine(fresh, name), Download(Files + commit + "/moto-mouse/" + Uri.EscapeDataString(name)));

            step = "building it";
            string windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows), compiler = Path.Combine(windows, @"Microsoft.NET\Framework64\v4.0.30319\csc.exe");
            if (!File.Exists(compiler)) compiler = Path.Combine(windows, @"Microsoft.NET\Framework\v4.0.30319\csc.exe");
            string exe = Path.Combine(fresh, "MotoMouse.exe");
            string said = Finish(compiler, "/nologo /optimize /target:winexe /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:\"" + exe + "\" \"" + Path.Combine(fresh, "MotoMouse.cs") + "\"", 60000);
            if (!File.Exists(exe)) throw new Exception("it couldn't be built. " + said);
            step = "trying it out";
            Finish(exe, "--check", 20000);

            step = "switching to it";
            Patiently(delegate { if (Directory.Exists(old)) Directory.Delete(old, true); });
            Directory.CreateDirectory(old);
            string mine = Application.ExecutablePath;
            List<string[]> moved = new List<string[]>(); // each {from, to}, to put back if something fails
            try
            {
                foreach (string name in names) Move(Path.Combine(here, name), Path.Combine(old, name), moved);
                Move(mine, Path.Combine(old, "MotoMouse.exe"), moved); // Windows lets a running program be moved, just not replaced
                foreach (string name in names) Move(Path.Combine(fresh, name), Path.Combine(here, name), moved);
                Move(exe, mine, moved);
                ProcessStartInfo start = new ProcessStartInfo(mine, "--updated");
                start.UseShellExecute = true;
                using (Process next = Process.Start(start))
                    if (next == null || next.WaitForExit(2000)) throw new Exception("the new copy didn't stay open"); // it should be waiting for this one to finish
            }
            catch (Exception)
            {
                for (int i = moved.Count - 1; i >= 0; i--)
                {
                    string[] one = moved[i];
                    Patiently(delegate { File.Move(one[1], one[0]); });
                }
                throw;
            }
            try { Directory.Delete(fresh, true); } catch (Exception) { }
            Restart = true;
        }

        static void Move(string from, string to, List<string[]> moved)
        {
            if (!File.Exists(from)) return;
            Patiently(delegate { File.Move(from, to); });
            moved.Add(new[] { from, to });
        }

        // An antivirus often holds on to a new file for a few seconds while it looks at it
        static void Patiently(MethodInvoker action)
        {
            for (int i = 0; ; i++)
            {
                try { action(); return; }
                catch (IOException) { if (i == 20) throw; }
                catch (UnauthorizedAccessException) { if (i == 20) throw; }
                Thread.Sleep(500);
            }
        }

        // Runs something to its end and gives back what it said. It has to end well
        static string Finish(string file, string arguments, int wait)
        {
            using (Process process = new Process())
            {
                StringBuilder text = new StringBuilder();
                process.StartInfo = new ProcessStartInfo(file, arguments);
                process.StartInfo.UseShellExecute = false;
                process.StartInfo.CreateNoWindow = true;
                process.StartInfo.RedirectStandardOutput = true;
                process.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) lock (text) text.Append(e.Data).Append(' '); };
                process.Start();
                process.BeginOutputReadLine();
                if (!process.WaitForExit(wait)) { process.Kill(); throw new Exception(Path.GetFileName(file) + " took too long"); }
                process.WaitForExit(); // the rest of what it said
                if (process.ExitCode != 0) throw new Exception(Path.GetFileName(file) + " stopped with " + process.ExitCode + ". " + text);
                return text.ToString();
            }
        }
    }

    // ---------- The Customize window ----------
    class Editor : Form
    {
        static Editor open;

        class Choice
        {
            public string Text, Action, Hint; // an Action that ends with a space needs more after it
            public Choice(string text, string action, string hint) { Text = text; Action = action; Hint = hint; }
            public override string ToString() { return Text; }
        }

        static readonly Choice[] choices =
        {
            new Choice("Open a website", "open ", "Its address, like youtube.com"),
            new Choice("Open a program, file or folder", "open ", "Pick it with Browse, or type its name, like notepad"),
            new Choice("Press keys", "press ", "Click the box, then press the keys together"),
            new Choice("Play or pause", "press PlayPause", ""),
            new Choice("Next song", "press NextSong", ""),
            new Choice("Last song", "press LastSong", ""),
            new Choice("Volume up", "press VolumeUp", ""),
            new Choice("Volume down", "press VolumeDown", ""),
            new Choice("Mute the laptop", "press Mute", ""),
            new Choice("Take a screenshot", "press Win+PrintScreen", ""),
            new Choice("Lock the laptop", "lock", ""),
            new Choice("Open this Customize window", "customize", "")
        };
        const int Website = 0, Program = 1, Shortcut = 2;

        // One button while it's being changed. What's typed for it is only checked when saving
        class Row
        {
            public string Name = "", Picture = "", Color = "", Detail = "";
            public int What;
            public override string ToString() { return Name.Trim() == "" ? "(no name)" : Name; }
        }

        readonly TextBox title = new TextBox(), name = new TextBox();
        readonly KeyBox detail = new KeyBox();
        readonly ListBox list = new ListBox();
        readonly ComboBox what = Drop(), picture = Drop(), color = Drop();
        readonly CheckBox windowsKey = new CheckBox();
        readonly Button add, remove, up, down, browse, upload, save;
        readonly PictureBox preview = new PictureBox();
        readonly List<string> looks = new List<string>(); // what each line of the picture box stands for
        readonly Label hint = Words(""), note = Words("");
        readonly TableLayoutPanel form;
        bool filling, changed;

        public static void Open()
        {
            if (open == null) { open = new Editor(); open.Show(); }
            if (open.WindowState == FormWindowState.Minimized) open.WindowState = FormWindowState.Normal;
            open.Activate();
        }

        Editor()
        {
            Text = "Customize " + Deck.Title;
            Font = SystemFonts.MessageBoxFont;
            AutoScaleDimensions = new SizeF(96, 96);
            AutoScaleMode = AutoScaleMode.Dpi;
            Icon = AppIcon.Value;
            FormBorderStyle = FormBorderStyle.FixedSingle; // FixedDialog wouldn't show the icon
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(640, 430);
            Padding = new Padding(12);

            add = Press("Add", delegate { AddRow(); });
            remove = Press("Remove", delegate { RemoveRow(); });
            up = Press("Move up", delegate { MoveRow(-1); });
            down = Press("Move down", delegate { MoveRow(1); });
            browse = Press("Browse\u2026", delegate { Browse(); });
            upload = Press("Upload\u2026", delegate { Upload(); });
            save = Press("Save", delegate { SaveAll(); });

            title.Text = Deck.Title;
            title.MaxLength = name.MaxLength = Deck.LongestName;
            title.Dock = name.Dock = detail.Dock = what.Dock = picture.Dock = color.Dock = list.Dock = DockStyle.Fill;
            list.IntegralHeight = false;
            windowsKey.Text = "With the Windows key";
            windowsKey.AutoSize = true;
            what.Items.AddRange(choices);
            FillPictures();
            color.Items.Add("Match the theme");
            foreach (string each in Deck.Colors) color.Items.Add(Friendly(each));

            TableLayoutPanel top = Grid(2);
            top.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            top.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            top.Dock = DockStyle.Top;
            top.AutoSize = true;
            top.Controls.Add(Words("Deck name"), 0, 0);
            top.Controls.Add(title, 1, 0);

            TableLayoutPanel left = Grid(2);
            left.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
            left.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 50));
            left.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            left.Dock = DockStyle.Left;
            left.Width = 230;
            left.Controls.Add(list, 0, 0);
            left.SetColumnSpan(list, 2);
            left.Controls.Add(add, 0, 1);
            left.Controls.Add(remove, 1, 1);
            left.Controls.Add(up, 0, 2);
            left.Controls.Add(down, 1, 2);
            foreach (Button each in new[] { add, remove, up, down }) each.Dock = DockStyle.Fill;

            form = Grid(1);
            form.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            form.Dock = DockStyle.Fill;
            form.Padding = new Padding(12, 0, 0, 0);
            preview.SizeMode = PictureBoxSizeMode.Zoom;
            preview.Size = new Size(26, 26);
            preview.Margin = new Padding(3, 1, 3, 0);
            upload.Margin = new Padding(3, 0, 0, 0);
            TableLayoutPanel pictures = Grid(3);
            pictures.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            pictures.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            pictures.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            pictures.Dock = DockStyle.Fill;
            pictures.AutoSize = true;
            pictures.Margin = new Padding(0);
            pictures.Controls.Add(preview, 0, 0);
            pictures.Controls.Add(picture, 1, 0);
            pictures.Controls.Add(upload, 2, 0);

            int row = 0;
            foreach (Control each in new Control[] { Words("Name"), name, Words("What it does"), what, hint, detail, windowsKey, browse, Words("Color"), color, Words("Picture"), pictures }) form.Controls.Add(each, 0, row++);

            FlowLayoutPanel bottom = new FlowLayoutPanel();
            bottom.Dock = DockStyle.Bottom;
            bottom.FlowDirection = FlowDirection.RightToLeft;
            bottom.AutoSize = true;
            note.Padding = new Padding(0, 4, 8, 0);
            bottom.Controls.Add(Press("Close", delegate { Close(); }));
            bottom.Controls.Add(save);
            bottom.Controls.Add(note);

            Controls.Add(form); // the last one added gets its place first
            Controls.Add(left);
            Controls.Add(top);
            Controls.Add(bottom);

            foreach (Deck.Button each in Deck.Buttons) list.Items.Add(RowFor(each));
            list.SelectedIndexChanged += delegate { if (!filling) Fill(); };
            title.TextChanged += delegate { Touch(); };
            name.TextChanged += delegate { Keep(); };
            detail.TextChanged += delegate { Keep(); };
            what.SelectedIndexChanged += delegate
            {
                if (filling) return;
                filling = true;
                detail.Text = "";
                windowsKey.Checked = false;
                filling = false;
                Keep();
                Fill();
            };
            picture.SelectedIndexChanged += delegate { Keep(); Preview(); };
            color.SelectedIndexChanged += delegate { Keep(); };
            windowsKey.CheckedChanged += delegate { Keep(); };
            if (list.Items.Count > 0) list.SelectedIndex = 0;
            Fill();
        }

        static ComboBox Drop()
        {
            ComboBox box = new ComboBox();
            box.DropDownStyle = ComboBoxStyle.DropDownList;
            box.MaxDropDownItems = 24;
            return box;
        }

        static Label Words(string text)
        {
            Label label = new Label();
            label.Text = text;
            label.AutoSize = true;
            label.UseMnemonic = false;
            label.Margin = new Padding(3, 7, 3, 1);
            return label;
        }

        static Button Press(string text, EventHandler click)
        {
            Button button = new Button();
            button.Text = text;
            button.AutoSize = true;
            button.Click += click;
            return button;
        }

        static TableLayoutPanel Grid(int columns)
        {
            TableLayoutPanel grid = new TableLayoutPanel();
            grid.ColumnCount = columns;
            return grid;
        }

        static string Friendly(string word)
        {
            if (word == "last") return "Last song";
            if (word == "next") return "Next song";
            if (word == "picture") return "Screenshot";
            if (word == "web") return "Globe";
            if (word == "app") return "Window";
            if (word == "keys") return "Keyboard";
            if (word == "mic") return "Microphone";
            if (word == "bolt") return "Lightning";
            return char.ToUpperInvariant(word[0]) + word.Substring(1);
        }

        // ---------- Between the list and the boxes ----------
        static Row RowFor(Deck.Button button)
        {
            Row row = new Row();
            row.Name = button.Name;
            row.Picture = button.Picture;
            row.Color = button.Color;
            row.What = Array.FindIndex(choices, delegate(Choice c) { return !c.Action.EndsWith(" ") && string.Equals(c.Action, button.Action, StringComparison.OrdinalIgnoreCase); });
            if (row.What >= 0) return row;
            row.What = button.Open == null ? Shortcut : IsSite(button.Open) ? Website : Program;
            int space = button.Action.IndexOf(' ');
            row.Detail = space < 0 ? "" : button.Action.Substring(space + 1).Trim();
            return row;
        }

        static bool IsSite(string address) { return address.StartsWith("http://", StringComparison.OrdinalIgnoreCase) || address.StartsWith("https://", StringComparison.OrdinalIgnoreCase); }

        void Fill()
        {
            Row row = list.SelectedItem as Row;
            filling = true;
            form.Enabled = remove.Enabled = row != null;
            up.Enabled = list.SelectedIndex > 0;
            down.Enabled = row != null && list.SelectedIndex < list.Items.Count - 1;
            add.Enabled = list.Items.Count < Deck.Most;
            Row shown = row ?? new Row();
            name.Text = shown.Name;
            what.SelectedIndex = shown.What;
            bool keys = shown.What == Shortcut, more = choices[shown.What].Action.EndsWith(" ");
            detail.Catching = keys;
            windowsKey.Checked = keys && shown.Detail.StartsWith("Win+", StringComparison.OrdinalIgnoreCase);
            detail.Text = windowsKey.Checked ? shown.Detail.Substring(4) : shown.Detail;
            hint.Text = choices[shown.What].Hint;
            hint.Visible = detail.Visible = more;
            windowsKey.Visible = keys;
            browse.Visible = shown.What == Program;
            picture.SelectedIndex = Math.Max(0, looks.IndexOf(shown.Picture));
            color.SelectedIndex = Array.IndexOf(Deck.Colors, shown.Color) + 1;
            filling = false;
            Preview();
        }

        void FillPictures()
        {
            looks.Clear();
            looks.Add("");
            looks.AddRange(Deck.Pictures);
            looks.AddRange(OwnPictures.Names());
            picture.Items.Clear();
            foreach (string each in looks) picture.Items.Add(each == "" ? "Match what it does" : Array.IndexOf(Deck.Pictures, each) >= 0 ? Friendly(each) : each + "  (yours)");
        }

        // Shows the chosen picture if it's one of your own
        void Preview()
        {
            Image before = preview.Image, now = null;
            string look = picture.SelectedIndex > 0 ? looks[picture.SelectedIndex] : "";
            if (look != "" && Array.IndexOf(Deck.Pictures, look) < 0)
            {
                try { using (Image file = Image.FromFile(OwnPictures.FileFor(look))) now = new Bitmap(file); } // a copy, so the file isn't kept open
                catch (Exception) { }
            }
            preview.Image = now;
            preview.Visible = now != null;
            if (before != null) before.Dispose();
        }

        void Upload()
        {
            using (OpenFileDialog pick = new OpenFileDialog())
            {
                pick.Title = "Pick a picture";
                pick.Filter = "Pictures|*.png;*.jpg;*.jpeg;*.gif;*.bmp;*.ico|Everything|*.*";
                pick.InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.MyPictures);
                if (pick.ShowDialog(this) == DialogResult.OK) Use(pick.FileName);
            }
        }

        void Use(string file)
        {
            string added;
            try { added = OwnPictures.Add(file); }
            catch (Exception e)
            {
                MessageBox.Show(this, "That picture didn't work: " + e.Message.TrimEnd('.') + ".", Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            filling = true;
            FillPictures();
            filling = false;
            picture.SelectedIndex = looks.IndexOf(added);
            Keep();
            Preview();
        }

        void Keep()
        {
            Row row = list.SelectedItem as Row;
            if (filling || row == null) return;
            bool renamed = row.Name != name.Text;
            row.Name = name.Text;
            row.What = what.SelectedIndex;
            row.Detail = (windowsKey.Checked ? "Win+" : "") + detail.Text;
            row.Picture = picture.SelectedIndex > 0 ? looks[picture.SelectedIndex] : "";
            row.Color = color.SelectedIndex > 0 ? Deck.Colors[color.SelectedIndex - 1] : "";
            if (renamed)
            {
                filling = true;
                list.Items[list.SelectedIndex] = row; // shows the new name
                filling = false;
            }
            Touch();
        }

        void Touch() { changed = true; note.Text = ""; }

        void AddRow()
        {
            Row row = new Row();
            row.Name = "New button";
            list.Items.Add(row);
            list.SelectedIndex = list.Items.Count - 1;
            Touch();
            name.Focus();
            name.SelectAll();
        }

        void RemoveRow()
        {
            int at = list.SelectedIndex;
            if (at < 0) return;
            list.Items.RemoveAt(at);
            if (list.Items.Count > 0) list.SelectedIndex = Math.Min(at, list.Items.Count - 1);
            Fill();
            Touch();
        }

        void MoveRow(int by)
        {
            int at = list.SelectedIndex, to = at + by;
            if (at < 0 || to < 0 || to >= list.Items.Count) return;
            object row = list.Items[at];
            filling = true;
            list.Items.RemoveAt(at);
            list.Items.Insert(to, row);
            filling = false;
            list.SelectedIndex = to;
            Fill();
            Touch();
        }

        void Browse()
        {
            using (OpenFileDialog pick = new OpenFileDialog())
            {
                pick.Title = "Pick what the button opens";
                pick.Filter = "Programs and shortcuts|*.exe;*.lnk;*.url|Everything|*.*";
                pick.DereferenceLinks = false; // a shortcut can hold more than the program's place
                pick.InitialDirectory = Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms);
                if (pick.ShowDialog(this) == DialogResult.OK) detail.Text = "\"" + pick.FileName + "\"";
            }
        }

        // ---------- Saving ----------
        bool SaveAll()
        {
            List<Deck.Button> buttons = new List<Deck.Button>();
            for (int i = 0; i < list.Items.Count; i++)
            {
                Row row = (Row)list.Items[i];
                string wrong = null, label = row.Name.Trim(), more = row.Detail.Trim(), action = choices[row.What].Action;
                Deck.Button button = null;
                if (label == "") wrong = "it needs a name";
                else if (label.IndexOfAny(new[] { '=', '[', ']' }) >= 0 || label[0] == '#') wrong = "its name can't have = [ ] in it, or start with #";
                else if (action.EndsWith(" ") && (more == "" || more == "Win+")) wrong = row.What == Shortcut ? "it needs some keys" : "it needs something to open";
                else
                {
                    if (row.What == Website && !IsSite(more)) more = "https://" + more;
                    button = Deck.Understand(label + " = " + (action.EndsWith(" ") ? action + more : action), out wrong);
                }
                if (button == null)
                {
                    list.SelectedIndex = i;
                    MessageBox.Show(this, "Check \"" + row + "\": " + wrong + ".", Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return false;
                }
                button.Picture = row.Picture;
                button.Color = row.Color;
                buttons.Add(button);
            }
            try { Deck.Save(buttons, title.Text.Trim()); }
            catch (Exception e)
            {
                MessageBox.Show(this, "It couldn't be saved: " + e.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            Text = "Customize " + Deck.Title;
            changed = false;
            note.Text = "Saved. It's on the Moto now if it's connected.";
            return true;
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (changed && e.CloseReason == CloseReason.UserClosing)
            {
                DialogResult answer = MessageBox.Show(this, "Save your changes?", Text, MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                e.Cancel = answer == DialogResult.Cancel || (answer == DialogResult.Yes && !SaveAll());
            }
            base.OnFormClosing(e);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            open = null;
            base.OnFormClosed(e);
            Dispose();
        }

        public static bool IsOpen { get { return open != null; } }

        // A box that can write down the keys pressed in it, instead of typing them
        class KeyBox : TextBox
        {
            bool catching;
            public bool Catching { set { catching = ReadOnly = value; BackColor = SystemColors.Window; } }

            protected override bool ProcessCmdKey(ref Message message, Keys keys)
            {
                if (!catching) return base.ProcessCmdKey(ref message, keys);
                int code = (int)(keys & Keys.KeyCode);
                if (code == 0x09 && (keys & (Keys.Control | Keys.Alt)) == 0) return base.ProcessCmdKey(ref message, keys); // Tab still goes to the next box
                if (code == 0x10 || code == 0x11 || code == 0x12) return true; // Shift, Ctrl or Alt, with more to come
                string key = Deck.NameOf(code);
                if (key != "") Text = ((keys & Keys.Control) != 0 ? "Ctrl+" : "") + ((keys & Keys.Alt) != 0 ? "Alt+" : "") + ((keys & Keys.Shift) != 0 ? "Shift+" : "") + key;
                return true;
            }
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

        // Only the mail thread calls this. Everything sent is plain text, and only pictures are long
        public void Write(string text)
        {
            byte[] body = Encoding.ASCII.GetBytes(text);
            int more = body.Length < 126 ? 0 : body.Length < 65536 ? 2 : 8; // how many extra bytes the length takes
            byte[] frame = new byte[2 + more + body.Length];
            frame[0] = 0x81;
            frame[1] = (byte)(more == 0 ? body.Length : more == 2 ? 126 : 127);
            for (int i = 0; i < more && i < 4; i++) frame[1 + more - i] = (byte)(body.Length >> (8 * i));
            Buffer.BlockCopy(body, 0, frame, 2 + more, body.Length);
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
        const string LogName = "Moto Mouse log.txt";
        public static string LogFile = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, LogName); // beside the program, easy to find and send

        static void FindLogPlace()
        {
            try { using (new FileStream(LogFile, FileMode.Append)) { } }
            catch (Exception) { LogFile = Path.Combine(folder, LogName); } // the program is somewhere it can't write
        }

        // Older versions kept the log in the settings folder, then in Downloads. It says how the last run went
        static void BringOldLog(string old)
        {
            try
            {
                if (!File.Exists(old) || string.Equals(Path.GetFullPath(old), Path.GetFullPath(LogFile), StringComparison.OrdinalIgnoreCase)) return;
                File.AppendAllText(LogFile, Shareable(File.ReadAllText(old)));
                File.Delete(old);
            }
            catch (Exception) { }
        }

        static string Downloads()
        {
            IntPtr path = IntPtr.Zero;
            try { return SHGetKnownFolderPath(new Guid("374DE290-123F-4565-9164-39C4925E467B"), 0, IntPtr.Zero, out path) == 0 ? Marshal.PtrToStringUni(path) : folder; }
            catch (Exception) { return folder; }
            finally { Marshal.FreeCoTaskMem(path); }
        }

        public static void Load()
        {
            try
            {
                Directory.CreateDirectory(folder);
                FindLogPlace();
                BringOldLog(Path.Combine(folder, "log.txt"));
                BringOldLog(Path.Combine(Downloads(), LogName));
                Log("---- Moto Mouse version " + Version + " started ----");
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

    // The log is made to be sent to someone, so it leaves out addresses, the phone's serial number, and the Windows user name
    static string Shareable(string text)
    {
        text = Regex.Replace(text, @"\b\d{1,3}(\.\d{1,3}){3}\b", "(address)");
        text = Regex.Replace(text, "-s \"[^\"]*\"", "-s (phone)");
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        return home.Length < 4 ? text : Regex.Replace(text, Regex.Escape(home), "~", RegexOptions.IgnoreCase);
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
                File.AppendAllText(Settings.LogFile, DateTime.Now.ToString("MMM d h:mm:ss tt  ", CultureInfo.InvariantCulture) + Shareable(text) + "\r\n");
            }
            catch (Exception) { }
        }
    }

    // The icon for the windows and the taskbar: three deck buttons and the mouse. Drawn here so there's no extra file to keep
    static class AppIcon
    {
        static Icon icon;
        public static Icon Value { get { return icon ?? (icon = Build(new[] { 16, 20, 24, 32, 40, 48, 64 })); } }

        public static Bitmap Draw(int side)
        {
            Bitmap picture = new Bitmap(side, side, System.Drawing.Imaging.PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(picture))
            using (Brush back = new SolidBrush(Color.FromArgb(99, 102, 241)))
            using (Brush tile = new SolidBrush(Color.FromArgb(199, 210, 254)))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.ScaleTransform(side / 64f, side / 64f); // everything below is on a 64 by 64 grid
                Rounded(g, back, 0, 0, 64, 15);
                Rounded(g, tile, 11, 11, 18, 5);
                Rounded(g, tile, 35, 11, 18, 5);
                Rounded(g, tile, 11, 35, 18, 5);
                g.FillPolygon(Brushes.White, new[] { new PointF(33, 32), new PointF(33, 56), new PointF(38.6f, 50.8f), new PointF(42.4f, 59.2f), new PointF(47, 57.2f), new PointF(43.2f, 48.9f), new PointF(50.6f, 48.4f) });
            }
            return picture;
        }

        static void Rounded(Graphics g, Brush fill, float x, float y, float size, float corner)
        {
            using (GraphicsPath path = new GraphicsPath())
            {
                float d = corner * 2, far = size - d;
                path.AddArc(x, y, d, d, 180, 90);
                path.AddArc(x + far, y, d, d, 270, 90);
                path.AddArc(x + far, y + far, d, d, 0, 90);
                path.AddArc(x, y + far, d, d, 90, 90);
                path.CloseFigure();
                g.FillPath(fill, path);
            }
        }

        // Puts every size into one .ico, so Windows can use the one that fits
        public static Icon Build(int[] sides)
        {
            using (MemoryStream file = new MemoryStream())
            using (BinaryWriter write = new BinaryWriter(file))
            {
                write.Write((short)0);
                write.Write((short)1);
                write.Write((short)sides.Length);
                int place = 6 + 16 * sides.Length;
                foreach (int side in sides)
                {
                    int length = 40 + side * side * 4 + MaskRow(side) * side;
                    write.Write((byte)side);
                    write.Write((byte)side);
                    write.Write((short)0);
                    write.Write((short)1);
                    write.Write((short)32);
                    write.Write(length);
                    write.Write(place);
                    place += length;
                }
                foreach (int side in sides)
                {
                    write.Write(40);
                    write.Write(side);
                    write.Write(side * 2); // the picture and its mask
                    write.Write((short)1);
                    write.Write((short)32);
                    write.Write(new byte[24]);
                    using (Bitmap picture = Draw(side))
                        for (int y = side - 1; y >= 0; y--)
                            for (int x = 0; x < side; x++) write.Write(picture.GetPixel(x, y).ToArgb());
                    write.Write(new byte[MaskRow(side) * side]); // empty, since the picture has its own see-through parts
                }
                file.Position = 0;
                return new Icon(file);
            }
        }

        static int MaskRow(int side) { return (side + 31) / 32 * 4; }
    }

    // Shows the log in a window of its own, so it works even if Notepad doesn't
    class Details : Form
    {
        static Details open;
        readonly TextBox box = new TextBox();

        public static void Open()
        {
            if (open == null) { open = new Details(); open.Show(); }
            open.Read();
            open.Activate();
        }

        Details()
        {
            Text = "Moto Mouse details";
            Icon = AppIcon.Value;
            Font = SystemFonts.MessageBoxFont;
            AutoScaleDimensions = new SizeF(96, 96);
            AutoScaleMode = AutoScaleMode.Dpi;
            StartPosition = FormStartPosition.CenterScreen;
            ClientSize = new Size(680, 400);
            Padding = new Padding(12);
            box.Multiline = box.ReadOnly = true;
            box.ScrollBars = ScrollBars.Vertical;
            box.BackColor = SystemColors.Window;
            box.Dock = DockStyle.Fill;
            FlowLayoutPanel bottom = new FlowLayoutPanel();
            bottom.Dock = DockStyle.Bottom;
            bottom.AutoSize = true;
            Add(bottom, "Copy", delegate { try { if (box.Text != "") Clipboard.SetText(box.Text); } catch (ExternalException) { } });
            Add(bottom, "Show the file", delegate { try { using (Process.Start("explorer.exe", "/select,\"" + Settings.LogFile + "\"")) { } } catch (Exception) { } });
            Controls.Add(box);
            Controls.Add(bottom);
        }

        static void Add(Control place, string text, EventHandler click)
        {
            Button button = new Button();
            button.Text = text;
            button.AutoSize = true;
            button.Click += click;
            place.Controls.Add(button);
        }

        void Read()
        {
            try { box.Text = File.ReadAllText(Settings.LogFile); }
            catch (Exception e) { box.Text = "The log couldn't be read: " + e.Message; }
            box.Select(box.TextLength, 0); // the newest is at the end
            box.ScrollToCaret();
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            open = null;
            base.OnFormClosed(e);
        }
    }

    // ---------- The icon by the clock ----------
    static class Tray
    {
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        static NotifyIcon icon;
        static ToolStripMenuItem status, onOff, wifi, startup, speeds, customize, update, updateItself;
        static bool offering;        // the last bubble was about an update, so clicking it installs that
        static bool offered;
        public static volatile bool WantsCustomize; // a deck button or opening the program again asked for it
        static Icon[] pictures;
        static string told = "", toldDeck = "";

        public static void Run(bool updated)
        {
            Application.EnableVisualStyles();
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
            customize = Item("Customize", delegate { Deck.Load(); Editor.Open(); });
            update = Item("Check for updates", delegate { if (Updates.Found) Updates.Install(); else Updates.Check(); Show(); });
            updateItself = Item("Install updates by itself", delegate { Settings.Set("autoupdate", Settings.Is("autoupdate") ? "" : "yes"); if (Settings.Is("autoupdate") && Updates.Found) Updates.Install(); Show(); });
            ContextMenuStrip menu = new ContextMenuStrip();
            menu.Items.AddRange(new ToolStripItem[] { status, new ToolStripSeparator(), onOff, speeds, wifi, startup, new ToolStripSeparator(),
                customize, update, updateItself, new ToolStripSeparator(),
                Item("Show details", delegate { Details.Open(); }),
                Item("Quit", delegate { icon.Visible = false; Application.Exit(); }) });
            menu.Opening += delegate { Show(); };

            icon = new NotifyIcon();
            icon.ContextMenuStrip = menu;
            icon.MouseClick += delegate(object sender, MouseEventArgs e) { if (e.Button == MouseButtons.Left && problem == null) { TurnOnOrOff(); Show(); } };
            icon.BalloonTipClicked += delegate { if (offering) Updates.Install(); };
            Show();
            icon.Visible = true;
            if (updated) Tell("Moto Mouse is updated", "This is version " + Version + ".", ToolTipIcon.None);
            if (StartsWithWindows()) SetStartup(true); // in case the folder moved
            if (!Settings.Is("welcomed"))
            {
                Settings.Set("welcomed", "yes");
                Tell("Moto Mouse is here now", "Click this icon to turn it on or off. Right-click it for more.", ToolTipIcon.None);
            }
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
            timer.Interval = 250;
            timer.Tick += delegate { Show(); };
            timer.Start();
            Application.Run();
        }

        static void Tell(string about, string text, ToolTipIcon kind)
        {
            offering = false;
            icon.ShowBalloonTip(10000, about, text, kind);
        }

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
            if (Updates.Restart) // the new copy is waiting for this one to finish
            {
                icon.Visible = false;
                Application.Exit();
                return;
            }
            if (WantsCustomize && !(Updates.Working && Updates.Found))
            {
                WantsCustomize = false;
                Deck.Load();
                Deck.CountAsUsed();
                Editor.Open();
            }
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
            customize.Text = "Customize " + Deck.Title.Replace("&", "&&") + "\u2026";
            update.Text = Updates.Working ? (Updates.Found ? "Installing the update\u2026" : "Looking for updates\u2026") : Updates.Found ? "Install the update" : "Check for updates";
            update.Enabled = !Updates.Working;
            customize.Enabled = !(Updates.Working && Updates.Found); // so nothing is half done when the new copy takes over
            updateItself.Checked = Settings.Is("autoupdate");
            string news = Updates.News;
            if (news != "" && icon.Visible) { Updates.News = ""; Tell("Moto Mouse", news, ToolTipIcon.None); }
            if (Updates.Found && !offered && !Updates.Working && icon.Visible)
            {
                offered = true;
                Tell("Moto Mouse has an update", "Click here to install it. It takes a few seconds.", ToolTipIcon.None);
                offering = true;
            }
            foreach (ToolStripMenuItem item in speeds.DropDownItems) item.Checked = (double)item.Tag == Settings.Speed;
            // Without a window, this is how it asks for help. Once each time
            bool help = problem != null || text.StartsWith("Can't find adb") || text.StartsWith("Look at the Moto");
            if (help && told != text && icon.Visible) Tell("Moto Mouse needs you", text, ToolTipIcon.None);
            told = help ? text : "";
            string trouble = Deck.Trouble;
            if (trouble != "" && trouble != toldDeck && icon.Visible) Tell("Check your deck buttons", trouble, ToolTipIcon.None);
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
    [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int process);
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
    [DllImport("shell32.dll")] static extern int SHGetKnownFolderPath([MarshalAs(UnmanagedType.LPStruct)] Guid folder, uint flags, IntPtr user, out IntPtr path);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandle(string name);
}
