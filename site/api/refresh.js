// POST {key, device, instance} -> re-checks the key and this device's activation with Polar
// and returns a fresh pass. A refunded, disabled or revoked key stops getting passes.
const L = require("./_licence.js");

module.exports = async (req, res) => {
  if (req.method !== "POST") return L.send(res, 405, { error: "Use POST" });
  if (!L.ready()) return L.send(res, 503, { error: "Licence activation isn't open yet. Try again later." });
  const b = await L.readBody(req);
  const key = L.clean(b.key, 100), device = L.clean(b.device, 64), instance = L.clean(b.instance, 64);
  if (!key || !device || !instance) return L.send(res, 400, { error: "Missing key, device or activation." });
  const r = await L.polar("validate", { key, activation_id: instance });
  if (r.status === 404 || (r.status === 200 && (!L.keyUsable(r.body) || !L.benefitAllowed(r.body)))) {
    return L.send(res, 403, { error: "This licence is no longer valid.", revoked: true });
  }
  if (r.status !== 200) return L.send(res, 503, { error: "The licence service is busy. Try again later." });
  return L.send(res, 200, { pass: L.signPass({ key, device, instance, email: (r.body.customer || {}).email }) });
};
