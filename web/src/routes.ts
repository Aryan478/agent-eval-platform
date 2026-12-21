import { useEffect, useState } from "react";

export type Route = "overview" | "tasks" | "run" | "compare" | "history";

export const ROUTES: Record<Route, { nav: string; title: string; subtitle: string }> = {
  overview: { nav: "Overview", title: "Overview", subtitle: "How every experiment performed, and why runs failed." },
  tasks: { nav: "Tasks", title: "Tasks", subtitle: "The benchmark: bug reports with hidden tests." },
  run: { nav: "Run", title: "Run", subtitle: "Give the agent a bug and your own test cases." },
  compare: { nav: "Compare", title: "Compare", subtitle: "Check whether a new version is safe to merge." },
  history: { nav: "History", title: "History", subtitle: "Runs made in this workbench." },
};

function parse(): Route {
  const r = window.location.hash.replace("#/", "") as Route;
  return r in ROUTES ? r : "overview";
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(parse);
  useEffect(() => {
    const on = () => setRoute(parse());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export const goto = (r: Route) => { window.location.hash = `#/${r}`; };
