// POST {key, device, name} -> activates the key for this device with Polar
// (uses one of the key's activations) and returns a signed offline pass.
const L = require("./_licence.js");

module.exports = async (req, res) => {
  if (req.method !== "POST") return L.send(res, 405, { error: "Use POST" });
  if (!L.ready()) return L.send(res, 503, { error: "Licence activation isn't open yet. Try again later." });
  const b = await L.readBody(req);
  const key = L.clean(b.key, 100), device = L.clean(b.device, 64), name = L.clean(b.name, 60) || "Wrenchlight device";
  if (!key || !/^[A-Za-z0-9_-]{8,100}$/.test(key)) return L.send(res, 400, { error: "That doesn't look like a licence key." });
  if (!/^[a-f0-9]{16,64}$/.test(device)) return L.send(res, 400, { error: "Missing device ID." });
  const r = await L.polar("activate", { key, label: name + " · " + device.slice(0, 8), meta: { device } });
  if (r.status === 404) return L.send(res, 403, { error: "That licence key wasn't found. Check it and try again." });
  if (r.status === 403) {
    return L.send(res, 403, { error: L.detail(r.body, "This key can't be activated.") +
      " If it's already on three devices, deactivate it on one of them first." });
  }
  if (r.status !== 200 || !r.body.id) return L.send(res, 503, { error: L.detail(r.body, "The licence service is busy. Try again later.") });
  const lk = r.body.license_key || {};
  if (!L.benefitAllowed(lk) || !L.keyUsable(lk)) {
    await L.polar("deactivate", { key, activation_id: r.body.id });
    return L.send(res, 403, { error: "This key isn't valid for Wrenchlight." });
  }
  const email = (lk.customer || {}).email || "";
  return L.send(res, 200, {
    pass: L.signPass({ key, device, instance: r.body.id, email }),
    instance: r.body.id,
    email,
    activations: { limit: lk.limit_activations },
  });
};
