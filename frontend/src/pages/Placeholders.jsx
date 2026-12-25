import { useAuth } from "../auth/AuthContext";

const heading = (slug) => slug.replace(/-/g, " ").replace(/^./, (c) => c.toUpperCase());

export function ComingSoon({ title }) {
  return <main className="portal"><h1>{heading(title)}</h1><p>Coming soon.</p></main>;
}

export function PortalHome({ title }) {
  const { user, logout } = useAuth();
  return (
    <main className="portal">
      <h1>{title}</h1>
      <p>Signed in as {user.full_name}</p>
      <button className="btn" onClick={logout}>Log out</button>
    </main>
  );
}
