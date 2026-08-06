// Beacons field_focused / field_changed events to the server so they show up
// in the episode's structured event log alongside submit/constraint events.
(function () {
  const form = document.getElementById("account-form");
  if (!form) return;

  const episodeId = window.location.pathname.split("/")[2];

  function send(eventType, field) {
    fetch(`/episodes/${episodeId}/event`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event_type: eventType, field: field }),
      keepalive: true,
    }).catch(() => {});
  }

  form.querySelectorAll("input, select, textarea").forEach((el) => {
    el.addEventListener("focus", () => send("field_focused", el.name));
    el.addEventListener("change", () => send("field_changed", el.name));
  });
})();
