import { Link } from 'react-router-dom';
import { useAuth } from '../../auth/AuthContext';

export default function LawyerDashboard() {
  const { user, logout } = useAuth();

  return (
    <main className="portal">
      <div className="row">
        <div>
          <h1 style={{ margin: 0 }}>Lawyer dashboard</h1>
          <p style={{ marginTop: 6 }}>Signed in as {user?.full_name}</p>
        </div>
        <button className="btn ghost" onClick={logout}>Log out</button>
      </div>

      <div className="portal-grid">
        <Link className="portal-card" to="/lawyer/appointments">
          <div>Appointments &amp; Requests</div>
          <small style={{ display: 'block', fontWeight: 400, marginTop: 6 }}>
            Review incoming booking requests, accept, decline, or propose a new slot.
          </small>
        </Link>
        <Link className="portal-card" to="/lawyer/availability">
          <div>Availability &amp; Slots</div>
          <small style={{ display: 'block', fontWeight: 400, marginTop: 6 }}>
            Manage your consultation hours, weekly schedule, and open booking slots.
          </small>
        </Link>
        <Link className="portal-card" to="/lawyer/cases">
          <div>Cases</div>
          <small style={{ display: 'block', fontWeight: 400, marginTop: 6 }}>
            Open new cases for your clients, edit case details, and track hearings.
          </small>
        </Link>
        <Link className="portal-card" to="/lawyer/messages">
          <div>Messages</div>
          <small style={{ display: 'block', fontWeight: 400, marginTop: 6 }}>
            Chat with the clients of your confirmed appointments.
          </small>
        </Link>
      </div>
    </main>
  );
}
