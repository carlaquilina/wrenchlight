package app.wrenchlight.core;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

public final class Dtc {
    private Dtc() {}

    static final Map<String, String> SAE = new HashMap<String, String>();
    private static final String[] STORAGE = {"No fault stored", "Stored, not present now", "Present, maturing", "Present now"};

    static {
        // Generated from wrenchlight/dtc.py SAE_GENERIC.
        String[][] t = {
            {"P0010", "Intake camshaft (VANOS) actuator circuit, bank 1"},
            {"P0011", "Intake camshaft timing over-advanced or performance, bank 1"},
            {"P0012", "Intake camshaft timing over-retarded, bank 1"},
            {"P0013", "Exhaust camshaft (VANOS) actuator circuit, bank 1"},
            {"P0014", "Exhaust camshaft timing over-advanced or performance, bank 1"},
            {"P0015", "Exhaust camshaft timing over-retarded, bank 1"},
            {"P0016", "Crankshaft/intake camshaft position correlation, bank 1"},
            {"P0017", "Crankshaft/exhaust camshaft position correlation, bank 1"},
            {"P0018", "Crankshaft/intake camshaft position correlation, bank 2"},
            {"P0019", "Crankshaft/exhaust camshaft position correlation, bank 2"},
            {"P0020", "Intake camshaft (VANOS) actuator circuit, bank 2"},
            {"P0021", "Intake camshaft timing over-advanced or performance, bank 2"},
            {"P0022", "Intake camshaft timing over-retarded, bank 2"},
            {"P0023", "Exhaust camshaft (VANOS) actuator circuit, bank 2"},
            {"P0024", "Exhaust camshaft timing over-advanced or performance, bank 2"},
            {"P0025", "Exhaust camshaft timing over-retarded, bank 2"},
            {"P0030", "O2 sensor heater control circuit, bank 1 sensor 1"},
            {"P0036", "O2 sensor heater control circuit, bank 1 sensor 2"},
            {"P0050", "O2 sensor heater control circuit, bank 2 sensor 1"},
            {"P0056", "O2 sensor heater control circuit, bank 2 sensor 2"},
            {"P0100", "Mass air flow sensor circuit"},
            {"P0101", "Mass air flow sensor range/performance"},
            {"P0102", "Mass air flow sensor circuit low"},
            {"P0103", "Mass air flow sensor circuit high"},
            {"P0106", "Manifold pressure sensor range/performance"},
            {"P0110", "Intake air temperature sensor circuit"},
            {"P0112", "Intake air temperature sensor circuit low"},
            {"P0113", "Intake air temperature sensor circuit high"},
            {"P0115", "Engine coolant temperature sensor circuit"},
            {"P0116", "Engine coolant temperature sensor range/performance"},
            {"P0117", "Engine coolant temperature sensor circuit low"},
            {"P0118", "Engine coolant temperature sensor circuit high"},
            {"P0120", "Throttle/pedal position sensor A circuit"},
            {"P0121", "Throttle/pedal position sensor A range/performance"},
            {"P0122", "Throttle/pedal position sensor A circuit low"},
            {"P0123", "Throttle/pedal position sensor A circuit high"},
            {"P0125", "Insufficient coolant temperature for closed-loop fuel control"},
            {"P0128", "Coolant below thermostat regulating temperature (often a stuck-open thermostat)"},
            {"P0130", "O2 sensor circuit, bank 1 sensor 1"},
            {"P0131", "O2 sensor circuit low voltage, bank 1 sensor 1"},
            {"P0132", "O2 sensor circuit high voltage, bank 1 sensor 1"},
            {"P0133", "O2 sensor slow response, bank 1 sensor 1"},
            {"P0134", "O2 sensor no activity, bank 1 sensor 1"},
            {"P0135", "O2 sensor heater circuit, bank 1 sensor 1"},
            {"P0136", "O2 sensor circuit, bank 1 sensor 2"},
            {"P0137", "O2 sensor circuit low voltage, bank 1 sensor 2"},
            {"P0138", "O2 sensor circuit high voltage, bank 1 sensor 2"},
            {"P0139", "O2 sensor slow response, bank 1 sensor 2"},
            {"P0141", "O2 sensor heater circuit, bank 1 sensor 2"},
            {"P0150", "O2 sensor circuit, bank 2 sensor 1"},
            {"P0151", "O2 sensor circuit low voltage, bank 2 sensor 1"},
            {"P0152", "O2 sensor circuit high voltage, bank 2 sensor 1"},
            {"P0153", "O2 sensor slow response, bank 2 sensor 1"},
            {"P0154", "O2 sensor no activity, bank 2 sensor 1"},
            {"P0155", "O2 sensor heater circuit, bank 2 sensor 1"},
            {"P0156", "O2 sensor circuit, bank 2 sensor 2"},
            {"P0157", "O2 sensor circuit low voltage, bank 2 sensor 2"},
            {"P0158", "O2 sensor circuit high voltage, bank 2 sensor 2"},
            {"P0159", "O2 sensor slow response, bank 2 sensor 2"},
            {"P0161", "O2 sensor heater circuit, bank 2 sensor 2"},
            {"P0170", "Fuel trim, bank 1"},
            {"P0171", "System too lean, bank 1 (often a vacuum leak)"},
            {"P0172", "System too rich, bank 1"},
            {"P0173", "Fuel trim, bank 2"},
            {"P0174", "System too lean, bank 2 (often a vacuum leak)"},
            {"P0175", "System too rich, bank 2"},
            {"P0201", "Injector circuit, cylinder 1"},
            {"P0202", "Injector circuit, cylinder 2"},
            {"P0203", "Injector circuit, cylinder 3"},
            {"P0204", "Injector circuit, cylinder 4"},
            {"P0205", "Injector circuit, cylinder 5"},
            {"P0206", "Injector circuit, cylinder 6"},
            {"P0207", "Injector circuit, cylinder 7"},
            {"P0208", "Injector circuit, cylinder 8"},
            {"P0217", "Engine over-temperature"},
            {"P0219", "Engine over-speed"},
            {"P0300", "Random or multiple cylinder misfire"},
            {"P0301", "Cylinder 1 misfire"},
            {"P0302", "Cylinder 2 misfire"},
            {"P0303", "Cylinder 3 misfire"},
            {"P0304", "Cylinder 4 misfire"},
            {"P0305", "Cylinder 5 misfire"},
            {"P0306", "Cylinder 6 misfire"},
            {"P0307", "Cylinder 7 misfire"},
            {"P0308", "Cylinder 8 misfire"},
            {"P0313", "Misfire detected with low fuel"},
            {"P0325", "Knock sensor 1 circuit, bank 1"},
            {"P0330", "Knock sensor 2 circuit, bank 2"},
            {"P0335", "Crankshaft position sensor circuit"},
            {"P0336", "Crankshaft position sensor range/performance"},
            {"P0340", "Camshaft position sensor circuit, bank 1"},
            {"P0341", "Camshaft position sensor range/performance, bank 1"},
            {"P0345", "Camshaft position sensor circuit, bank 2"},
            {"P0346", "Camshaft position sensor range/performance, bank 2"},
            {"P0351", "Ignition coil A circuit (cylinder 1)"},
            {"P0352", "Ignition coil B circuit (cylinder 2)"},
            {"P0353", "Ignition coil C circuit (cylinder 3)"},
            {"P0354", "Ignition coil D circuit (cylinder 4)"},
            {"P0355", "Ignition coil E circuit (cylinder 5)"},
            {"P0356", "Ignition coil F circuit (cylinder 6)"},
            {"P0357", "Ignition coil G circuit (cylinder 7)"},
            {"P0358", "Ignition coil H circuit (cylinder 8)"},
            {"P0410", "Secondary air injection system"},
            {"P0411", "Secondary air injection system incorrect flow"},
            {"P0412", "Secondary air injection valve circuit"},
            {"P0420", "Catalyst efficiency below threshold, bank 1"},
            {"P0430", "Catalyst efficiency below threshold, bank 2"},
            {"P0440", "Evaporative emission system"},
            {"P0441", "Evaporative system incorrect purge flow"},
            {"P0442", "Evaporative system small leak"},
            {"P0443", "Evaporative purge valve circuit"},
            {"P0455", "Evaporative system large leak (check the fuel cap)"},
            {"P0456", "Evaporative system very small leak"},
            {"P0460", "Fuel level sensor circuit"},
            {"P0480", "Cooling fan control circuit"},
            {"P0491", "Secondary air injection system, bank 1"},
            {"P0492", "Secondary air injection system, bank 2"},
            {"P0500", "Vehicle speed sensor"},
            {"P0505", "Idle control system"},
            {"P0506", "Idle speed lower than expected"},
            {"P0507", "Idle speed higher than expected"},
            {"P0520", "Oil pressure sensor or switch circuit"},
            {"P0530", "A/C refrigerant pressure sensor circuit"},
            {"P0560", "System voltage"},
            {"P0562", "System voltage low"},
            {"P0563", "System voltage high"},
            {"P0600", "Engine computer communication link"},
            {"P0601", "Engine computer memory checksum error"},
            {"P0603", "Engine computer keep-alive memory error"},
            {"P0604", "Engine computer RAM error"},
            {"P0605", "Engine computer ROM error"},
            {"P0606", "Engine computer processor fault"},
            {"P0700", "Transmission control system fault (read the gearbox module)"},
            {"P1000", "OBD readiness tests not complete (manufacturer code)"},
            {"P2096", "Post-catalyst fuel trim too lean, bank 1"},
            {"P2097", "Post-catalyst fuel trim too rich, bank 1"},
            {"P2098", "Post-catalyst fuel trim too lean, bank 2"},
            {"P2099", "Post-catalyst fuel trim too rich, bank 2"},
            {"P2177", "System too lean off idle, bank 1"},
            {"P2178", "System too rich off idle, bank 1"},
            {"P2179", "System too lean off idle, bank 2"},
            {"P2180", "System too rich off idle, bank 2"},
            {"P2187", "System too lean at idle, bank 1"},
            {"P2188", "System too rich at idle, bank 1"},
            {"P2189", "System too lean at idle, bank 2"},
            {"P2190", "System too rich at idle, bank 2"},
            {"P2195", "O2 sensor signal stuck lean, bank 1 sensor 1"},
            {"P2196", "O2 sensor signal stuck rich, bank 1 sensor 1"},
            {"P2197", "O2 sensor signal stuck lean, bank 2 sensor 1"},
            {"P2198", "O2 sensor signal stuck rich, bank 2 sensor 1"},
            {"P2270", "O2 sensor signal stuck lean, bank 1 sensor 2"},
            {"P2271", "O2 sensor signal stuck rich, bank 1 sensor 2"},
            {"P2272", "O2 sensor signal stuck lean, bank 2 sensor 2"},
            {"P2273", "O2 sensor signal stuck rich, bank 2 sensor 2"},
        };
        for (String[] r : t) SAE.put(r[0], r[1]);
    }

    static JSONObject fault(String code, Integer status, String kind, String desc) throws JSONException {
        JSONObject o = new JSONObject();
        o.put("code", code);
        o.put("status", status == null ? JSONObject.NULL : String.format("%02X", status));
        o.put("kind", kind);
        o.put("description", desc == null ? "" : desc);
        JSONArray flags = new JSONArray();
        if (status != null) {
            flags.put(STORAGE[(status >> 5) & 3]);
            if ((status & 0x80) != 0) flags.put("Warning lamp requested");
            if ((status & 0x10) != 0) flags.put("Test not complete since clear");
        }
        o.put("flags", flags);
        return o;
    }

    public static JSONArray parseKwp(byte[] r, Map<String, String> notes) throws JSONException { return parseKwp(r, notes, -1); }

    /** A note saved for this module ("12:2A82") wins over one for the bare code ("2A82"). */
    public static JSONArray parseKwp(byte[] r, Map<String, String> notes, int address) throws JSONException {
        if (r.length == 0 || (r[0] & 0xFF) != 0x58) throw new IllegalArgumentException("not a fault memory response: " + Hex.of(r));
        int count = r.length > 1 ? r[1] & 0xFF : 0;
        JSONArray a = new JSONArray();
        for (int i = 0; i < count && 2 + 3 * i + 2 < r.length; i++) {
            int o = 2 + 3 * i;
            String code = String.format("%02X%02X", r[o] & 0xFF, r[o + 1] & 0xFF);
            String desc = address >= 0 ? notes.get(String.format("%02X:%s", address, code)) : null;
            a.put(fault(code, r[o + 2] & 0xFF, "bmw", desc != null && desc.length() > 0 ? desc : notes.get(code)));
        }
        return a;
    }

    public static String obdCode(int hi, int lo) {
        return String.format("%c%d%X%02X", "PCBU".charAt((hi >> 6) & 3), (hi >> 4) & 3, hi & 0xF, lo);
    }

    public static JSONArray parseMode03(Iterable<byte[]> payloads) throws JSONException {
        return parseMode03(payloads, new HashMap<String, String>());
    }

    public static JSONArray parseMode03(Iterable<byte[]> payloads, Map<String, String> notes) throws JSONException {
        Map<String, JSONObject> seen = new LinkedHashMap<String, JSONObject>();
        for (byte[] p : payloads) {
            if (p.length == 0 || (p[0] & 0xFF) != 0x43) continue;
            byte[] body = Hex.slice(p, 1, p.length);
            if (body.length % 2 == 1) body = Hex.slice(body, 1, body.length);
            for (int i = 0; i + 1 < body.length; i += 2) {
                int hi = body[i] & 0xFF, lo = body[i + 1] & 0xFF;
                if (hi == 0 && lo == 0) continue;
                String c = obdCode(hi, lo);
                if (!seen.containsKey(c)) seen.put(c, fault(c, null, "obd", notes.get(c) != null ? notes.get(c) : SAE.get(c)));
            }
        }
        JSONArray a = new JSONArray();
        for (JSONObject o : seen.values()) a.put(o);
        return a;
    }
}
