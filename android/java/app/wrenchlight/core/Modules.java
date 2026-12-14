package app.wrenchlight.core;

import java.util.LinkedHashMap;
import java.util.Map;

/** Expected E70 modules. Addresses are the usual E-series map; the scan shows what really answers. */
public final class Modules {
    public static final Map<Integer, String[]> E70 = new LinkedHashMap<Integer, String[]>();

    static {
        add(0x00, "JBE", "Junction box electronics");
        add(0x01, "ACSM", "Airbag / crash safety module");
        add(0x02, "SZL", "Steering column switch cluster");
        add(0x12, "DME", "Engine control (Bosch ME9.2, N62)");
        add(0x18, "EGS", "Automatic transmission (ZF 6HP)");
        add(0x19, "VTG", "Transfer case (xDrive)");
        add(0x1C, "LDM", "Longitudinal dynamics management");
        add(0x20, "RDC", "Tyre pressure monitoring");
        add(0x29, "DSC", "Dynamic stability control / ABS");
        add(0x2A, "EMF", "Electric parking brake");
        add(0x2E, "EDC", "Electronic damper control");
        add(0x38, "EHC", "Rear air suspension");
        add(0x40, "CAS", "Car access system");
        add(0x56, "FZD", "Roof function centre");
        add(0x5D, "KBM", "Body basic module");
        add(0x60, "KOMBI", "Instrument cluster");
        add(0x63, "CCC/CIC", "Head unit / navigation");
        add(0x64, "PDC", "Park distance control");
        add(0x6D, "SM", "Seat module");
        add(0x71, "AHM", "Trailer module");
        add(0x72, "FRM", "Footwell module (lights)");
        add(0x73, "CID", "Central information display");
        add(0x78, "IHKA", "Climate control");
        add(0xA0, "CIC", "Car information computer");
    }

    private static void add(int a, String s, String n) { E70.put(a, new String[]{s, n}); }

    private Modules() {}
}
