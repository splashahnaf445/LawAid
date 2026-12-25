import { Link } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";

const CARDS = [
  ["Find Lawyers", "find-lawyers"],
  ["Appointments", "appointments"],
  ["My Cases", "my-cases"],
  ["Notifications", "notifications"],
];

export default function ClientDashboard() {
  const { user } = useAuth();
  return (
    <main className="portal">
      <h1>Welcome back, {user.full_name.split(" ")[0]}</h1>
      <p>Your consultations, hearing dates and court cases in one place.</p>
      <div className="portal-grid">
        {CARDS.map(([title, path]) => (
          <Link key={path} className="portal-card" to={`/client/${path}`}>{title} →</Link>
        ))}
      </div>
    </main>
  );
}
