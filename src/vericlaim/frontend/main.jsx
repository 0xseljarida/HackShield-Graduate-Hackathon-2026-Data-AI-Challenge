import { createRoot } from "react-dom/client";
import { Intake } from "./Intake";
import { Dashboard } from "./Dashboard";
import "./style.css";

const intake = location.pathname === "/new";
const examples = new URLSearchParams(location.search).get("examples") === "1";

function BrandMark() {
  return <svg className="brand-mark" viewBox="100 115 800 800" aria-hidden="true">
    <path d="M 825.72 319.29 A 380.00 380.00 0 0 1 801.47 746.33 L 736.42 696.41 A 298.00 298.00 0 0 0 755.44 361.52 Z" fill="#00008F" />
    <path d="M 803.48 743.69 A 380.00 380.00 0 1 1 695.71 189.28 L 653.48 259.56 A 298.00 298.00 0 1 0 737.99 694.34 Z" fill="#151833" />
    <path d="M 233.04 306.07 L 500.00 726.48 L 743.40 343.17 L 650.88 343.17 L 500.00 580.77 L 289.50 249.28 Z" fill="#151833" />
    <path d="M 677.10 301.87 L 769.63 301.87 L 875.59 135.00 L 783.07 135.00 Z" fill="#FF1721" />
  </svg>;
}

function App() {
  return <>
    <header className="topbar">
      <div className="shell nav">
        <a className="brand" href="/" aria-label="VeriClaim, accueil">
          <BrandMark />VeriClaim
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
