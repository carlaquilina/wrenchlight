// Local test for the licence endpoints with a fake Polar API. Run: node site/test-api.js
const assert = require("node:assert");
const crypto = require("node:crypto");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const { privateKey } = crypto.generateKeyPairSync("rsa", { modulusLength: 2048 });
const pubN = privateKey.export({ format: "jwk" }).n;
process.env.LICENCE_PRIVATE_KEY = privateKey.export({ type: "pkcs8", format: "pem" }).replace(/\n/g, "\\n");
process.env.POLAR_ORG_ID = "org-uuid";
process.env.POLAR_BENEFIT_ID = "ben-1";

const KEY = "WRENCH-ABCD-1234-EFGH";
let st = { status: "granted", benefit: "ben-1", down: false, full: false };
global.fetch = async (url, opts) => {
  if (st.down) throw new Error("offline");
  const f = JSON.parse(opts.body);
  assert.strictEqual(f.organization_id, "org-uuid");
  const action = url.split("/").pop();
  const lk = { status: st.status, benefit_id: st.benefit, expires_at: null, limit_activations: 2, customer: { email: "buyer@example.com" } };
  const reply = (status, body) => ({ status, json: async () => { if (body === undefined) throw new Error("no body"); return body; } });
  if (f.key !== KEY) return reply(404, { error: "ResourceNotFound", detail: "Not found" });
  if (action === "activate") {
    if (st.full || st.status !== "granted") return reply(403, { error: "NotPermitted", detail: "License key activation limit reached." });
    return reply(200, { id: "act-1", license_key_id: "lk", label: f.label, license_key: lk });
  }
  if (action === "validate") return st.status === "granted" ? reply(200, Object.assign({ activation: { id: f.activation_id } }, lk)) : reply(404, { error: "ResourceNotFound", detail: "x" });
  if (action === "deactivate") return reply(204);
};

const api = (name) => require(path.join(__dirname, "api", name + ".js"));
function call(name, body, method = "POST") {
  return new Promise((resolve) => {
    const res = { headers: {}, setHeader(k, v) { this.headers[k] = v; }, end(s) { resolve({ code: this.statusCode, body: JSON.parse(s) }); } };
    api(name)({ method, body }, res);
  });
}

(async () => {
  const DEV = "0123456789abcdef0123456789abcdef";
  const lsState = st;
  let r = await call("activate", { key: KEY, device: DEV, name: "Test Mac" });
  assert.strictEqual(r.code, 200, JSON.stringify(r.body));
  assert.strictEqual(r.body.activations.limit, 2);
  // the Python verifier must accept the pass for this device and key, and reject others
  const py = `
import sys, wrenchlight.licence as L
n = int.from_bytes(L._b64d(sys.argv[2]), "big")
L.PUB_N = n
p = L.check_pass(sys.argv[1], sys.argv[3], sys.argv[4])
for dev, key in ((sys.argv[3] + "x", sys.argv[4]), (sys.argv[3], "WRONG-KEY-0000")):
    try:
        L.check_pass(sys.argv[1], dev, key); raise SystemExit("accepted a bad pass")
    except L.LicenceError:
        pass
print(p["i"])`;
  const root = path.join(__dirname, "..");
  const out = execFileSync("python3", ["-c", py.replace("L.PUB_N = n", "L.PUB_N = n\nimport functools; L.rsa_verify = functools.partial(L.rsa_verify, n=n)"), r.body.pass, pubN, DEV, KEY], { cwd: root }).toString().trim();
  assert.strictEqual(out, "act-1");

  assert.strictEqual((await call("activate", { key: "bad", device: DEV })).code, 400);
  assert.strictEqual((await call("activate", { key: "WRONG-KEY-9999", device: DEV })).code, 403);
  assert.strictEqual((await call("activate", { key: KEY, device: "nope" })).code, 400);
  assert.strictEqual((await call("activate", {}, "GET")).code, 405);

  st.benefit = "other";
  r = await call("activate", { key: KEY, device: DEV });
  assert.strictEqual(r.code, 403); assert.match(r.body.error, /isn't valid for Wrenchlight/);
  st.benefit = "ben-1";
  st.full = true;
  r = await call("activate", { key: KEY, device: DEV });
  assert.strictEqual(r.code, 403); assert.match(r.body.error, /three devices/);
  st.full = false;

  r = await call("refresh", { key: KEY, device: DEV, instance: "act-1" });
  assert.strictEqual(r.code, 200); assert.ok(r.body.pass);
  lsState.down = true;
  r = await call("refresh", { key: KEY, device: DEV, instance: "act-1" });
  assert.strictEqual(r.code, 503); assert.ok(!r.body.revoked);
  lsState.down = false; st.status = "revoked";
  r = await call("refresh", { key: KEY, device: DEV, instance: "act-1" });
  assert.strictEqual(r.code, 403); assert.strictEqual(r.body.revoked, true);
  st.status = "granted";

  r = await call("check", { key: KEY });
  assert.strictEqual(r.code, 200); assert.strictEqual(r.body.email, "b•••@example.com");
  assert.strictEqual((await call("check", { key: "WRONG-KEY-9999" })).code, 403);
  r = await call("deactivate", { key: KEY, instance: "act-1" });
  assert.strictEqual(r.code, 200);
  console.log("licence API: all checks passed");
})().catch((e) => { console.error(e); process.exit(1); });
