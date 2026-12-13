"""Builds wrenchlight/web/module-reads.json: every read-only job (KWP $21/$22) whose request bytes
BMW's own job header states, for the modules an E70 carries.

Source: bmw-unified-db release database (https://github.com/gediz/bmw-unified-db, tables job and
job_result; data decoded from BMW SGBD files). Run: python3 tools/make_module_reads.py /tmp/bmw.sqlite
"""
import json
import os
import re
import sqlite3
import sys

MODULES = {  # sgbd -> (address, short name, what it is)
    "n62_tue2": (0x12, "DME", "Engine"), "gs19d": (0x18, "EGS", "Gearbox"), "vgsg70": (0x19, "VGSG", "Transfer case"),
    "dxc_70": (0x29, "DSC", "Stability / ABS"), "emf_70": (0x2A, "EMF", "Parking brake"), "ehc_70": (0x38, "EHC", "Air suspension"),
    "cas": (0x40, "CAS", "Keys / start"), "komb70": (0x60, "KOMBI", "Instrument cluster"), "frm_70": (0x72, "FRM", "Lights / windows"),
    "ihka70": (0x78, "IHKA", "Climate"), "jbbf70": (0x00, "JBE", "Junction box"), "ldm_70": (0x15, "LDM", "Cruise / dynamics"),
    "ars_70": (0x23, "ARS", "Dynamic Drive"), "afs_70": (0x16, "AFS", "Active steering"), "pdc_65_2": (0x64, "PDC", "Parking sensors"),
    "fzd_70": (0x56, "FZD", "Roof functions"), "rdckwp": (0x20, "RDC", "Tyre pressure"), "ahm_70": (0x71, "AHM", "Trailer"),
    "cicr": (0x63, "CIC", "Head unit"), "vdm_70": (0x39, "VDM", "Dampers"),
}
SKIP = re.compile(r"^(FLASH_|AUTHENTISIERUNG|SPEICHER_|AIF_|DIAGNOSE)")
# Never offered: immobiliser and key secrets (ISN, key codes, transponder pages). Reading them is
# only useful for key or immobiliser work, which Wrenchlight doesn't do.
SECRET = re.compile(r"ISN|SCHLUESSEL|Schluessel|TRSP|Transponder|FNDCOM|Handsender|HS_DATEN|THS|STARTWERT|EWS|Byte des|^1 Byte", re.I)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from reads_en import EN  # noqa: E402


def request(d: str) -> str | None:
    for pat, pre in ((r"^0x(2[12][0-9A-Fa-f]{2,4})\b", ""),
                     (r"\$22\s+ReadDataByCommonIdentifier\s+\$([0-9A-Fa-f]{4})\b", "22"),
                     (r"\$22[^$]{0,40}\$([0-9A-Fa-f]{4})\b", "22"),
                     (r"\$21\s+ReadDataByLocalIdentifier\s+(?:LocalIdentifier\s+|LID)?\$?([0-9A-Fa-f]{2})\b", "21"),
                     (r"0x21,\s*0x([0-9A-Fa-f]{2})", "21"), (r"\$21,\s*\$([0-9A-Fa-f]{2})", "21")):
        m = re.search(pat, d)
        if m:
            r = (pre + m.group(1)).upper()
            return r if len(r) == {"21": 4, "22": 6}[r[:2]] else None
    return None


def main(db: str) -> None:
    c = sqlite3.connect(db)
    out = []
    for sgbd, (addr, short, name) in MODULES.items():
        jobs = []
        for job, d in c.execute("select name, description from job where sgbd=? and (name like 'STATUS%' or name like '%LESEN%' "
                                "or name like 'IS_%')", (sgbd,)):
            d = " ".join((d or "").split())
            req = request(d)
            if not req or SKIP.match(job) or SECRET.search(job) or SECRET.search(d):
                continue
            res = [r for (r,) in c.execute("select name from job_result where sgbd=? and job=? order by ord", (sgbd, job))
                   if r not in ("JOB_STATUS", "_TEL_AUFTRAG", "_TEL_ANTWORT") and not r.endswith("_EINH")]
            text = re.sub(r"^0x[0-9A-Fa-f& x]+\s+\S+\s+", "", d)
            text = re.split(r"\s(KWP ?2000|Aktivierung:|Modus\s*:)", text)[0].strip()
            if text not in EN:
                print("no English for", sgbd, job, repr(text), file=sys.stderr)
            jobs.append({"job": job, "title": EN.get(text, job.replace("_", " ").title()), "req": " ".join(req[i:i + 2] for i in range(0, len(req), 2)), "text": text[:140], "results": res[:40]})
        out.append({"sgbd": sgbd, "address": "%02X" % addr, "short": short, "name": name, "jobs": jobs})
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "wrenchlight", "web", "module-reads.json")
    with open(path, "w") as fh:
        json.dump({"source": "bmw-unified-db (BMW SGBD job headers)", "modules": out}, fh, separators=(",", ":"))
    print("wrote", path, sum(len(m["jobs"]) for m in out), "reads")


if __name__ == "__main__":
    main(sys.argv[1])
