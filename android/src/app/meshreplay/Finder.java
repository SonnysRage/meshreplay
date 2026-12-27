package app.meshreplay;

import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/** Finds MeshReplay on the home network and signs in to it. No Android code in here, so it can be tested on a PC. */
class Finder {
    static final int PORT = 8766;

    static String base(String host) { return "http://" + host + ":" + PORT; }

    /** 3 = a copy from before the phone app, 0 = nothing there, 1 = MeshReplay but not one that knows our key, 2 = the PC we signed in to. */
    static int check(String host, String key, int timeout) {
        byte[] b = new byte[16];
        new java.security.SecureRandom().nextBytes(b);
        String nonce = hex(b);
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base(host) + "/hello?n=" + nonce).openConnection(Proxy.NO_PROXY);
            c.setConnectTimeout(timeout);
            c.setReadTimeout(2500);
            c.setInstanceFollowRedirects(false);
            int code = c.getResponseCode();
            if (code == 302 && "/pin".equals(c.getHeaderField("Location"))) return 3;
            if (code != 200) return 0;
            String t = read(c);
            if (!t.startsWith("MeshReplay ")) return 0;
            if (key.isEmpty()) return 1;
            Mac m = Mac.getInstance("HmacSHA256");
            m.init(new SecretKeySpec(key.getBytes("UTF-8"), "HmacSHA256"));
            return hex(m.doFinal(("hello" + nonce).getBytes("UTF-8"))).equals(t.substring(11).trim()) ? 2 : 1;
        } catch (Exception e) {
            return 0;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** The key on success, otherwise "!" and the HTTP code (403 wrong PIN, 429 too many tries, 0 no answer). */
    static String login(String host, String pin) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(base(host) + "/login").openConnection(Proxy.NO_PROXY);
            c.setConnectTimeout(4000);
            c.setReadTimeout(4000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            OutputStream o = c.getOutputStream();
            o.write(("pin=" + URLEncoder.encode(pin, "UTF-8")).getBytes("UTF-8"));
            o.close();
            int code = c.getResponseCode();
            if (code != 200) return "!" + code;
            String key = read(c).trim();
            return key.matches("[0-9a-f]{64}") ? key : "!0";
        } catch (Exception e) {
            return "!0";
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** This phone's own addresses on home-type networks, up to the last dot. */
    static List<String> networks() {
        List<String> out = new ArrayList<String>();
        try {
            for (NetworkInterface n : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!n.isUp() || n.isLoopback()) continue;
                for (InetAddress a : Collections.list(n.getInetAddresses()))
                    if (a instanceof Inet4Address && a.isSiteLocalAddress()) {
                        String s = a.getHostAddress();
                        s = s.substring(0, s.lastIndexOf('.') + 1);
                        if (!out.contains(s) && out.size() < 3) out.add(s);
                    }
            }
        } catch (SocketException e) { /* no network */ }
        return out;
    }

    /** Looks at every address on the network. Prefers the PC that knows our key; else {address, "1"}; else null. */
    static String[] scan(List<String> networks, final String key) {
        ExecutorService pool = Executors.newFixedThreadPool(48);
        CompletionService<String[]> done = new ExecutorCompletionService<String[]>(pool);
        int jobs = 0;
        String[] best = null;
        try {
            for (String net : networks)
                for (int i = 1; i < 255; i++) {
                    final String host = net + i;
                    done.submit(new Callable<String[]>() {
                        public String[] call() {
                            int r = check(host, key, 900);
                            return r == 0 || r == 3 ? null : new String[]{host, "" + r};
                        }
                    });
                    jobs++;
                }
            while (jobs-- > 0) {
                String[] r = done.take().get();
                if (r == null) continue;
                if (r[1].equals("2") || key.isEmpty()) return r;
                best = r;
            }
        } catch (Exception e) { /* give back what we have */
        } finally {
            pool.shutdownNow();
        }
        return best;
    }

    /** Accepts "192.168.1.5", with or without http:// and the port. Returns "" if it is not an address. */
    static String tidy(String s) {
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\d{1,3}(\\.\\d{1,3}){3}").matcher(s);
        return m.find() ? m.group() : "";
    }

    static String read(HttpURLConnection c) throws IOException {
        InputStream in = c.getInputStream();
        byte[] b = new byte[512];
        int n = 0, r;
        while (n < b.length && (r = in.read(b, n, b.length - n)) > 0) n += r;
        in.close();
        return new String(b, 0, n, "UTF-8");
    }

    static String hex(byte[] b) {
        StringBuilder s = new StringBuilder();
        for (byte x : b) s.append(String.format(Locale.ROOT, "%02x", x));
        return s.toString();
    }
}
