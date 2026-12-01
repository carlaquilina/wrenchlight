import app.wrenchlight.core.*;
import java.io.*;
import java.util.*;
import org.json.*;

/** Desktop checks for the Android engine. Args: bmwFastPort elmPort indexHtml httpPort */
public class JvmTest {
    static int fails = 0;
    static void check(boolean c, String what) { System.out.println((c ? "PASS " : "FAIL ") + what); if (!c) fails++; }

    static void flow(String name, Link l) throws Exception {
        Diag d = new Diag(l, new HashMap<String, String>());
        JSONArray mods = d.scan(false, null);
        Set<String> a = new HashSet<String>();
        String dmeIdent = "";
        for (int i = 0; i < mods.length(); i++) { a.add(mods.getJSONObject(i).getString("address"));
            if (mods.getJSONObject(i).getString("address").equals("12")) dmeIdent = mods.getJSONObject(i).getString("ident_text"); }
        check(a.containsAll(Arrays.asList("12", "18", "29", "40")) && a.size() == 7, name + " scan finds 7 modules " + a);
        check(dmeIdent.contains("7568412"), name + " DME ident");
        JSONArray f = d.readFaults(0x12);
        check(f.length() == 2 && f.getJSONObject(0).getString("code").equals("2A82"), name + " DME faults " + f);
        d.clearFaults(0x72);
        check(d.readFaults(0x72).length() == 0, name + " clear FRM faults");
        JSONArray o = d.obdFaults();
        check(o.length() == 2 && o.getJSONObject(0).getString("code").equals("P0171"), name + " OBD codes " + o);
        JSONArray live = d.live();
        double rpm = -1, volts = -1;
        for (int i = 0; i < live.length(); i++) { JSONObject v = live.getJSONObject(i);
            if (v.getString("key").equals("rpm")) rpm = v.getDouble("value");
            if (v.getString("key").equals("volts")) volts = v.getDouble("value"); }
        check(rpm >= 600 && rpm <= 2600 && volts == 13.93, name + " live rpm=" + rpm + " volts=" + volts);
        boolean blocked = false;
        try { l.kwp(0x12, Hex.bytes(0x2E, 0x00), 500, false); } catch (Link.GuardException e) { blocked = true; }
        check(blocked, name + " guard blocks write service");
        blocked = false;
        try { l.kwp(0x12, Hex.bytes(0x14, 0xFF, 0xFF), 500, false); } catch (Link.GuardException e) { blocked = true; }
        check(blocked, name + " guard blocks unconfirmed clear");
        l.close();
    }

    public static void main(String[] args) throws Exception {
        int pb = Integer.parseInt(args[0]), pe = Integer.parseInt(args[1]);
        flow("sim", new SimLink(null));
        flow("bmw-fast", new BmwFastLink("127.0.0.1", pb, null));
        ElmLink e = new ElmLink("127.0.0.1", pe, null);
        check(e.version.contains("ELM327"), "elm version");
        flow("elm", e);
        File tmp = new File(System.getProperty("java.io.tmpdir"), "wl-test");
        JSONObject r = Probe.run(Arrays.asList("127.0.0.1"), new int[]{pb}, tmp, new Link.Log() { public void add(String d, String t) {} });
        check(r.getJSONObject("best").getString("kind").equals("bmw-fast"), "probe bmw-fast");
        r = Probe.run(Arrays.asList("127.0.0.1"), new int[]{pe}, tmp, new Link.Log() { public void add(String d, String t) {} });
        check(r.getJSONObject("best").getString("kind").equals("elm327"), "probe elm327");
        final String index = args[2];
        ApiServer s = new ApiServer(new ApiServer.Assets() { public InputStream open(String n) throws IOException { return new FileInputStream(index); } }, tmp);
        int port = s.start(Integer.parseInt(args[3]));
        System.out.println("HTTP on " + port + " fails=" + fails);
        if (args.length > 4) Thread.sleep(Long.parseLong(args[4]));
        System.exit(fails == 0 ? 0 : 1);
    }
}
