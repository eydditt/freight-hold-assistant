const badge = document.querySelector("#pending");
if (badge) {
  window.setInterval(async () => {
    try {
      const response = await fetch("/pending");
      if (response.ok && response.headers.get("Content-Type").includes("application/json")) {
        badge.textContent = (await response.json()).pending;
      }
    } catch {
      // Keep the last count visible if the local app is restarting.
    }
  }, 15000);
}