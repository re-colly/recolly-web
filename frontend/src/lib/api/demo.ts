/**
 * The demo workspace: the app on the in-memory backend (src/mocks), whatever this
 * site normally uses. It lasts for one browser tab and never calls the real backend.
 */
const KEY = "recolly-demo";
export const MOCK_SIGNED_OUT_KEY = "recolly-mock-signed-out";

export function isDemo(): boolean {
  try {
    return typeof window !== "undefined" && sessionStorage.getItem(KEY) === "1";
  } catch {
    return false; // storage is blocked
  }
}

const TOUR_KEY = "recolly-demo-tour";
export const isTourSeen = () => !isDemo() || sessionStorage.getItem(TOUR_KEY) === "1";
export const markTourSeen = () => {
  if (isDemo()) sessionStorage.setItem(TOUR_KEY, "1");
};

/** Loads the page again, because the backend is picked once per page load. */
export function startDemo() {
  sessionStorage.setItem(KEY, "1");
  sessionStorage.removeItem(TOUR_KEY);
  localStorage.removeItem(MOCK_SIGNED_OUT_KEY);
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign("/w/ws_acme/c/ch_backend");
}

export function leaveDemo(href = "/") {
  sessionStorage.removeItem(KEY);
  window.location.assign(href);
}
