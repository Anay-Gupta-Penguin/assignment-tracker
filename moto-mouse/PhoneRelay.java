// Runs on the phone while Moto Mouse uses it over Wi-Fi. Older Android phones can't pass a connection from the
// phone to the laptop over Wi-Fi, so the laptop connects first and this joins it to the companion page:
//
//   companion page  ->  port 47800 [this] port 47801  <-  Moto Mouse on the laptop
//
// It only listens on the phone itself, never on the network, and passes everything along unread. It stops when
// Moto Mouse does, or after 30 seconds without it. phone-relay.jar is this file, built by build-relay.sh.

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;

public final class PhoneRelay {
    static final Object gate = new Object();
    static Socket waiting; // from the laptop, not used by a page yet
    static Socket page, laptop; // the two that are joined
    static long lastLaptop = System.nanoTime();

    public static void main(String[] args) throws Exception {
        final ServerSocket pages, laptops;
        try {
            pages = open(args.length > 0 ? Integer.parseInt(args[0]) : 47800);
            laptops = open(args.length > 1 ? Integer.parseInt(args[1]) : 47801);
        } catch (IOException e) {
            System.out.println("busy");
            System.exit(1);
            return;
        }
        new Thread() { public void run() { takeLaptops(laptops); } }.start();
        new Thread() { public void run() { takePages(pages); } }.start();
        new Thread() { public void run() { stopWithLaptop(); } }.start();
        System.out.println("ready");
        while (true) {
            Thread.sleep(2000);
            synchronized (gate) {
                if (waiting == null && page == null && System.nanoTime() - lastLaptop > 30000000000L) System.exit(0);
            }
        }
    }

    static ServerSocket open(int port) throws IOException {
        ServerSocket server = new ServerSocket();
        server.setReuseAddress(true);
        server.bind(new InetSocketAddress(InetAddress.getByName("127.0.0.1"), port), 5);
        return server;
    }

    // The laptop holds this program's input open for as long as it's there
    static void stopWithLaptop() {
        try {
            while (System.in.read() >= 0) { }
        } catch (IOException e) { }
        System.exit(0);
    }

    // A new connection from the laptop means the last one is over, even if the Wi-Fi dropped without saying so
    static void takeLaptops(ServerSocket server) {
        while (true) {
            try {
                Socket socket = server.accept();
                socket.setTcpNoDelay(true);
                synchronized (gate) {
                    close(waiting);
                    close(page);
                    close(laptop);
                    page = laptop = null;
                    waiting = socket;
                    lastLaptop = System.nanoTime();
                }
            } catch (IOException e) {
                System.exit(1);
            }
        }
    }

    static void takePages(ServerSocket server) {
        while (true) {
            try {
                Socket socket = server.accept();
                socket.setTcpNoDelay(true);
                synchronized (gate) {
                    if (waiting == null) {
                        close(socket); // the page tries again by itself
                        continue;
                    }
                    page = socket;
                    laptop = waiting;
                    waiting = null;
                    join(page, laptop);
                    join(laptop, page);
                }
            } catch (IOException e) {
                System.exit(1);
            }
        }
    }

    static void join(final Socket from, final Socket to) {
        new Thread() {
            public void run() {
                try {
                    InputStream in = from.getInputStream();
                    OutputStream out = to.getOutputStream();
                    byte[] part = new byte[4096];
                    for (int n; (n = in.read(part)) >= 0; ) out.write(part, 0, n);
                } catch (IOException e) { }
                close(from);
                close(to);
                synchronized (gate) {
                    if (page == from || page == to) {
                        page = laptop = null;
                        lastLaptop = System.nanoTime();
                    }
                }
            }
        }.start();
    }

    static void close(Socket socket) {
        if (socket == null) return;
        try {
            socket.close();
        } catch (IOException e) { }
    }
}
