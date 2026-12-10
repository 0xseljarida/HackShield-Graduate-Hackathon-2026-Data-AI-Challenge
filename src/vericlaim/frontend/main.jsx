import { createRoot } from "react-dom/client";
import { Intake } from "./Intake";
import { Dashboard } from "./Dashboard";
import "./style.css";

const intake = location.pathname === "/new";
const examples = new URLSearchParams(location.search).get("examples") === "1";

function App() {
  return <>
    <header className="topbar">
      <div className="shell nav">
        <a className="brand" href="/" aria-label="VeriClaim, accueil">
          <span className="brand-mark" aria-hidden="true" />VeriClaim
        </a>
        <nav className="flex items-center gap-3 sm:gap-6" aria-label="Navigation principale">
          <a className="back" href={intake || examples ? "/" : "/?examples=1"}>
            {intake || examples ? "Mes dossiers" : "Exemples"}
          </a>
          {!intake && <a className="primary" href="/new">Déclarer un sinistre</a>}
        </nav>
      </div>
    </header>
    {intake ? <Intake /> : <Dashboard examples={examples} />}
  </>;
}

createRoot(document.getElementById("root")).render(<App />);
