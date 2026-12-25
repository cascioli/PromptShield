import { Link } from "react-router";

export function Piede() {
  return (
    <footer className="piede">
      <nav aria-label="Documenti legali">
        <ul>
          <li>
            <Link to="/termini">Termini</Link>
          </li>
          <li>
            <Link to="/informativa">Privacy</Link>
          </li>
        </ul>
      </nav>
    </footer>
  );
}
