package app.meshreplay;

import android.app.Activity;
import android.content.*;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.webkit.*;
import android.widget.*;

/** Finds MeshReplay on the PC, asks for its PIN once, then shows its phone screen. */
public class MainActivity extends Activity {
    static final int INK = 0xff14120f, IVORY = 0xffece7dd, MUTE = 0xffd3cdc1, GOLD = 0xffecca84, LINE = 0x40fff0dc;
    SharedPreferences saved;
    WebView web;
    ScrollView connect;
    TextView title, note;
    EditText address, pin;
    Button go, again;
    ProgressBar busy;
    String host = "", key = "";
    boolean showing, looking;       // showing: the MeshReplay screen is up. looking: a search is running

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        saved = getSharedPreferences("pc", MODE_PRIVATE);
        host = saved.getString("host", "");
        key = saved.getString("key", "");
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(INK);
        web = new WebView(this);
        web.setBackgroundColor(INK);
        web.setVisibility(View.INVISIBLE);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            boolean failed;
            @Override public boolean shouldOverrideUrlLoading(WebView v, String url) {
                if (url.startsWith(Finder.base(host) + "/app")) return false;
                if (url.startsWith(Finder.base(host) + "/")) {      // sent to the PIN page: the key is no longer good
                    askPin("The PIN has changed. Type the new one.");
                    return true;
                }
                try { startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url))); } catch (ActivityNotFoundException e) { /* no browser */ }
                return true;
            }
            @Override public void onPageStarted(WebView v, String url, Bitmap i) { failed = false; }
            @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) { failed = true; notFound(); }
            }
            @Override public void onPageFinished(WebView v, String url) {
                if (!failed && showing) { web.setVisibility(View.VISIBLE); connect.setVisibility(View.GONE); }
            }
        });
        root.addView(web);
        root.addView(connect = connectScreen());
        setContentView(root);
        screen("Looking for MeshReplay on your Wi-Fi", "", false, false, true);      // hides the setup boxes, so look() can run
    }

    // onResume also runs straight after onCreate
    @Override protected void onResume() { super.onResume(); web.onResume(); look(showing); }
    @Override protected void onPause() { web.onPause(); super.onPause(); }
    @Override protected void onDestroy() { web.destroy(); super.onDestroy(); }

    @Override public void onBackPressed() {
        if (!showing) { super.onBackPressed(); return; }
        web.evaluateJavascript("window.phoneBack?phoneBack():false", new ValueCallback<String>() {
            public void onReceiveValue(String v) { if (!"true".equals(v)) moveTaskToBack(true); }
        });
    }

    /** Check the PC we know, then search the network for it. Quiet: leave the screen alone unless it has moved. */
    void look(final boolean quiet) {
        if (looking || (!quiet && pin.getVisibility() == View.VISIBLE)) return;
        looking = true;
        if (!quiet) screen("Looking for MeshReplay on your Wi-Fi", "", false, false, true);
        final String h = host, k = key;
        new Thread() { public void run() {
            final String[] found = !h.isEmpty() && !k.isEmpty() && Finder.check(h, k, 2500) == 2
                ? new String[]{h, "2"} : Finder.scan(Finder.networks(), k);
            runOnUiThread(new Runnable() { public void run() {
                looking = false;
                if (isFinishing()) return;
                if (found != null && found[1].equals("2")) {
                    if (!quiet || !found[0].equals(host)) open(found[0], k);
                } else if (!quiet) {
                    if (found != null) { host = found[0]; askPin("Found your PC at " + host + ". Type the PIN shown under Contacts in MeshReplay on the PC."); }
                    else notFound();
                }
            } });
        } }.start();
    }

    void open(String h, String k) {
        host = h; key = k;
        saved.edit().putString("host", h).putString("key", k).commit();
        CookieManager c = CookieManager.getInstance();
        c.setAcceptCookie(true);
        c.setCookie(Finder.base(h) + "/", "k=" + k + "; Path=/; HttpOnly; Max-Age=31536000");
        c.flush();
        showing = true;
        screen("Opening MeshReplay", "", false, false, true);
        web.loadUrl(Finder.base(h) + "/app");
    }

    void askPin(String why) {
        showing = false;
        pin.setText("");
        screen("Enter your PIN", why, false, true, false);
        pin.requestFocus();
    }

    void notFound() {
        showing = false;
        address.setText(host);
        screen("Can't find your PC", "Check that MeshReplay is open on the PC and this phone is on the same Wi-Fi.\n\nIf it still isn't found, type the PC's address from the Contacts tab in MeshReplay. Just the numbers and dots, such as 192.168.1.20.", true, false, false);
    }

    void connectPressed() {
        ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(connect.getWindowToken(), 0);
        if (address.getVisibility() == View.VISIBLE) {
            final String h = Finder.tidy(address.getText().toString()), k = key;
            if (h.isEmpty()) { note.setText("Type the address as four numbers, such as 192.168.1.20"); return; }
            screen("Connecting to " + h, "", false, false, true);
            new Thread() { public void run() {
                final int r = Finder.check(h, k, 4000);
                runOnUiThread(new Runnable() { public void run() {
                    host = h;
                    if (r == 2) open(h, k);
                    else if (r == 1) askPin("Type the PIN shown under Contacts in MeshReplay on the PC.");
                    else if (r == 3) { notFound(); title.setText("Restart MeshReplay"); note.setText("Your PC is running an older copy. Close MeshReplay on the PC, wait 30 seconds, open it again, then press Connect."); }
                    else notFound();
                } });
            } }.start();
            return;
        }
        final String p = pin.getText().toString().trim(), h = host;
        if (p.length() != 6) { note.setText("The PIN has 6 digits."); return; }
        screen("Signing in", "", false, false, true);
        new Thread() { public void run() {
            final String k = Finder.login(h, p);
            runOnUiThread(new Runnable() { public void run() {
                if (!k.startsWith("!")) open(h, k);
                else if (k.equals("!403")) askPin("That PIN is not right. It is shown under Contacts in MeshReplay on the PC.");
                else if (k.equals("!429")) askPin("Too many wrong tries. Wait 10 minutes, then try again.");
                else notFound();
            } });
        } }.start();
    }

    // ---------- the connect screen ----------
    void screen(String head, String text, boolean askAddress, boolean askPin, boolean working) {
        connect.setVisibility(View.VISIBLE);
        if (!showing) web.setVisibility(View.INVISIBLE);
        title.setText(head);
        note.setText(text);
        address.setVisibility(askAddress ? View.VISIBLE : View.GONE);
        pin.setVisibility(askPin ? View.VISIBLE : View.GONE);
        go.setVisibility(askAddress || askPin ? View.VISIBLE : View.GONE);
        again.setVisibility(askAddress || askPin ? View.VISIBLE : View.GONE);
        busy.setVisibility(working ? View.VISIBLE : View.GONE);
    }

    int dp(float v) { return Math.round(v * getResources().getDisplayMetrics().density); }

    void put(LinearLayout to, View v, int w, int h, int gap) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(w, h);
        p.topMargin = dp(gap);
        p.gravity = Gravity.CENTER_HORIZONTAL;
        to.addView(v, p);
    }

    GradientDrawable box(int fill, int line) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(fill); d.setStroke(dp(1), line); d.setCornerRadius(dp(8));
        return d;
    }

    TextView words(float size, int color) {
        TextView t = new TextView(this);
        t.setTextSize(size); t.setTextColor(color); t.setGravity(Gravity.CENTER); t.setLineSpacing(0, 1.2f);
        return t;
    }

    EditText field(String hint, int type) {
        EditText e = new EditText(this);
        e.setHint(hint); e.setInputType(type); e.setSingleLine();
        e.setTextSize(20); e.setTextColor(IVORY); e.setHintTextColor(0xff98938a); e.setGravity(Gravity.CENTER);
        e.setBackground(box(0x10fff4e4, LINE));
        e.setOnEditorActionListener(new TextView.OnEditorActionListener() {
            public boolean onEditorAction(TextView v, int id, KeyEvent k) { if (k == null || k.getAction() == KeyEvent.ACTION_DOWN) connectPressed(); return true; }
        });
        return e;
    }

    Button button(String text, int fill, int color, View.OnClickListener click) {
        Button b = new Button(this);
        b.setText(text); b.setAllCaps(false); b.setTextSize(16); b.setTextColor(color); b.setStateListAnimator(null);
        b.setBackground(box(fill, GOLD)); b.setOnClickListener(click);
        return b;
    }

    ScrollView connectScreen() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER);
        l.setPadding(dp(28), dp(28), dp(28), dp(28));
        ImageView cat = new ImageView(this);
        cat.setImageResource(R.drawable.logo);
        put(l, cat, dp(112), dp(112), 0);
        int full = ViewGroup.LayoutParams.MATCH_PARENT, wrap = ViewGroup.LayoutParams.WRAP_CONTENT;
        put(l, title = words(22, GOLD), full, wrap, 20);
        put(l, note = words(16, MUTE), full, wrap, 10);
        put(l, busy = new ProgressBar(this), dp(40), dp(40), 16);
        put(l, address = field("192.168.1.20", InputType.TYPE_CLASS_PHONE), full, dp(56), 20);
        put(l, pin = field("6-digit PIN", InputType.TYPE_CLASS_NUMBER), full, dp(56), 20);
        put(l, go = button("Connect", GOLD, INK, new View.OnClickListener() { public void onClick(View v) { connectPressed(); } }), full, dp(52), 14);
        put(l, again = button("Search again", 0, GOLD, new View.OnClickListener() { public void onClick(View v) { pin.setVisibility(View.GONE); look(false); } }), full, dp(52), 10);
        ScrollView s = new ScrollView(this);
        s.setFillViewport(true);
        s.setBackgroundColor(INK);
        s.addView(l, new ViewGroup.LayoutParams(full, wrap));
        return s;
    }
}
