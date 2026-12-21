import { useEffect, useState } from "react";
import Sidebar from "./components/Sidebar";
import Compare from "./pages/Compare";
import History from "./pages/History";
import Overview from "./pages/Overview";
import Run from "./pages/Run";
import Tasks from "./pages/Tasks";
import { ROUTES, useRoute } from "./routes";
import type { Form } from "./types";

const INITIAL: Form = {
  issue: "add(2, 3) returns 6 but should return 5. The function should add the two numbers.",
  fname: "calc.py",
  code: "def add(a, b):\n    return a * b\n",
  tname: "tests/test_calc.py",
  tests: "import unittest\nfrom calc import add\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n\n    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)\n\n    def test_negative(self):\n        self.assertEqual(add(-1, 4), 3)\n",
  modelId: "openai/gpt-oss-120b",
  steps: 3,
  sandbox: "subprocess",
  taskId: "",
};

export default function App() {
  const route = useRoute();
  const [form, setFormState] = useState<Form>(INITIAL);
  const setForm = (patch: Partial<Form>) => setFormState((f) => ({ ...f, ...patch }));

  useEffect(() => { document.title = `${ROUTES[route].title} · agenteval`; }, [route]);

  return (
    <div className="app">
      <Sidebar route={route} />
      <div className="main">
        <header className="top"><h1>{ROUTES[route].title}</h1><p>{ROUTES[route].subtitle}</p></header>
        <section className="view">
          {route === "overview" && <Overview />}
          {route === "tasks" && <Tasks onOpen={setForm} />}
          {route === "compare" && <Compare />}
          {route === "history" && <History />}
          <div style={{ display: route === "run" ? "block" : "none" }}><Run form={form} setForm={setForm} /></div>
        </section>
      </div>
    </div>
  );
}
