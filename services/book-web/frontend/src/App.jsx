import { BrowserRouter, Routes, Route, NavLink } from "react-router-dom";
import BooksPage from "./pages/BooksPage.jsx";
import AuthorsPage from "./pages/AuthorsPage.jsx";
import PublishersPage from "./pages/PublishersPage.jsx";
import BookCardPage from "./pages/BookCardPage.jsx";
import NoMetadataPage from "./pages/NoMetadataPage.jsx";

const navStyle = { display: "flex", gap: "1rem", padding: "0.5rem 1rem", borderBottom: "1px solid #ccc" };
const linkStyle = ({ isActive }) => ({ fontWeight: isActive ? "bold" : "normal", textDecoration: "none" });

export default function App() {
  return (
    <BrowserRouter>
      <nav style={navStyle}>
        <NavLink to="/" style={linkStyle}>Книги</NavLink>
        <NavLink to="/authors" style={linkStyle}>Авторы</NavLink>
        <NavLink to="/publishers" style={linkStyle}>Издательства</NavLink>
        <NavLink to="/no-metadata" style={linkStyle}>Без метаданных</NavLink>
      </nav>
      <main style={{ padding: "1rem" }}>
        <Routes>
          <Route path="/" element={<BooksPage />} />
          <Route path="/authors" element={<AuthorsPage />} />
          <Route path="/publishers" element={<PublishersPage />} />
          <Route path="/no-metadata" element={<NoMetadataPage />} />
          <Route path="/books/:sha256" element={<BookCardPage />} />
        </Routes>
      </main>
    </BrowserRouter>
  );
}
