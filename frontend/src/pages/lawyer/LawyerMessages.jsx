import { Link } from 'react-router-dom';
import { MessagesView } from '../client/Messages';

export default function LawyerMessages() {
  return (
    <main className="portal">
      <div className="row" style={{ marginBottom: 20 }}>
        <div>
          <h1 style={{ margin: 0 }}>Messages</h1>
          <p style={{ marginTop: 6 }}>Chat with the clients of your confirmed appointments.</p>
        </div>
        <Link className="btn ghost sm" to="/lawyer/dashboard">← Back to Dashboard</Link>
      </div>
      <MessagesView emptyText="No conversations yet. A chat opens here once you have confirmed a client's appointment." />
    </main>
  );
}
