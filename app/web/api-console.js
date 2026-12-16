"use strict";

const byId = (id) => document.getElementById(id);
let loading = false;

async function get(path) {
  const response = await fetch(path, { credentials: "same-origin", cache: "no-store" });
  const result = await response.json();
  if (!response.ok || result.ok !== true) {
    throw new Error(result.error?.message || "The API request failed.");
  }
  return result.data;
}

function populate(id, items, render) {
  const list = byId(id);
  list.replaceChildren();
  if (items.length === 0) {
    const item = document.createElement("li");
    item.textContent = "None";
    list.append(item);
    return;
  }
  for (const value of items) {
    const item = document.createElement("li");
    render(item, value);
    list.append(item);
  }
}

async function refresh() {
  if (loading) return;
  loading = true;
  byId("refresh").disabled = true;
  byId("status").textContent = "Requesting service status…";
  try {
    const [health, scenarios, matches] = await Promise.all([
      get("/api/v1/health"), get("/api/v1/scenarios"), get("/api/v1/matches")
    ]);
    byId("health").textContent = JSON.stringify(health, null, 2);
    populate("scenarios", scenarios, (item, scenario) => {
      item.textContent = scenario.title + " (" + scenario.id + ") — " +
        scenario.rounds + " rounds, " + scenario.relay_count + " relays";
    });
    populate("matches", matches.items, (item, mission) => {
      const link = document.createElement("a");
      link.href = "/api/v1/matches/" + encodeURIComponent(mission.match_id);
      link.textContent = mission.scenario_id + " — round " + mission.round +
        " — " + mission.phase + (mission.committed ? " (committed)" : "");
      item.append(link);
    });
    byId("count").textContent = "Showing " + matches.items.length + " of " + matches.total;
    byId("status").textContent = "Local API responded successfully.";
  } catch (error) {
    byId("status").textContent = "Could not read the API: " + error.message;
    byId("health").textContent = "";
    byId("scenarios").replaceChildren();
    byId("matches").replaceChildren();
    byId("count").textContent = "";
  } finally {
    loading = false;
    byId("refresh").disabled = false;
  }
}
byId("refresh").addEventListener("click", refresh);
refresh();
