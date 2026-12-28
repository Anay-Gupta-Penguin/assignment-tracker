// Moto Mouse: lets this laptop's mouse and keyboard work on the phone that sits between two screens.
//
// How it works
//   1. Windows tells this program about each mouse movement (a "mouse hook"). When the pointer is about to go
//      from one screen to the other, the program holds it there and sends the movement to the phone instead.
//   2. The phone's companion page draws its own pointer and presses what's under it.
//   3. When that pointer leaves the far side of the phone, the real one appears on the other screen.
//   4. Clicking a box you can type in on the phone sends the keyboard there too, until you click away or leave.
//
// What it doesn't do: the rest of the time it can't see the keyboard (only its own Ctrl+Alt+M shortcut). It saves
// nothing, and only talks to this laptop and the phone on the cable. Start it with "Start Moto Mouse.cmd".
//
// Written for the C# 5 compiler that comes with Windows, so nothing has to be installed to build it.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

static class MotoMouse
{
    const int Port = 47800; // the companion page looks for this one
    const string Page = "https://assignment-tracker-lovat-two.vercel.app"; // the only site allowed to connect

    static double speed = 1.0;

    // ---------- Shared between threads, only touched while holding "gate" ----------
    static readonly object gate = new object();
    static bool onPhone, typing, paused, sideways, holding, swallowLeftUp, swallowRightUp, swallowMiddleUp;
    static double x, y;            // the pointer on the phone, in the page's own pixels
    static double width, height;   // the page's size, 0 until it says
    static RECT first, second;     // the screens before and after the phone: left and right, or top and bottom
    static DateTime lastPong, crossed, cameBack;
    static Link phone;
    static readonly List<string> outbox = new List<string>();
    static readonly AutoResetEvent mail = new AutoResetEvent(false);

    static int Main(string[] args)
    {
        foreach (string arg in args)
        {
            double value;
            if (arg.StartsWith("speed=") && double.TryParse(arg.Substring(6), NumberStyles.Float, CultureInfo.InvariantCulture, out value) && value >= 0.1 && value <= 10) speed = value;
        }
        bool onlyOne;
        using (new Mutex(true, "MotoMouse", out onlyOne))
        {
            if (!onlyOne) { Console.WriteLine("Moto Mouse is already running in another window."); return 1; }
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); } catch (EntryPointNotFoundException) { SetProcessDPIAware(); }

            TcpListener listener = new TcpListener(IPAddress.Loopback, Port); // this laptop only, so no firewall question
            try { listener.Start(); }
            catch (SocketException) { Console.WriteLine("Another program is using port " + Port + ". Restart the laptop and try again."); return 1; }

            Console.WriteLine("Moto Mouse is on. Keep this window open (you can minimize it).");
            Console.WriteLine("  Ctrl+Alt+M  gets your mouse back right away, and turns crossing off or on");
            Console.WriteLine("  Hold Ctrl   while crossing to skip the phone");
            Console.WriteLine("  Click a typing box on the Moto to use the keyboard there. Esc stops typing");
            Console.WriteLine("  Close this window to stop");
            Console.WriteLine();

            StartThread(delegate { Listen(listener); });
            StartThread(SendMail);
            StartThread(Watch);
            StartThread(MouseThread);
            StatusLoop(); // the only thread that writes to the window, because Windows can freeze writing
            return 0;
        }
    }

    static void StartThread(ThreadStart work)
    {
        Thread thread = new Thread(work);
        thread.IsBackground = true;
        thread.Start();
    }

    // ---------- The mouse ----------
    static HookProc hook; // kept here so it isn't cleaned up while Windows still uses it
    static volatile string mouseProblem;

    static void MouseThread()
    {
        mouseThread = GetCurrentThreadId();
        keyHook = OnKey;
        Thread.CurrentThread.Priority = ThreadPriority.Highest;
        hook = OnMouse;
        if (SetWindowsHookEx(14, hook, GetModuleHandle(null), 0) == IntPtr.Zero) mouseProblem = "Windows didn't let Moto Mouse follow the mouse (error " + Marshal.GetLastWin32Error() + ").";
        if (!RegisterHotKey(IntPtr.Zero, 1, 0x4003, 0x4D)) // Ctrl+Alt+M
        {
            // Never run without the way out
            mouseProblem = "Another program already uses Ctrl+Alt+M. Close it, then start Moto Mouse again.";
            lock (gate) paused = true;
        }
        MSG msg;
        while (GetMessage(out msg, IntPtr.Zero, 0, 0) > 0)
        {
            if (msg.message == KeysChanged) FollowKeys();
            if (msg.message != 0x0312 || mouseProblem != null) continue;
            lock (gate)
            {
                paused = !paused;
                LetGo();
            }
        }
    }

    // ---------- The keyboard ----------
    const uint KeysChanged = 0x8000;
    static uint mouseThread;
    static HookProc keyHook;
    static IntPtr keyHandle;                      // zero whenever nothing is being typed on the phone
    static readonly long[] taken = new long[256]; // when each key that went to the phone was last seen held down

    static void SetTyping(bool on)
    {
        if (typing == on) return;
        typing = on;
        PostThreadMessage(mouseThread, KeysChanged, IntPtr.Zero, IntPtr.Zero);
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
            x += (mouse.pt.x - real.x) * speed; // the real pointer stays still, so this is just the movement
            y += (mouse.pt.y - real.y) * speed;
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
        if (paused || !Ready()) return false;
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
        return phone != null && width > 0 && height > 0 && (DateTime.UtcNow - lastPong).TotalSeconds < 5;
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
        int turn = 0;
        while (true)
        {
            Thread.Sleep(250);
            lock (gate)
            {
                // It's asked less often while the mouse is on the laptop, so the wait starts at the crossing
                DateTime since = lastPong > crossed ? lastPong : crossed;
                if (onPhone && (phone == null || (DateTime.UtcNow - since).TotalSeconds > 1.5)) LetGo();
                if (keyHandle != IntPtr.Zero && !typing) PostThreadMessage(mouseThread, KeysChanged, IntPtr.Zero, IntPtr.Zero);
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
                StartThread(delegate { Serve(client); });
            }
            catch (SocketException) { Thread.Sleep(500); }
        }
    }

    static void Serve(TcpClient client)
    {
        Link link = null;
        try
        {
            link = Link.Open(client);
            if (link == null) return;
            Link old;
            lock (gate)
            {
                LetGo();
                old = phone;
                phone = link;
                width = height = 0;
                outbox.Clear();
                lastPong = DateTime.UtcNow;
            }
            if (old != null) old.Close(); // the newest page wins
            string text;
            while ((text = link.Read()) != null)
            {
                string[] parts = text.Split(' ');
                lock (gate)
                {
                    if (phone != link) return;
                    lastPong = DateTime.UtcNow;
                    if (parts[0] == "type") SetTyping(onPhone && parts.Length == 2 && parts[1] == "1");
                    double w, h;
                    if (parts[0] == "size" && parts.Length == 3 && double.TryParse(parts[1], NumberStyles.Float, CultureInfo.InvariantCulture, out w)
                        && double.TryParse(parts[2], NumberStyles.Float, CultureInfo.InvariantCulture, out h) && w >= 100 && h >= 100 && w < 10000 && h < 10000)
                    {
                        width = w;
                        height = h;
                    }
                }
            }
        }
        catch (Exception) { } // unplugged or closed, and the page connects again by itself
        finally
        {
            lock (gate) if (link != null && phone == link) { LetGo(); phone = null; outbox.Clear(); }
            client.Close();
        }
    }

    // One WebSocket connection: just the small part of the standard that's needed here
    class Link
    {
        TcpClient client;
        NetworkStream stream;

        public static Link Open(TcpClient client)
        {
            client.NoDelay = true;
            Link link = new Link();
            link.client = client;
            link.stream = client.GetStream();
            link.stream.ReadTimeout = 5000;
            link.stream.WriteTimeout = 2000;
            StringBuilder head = new StringBuilder();
            while (!head.ToString().EndsWith("\r\n\r\n"))
            {
                int b = link.stream.ReadByte();
                if (b < 0 || head.Length > 8000) return null;
                head.Append((char)b);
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

    // ---------- The cable, and what the window says ----------
    static void StatusLoop()
    {
        string adb = FindAdb(), said = "";
        bool started = false;
        while (true)
        {
            string say;
            bool connected, off;
            lock (gate) { connected = Ready(); off = paused; }
            if (mouseProblem != null) say = mouseProblem;
            else if (connected) say = off ? "Crossing is off. Press Ctrl+Alt+M to turn it back on." : "Ready! Move your mouse from one screen to the other.";
            else if (adb == null)
            {
                adb = FindAdb();
                say = "Can't find adb. Put Google's \"platform-tools\" folder next to this program.";
            }
            else
            {
                if (!started) { Run(adb, "start-server", false); started = true; }
                say = Cable(adb);
            }
            if (say != said) Console.WriteLine(DateTime.Now.ToString("h:mm tt  ", CultureInfo.InvariantCulture) + say);
            said = say;
            Thread.Sleep(connected || mouseProblem != null ? 500 : 2000);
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

    // Lets the phone reach this program through the cable, and says what's missing
    static string Cable(string adb)
    {
        string list = Run(adb, "devices", true);
        List<string> ready = new List<string>();
        bool ask = false;
        foreach (string line in list.Split('\n'))
        {
            string[] parts = line.Trim().Split('\t');
            if (parts.Length != 2) continue;
            if (parts[1] == "device") ready.Add(parts[0]);
            if (parts[1] == "unauthorized") ask = true;
        }
        if (ready.Count > 1) return "More than one Android device is plugged in. Unplug the others.";
        if (ready.Count == 0) return ask ? "Look at the Moto and tap Allow for USB debugging." : "Waiting for the Moto. Plug it in and check that USB debugging is on.";
        string port = "tcp:" + Port;
        string answer = Run(adb, "-s \"" + ready[0] + "\" reverse " + port + " " + port, true);
        if (answer.Contains("error")) return "The Moto is plugged in, but the cable connection didn't work: " + answer.Trim();
        return "The Moto is plugged in. Now open the companion on it, and set Settings > Laptop mouse to On.";
    }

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
    [StructLayout(LayoutKind.Sequential)] struct MSG { public IntPtr hwnd; public uint message; public IntPtr wParam, lParam; public uint time; public POINT pt; }
    [StructLayout(LayoutKind.Sequential)] struct MONITORINFO { public int cbSize; public RECT rcMonitor, rcWork; public uint flags; }

    [DllImport("user32.dll", SetLastError = true)] static extern IntPtr SetWindowsHookEx(int kind, HookProc proc, IntPtr module, uint thread);
    [DllImport("user32.dll")] static extern bool UnhookWindowsHookEx(IntPtr hook);
    [DllImport("user32.dll")] static extern bool PostThreadMessage(uint thread, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern short GetKeyState(int key);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, IntPtr process);
    [DllImport("user32.dll")] static extern IntPtr GetKeyboardLayout(uint thread);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int ToUnicodeEx(uint key, uint scan, byte[] state, StringBuilder text, int size, uint flags, IntPtr layout);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern IntPtr CallNextHookEx(IntPtr hook, int code, IntPtr message, IntPtr info);
    [DllImport("user32.dll")] static extern int GetMessage(out MSG msg, IntPtr window, uint from, uint to);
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
