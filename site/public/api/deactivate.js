// POST {key, instance} -> frees this device's activation so the key can move to another device.
const L = require("./_licence.js");

module.exports = async (req, res) => {
  if (req.method !== "POST") return L.send(res, 405, { error: "Use POST" });
  const b = await L.readBody(req);
  const key = L.clean(b.key, 100), instance = L.clean(b.instance, 64);
  if (!key || !instance) return L.send(res, 400, { error: "Missing key or activation." });
  const r = await L.polar("deactivate", { key, activation_id: instance });
  if (r.status !== 204 && r.status !== 200 && r.status !== 404) {
    return L.send(res, 503, { error: L.detail(r.body, "Could not deactivate. Try again later.") });
  }
  return L.send(res, 200, { ok: true });
};
