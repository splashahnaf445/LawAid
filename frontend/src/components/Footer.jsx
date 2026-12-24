export default function Footer() {
  return (
    <footer style={{ borderTop: '1px solid var(--line)', padding: '1.5rem', textAlign: 'center', color: 'var(--mut)', fontSize: 13 }}>
      © {new Date().getFullYear()} LawAid
    </footer>
  )
}
