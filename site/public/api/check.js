// POST {key} -> confirms a key is a real, active Wrenchlight purchase (uses no activation).
// Used by the setup page so buyers see "Bought ✓" before they install anything.
const L = require("./_licence.js");

function mask(email) {
  const m = /^(.)(.*)(@.*)$/.exec(email || "");
  return m ? m[1] + "•••" + m[3] : "";
}

module.exports = async (req, res) => {
  if (req.method !== "POST") return L.send(res, 405, { error: "Use POST" });
  if (!L.ready()) return L.send(res, 503, { error: "Licence checks aren't open yet. Try again later." });
  const b = await L.readBody(req);
  const key = L.clean(b.key, 100);
  if (!/^[A-Za-z0-9_-]{8,100}$/.test(key)) return L.send(res, 400, { error: "That doesn't look like a licence key. It starts with WRENCH-." });
  const r = await L.polar("validate", { key });
  if (r.status === 404 || (r.status === 200 && (!L.keyUsable(r.body) || !L.benefitAllowed(r.body)))) {
    return L.send(res, 403, { error: "That key isn't valid. Check it against the email from Polar." });
  }
  if (r.status !== 200) return L.send(res, 503, { error: "The licence service is busy. Try again in a minute." });
  return L.send(res, 200, { ok: true, email: mask((r.body.customer || {}).email), limit: r.body.limit_activations });
};
